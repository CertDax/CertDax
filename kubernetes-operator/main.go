package main

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	appsv1 "k8s.io/api/apps/v1"
	corev1 "k8s.io/api/core/v1"
	networkingv1 "k8s.io/api/networking/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	k8sruntime "k8s.io/apimachinery/pkg/runtime"
	"k8s.io/apimachinery/pkg/runtime/schema"
	utilruntime "k8s.io/apimachinery/pkg/util/runtime"
	clientgoscheme "k8s.io/client-go/kubernetes/scheme"
	ctrl "sigs.k8s.io/controller-runtime"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/healthz"
	"sigs.k8s.io/controller-runtime/pkg/log/zap"

	k8serrors "k8s.io/apimachinery/pkg/api/errors"
	"k8s.io/apimachinery/pkg/apis/meta/v1/unstructured"

	"k8s.io/client-go/discovery"

	"github.com/go-logr/logr"
	uzap "go.uber.org/zap"
	"go.uber.org/zap/zapcore"

	certdaxv1alpha1 "github.com/certdax/kubernetes-operator/api/v1alpha1"
	"github.com/certdax/kubernetes-operator/internal/certdax"
	"github.com/certdax/kubernetes-operator/internal/controller"
	"github.com/certdax/kubernetes-operator/internal/enrol"
	"github.com/certdax/kubernetes-operator/internal/logbuffer"
	"github.com/certdax/kubernetes-operator/internal/usage"
)

var version = "dev"

var scheme = k8sruntime.NewScheme()

// bindingKey signs the certificate IDs the operator puts on resources
// (internal/controller/binding.go). Loaded at startup.
var bindingKey []byte

// Cluster external IP discovery is cached to avoid hitting the external
// service on every heartbeat. The value is refreshed periodically.
var (
	externalIPCache     string
	externalIPExpiresAt time.Time
	externalIPMu        sync.Mutex
)

// formatMemoryLimit turns a byte count string (as produced by the downward
// API via resourceFieldRef on limits.memory) into a human-readable MiB value.
// Returns an empty string when no limit is set.
func formatMemoryLimit(raw string) string {
	if raw == "" {
		return ""
	}
	bytes, err := strconv.ParseInt(raw, 10, 64)
	if err != nil || bytes <= 0 {
		return ""
	}
	return fmt.Sprintf("%.0f MiB", float64(bytes)/1024/1024)
}

// discoverClusterExternalIP returns the public egress IP of the cluster.
// It queries a public IP echo service with a short timeout. Results are
// cached for 1 hour. On failure an empty string is returned and the call
// is retried on the next heartbeat after a short back-off.
func discoverClusterExternalIP() string {
	externalIPMu.Lock()
	defer externalIPMu.Unlock()

	if time.Now().Before(externalIPExpiresAt) && externalIPCache != "" {
		return externalIPCache
	}

	client := &http.Client{Timeout: 5 * time.Second}
	resp, err := client.Get("https://api.ipify.org")
	if err != nil {
		// Back off for 5 minutes on failure
		externalIPExpiresAt = time.Now().Add(5 * time.Minute)
		return externalIPCache
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		externalIPExpiresAt = time.Now().Add(5 * time.Minute)
		return externalIPCache
	}
	body, err := io.ReadAll(io.LimitReader(resp.Body, 64))
	if err != nil {
		externalIPExpiresAt = time.Now().Add(5 * time.Minute)
		return externalIPCache
	}
	ip := strings.TrimSpace(string(body))
	if net.ParseIP(ip) == nil {
		externalIPExpiresAt = time.Now().Add(5 * time.Minute)
		return externalIPCache
	}
	externalIPCache = ip
	externalIPExpiresAt = time.Now().Add(1 * time.Hour)
	return externalIPCache
}

func init() {
	utilruntime.Must(clientgoscheme.AddToScheme(scheme))
	utilruntime.Must(certdaxv1alpha1.AddToScheme(scheme))
}

func main() {
	// Setup logger with ring buffer to capture recent logs
	logBuf := logbuffer.New(200)
	opts := zap.Options{Development: false}
	ctrl.SetLogger(zap.New(zap.UseFlagOptions(&opts), zap.RawZapOpts(uzap.WrapCore(func(core zapcore.Core) zapcore.Core {
		return zapcore.NewTee(core, logBuf.ZapCore(zapcore.InfoLevel))
	}))))

	setupLog := ctrl.Log.WithName("setup")

	// Configuration from environment
	apiURL := os.Getenv("CERTDAX_API_URL")
	if apiURL == "" {
		setupLog.Error(fmt.Errorf("CERTDAX_API_URL not set"), "CertDax API URL is required")
		os.Exit(1)
	}

	apiKey := os.Getenv("CERTDAX_API_KEY")
	if apiKey == "" {
		setupLog.Error(fmt.Errorf("CERTDAX_API_KEY not set"), "CertDax API key is required")
		os.Exit(1)
	}

	syncIntervalStr := os.Getenv("CERTDAX_SYNC_INTERVAL")
	defaultSync := 1 * time.Hour
	if syncIntervalStr != "" {
		if d, err := time.ParseDuration(syncIntervalStr); err == nil {
			defaultSync = d
		}
	}

	namespace := os.Getenv("WATCH_NAMESPACE")

	// Create manager
	// Cache only the operator's own Secrets (and one namespace if configured);
	// other Secrets are read directly through the manager's API reader.
	mgrOptions := ctrl.Options{
		Scheme:                 scheme,
		HealthProbeBindAddress: ":8081",
		Cache:                  controller.CacheOptions(namespace),
	}

	mgr, err := ctrl.NewManager(ctrl.GetConfigOrDie(), mgrOptions)
	if err != nil {
		setupLog.Error(err, "Unable to create manager")
		os.Exit(1)
	}

	// Binding key: signs the certificate IDs on resources, so a resource can
	// never pick another certificate by editing an annotation. Kept in a
	// Secret next to the operator; created on first start.
	keySecret := strings.TrimSpace(os.Getenv("CERTDAX_BINDING_KEY_SECRET"))
	if keySecret == "" {
		keySecret = "certdax-operator-binding-key"
	}
	if podNS := os.Getenv("POD_NAMESPACE"); podNS != "" {
		direct, err := client.New(mgr.GetConfig(), client.Options{Scheme: scheme})
		if err == nil {
			bindingKey, err = controller.LoadBindingKey(context.Background(), direct, direct, podNS, keySecret)
		}
		if err != nil {
			setupLog.Error(err, "Unable to load the binding key", "secret", podNS+"/"+keySecret)
			os.Exit(1)
		}
	} else {
		setupLog.Info("POD_NAMESPACE not set: the binding key only lives in this process; resources are signed again from their status after a restart")
		bindingKey = controller.RandomKey()
	}
	policy := controller.Policy{
		CertificateIDNamespaces: controller.ParseNamespaceList(os.Getenv("CERTDAX_CERTIFICATE_ID_NAMESPACES")),
		SecretNamespaces:        controller.ParseNamespaceList(os.Getenv("CERTDAX_SECRET_NAMESPACES")),
	}

	// Set up the CertDax API client. CERTDAX_CA_BUNDLE (a file or inline PEM)
	// is trusted on top of the system roots, so the API can sit behind an
	// internal CA in token mode too, not only with Vault enrolment.
	caBundle := readMaybeFile(os.Getenv("CERTDAX_CA_BUNDLE"))
	certdaxClient := certdax.NewClient(apiURL, apiKey)
	if caBundle != "" {
		certdaxClient = certdax.NewClientWithCA(apiURL, apiKey, []byte(caBundle))
	}

	// Start heartbeat goroutine
	operatorToken := os.Getenv("CERTDAX_OPERATOR_TOKEN")
	heartbeatClient, mtlsResult, enrolCfg, mtlsErr := buildHeartbeatClient(apiURL, operatorToken, setupLog)
	// If Vault enrolment provided a CA chain that signs the backend
	// frontend certificate, also use it to verify the regular
	// cert-fetching client. The cert-fetch path goes over the public
	// ingress (typically port 443, fronted by a public CA), so the
	// trust pool is the system store + the internal CA on top.
	if mtlsResult != nil && len(mtlsResult.CAPEM) > 0 {
		certdaxClient = certdax.NewClientWithCA(apiURL, apiKey, mtlsResult.CAPEM)
	}

	// Set up the controller
	reconciler := &controller.CertDaxCertificateReconciler{
		Client:      mgr.GetClient(),
		APIReader:   mgr.GetAPIReader(),
		Scheme:      mgr.GetScheme(),
		CertDaxAPI:  certdaxClient,
		DefaultSync: defaultSync,
		BindingKey:  bindingKey,
		Policy:      policy,
	}
	if err := reconciler.SetupWithManager(mgr); err != nil {
		setupLog.Error(err, "Unable to create controller")
		os.Exit(1)
	}

	// Health checks
	if err := mgr.AddHealthzCheck("healthz", healthz.Ping); err != nil {
		setupLog.Error(err, "Unable to set up health check")
		os.Exit(1)
	}
	if err := mgr.AddReadyzCheck("readyz", healthz.Ping); err != nil {
		setupLog.Error(err, "Unable to set up readiness check")
		os.Exit(1)
	}

	setupLog.Info("Starting CertDax Kubernetes Operator",
		"apiURL", apiURL,
		"syncInterval", defaultSync.String(),
		"version", version,
		"certificateIdNamespaces", policy.CertificateIDNamespaces,
		"secretNamespaces", policy.SecretNamespaces,
	)

	// Heartbeat goroutine — re-uses the enrolment result captured above
	if heartbeatClient != nil {
		k8sClient := mgr.GetClient()
		go runHeartbeat(heartbeatClient, k8sClient, mgr.GetAPIReader(), namespace, 30*time.Second, logBuf)
		setupLog.Info("Heartbeat reporting enabled")
		if enrolCfg != nil && mtlsResult != nil {
			go runEnrolmentMaintenance(enrolCfg, mtlsResult, heartbeatClient, 10*time.Minute)
		}
	} else if mtlsErr != nil {
		setupLog.Error(mtlsErr, "Heartbeat disabled — Vault enrolment failed and no fallback token set")
	} else {
		setupLog.Info("Heartbeat disabled — set CERTDAX_OPERATOR_TOKEN or VAULT_* envs to enable")
	}

	if err := mgr.Start(ctrl.SetupSignalHandler()); err != nil {
		setupLog.Error(err, "Problem running manager")
		os.Exit(1)
	}
}

// buildHeartbeatClient picks the strongest available authentication
// path. Order:
//
//  1. Vault AppRole + mTLS (RFC 0001 §6.3) when VAULT_ADDR + role_id +
//     wrap_token / cached cert are present. This is the v2.0+ default.
//  2. Legacy CERTDAX_OPERATOR_TOKEN bearer fallback. Kept so existing
//     installs that haven't been re-enrolled keep talking until the
//     operator is upgraded chart-side.
//  3. Nothing — heartbeat is disabled and the operator runs reconcile-only.
func buildHeartbeatClient(apiURL, operatorToken string, log logr.Logger) (*certdax.Client, *enrol.Result, *enrol.Config, error) {
	vaultAddr := strings.TrimSpace(os.Getenv("VAULT_ADDR"))
	if vaultAddr != "" {
		// The mTLS heartbeat does not go through the public Let's
		// Encrypt ingress — that ingress terminates TLS and would
		// strip the client cert. Instead we hit the dedicated mTLS
		// listener (port 10443 on docker-compose, NodePort 30444 in
		// the Helm chart). CERTDAX_MTLS_API_URL points at it; if
		// unset we fall back to apiURL for backwards compatibility
		// with installs that publish a single ingress for both.
		mtlsURL := strings.TrimSpace(os.Getenv("CERTDAX_MTLS_API_URL"))
		if mtlsURL == "" {
			mtlsURL = apiURL
		}
		cfg := &enrol.Config{
			StateDir:   envDefault("CERTDAX_STATE_DIR", "/var/lib/certdax-operator"),
			VaultAddr:  vaultAddr,
			RoleID:     os.Getenv("VAULT_ROLE_ID"),
			WrapToken:  os.Getenv("VAULT_WRAP_TOKEN"),
			CAChainPEM: readMaybeFile(os.Getenv("CERTDAX_CA_BUNDLE")),
			PKIMount:   envDefault("VAULT_PKI_MOUNT", "pki_internal"),
			PKIRole:    envDefault("VAULT_PKI_ROLE", "operator"),
			CommonName: os.Getenv("OPERATOR_CN"),
			CertTTL:    envDefault("OPERATOR_CERT_TTL", "24h"),
			Log:        ctrl.Log.WithName("enrol"),
			Recover: func(cert tls.Certificate, roots *x509.CertPool) (string, string, error) {
				return certdax.NewMTLSClient(mtlsURL, cert, roots).RecoverToken()
			},
		}
		// OPERATOR_CN is optional: without it the operator derives its
		// identity from its Vault token (policy operator-<id>).
		// Mirror the enrolment state into a Secret so a rescheduled pod
		// keeps its identity (the wrap token is single-use).
		if name := strings.TrimSpace(os.Getenv("CERTDAX_STATE_SECRET")); name != "" {
			ns := os.Getenv("POD_NAMESPACE")
			if ns == "" {
				return nil, nil, nil, fmt.Errorf("POD_NAMESPACE is required when CERTDAX_STATE_SECRET is set")
			}
			direct, err := client.New(ctrl.GetConfigOrDie(), client.Options{Scheme: scheme})
			if err != nil {
				return nil, nil, nil, fmt.Errorf("kubernetes client for enrolment state: %w", err)
			}
			cfg.Store = &enrol.SecretStore{Client: direct, Namespace: ns, Name: name}
		}
		res, err := enrol.EnsureCertificate(cfg)
		if err != nil {
			return nil, nil, nil, fmt.Errorf("vault enrolment: %w", err)
		}
		log.Info("Vault enrolment succeeded; using mTLS for heartbeat",
			"commonName", res.CommonName,
			"mtlsURL", mtlsURL,
			"serial", res.Serial,
			"notAfter", res.NotAfter.Format(time.RFC3339),
		)
		return certdax.NewMTLSClient(mtlsURL, res.Certificate, res.RootCAs), res, cfg, nil
	}
	if operatorToken != "" {
		log.Info("Using legacy bearer-token heartbeat (no VAULT_ADDR set)")
		if ca := readMaybeFile(os.Getenv("CERTDAX_CA_BUNDLE")); ca != "" {
			return certdax.NewClientWithCA(apiURL, operatorToken, []byte(ca)), nil, nil, nil
		}
		return certdax.NewClient(apiURL, operatorToken), nil, nil, nil
	}
	return nil, nil, nil, nil
}

// runEnrolmentMaintenance keeps the periodic Vault token alive and
// renews the mTLS client cert at half its lifetime, swapping it into
// the heartbeat client. Without it the cert expires after its TTL and
// the operator drops offline.
func runEnrolmentMaintenance(cfg *enrol.Config, res *enrol.Result, hb *certdax.Client, interval time.Duration) {
	logger := ctrl.Log.WithName("enrol")
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for range ticker.C {
		next, err := enrol.Maintain(cfg, res)
		if err != nil {
			logger.Error(err, "Enrolment maintenance failed; retrying", "certNotAfter", res.NotAfter.Format(time.RFC3339))
			continue
		}
		if next != res {
			hb.SetClientCertificate(next.Certificate)
			res = next
		}
	}
}

func envDefault(key, def string) string {
	if v := strings.TrimSpace(os.Getenv(key)); v != "" {
		return v
	}
	return def
}

// readMaybeFile returns the content of the path when it points at an
// existing file. Otherwise it treats the value itself as inline PEM
// data (operator may also embed the CA bundle directly via Helm).
func readMaybeFile(value string) string {
	v := strings.TrimSpace(value)
	if v == "" {
		return ""
	}
	if data, err := os.ReadFile(v); err == nil {
		return string(data)
	}
	return v
}

func runHeartbeat(heartbeatClient *certdax.Client, k8sClient client.Client, apiReader client.Reader, watchNamespace string, interval time.Duration, logBuf *logbuffer.RingBuffer) {
	logger := ctrl.Log.WithName("heartbeat")

	// Prime CPU measurement before waiting so first heartbeat already has a delta
	prevCPUTime := getProcessCPUTime()
	prevWall := time.Now()

	// Wait a bit for the cache to sync
	time.Sleep(5 * time.Second)

	// Discover Kubernetes version (once)
	k8sVersion := discoverK8sVersion()

	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	for ; true; <-ticker.C {
		cpuTime := getProcessCPUTime()
		now := time.Now()

		var cpuPercent string
		wallDelta := now.Sub(prevWall).Seconds()
		if wallDelta > 0 {
			pct := (cpuTime - prevCPUTime) / wallDelta * 100
			cpuPercent = fmt.Sprintf("%.1f%%", pct)
		}
		prevCPUTime = cpuTime
		prevWall = now

		payload := buildHeartbeatPayload(k8sClient, apiReader, watchNamespace, cpuPercent, logBuf, k8sVersion)
		hbResp, err := heartbeatClient.SendHeartbeat(payload)
		if err != nil {
			logger.Error(err, "Failed to send heartbeat")
			continue
		}

		// Handle dashboard-initiated self-uninstall request.
		if hbResp.PendingUninstall {
			handleSelfUninstall(heartbeatClient, k8sClient, logger)
			return
		}

		// Reconcile desired certificates from the dashboard
		if len(hbResp.DesiredCertificates) > 0 || true {
			reconcileDesiredCertificates(k8sClient, watchNamespace, hbResp.DesiredCertificates, logger)
		}

		// Delete CRs requested via the dashboard
		if len(hbResp.DeleteCertificates) > 0 {
			deleteCertificateCRs(k8sClient, apiReader, watchNamespace, hbResp.DeleteCertificates, logger)
		}
	}
}

// handleSelfUninstall is invoked when the CertDax backend requests that this
// operator remove itself from the cluster. The operator acknowledges the
// request (which causes the server to delete its DB record), then deletes its
// own Deployment resource. Kubernetes terminates the pod shortly after, so we
// also exit the process as a fallback.
func handleSelfUninstall(apiClient *certdax.Client, k8sClient client.Client, logger logr.Logger) {
	logger.Info("Received self-uninstall request from CertDax dashboard")

	// Acknowledge first so the server deletes our record even if the in-cluster
	// cleanup fails.
	if err := apiClient.AckUninstalled(); err != nil {
		logger.Error(err, "Failed to acknowledge uninstall (will continue cleanup regardless)")
	} else {
		logger.Info("CertDax server acknowledged uninstall; operator record deleted")
	}

	// Delete our own Deployment so the cluster stops running us.
	podNamespace := os.Getenv("POD_NAMESPACE")
	deploymentName := os.Getenv("DEPLOYMENT_NAME")
	if podNamespace == "" || deploymentName == "" {
		logger.Info("POD_NAMESPACE or DEPLOYMENT_NAME env var missing; cannot auto-delete own Deployment. Remove the helm release manually.",
			"namespace", podNamespace, "deployment", deploymentName)
	} else {
		dep := &appsv1.Deployment{
			ObjectMeta: metav1.ObjectMeta{
				Name:      deploymentName,
				Namespace: podNamespace,
			},
		}
		ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
		defer cancel()
		if err := k8sClient.Delete(ctx, dep); err != nil {
			if k8serrors.IsNotFound(err) {
				logger.Info("Operator Deployment already gone", "deployment", deploymentName, "namespace", podNamespace)
			} else {
				logger.Error(err, "Failed to delete operator Deployment",
					"deployment", deploymentName, "namespace", podNamespace)
			}
		} else {
			logger.Info("Deleted operator Deployment; pod will be terminated by kubelet",
				"deployment", deploymentName, "namespace", podNamespace)
		}
	}

	// Give the API server a moment to propagate the deletion, then exit the
	// process so the pod is replaced with nothing (since the Deployment is gone).
	time.Sleep(5 * time.Second)
	logger.Info("Operator exiting after self-uninstall")
	os.Exit(0)
}

const dashboardManagedLabel = "certdax.com/dashboard-managed"

// reconcileDesiredCertificates ensures the cluster matches the desired state from the CertDax dashboard.
// It creates missing CertDaxCertificate CRs and deletes ones removed from the dashboard.
// Only CRs with the "certdax.com/dashboard-managed" label are managed; manually-created CRs are untouched.
func reconcileDesiredCertificates(k8sClient client.Client, watchNamespace string, desired []certdax.DesiredCertificate, logger logr.Logger) {
	ctx := context.Background()

	// Build a set of desired deployment IDs
	desiredByID := make(map[int]certdax.DesiredCertificate, len(desired))
	for _, d := range desired {
		desiredByID[d.ID] = d
	}

	// List all dashboard-managed CertDaxCertificates
	var certList certdaxv1alpha1.CertDaxCertificateList
	listOpts := []client.ListOption{
		client.MatchingLabels{dashboardManagedLabel: "true"},
	}
	if watchNamespace != "" {
		listOpts = append(listOpts, client.InNamespace(watchNamespace))
	}
	if err := k8sClient.List(ctx, &certList, listOpts...); err != nil {
		logger.Error(err, "Failed to list dashboard-managed CertDaxCertificates")
		return
	}

	// Track existing deployment IDs in cluster. Labels can be copied: a CR
	// only counts for a desired deployment at the namespace and name the
	// operator gives it.
	existingIDs := make(map[int]certdaxv1alpha1.CertDaxCertificate)
	for _, cr := range certList.Items {
		if idStr, ok := cr.Labels["certdax.com/deployment-id"]; ok {
			if id, err := strconv.Atoi(idStr); err == nil {
				if d, wanted := desiredByID[id]; wanted && (cr.Namespace != deploymentNamespace(d) || cr.Name != deploymentCRName(id)) {
					continue
				}
				existingIDs[id] = cr
			}
		}
	}

	// Dashboard deployments name their certificate in spec.certificateId:
	// sign it (and put it back if someone changed it), so the reconciler
	// accepts it whatever the certificateIdNamespaces policy says.
	for id, cr := range existingIDs {
		d, wanted := desiredByID[id]
		if !wanted {
			continue
		}
		cr := cr
		if cr.Spec.CertificateID != d.CertificateID || cr.Spec.Type != d.Type {
			cr.Spec.CertificateID, cr.Spec.Type = d.CertificateID, d.Type
			if err := k8sClient.Update(ctx, &cr); err != nil {
				logger.Error(err, "Failed to restore the dashboard certificate on CertDaxCertificate", "name", cr.Name, "namespace", cr.Namespace)
				continue
			}
		}
		if !controller.SpecIDSigned(bindingKey, &cr) {
			signDashboardCR(ctx, k8sClient, &cr, logger)
		}
	}

	// Create missing CRs
	for id, d := range desiredByID {
		if _, exists := existingIDs[id]; exists {
			continue
		}
		ns := deploymentNamespace(d)
		crName := deploymentCRName(id)

		cr := &certdaxv1alpha1.CertDaxCertificate{
			ObjectMeta: metav1.ObjectMeta{
				Name:      crName,
				Namespace: ns,
				Labels: map[string]string{
					dashboardManagedLabel:       "true",
					"certdax.com/deployment-id": strconv.Itoa(id),
				},
			},
			Spec: certdaxv1alpha1.CertDaxCertificateSpec{
				CertificateID: d.CertificateID,
				Type:          d.Type,
				SecretName:    d.SecretName,
				SyncInterval:  d.SyncInterval,
				IncludeCA:     d.IncludeCA,
			},
		}

		if err := k8sClient.Create(ctx, cr); err != nil {
			if k8serrors.IsAlreadyExists(err) {
				continue
			}
			logger.Error(err, "Failed to create CertDaxCertificate from dashboard", "name", crName, "namespace", ns)
		} else {
			logger.Info("Created CertDaxCertificate from dashboard", "name", crName, "namespace", ns, "certificateId", d.CertificateID)
			signDashboardCR(ctx, k8sClient, cr, logger)
		}
	}

	// Delete CRs that are no longer desired
	for id, cr := range existingIDs {
		if _, wanted := desiredByID[id]; wanted {
			continue
		}
		crCopy := cr
		if err := k8sClient.Delete(ctx, &crCopy); err != nil {
			if !k8serrors.IsNotFound(err) {
				logger.Error(err, "Failed to delete CertDaxCertificate removed from dashboard", "name", cr.Name, "namespace", cr.Namespace)
			}
		} else {
			logger.Info("Deleted CertDaxCertificate removed from dashboard", "name", cr.Name, "namespace", cr.Namespace)
		}
	}
}

func deploymentNamespace(d certdax.DesiredCertificate) string {
	if d.Namespace == "" {
		return "default"
	}
	return d.Namespace
}

func deploymentCRName(id int) string { return fmt.Sprintf("cdx-deploy-%d", id) }

// signDashboardCR marks spec.certificateId of a dashboard CR as set by the operator.
func signDashboardCR(ctx context.Context, k8sClient client.Client, cr *certdaxv1alpha1.CertDaxCertificate, logger logr.Logger) {
	base := cr.DeepCopy()
	if cr.Annotations == nil {
		cr.Annotations = map[string]string{}
	}
	for k, v := range controller.SignSpec(bindingKey, cr) {
		cr.Annotations[k] = v
	}
	if err := k8sClient.Patch(ctx, cr, client.MergeFrom(base)); err != nil {
		logger.Error(err, "Failed to sign the dashboard CertDaxCertificate", "name", cr.Name, "namespace", cr.Namespace)
	}
}

// resolvedCertificateID is the certificate a CR serves: spec.certificateId,
// else the signed annotation or the status. Never an unsigned annotation.
func resolvedCertificateID(cr *certdaxv1alpha1.CertDaxCertificate) int {
	if cr.Spec.CertificateID != 0 {
		return cr.Spec.CertificateID
	}
	id, _ := controller.TrustedCertificate(bindingKey, cr)
	return id
}

// deleteCertificateCRs deletes CertDaxCertificate CRs that have been marked
// for deletion via the dashboard (for YAML-created certs).
func deleteCertificateCRs(k8sClient client.Client, apiReader client.Reader, watchNamespace string, toDelete []certdax.DeleteCertificate, logger logr.Logger) {
	ctx := context.Background()

	var certList certdaxv1alpha1.CertDaxCertificateList
	listOpts := []client.ListOption{}
	if watchNamespace != "" {
		listOpts = append(listOpts, client.InNamespace(watchNamespace))
	}
	if err := k8sClient.List(ctx, &certList, listOpts...); err != nil {
		logger.Error(err, "Failed to list CertDaxCertificates for deletion")
		return
	}

	// Build a set of (certificate_id, type) to delete
	deleteSet := make(map[string]bool, len(toDelete))
	for _, d := range toDelete {
		key := fmt.Sprintf("%d/%s", d.CertificateID, d.Type)
		deleteSet[key] = true
	}

	for _, cr := range certList.Items {
		// Skip dashboard-managed CRs — those are handled by reconcileDesiredCertificates
		if cr.Labels[dashboardManagedLabel] == "true" {
			continue
		}

		// Resolve cert ID the same way as the heartbeat
		resolvedID := resolvedCertificateID(&cr)

		key := fmt.Sprintf("%d/%s", resolvedID, cr.Spec.Type)
		if !deleteSet[key] {
			continue
		}

		// Delete the associated TLS secret first
		secretNs := cr.Spec.SecretNamespace
		if secretNs == "" {
			secretNs = cr.Namespace
		}
		secret := &corev1.Secret{}
		secretKey := client.ObjectKey{Namespace: secretNs, Name: controller.SanitizeSecretName(cr.Spec.SecretName)}
		// Directly: an unlabelled Secret is not in the operator's cache.
		// Only a Secret the operator wrote for this certificate is removed.
		if err := apiReader.Get(ctx, secretKey, secret); err == nil &&
			secret.Labels[controller.ManagedByLabel] == controller.ManagedByValue &&
			secret.Labels["certdax.com/certificate-id"] == strconv.Itoa(resolvedID) {
			if err := k8sClient.Delete(ctx, secret); err != nil && !k8serrors.IsNotFound(err) {
				logger.Error(err, "Failed to delete TLS secret", "secret", secretKey)
			} else {
				logger.Info("Deleted TLS secret for CR deletion", "secret", secretKey)
			}
		}

		// Delete the CR
		crCopy := cr
		if err := k8sClient.Delete(ctx, &crCopy); err != nil {
			if !k8serrors.IsNotFound(err) {
				logger.Error(err, "Failed to delete CertDaxCertificate CR", "name", cr.Name, "namespace", cr.Namespace)
			}
		} else {
			logger.Info("Deleted CertDaxCertificate CR per dashboard request", "name", cr.Name, "namespace", cr.Namespace, "certificateId", resolvedID)
		}
	}
}

// getProcessCPUTime returns the process CPU time (user + system) in seconds
// using the getrusage syscall, which is always available.
func getProcessCPUTime() float64 {
	var usage syscall.Rusage
	if err := syscall.Getrusage(syscall.RUSAGE_SELF, &usage); err != nil {
		return 0
	}
	userSec := float64(usage.Utime.Sec) + float64(usage.Utime.Usec)/1e6
	sysSec := float64(usage.Stime.Sec) + float64(usage.Stime.Usec)/1e6
	return userSec + sysSec
}

func discoverK8sVersion() string {
	cfg, err := ctrl.GetConfig()
	if err != nil {
		return ""
	}
	dc, err := discovery.NewDiscoveryClientForConfig(cfg)
	if err != nil {
		return ""
	}
	info, err := dc.ServerVersion()
	if err != nil {
		return ""
	}
	return info.GitVersion
}

func buildHeartbeatPayload(k8sClient client.Client, apiReader client.Reader, watchNamespace string, cpuPercent string, logBuf *logbuffer.RingBuffer, k8sVersion string) *certdax.HeartbeatPayload {
	ctx := context.Background()

	// Count managed CertDaxCertificates
	var certList certdaxv1alpha1.CertDaxCertificateList
	listOpts := []client.ListOption{}
	if watchNamespace != "" {
		listOpts = append(listOpts, client.InNamespace(watchNamespace))
	}
	// Build a map of secret (ns/name) -> ingress/ingressroute names that reference it
	secretToIngresses := map[string][]string{}
	// and the fuller "used by" index (Ingress, IngressRoute, Gateway API, pods)
	used := usage.Index{}

	// Standard Kubernetes Ingresses
	var ingressList networkingv1.IngressList
	if err := k8sClient.List(ctx, &ingressList); err == nil {
		for _, ing := range ingressList.Items {
			for _, tls := range ing.Spec.TLS {
				key := ing.Namespace + "/" + tls.SecretName
				secretToIngresses[key] = append(secretToIngresses[key], ing.Namespace+"/"+ing.Name)
				used.AddIngress("Ingress", ing.Namespace, ing.Name, tls.SecretName, tls.Hosts)
			}
		}
	}

	// Traefik IngressRoutes
	irGVK := schema.GroupVersionKind{Group: "traefik.io", Version: "v1alpha1", Kind: "IngressRoute"}
	irList := &unstructured.UnstructuredList{}
	irList.SetGroupVersionKind(irGVK)
	if err := k8sClient.List(ctx, irList); err == nil {
		for _, ir := range irList.Items {
			tlsObj, found, _ := unstructured.NestedMap(ir.Object, "spec", "tls")
			if !found {
				continue
			}
			if secretName, ok := tlsObj["secretName"].(string); ok && secretName != "" {
				key := ir.GetNamespace() + "/" + secretName
				secretToIngresses[key] = append(secretToIngresses[key], ir.GetNamespace()+"/"+ir.GetName())
				used.AddIngress("IngressRoute", ir.GetNamespace(), ir.GetName(), secretName, nil)
			}
		}
	}

	// Gateway API and pods are read uncached (no informers, list only)
	if apiReader != nil {
		usage.CollectGateways(ctx, apiReader, used)
		usage.CollectCephClusters(ctx, apiReader, used)
	}

	managed, ready, failed, pending := 0, 0, 0, 0
	certs := []certdax.ManagedCert{}
	if err := k8sClient.List(ctx, &certList, listOpts...); err == nil {
		if apiReader != nil {
			usage.CollectPods(ctx, apiReader, certList.Items, used)
		}
		managed = len(certList.Items)
		for _, c := range certList.Items {
			if c.Status.Ready {
				ready++
			} else if c.Status.Message == "Waiting for certificate to be issued" || c.Status.Message == "" {
				pending++
			} else {
				failed++
			}
			ns := c.Spec.SecretNamespace
			if ns == "" {
				ns = c.Namespace
			}
			// Resolve certificate ID: spec, else signed annotation or status
			resolvedID := resolvedCertificateID(&c)

			_, isDashboardManaged := c.Labels[dashboardManagedLabel]
			usedBy, usedByTruncated := used.For(ns + "/" + controller.SanitizeSecretName(c.Spec.SecretName))

			certs = append(certs, certdax.ManagedCert{
				CertificateID:    resolvedID,
				Type:             c.Spec.Type,
				SecretName:       controller.SanitizeSecretName(c.Spec.SecretName),
				Namespace:        ns,
				CommonName:       c.Status.CommonName,
				Ready:            c.Status.Ready,
				ExpiresAt:        c.Status.ExpiresAt,
				LastSyncedAt:     c.Status.LastSyncedAt,
				Message:          c.Status.Message,
				Ingresses:        secretToIngresses[ns+"/"+controller.SanitizeSecretName(c.Spec.SecretName)],
				UsedBy:           usedBy,
				UsedByTruncated:  usedByTruncated,
				CRName:           c.Name,
				DashboardManaged: isDashboardManaged,
			})
		}
	}

	// Collect last error from any failed cert (skip pending/waiting states)
	var lastError string
	for _, c := range certList.Items {
		if !c.Status.Ready && c.Status.Message != "" && c.Status.Message != "Waiting for certificate to be issued" {
			lastError = c.Status.Message
			break
		}
	}

	// Get memory stats
	var memStats runtime.MemStats
	runtime.ReadMemStats(&memStats)

	// List available namespaces (exclude system and infrastructure namespaces)
	podNamespace := os.Getenv("POD_NAMESPACE")
	excludeNs := map[string]bool{
		"kube-system": true, "kube-public": true, "kube-node-lease": true,
		"local-path-storage": true,
	}
	if podNamespace != "" {
		excludeNs[podNamespace] = true
	}
	var availableNamespaces []string
	var nsList corev1.NamespaceList
	if err := k8sClient.List(ctx, &nsList); err == nil {
		for _, ns := range nsList.Items {
			name := ns.Name
			if excludeNs[name] {
				continue
			}
			// Exclude CertDax-related namespaces
			if strings.HasPrefix(name, "certdax") {
				continue
			}
			availableNamespaces = append(availableNamespaces, name)
		}
	}

	return &certdax.HeartbeatPayload{
		Namespace:           os.Getenv("POD_NAMESPACE"),
		DeploymentName:      os.Getenv("DEPLOYMENT_NAME"),
		ClusterName:         os.Getenv("CLUSTER_NAME"),
		OperatorVersion:     version,
		KubernetesVersion:   k8sVersion,
		PodName:             os.Getenv("POD_NAME"),
		PodIP:               os.Getenv("POD_IP"),
		NodeName:            os.Getenv("NODE_NAME"),
		ClusterExternalIP:   discoverClusterExternalIP(),
		CPUUsage:            cpuPercent,
		MemoryUsage:         fmt.Sprintf("%.1f MiB", float64(memStats.Alloc)/1024/1024),
		MemoryLimit:         formatMemoryLimit(os.Getenv("MEMORY_LIMIT")),
		ManagedCertificates: managed,
		ReadyCertificates:   ready,
		PendingCertificates: pending,
		FailedCertificates:  failed,
		Certificates:        certs,
		AvailableNamespaces: availableNamespaces,
		LastError:           lastError,
		RecentLogs:          logBuf.Lines(),
	}
}
