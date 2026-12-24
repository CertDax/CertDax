// Package controller implements the Kubernetes reconciler for CertDaxCertificate resources.
package controller

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	stderrors "errors"
	"fmt"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	corev1 "k8s.io/api/core/v1"
	"k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/labels"
	"k8s.io/apimachinery/pkg/runtime"
	"k8s.io/apimachinery/pkg/types"
	ctrl "sigs.k8s.io/controller-runtime"
	"sigs.k8s.io/controller-runtime/pkg/cache"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/controller/controllerutil"
	"sigs.k8s.io/controller-runtime/pkg/log"

	certdaxv1alpha1 "github.com/certdax/kubernetes-operator/api/v1alpha1"
	certdaxclient "github.com/certdax/kubernetes-operator/internal/certdax"
)

// sanitizeSecretName ensures the name is a valid RFC 1123 subdomain.
var nonAlphanumDot = regexp.MustCompile(`[^a-z0-9.-]`)
var multiDash = regexp.MustCompile(`-{2,}`)

func SanitizeSecretName(name string) string {
	name = strings.ToLower(name)
	name = strings.ReplaceAll(name, "*", "wildcard")
	name = nonAlphanumDot.ReplaceAllString(name, "-")
	name = multiDash.ReplaceAllString(name, "-")
	name = strings.Trim(name, "-.")
	if name == "" {
		name = "cert-tls"
	}
	return name
}

// CertDaxCertificateReconciler reconciles a CertDaxCertificate object.
type CertDaxCertificateReconciler struct {
	client.Client
	// APIReader reads straight from the API server. The manager's cache only
	// holds Secrets labelled ManagedByLabel=ManagedByValue (see CacheOptions),
	// so a Secret the operator has not labelled yet (a keystore password
	// Secret, or a TLS Secret taken over from another tool) is read here.
	APIReader   client.Reader
	Scheme      *runtime.Scheme
	CertDaxAPI  *certdaxclient.Client
	DefaultSync time.Duration
	// BindingKey signs the certificate IDs the operator writes on resources
	// (see binding.go). Empty: a random key for this process.
	BindingKey []byte
	// Policy: where spec.certificateId and spec.secretNamespace are allowed.
	Policy  Policy
	keyOnce sync.Once
}

// Label the operator puts on every Secret it writes; its cache holds only these.
const (
	ManagedByLabel = "app.kubernetes.io/managed-by"
	ManagedByValue = "certdax-operator"
)

// secretReader is the uncached reader in the manager, the client in tests.
func (r *CertDaxCertificateReconciler) secretReader() client.Reader {
	if r.APIReader != nil {
		return r.APIReader
	}
	return r.Client
}

// CacheOptions limits the manager's Secret cache to the operator's own
// Secrets. Without it controller-runtime caches every Secret in the cluster
// (Owns(&corev1.Secret{})), which outgrew a 128Mi memory limit in a cluster
// with a few hundred Secrets.
func CacheOptions(namespace string) cache.Options {
	opts := cache.Options{
		ByObject: map[client.Object]cache.ByObject{
			&corev1.Secret{}: {Label: labels.SelectorFromSet(labels.Set{ManagedByLabel: ManagedByValue})},
		},
	}
	if namespace != "" {
		opts.DefaultNamespaces = map[string]cache.Config{namespace: {}}
	}
	return opts
}

// mergeLabels keeps labels other tools put on a Secret and overlays the
// operator's own.
func mergeLabels(existing, own map[string]string) map[string]string {
	out := make(map[string]string, len(existing)+len(own))
	for k, v := range existing {
		out[k] = v
	}
	for k, v := range own {
		out[k] = v
	}
	return out
}

// labelsCurrent reports whether every label the operator wants is on the Secret.
func labelsCurrent(have, want map[string]string) bool {
	for k, v := range want {
		if have[k] != v {
			return false
		}
	}
	return true
}

// Reconcile fetches the certificate from CertDax and creates/updates the TLS secret.
func (r *CertDaxCertificateReconciler) Reconcile(ctx context.Context, req ctrl.Request) (ctrl.Result, error) {
	logger := log.FromContext(ctx)

	// Fetch the CertDaxCertificate resource
	var certCR certdaxv1alpha1.CertDaxCertificate
	if err := r.Get(ctx, req.NamespacedName, &certCR); err != nil {
		if errors.IsNotFound(err) {
			return ctrl.Result{}, nil
		}
		return ctrl.Result{}, err
	}
	if !certCR.DeletionTimestamp.IsZero() {
		// Being deleted (e.g. its namespace is going away): writing a Secret
		// or status now only produces "being terminated" errors. With
		// deletePolicy Delete, first remove what this resource requested.
		if controllerutil.ContainsFinalizer(&certCR, CleanupFinalizer) {
			return r.finishDelete(ctx, &certCR)
		}
		logger.V(1).Info("CertDaxCertificate is being deleted, skipping", "name", certCR.Name)
		return ctrl.Result{}, nil
	}
	wantFinalizer := certCR.Spec.DeletePolicy == DeletePolicyDelete
	if wantFinalizer != controllerutil.ContainsFinalizer(&certCR, CleanupFinalizer) {
		base := certCR.DeepCopy()
		if wantFinalizer {
			controllerutil.AddFinalizer(&certCR, CleanupFinalizer)
		} else {
			controllerutil.RemoveFinalizer(&certCR, CleanupFinalizer)
		}
		if err := r.patchFinalizers(ctx, &certCR, base); err != nil {
			if errors.IsConflict(err) {
				return ctrl.Result{RequeueAfter: time.Second}, nil
			}
			return ctrl.Result{}, err
		}
	}

	// Which certificate and which namespace this resource may use
	if certCR.Spec.CertificateID != 0 && !r.specIDAllowed(&certCR) {
		return r.refuse(ctx, &certCR, ReasonCertificateIDNotAllowed, fmt.Sprintf(
			"spec.certificateId is not allowed in namespace %s: a cluster administrator can allow it (security.certificateIdNamespaces in the operator's Helm values), or deploy the certificate from the CertDax dashboard",
			certCR.Namespace), 0)
	}
	if !r.secretNamespaceAllowed(&certCR) {
		return r.refuse(ctx, &certCR, ReasonSecretNamespaceDenied, fmt.Sprintf(
			"spec.secretNamespace %s is not allowed: a cluster administrator can allow it (security.secretNamespaces in the operator's Helm values)",
			certCR.Spec.SecretNamespace), 0)
	}

	// Determine sync interval
	syncInterval := r.DefaultSync
	if certCR.Spec.SyncInterval != "" {
		if d, err := time.ParseDuration(certCR.Spec.SyncInterval); err == nil {
			syncInterval = d
		}
	}

	// ---- Certificate request flow ----
	// If certificateId is 0 and a request block is provided, ask the backend
	// to create a new certificate first.
	// The signed annotation is written first and survives status conflicts,
	// so it wins over the status (which can lag after a certificate switch).
	// An annotation without a valid signature is never used (binding.go).
	certID := certCR.Spec.CertificateID
	trustedType := certCR.Spec.Type
	if certID == 0 {
		certID, trustedType, _ = r.currentID(ctx, &certCR)
	}
	justRequested := false

	if certID == 0 {
		if certCR.Spec.Request == nil {
			r.updateStatus(ctx, &certCR, false, "certificateId is 0 and no request block provided", "", "")
			logger.Info("Nothing to do: no certificateId and no request block", "name", certCR.Name)
			return ctrl.Result{}, nil
		}

		logger.Info("Requesting new certificate via CertDax API",
			"name", certCR.Name,
			"commonName", certCR.Spec.Request.CommonName,
			"type", certCR.Spec.Type,
		)

		resp, err := r.CertDaxAPI.RequestCertificate(requestPayload(&certCR.Spec))
		if err != nil {
			r.updateStatus(ctx, &certCR, false, fmt.Sprintf("Failed to request certificate: %v", err), "", "")
			logger.Error(err, "Failed to request certificate from CertDax")
			return ctrl.Result{RequeueAfter: syncInterval}, nil
		}

		certID = resp.ID
		logger.Info("Certificate requested successfully",
			"name", certCR.Name,
			"newCertificateId", certID,
			"status", resp.Status,
		)

		// Persist the assigned ID via annotation (survives status conflicts)
		latest := &certdaxv1alpha1.CertDaxCertificate{}
		if err := r.Get(ctx, req.NamespacedName, latest); err != nil {
			logger.Error(err, "Failed to re-fetch CR after certificate request")
			return ctrl.Result{RequeueAfter: 5 * time.Second}, nil
		}
		if latest.Annotations == nil {
			latest.Annotations = make(map[string]string)
		}
		latest.Annotations[AnnCertificateID] = fmt.Sprintf("%d", certID)
		latest.Annotations[AnnCertificateType] = certCR.Spec.Type
		latest.Annotations[AnnCertificateIDSig] = Sign(r.bindingKey(), latest, slotCurrent, certCR.Spec.Type, certID)
		latest.Annotations[AnnRequestHash] = RequestHash(&certCR.Spec)
		if err := r.Update(ctx, latest); err != nil {
			logger.Error(err, "Failed to save certificate-id annotation")
			return ctrl.Result{RequeueAfter: 5 * time.Second}, nil
		}

		// Now update status (retry once on conflict since the annotation update just changed the resource)
		for attempt := 0; attempt < 2; attempt++ {
			fresh := &certdaxv1alpha1.CertDaxCertificate{}
			if err := r.Get(ctx, req.NamespacedName, fresh); err != nil {
				break
			}
			fresh.Status.CertificateID = certID
			fresh.Status.Message = fmt.Sprintf("Certificate requested (id=%d), waiting for issuance", certID)
			if err := r.Status().Update(ctx, fresh); err == nil {
				break
			}
		}

		// For ACME certs the cert won't be ready immediately; requeue.
		if resp.Status != "issued" {
			return ctrl.Result{RequeueAfter: 30 * time.Second}, nil
		}
		justRequested = true
	}

	// Type of the certificate currently in the Secret: a changed request can
	// switch type (e.g. private CA -> ACME) only once the new one is issued.
	currentType := certCR.Spec.Type
	if certCR.Spec.CertificateID == 0 && !justRequested {
		currentType = trustedType
	}

	// A changed request block orders a new certificate; the current one is
	// served until the new one is issued.
	notice := ""
	soon := false
	if !justRequested && certCR.Spec.CertificateID == 0 && certCR.Spec.Request != nil {
		notice, soon = r.followRequestChange(ctx, &certCR, &certID, &currentType)
	}

	// Renewal asked for via the certdax.com/renew-requested annotation.
	if want := certCR.Annotations[AnnRenewRequested]; want != "" && want != certCR.Annotations[AnnRenewHandled] {
		result := "requested"
		if err := r.CertDaxAPI.RenewCertificate(currentType, certID); err != nil {
			result = "refused: " + err.Error()
		}
		if err := r.patchAnnotations(ctx, &certCR, map[string]string{AnnRenewHandled: want, AnnRenewResult: result}); err != nil {
			logger.Error(err, "Failed to record renewal result")
		}
		logger.Info("Renewal requested via annotation", "name", certCR.Name, "certificateId", certID, "result", result)
		notice = joinNotice(notice, "Renewal "+result)
		soon = true
	}

	logger.V(1).Info("Reconciling CertDaxCertificate",
		"name", certCR.Name,
		"certificateId", certID,
		"type", certCR.Spec.Type,
	)

	// Fetch certificate from CertDax API
	certResp, err := r.CertDaxAPI.FetchCertificate(currentType, certID)
	if err != nil {
		if stderrors.Is(err, certdaxclient.ErrNotYetIssued) {
			certCR.Status.CertDaxStatus = "pending"
			// Only update status if it changed, to avoid triggering a watch event loop
			if certCR.Status.Message != "Waiting for certificate to be issued" {
				r.updateStatusWithReason(ctx, &certCR, false, "Waiting for certificate to be issued", "", "", "Pending")
			}
			logger.Info("Certificate not yet issued, will retry in 60s", "name", certCR.Name, "certificateId", certID)
			return ctrl.Result{RequeueAfter: 60 * time.Second}, nil
		}
		var failed *certdaxclient.RequestFailedError
		if stderrors.As(err, &failed) {
			certCR.Status.CertDaxStatus = "error"
			// CertDax retries failed ACME requests itself; keep polling so the
			// Secret appears as soon as a retry (or a manual Renew) succeeds.
			msg := "CertDax could not issue the certificate: " + failed.Message
			if certCR.Status.Message != msg {
				r.updateStatusWithReason(ctx, &certCR, false, msg, "", "", "Failed")
			}
			logger.Info("Certificate request failed in CertDax, will retry in 5m", "name", certCR.Name, "certificateId", certID, "reason", failed.Message)
			return ctrl.Result{RequeueAfter: 5 * time.Minute}, nil
		}
		if stderrors.Is(err, certdaxclient.ErrNotFound) {
			r.updateStatus(ctx, &certCR, false, "Certificate not found in CertDax (deleted?)", "", "")
			logger.Info("Certificate not found (404), stopping reconcile", "name", certCR.Name, "certificateId", certID)
			return ctrl.Result{}, nil
		}
		r.updateStatus(ctx, &certCR, false, fmt.Sprintf("Failed to fetch certificate: %v", err), "", "")
		logger.Error(err, "Failed to fetch certificate from CertDax")
		return ctrl.Result{RequeueAfter: syncInterval}, nil
	}

	// Determine target namespace
	secretNamespace := certCR.Namespace
	if certCR.Spec.SecretNamespace != "" {
		secretNamespace = certCR.Spec.SecretNamespace
	}

	// Build the TLS secret
	secret := &corev1.Secret{
		ObjectMeta: metav1.ObjectMeta{
			Name:      SanitizeSecretName(certCR.Spec.SecretName),
			Namespace: secretNamespace,
		},
	}

	// Check if the secret already exists
	// Read directly: a Secret without the operator's label is not in the
	// cache, and "not found" would make the operator try to create it.
	existingSecret := &corev1.Secret{}
	err = r.secretReader().Get(ctx, types.NamespacedName{Name: secret.Name, Namespace: secret.Namespace}, existingSecret)
	secretExists := err == nil
	if secretExists {
		wantTLS := !(certResp.IsCA || certResp.PrivateKeyPEM == "")
		if why := secretTakeoverRefusal(existingSecret, &certCR, wantTLS); why != "" {
			return r.refuse(ctx, &certCR, ReasonSecretNotOwned, why, time.Minute)
		}
	}

	// tls.crt: for ACME the leaf plus the intermediates (full chain), as web
	// and mail servers serve tls.crt as-is and clients need the intermediate.
	// Private-CA certificates keep the leaf only (the root is in ca.crt).
	tlsCrt := TLSCertificatePEM(currentType, certResp)

	// Prepare secret data.
	//
	// CA certificates are distributed as trust anchors only — the backend
	// never sends the CA's private key, so we must materialise an Opaque
	// secret with a single `ca.crt` entry. Building a kubernetes.io/tls
	// secret without tls.key would be rejected by the API server, and we
	// must never surface a CA private key in the cluster anyway.
	isCAOnly := certResp.IsCA || certResp.PrivateKeyPEM == ""
	if isCAOnly {
		secret.Type = corev1.SecretTypeOpaque
		secret.Data = map[string][]byte{
			"ca.crt": []byte(certResp.CertificatePEM),
		}
	} else {
		secret.Type = corev1.SecretTypeTLS
		secret.Data = map[string][]byte{
			corev1.TLSCertKey:       []byte(tlsCrt),
			corev1.TLSPrivateKeyKey: []byte(certResp.PrivateKeyPEM),
		}

		// Add CA certificate if available and requested
		if certCR.Spec.IncludeCA && certResp.ChainPEM != "" {
			secret.Data["ca.crt"] = []byte(certResp.ChainPEM)
		}
	}

	// Apply labels
	secret.Labels = map[string]string{}
	for k, v := range certCR.Spec.SecretLabels {
		secret.Labels[k] = v
	}
	// The operator's own labels last: a secretLabels entry must not hide the
	// Secret from the operator's label-filtered cache.
	secret.Labels[ManagedByLabel] = ManagedByValue
	secret.Labels["certdax.com/certificate-id"] = fmt.Sprintf("%d", certID)
	secret.Labels["certdax.com/certificate-type"] = currentType

	// Apply annotations
	secret.Annotations = map[string]string{
		"certdax.com/common-name": certResp.CommonName,
		"certdax.com/expires-at":  certResp.ExpiresAt,
		"certdax.com/synced-at":   time.Now().UTC().Format(time.RFC3339),
	}
	for k, v := range certCR.Spec.SecretAnnotations {
		secret.Annotations[k] = v
	}

	// PKCS#12 keystore (spec.keystores.pkcs12), for Windows/IIS/Java
	if !isCAOnly {
		var prev *corev1.Secret
		if secretExists {
			prev = existingSecret
		}
		notice = joinNotice(notice, r.applyPKCS12(ctx, &certCR, secret, prev))
	}

	// Set owner reference only if secret is in the same namespace
	if secretNamespace == certCR.Namespace {
		secret.OwnerReferences = []metav1.OwnerReference{
			*metav1.NewControllerRef(&certCR, certdaxv1alpha1.GroupVersion.WithKind("CertDaxCertificate")),
		}
	}

	// Create or update the secret
	if secretExists {
		// Skip update if cert data hasn't changed (avoids re-triggering reconcile loops)
		unchanged := false
		if isCAOnly {
			unchanged = existingSecret.Type == corev1.SecretTypeOpaque &&
				string(existingSecret.Data["ca.crt"]) == certResp.CertificatePEM
		} else {
			unchanged = string(existingSecret.Data[corev1.TLSCertKey]) == tlsCrt &&
				string(existingSecret.Data[corev1.TLSPrivateKeyKey]) == certResp.PrivateKeyPEM &&
				string(existingSecret.Data[KeystoreP12Key]) == string(secret.Data[KeystoreP12Key]) &&
				string(existingSecret.Data[TruststoreP12Key]) == string(secret.Data[TruststoreP12Key]) &&
				existingSecret.Annotations[PKCS12ProfileAnnot] == secret.Annotations[PKCS12ProfileAnnot]
		}
		// A missing label is a change too: without it the Secret stays
		// invisible to the operator's cache and watch.
		unchanged = unchanged && labelsCurrent(existingSecret.Labels, secret.Labels)
		if unchanged {
			logger.V(1).Info("TLS secret already up to date, skipping update", "secret", secret.Name, "namespace", secret.Namespace)
		} else {
			// Detect renewal: old expiry differs from new expiry
			oldExpiry := ""
			if existingSecret.Annotations != nil {
				oldExpiry = existingSecret.Annotations["certdax.com/expires-at"]
			}
			// Kubernetes forbids changing a Secret's type in place; if we
			// are switching between TLS and Opaque (e.g. a leaf cert was
			// reassigned to a CA, or vice-versa) we have to delete the
			// old secret first and recreate it.
			if existingSecret.Type != secret.Type {
				if err := r.Delete(ctx, existingSecret); err != nil && !errors.IsNotFound(err) {
					return r.secretWriteFailed(ctx, &certCR, "Failed to delete secret for type change", err, certResp)
				}
				if err := r.Create(ctx, secret); err != nil {
					return r.secretWriteFailed(ctx, &certCR, "Failed to recreate secret after type change", err, certResp)
				}
				logger.Info("Recreated secret with new type",
					"secret", secret.Name, "namespace", secret.Namespace, "newType", secret.Type)
			} else {
				existingSecret.Data = secret.Data
				existingSecret.Labels = mergeLabels(existingSecret.Labels, secret.Labels)
				existingSecret.Annotations = secret.Annotations
				if secretNamespace == certCR.Namespace {
					existingSecret.OwnerReferences = secret.OwnerReferences
				}
				if err := r.Update(ctx, existingSecret); err != nil {
					return r.secretWriteFailed(ctx, &certCR, "Failed to update secret", err, certResp)
				}
			}
			if oldExpiry != "" && oldExpiry != certResp.ExpiresAt {
				logger.Info("Certificate renewed — TLS secret updated",
					"secret", secret.Name,
					"namespace", secret.Namespace,
					"commonName", certResp.CommonName,
					"previousExpiry", oldExpiry,
					"newExpiry", certResp.ExpiresAt,
				)
			} else {
				logger.Info("TLS secret updated", "secret", secret.Name, "namespace", secret.Namespace, "commonName", certResp.CommonName)
			}
		}
	} else {
		if err := r.Create(ctx, secret); err != nil {
			return r.secretWriteFailed(ctx, &certCR, "Failed to create secret", err, certResp)
		}
		logger.Info("TLS secret created",
			"secret", secret.Name,
			"namespace", secret.Namespace,
			"commonName", certResp.CommonName,
			"expires", certResp.ExpiresAt,
		)
	}

	// Update status. A renewal that is running or failed in CertDax still
	// serves the last issued certificate; say so, and look again sooner so
	// the renewed certificate lands without waiting a full sync interval.
	message, requeue := syncedMessage(certResp, syncInterval)
	if notice != "" {
		message = joinNotice(notice, message)
	}
	if soon && requeue > time.Minute {
		requeue = time.Minute
	}
	certCR.Status.CertDaxStatus = certResp.Status
	if certCR.Status.CertDaxStatus == "" {
		certCR.Status.CertDaxStatus = "valid"
	}
	r.updateStatus(ctx, &certCR, true, message, certResp.CommonName, certResp.ExpiresAt)

	return ctrl.Result{RequeueAfter: requeue}, nil
}

// TLSCertificatePEM is the tls.crt content for a certificate: the full chain
// (leaf + intermediates) for ACME, the leaf only for private-CA certificates.
func TLSCertificatePEM(certType string, resp *certdaxclient.CertificateResponse) string {
	leaf := resp.CertificatePEM
	chain := strings.TrimSpace(resp.ChainPEM)
	if certType != "acme" || chain == "" {
		return leaf
	}
	if !strings.HasSuffix(leaf, "\n") {
		leaf += "\n"
	}
	return leaf + chain + "\n"
}

// syncedMessage is the status message after a successful sync and when to
// look again: soon while CertDax is renewing or after a failed renewal.
func syncedMessage(resp *certdaxclient.CertificateResponse, syncInterval time.Duration) (string, time.Duration) {
	soon := 5 * time.Minute
	if syncInterval < soon {
		soon = syncInterval
	}
	switch resp.Status {
	case "error":
		msg := "Certificate synced (last issued version); renewal failed in CertDax"
		if resp.ErrorMessage != "" {
			msg += ": " + resp.ErrorMessage
		}
		return msg, soon
	case "pending", "renewing", "processing", "awaiting_dns_ownership":
		return "Certificate synced (last issued version); renewal in progress in CertDax", soon
	}
	return "Certificate synced successfully", syncInterval
}

// namespaceTerminating reports whether err is the API server refusing new
// objects because the namespace is being deleted. That is the normal end of a
// CertDaxCertificate whose namespace is removed, not a failure.
func namespaceTerminating(err error) bool {
	return errors.HasStatusCause(err, corev1.NamespaceTerminatingCause)
}

// secretWriteFailed handles a failed write of the TLS Secret. A namespace
// that is being deleted ends the reconcile quietly; anything else is recorded
// in the status and returned as an error, so controller-runtime retries it
// with backoff. (It ignores RequeueAfter when an error is returned, and warns
// about the combination, so only the error is returned.)
func (r *CertDaxCertificateReconciler) secretWriteFailed(
	ctx context.Context,
	certCR *certdaxv1alpha1.CertDaxCertificate,
	what string,
	err error,
	certResp *certdaxclient.CertificateResponse,
) (ctrl.Result, error) {
	if namespaceTerminating(err) {
		log.FromContext(ctx).V(1).Info("Namespace is being deleted, skipping secret sync",
			"name", certCR.Name, "namespace", certCR.Namespace)
		return ctrl.Result{}, nil
	}
	r.updateStatus(ctx, certCR, false, fmt.Sprintf("%s: %v", what, err), certResp.CommonName, certResp.ExpiresAt)
	return ctrl.Result{}, err
}

func (r *CertDaxCertificateReconciler) updateStatus(
	ctx context.Context,
	certCR *certdaxv1alpha1.CertDaxCertificate,
	ready bool,
	message, commonName, expiresAt string,
) {
	r.updateStatusWithReason(ctx, certCR, ready, message, commonName, expiresAt, "Reconciled")
}

func (r *CertDaxCertificateReconciler) updateStatusWithReason(
	ctx context.Context,
	certCR *certdaxv1alpha1.CertDaxCertificate,
	ready bool,
	message, commonName, expiresAt, reason string,
) {
	// Re-fetch the latest version to avoid conflict errors
	latest := &certdaxv1alpha1.CertDaxCertificate{}
	if err := r.Get(ctx, types.NamespacedName{Name: certCR.Name, Namespace: certCR.Namespace}, latest); err != nil {
		if errors.IsNotFound(err) {
			return // CR was deleted, nothing to update
		}
		log.FromContext(ctx).Error(err, "Failed to re-fetch CertDaxCertificate for status update")
		return
	}

	latest.Status.Ready = ready
	latest.Status.Message = message
	latest.Status.LastSyncedAt = time.Now().UTC().Format(time.RFC3339)
	if commonName != "" {
		latest.Status.CommonName = commonName
	}
	if expiresAt != "" {
		latest.Status.ExpiresAt = expiresAt
	}
	latest.Status.SecretName = SanitizeSecretName(certCR.Spec.SecretName)
	if certCR.Status.CertificateID != 0 {
		latest.Status.CertificateID = certCR.Status.CertificateID
	}
	if certCR.Status.CertDaxStatus != "" {
		latest.Status.CertDaxStatus = certCR.Status.CertDaxStatus
	}

	conditionType := "Ready"
	conditionStatus := metav1.ConditionFalse
	if ready {
		conditionStatus = metav1.ConditionTrue
	}

	// Update or add condition
	found := false
	for i, c := range latest.Status.Conditions {
		if c.Type == conditionType {
			latest.Status.Conditions[i].Status = conditionStatus
			latest.Status.Conditions[i].Message = message
			latest.Status.Conditions[i].LastTransitionTime = metav1.Now()
			latest.Status.Conditions[i].Reason = reason
			found = true
			break
		}
	}
	if !found {
		latest.Status.Conditions = append(latest.Status.Conditions, metav1.Condition{
			Type:               conditionType,
			Status:             conditionStatus,
			Message:            message,
			Reason:             reason,
			LastTransitionTime: metav1.Now(),
		})
	}

	if err := r.Status().Update(ctx, latest); err != nil {
		if errors.IsNotFound(err) || namespaceTerminating(err) {
			return // CR or its namespace is being deleted
		}
		log.FromContext(ctx).Error(err, "Failed to update CertDaxCertificate status")
	}
}

// SetupWithManager sets up the controller with the Manager.
func (r *CertDaxCertificateReconciler) SetupWithManager(mgr ctrl.Manager) error {
	return ctrl.NewControllerManagedBy(mgr).
		For(&certdaxv1alpha1.CertDaxCertificate{}).
		Owns(&corev1.Secret{}).
		Complete(r)
}

// Annotations and finalizer used by the operator.
const (
	AnnCertificateID   = "certdax.com/certificate-id"
	AnnCertificateType = "certdax.com/certificate-type"
	AnnRequestHash     = "certdax.com/request-hash"
	AnnPendingID       = "certdax.com/pending-certificate-id"
	AnnPendingType     = "certdax.com/pending-certificate-type"
	AnnPendingHash     = "certdax.com/pending-request-hash"
	// Set AnnRenewRequested to a new value (e.g. a timestamp) to renew once;
	// the operator copies it to AnnRenewHandled and writes AnnRenewResult.
	AnnRenewRequested = "certdax.com/renew-requested"
	AnnRenewHandled   = "certdax.com/renew-handled"
	AnnRenewResult    = "certdax.com/renew-result"

	CleanupFinalizer   = "certdax.com/cleanup"
	DeletePolicyDelete = "Delete"
)

// RequestHash identifies the requested certificate: type plus request block.
func RequestHash(spec *certdaxv1alpha1.CertDaxCertificateSpec) string {
	b, _ := json.Marshal(struct {
		Type    string                              `json:"type"`
		Request *certdaxv1alpha1.CertificateRequest `json:"request"`
	}{spec.Type, spec.Request})
	sum := sha256.Sum256(b)
	return hex.EncodeToString(sum[:8])
}

func requestPayload(spec *certdaxv1alpha1.CertDaxCertificateSpec) *certdaxclient.CertificateRequestPayload {
	q := spec.Request
	return &certdaxclient.CertificateRequestPayload{
		CommonName:         q.CommonName,
		SANDomains:         q.SANDomains,
		Type:               spec.Type,
		ProviderID:         q.ProviderID,
		DnsProviderID:      q.DnsProviderID,
		CaID:               q.CaID,
		IsCA:               q.IsCA,
		AutoRenew:          q.AutoRenew,
		ReuseKey:           q.ReuseKey,
		ValidityDays:       q.ValidityDays,
		KeyType:            q.KeyType,
		KeySize:            q.KeySize,
		Country:            q.Country,
		State:              q.State,
		Locality:           q.Locality,
		Organization:       q.Organization,
		OrganizationalUnit: q.OrganizationalUnit,
	}
}

func annotationInt(cr *certdaxv1alpha1.CertDaxCertificate, key string) int {
	n, err := strconv.Atoi(cr.Annotations[key])
	if err != nil || n < 0 {
		return 0
	}
	return n
}

// refuse marks the resource not ready with reason and msg and stops; after
// requeue if > 0 (a condition that can clear by itself), else on the next change.
func (r *CertDaxCertificateReconciler) refuse(ctx context.Context, cr *certdaxv1alpha1.CertDaxCertificate, reason, msg string, requeue time.Duration) (ctrl.Result, error) {
	if cr.Status.Message != msg || cr.Status.Ready {
		log.FromContext(ctx).Info("CertDaxCertificate refused", "name", cr.Name, "namespace", cr.Namespace, "reason", reason, "message", msg)
		r.updateStatusWithReason(ctx, cr, false, msg, "", "", reason)
	}
	return ctrl.Result{RequeueAfter: requeue}, nil
}

func joinNotice(a, b string) string {
	if a == "" {
		return b
	}
	if b == "" {
		return a
	}
	return a + "; " + b
}

// patchAnnotations sets annotations (an empty value removes one) on the
// stored object and mirrors them on cr.
func (r *CertDaxCertificateReconciler) patchAnnotations(ctx context.Context, cr *certdaxv1alpha1.CertDaxCertificate, set map[string]string) error {
	latest := &certdaxv1alpha1.CertDaxCertificate{}
	if err := r.Get(ctx, types.NamespacedName{Name: cr.Name, Namespace: cr.Namespace}, latest); err != nil {
		return err
	}
	base := latest.DeepCopy()
	if latest.Annotations == nil {
		latest.Annotations = map[string]string{}
	}
	if cr.Annotations == nil {
		cr.Annotations = map[string]string{}
	}
	for k, v := range set {
		if v == "" {
			delete(latest.Annotations, k)
			delete(cr.Annotations, k)
		} else {
			latest.Annotations[k] = v
			cr.Annotations[k] = v
		}
	}
	return r.Patch(ctx, latest, client.MergeFrom(base))
}

// followRequestChange handles a request block that differs from the one the
// current certificate was requested with: it orders the new certificate and,
// once CertDax has issued it, switches certID/currentType to it. Until then
// the current certificate keeps being served. Returns a status notice and
// whether to look again soon.
func (r *CertDaxCertificateReconciler) followRequestChange(
	ctx context.Context,
	cr *certdaxv1alpha1.CertDaxCertificate,
	certID *int,
	currentType *string,
) (string, bool) {
	logger := log.FromContext(ctx)
	want := RequestHash(&cr.Spec)
	stored := cr.Annotations[AnnRequestHash]
	if stored == "" {
		// Requested before the operator tracked requests: adopt as is.
		if err := r.patchAnnotations(ctx, cr, map[string]string{AnnRequestHash: want, AnnCertificateType: *currentType}); err != nil {
			logger.Error(err, "Failed to record request hash")
		}
		return "", false
	}
	if stored == want {
		if cr.Annotations[AnnPendingID] != "" {
			// The change was undone before the new certificate arrived.
			r.discardPending(ctx, cr)
		}
		return "", false
	}

	pendingID := r.pendingID(cr)
	if cr.Annotations[AnnPendingHash] != want || pendingID == 0 {
		if pendingID != 0 {
			r.discardPending(ctx, cr) // ordered for an earlier change
		}
		resp, err := r.CertDaxAPI.RequestCertificate(requestPayload(&cr.Spec))
		if err != nil {
			logger.Error(err, "Requesting the changed certificate failed", "name", cr.Name)
			return fmt.Sprintf("The request changed, but CertDax refused the new certificate (%v); the current certificate stays", err), true
		}
		if resp.ID == *certID && cr.Spec.Type == *currentType {
			// CertDax handed back the same certificate (only e.g. reuseKey changed).
			_ = r.patchAnnotations(ctx, cr, map[string]string{AnnRequestHash: want})
			return "", false
		}
		pendingID = resp.ID
		if err := r.patchAnnotations(ctx, cr, map[string]string{
			AnnPendingID:    strconv.Itoa(pendingID),
			AnnPendingType:  cr.Spec.Type,
			AnnPendingHash:  want,
			AnnPendingIDSig: Sign(r.bindingKey(), cr, slotPending, cr.Spec.Type, pendingID),
		}); err != nil {
			logger.Error(err, "Failed to record the pending certificate")
		}
		logger.Info("Request changed, new certificate requested", "name", cr.Name, "current", *certID, "new", pendingID)
	}

	if _, err := r.CertDaxAPI.FetchCertificate(cr.Spec.Type, pendingID); err != nil {
		var failed *certdaxclient.RequestFailedError
		if stderrors.As(err, &failed) {
			return fmt.Sprintf("The new certificate (id=%d) for the changed request failed in CertDax: %s; the current certificate stays", pendingID, failed.Message), true
		}
		return fmt.Sprintf("New certificate (id=%d) for the changed request is being issued; the current certificate stays until then", pendingID), true
	}

	// Issued: switch over.
	oldID, oldType := *certID, *currentType
	if err := r.patchAnnotations(ctx, cr, map[string]string{
		AnnCertificateID:    strconv.Itoa(pendingID),
		AnnCertificateType:  cr.Spec.Type,
		AnnCertificateIDSig: Sign(r.bindingKey(), cr, slotCurrent, cr.Spec.Type, pendingID),
		AnnRequestHash:      want,
		AnnPendingID:        "",
		AnnPendingType:      "",
		AnnPendingHash:      "",
		AnnPendingIDSig:     "",
	}); err != nil {
		logger.Error(err, "Failed to switch to the new certificate")
		return "Switching to the new certificate failed; retrying", true
	}
	*certID, *currentType = pendingID, cr.Spec.Type
	cr.Status.CertificateID = pendingID
	logger.Info("Switched to the certificate of the changed request", "name", cr.Name, "old", oldID, "new", pendingID)
	if cr.Spec.DeletePolicy == DeletePolicyDelete && oldID != pendingID {
		if err := r.deleteInCertDax(ctx, cr, oldType, oldID); err != nil {
			logger.Error(err, "Removing the replaced certificate from CertDax failed", "certificateId", oldID)
		}
	}
	return "Switched to the new certificate after the request changed", false
}

// discardPending forgets a pending certificate (and removes it from CertDax
// with deletePolicy Delete).
func (r *CertDaxCertificateReconciler) discardPending(ctx context.Context, cr *certdaxv1alpha1.CertDaxCertificate) {
	// Only a signed pending ID is removed from CertDax; a forged one is just dropped.
	id, typ := r.pendingID(cr), cr.Annotations[AnnPendingType]
	_ = r.patchAnnotations(ctx, cr, map[string]string{AnnPendingID: "", AnnPendingType: "", AnnPendingHash: "", AnnPendingIDSig: ""})
	if id != 0 && typ != "" && cr.Spec.DeletePolicy == DeletePolicyDelete {
		if err := r.deleteInCertDax(ctx, cr, typ, id); err != nil {
			log.FromContext(ctx).Error(err, "Removing the abandoned certificate from CertDax failed", "certificateId", id)
		}
	}
}

// usedElsewhere reports whether another CertDaxCertificate (not being
// deleted) serves or waits for this certificate.
func (r *CertDaxCertificateReconciler) usedElsewhere(ctx context.Context, self *certdaxv1alpha1.CertDaxCertificate, certType string, certID int) (bool, error) {
	var all certdaxv1alpha1.CertDaxCertificateList
	if err := r.List(ctx, &all); err != nil {
		return false, err
	}
	for i := range all.Items {
		o := &all.Items[i]
		if (o.Namespace == self.Namespace && o.Name == self.Name) || !o.DeletionTimestamp.IsZero() {
			continue
		}
		curType := o.Annotations[AnnCertificateType]
		if curType == "" {
			curType = o.Spec.Type
		}
		ids := []struct {
			t  string
			id int
		}{
			{o.Spec.Type, o.Spec.CertificateID},
			{curType, annotationInt(o, AnnCertificateID)},
			{curType, o.Status.CertificateID},
			{o.Annotations[AnnPendingType], annotationInt(o, AnnPendingID)},
		}
		for _, x := range ids {
			if x.id == certID && x.t == certType {
				return true, nil
			}
		}
	}
	return false, nil
}

// deleteInCertDax removes a certificate this resource requested, unless
// another CertDaxCertificate still uses it.
func (r *CertDaxCertificateReconciler) deleteInCertDax(ctx context.Context, cr *certdaxv1alpha1.CertDaxCertificate, certType string, certID int) error {
	if certID == 0 || certType == "" {
		return nil
	}
	used, err := r.usedElsewhere(ctx, cr, certType, certID)
	if err != nil {
		return err
	}
	if used {
		log.FromContext(ctx).Info("Certificate still used by another CertDaxCertificate, kept in CertDax", "certificateId", certID)
		return nil
	}
	return r.CertDaxAPI.DeleteCertificate(certType, certID)
}

// finishDelete runs the Delete policy for a resource being deleted, then
// releases it. A CertDax outage is retried for up to 10 minutes; after that
// the resource is released anyway so a namespace deletion never hangs.
func (r *CertDaxCertificateReconciler) finishDelete(ctx context.Context, cr *certdaxv1alpha1.CertDaxCertificate) (ctrl.Result, error) {
	logger := log.FromContext(ctx)
	var errs []error
	// Only what this resource requested (signed annotation or status), never
	// an id given in spec.certificateId or written into an annotation by hand.
	curID, curType := TrustedCertificate(r.bindingKey(), cr)
	if err := r.deleteInCertDax(ctx, cr, curType, curID); err != nil {
		errs = append(errs, err)
	}
	if err := r.deleteInCertDax(ctx, cr, cr.Annotations[AnnPendingType], r.pendingID(cr)); err != nil {
		errs = append(errs, err)
	}
	if len(errs) > 0 && time.Since(cr.DeletionTimestamp.Time) < 10*time.Minute {
		logger.Error(stderrors.Join(errs...), "Removing the certificate from CertDax failed, retrying", "name", cr.Name)
		return ctrl.Result{RequeueAfter: 30 * time.Second}, nil
	}
	if len(errs) > 0 {
		logger.Error(stderrors.Join(errs...), "Giving up removing the certificate from CertDax; it stays there", "name", cr.Name)
	}
	base := cr.DeepCopy()
	controllerutil.RemoveFinalizer(cr, CleanupFinalizer)
	if err := r.patchFinalizers(ctx, cr, base); err != nil {
		switch {
		case errors.IsNotFound(err):
		case errors.IsConflict(err):
			// Changed meanwhile, e.g. the garbage collector dropped its
			// foregroundDeletion finalizer: retry with the current object.
			// The CertDax delete above is idempotent (a 404 counts as done).
			return ctrl.Result{RequeueAfter: time.Second}, nil
		default:
			return ctrl.Result{}, err
		}
	}
	return ctrl.Result{}, nil
}

// patchFinalizers writes cr's finalizer list. A merge patch replaces the
// whole list, so it is sent with the resourceVersion: a stale copy then gives
// a conflict instead of putting back a finalizer someone else removed (the API
// server refuses that with "no new finalizers can be added if the object is
// being deleted").
func (r *CertDaxCertificateReconciler) patchFinalizers(ctx context.Context, cr, base *certdaxv1alpha1.CertDaxCertificate) error {
	return r.Patch(ctx, cr, client.MergeFromWithOptions(base, client.MergeFromWithOptimisticLock{}))
}
