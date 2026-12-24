package controller

import (
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"strconv"
	"strings"

	corev1 "k8s.io/api/core/v1"
	"k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/types"
	"sigs.k8s.io/controller-runtime/pkg/client"

	certdaxv1alpha1 "github.com/certdax/kubernetes-operator/api/v1alpha1"
)

// Binding of CertDax certificate IDs to CertDaxCertificate resources.
//
// The operator's API key can read every certificate in CertDax, private key
// included. A resource therefore never chooses which certificate it gets:
//
//   - An ID the operator requested itself (certdax.com/certificate-id and
//     certdax.com/pending-certificate-id) carries an HMAC signature bound to
//     the resource's UID, namespace and name. Annotations are writable by
//     anyone who may edit the resource; a changed, copied or forged ID fails
//     the signature and is ignored (not fetched, renewed or deleted).
//   - status.certificateId is trusted: only the operator writes the status
//     subresource. An unsigned annotation that matches it (resources from
//     before signing, or after the key was lost) is signed again.
//   - spec.certificateId is honoured for resources the operator created from
//     the CertDax dashboard (signed), and otherwise only in namespaces an
//     administrator allowed (CERTDAX_CERTIFICATE_ID_NAMESPACES).
//   - spec.secretNamespace pointing elsewhere is allowed only for namespaces
//     in CERTDAX_SECRET_NAMESPACES.
const (
	AnnCertificateIDSig = "certdax.com/certificate-id-sig"
	AnnPendingIDSig     = "certdax.com/pending-certificate-id-sig"
	AnnSpecIDSig        = "certdax.com/spec-certificate-id-sig"

	slotCurrent = "current"
	slotPending = "pending"
	slotSpec    = "spec"

	// BindingKeyField is the data key of the binding-key Secret.
	BindingKeyField = "key"

	ReasonCertificateIDNotAllowed = "CertificateIdNotAllowed"
	ReasonSecretNamespaceDenied   = "SecretNamespaceNotAllowed"
	ReasonSecretNotOwned          = "SecretNotOwned"
)

// Policy holds the administrator's choices. The zero value is the strict
// default: no spec.certificateId outside dashboard resources, Secrets only in
// the resource's own namespace.
type Policy struct {
	// Namespaces where spec.certificateId may be set by hand; "*" = all.
	CertificateIDNamespaces []string
	// Namespaces spec.secretNamespace may point to; "*" = all.
	SecretNamespaces []string
}

// ParseNamespaceList reads a comma- or space-separated namespace list.
func ParseNamespaceList(s string) []string {
	var out []string
	for _, f := range strings.FieldsFunc(s, func(r rune) bool { return r == ',' || r == ' ' || r == '\n' || r == '\t' }) {
		if f = strings.TrimSpace(f); f != "" {
			out = append(out, f)
		}
	}
	return out
}

func inList(list []string, ns string) bool {
	for _, x := range list {
		if x == "*" || x == ns {
			return true
		}
	}
	return false
}

// Sign returns the signature for certificate id of certType in slot of cr.
// cr must have a UID (i.e. exist in the API server).
func Sign(key []byte, cr *certdaxv1alpha1.CertDaxCertificate, slot, certType string, id int) string {
	mac := hmac.New(sha256.New, key)
	fmt.Fprintf(mac, "certdax-binding/v1\x00%s\x00%s\x00%s\x00%s\x00%s\x00%d",
		cr.UID, cr.Namespace, cr.Name, slot, certType, id)
	return hex.EncodeToString(mac.Sum(nil))
}

func verify(key []byte, cr *certdaxv1alpha1.CertDaxCertificate, slot, certType string, id int, sig string) bool {
	if len(key) == 0 || id == 0 || sig == "" || cr.UID == "" {
		return false
	}
	return hmac.Equal([]byte(Sign(key, cr, slot, certType, id)), []byte(sig))
}

// annotatedType is the type of the certificate in the Secret: the annotation
// once a request switched type, else the spec.
func annotatedType(cr *certdaxv1alpha1.CertDaxCertificate) string {
	if t := cr.Annotations[AnnCertificateType]; t != "" {
		return t
	}
	return cr.Spec.Type
}

// TrustedCertificate is the certificate (ID and type) a resource may use
// without an explicit spec.certificateId: the signed annotation, else the
// status (only the operator writes it) with the type from the spec, as an
// unsigned type annotation could point the same ID at another certificate.
// ID 0 if neither.
func TrustedCertificate(key []byte, cr *certdaxv1alpha1.CertDaxCertificate) (int, string) {
	typ := annotatedType(cr)
	if id := annotationInt(cr, AnnCertificateID); verify(key, cr, slotCurrent, typ, id, cr.Annotations[AnnCertificateIDSig]) {
		return id, typ
	}
	return cr.Status.CertificateID, cr.Spec.Type
}

// SpecIDSigned reports whether spec.certificateId was set by the operator
// (a resource created from the CertDax dashboard).
func SpecIDSigned(key []byte, cr *certdaxv1alpha1.CertDaxCertificate) bool {
	return verify(key, cr, slotSpec, cr.Spec.Type, cr.Spec.CertificateID, cr.Annotations[AnnSpecIDSig])
}

// SignSpec returns the annotation that marks spec.certificateId as set by the operator.
func SignSpec(key []byte, cr *certdaxv1alpha1.CertDaxCertificate) map[string]string {
	return map[string]string{AnnSpecIDSig: Sign(key, cr, slotSpec, cr.Spec.Type, cr.Spec.CertificateID)}
}

// bindingKey returns the configured key, or a random one for this process
// (tests, or running without a key Secret: signatures are then renewed from
// the status after a restart).
func (r *CertDaxCertificateReconciler) bindingKey() []byte {
	r.keyOnce.Do(func() {
		if len(r.BindingKey) == 0 {
			r.BindingKey = RandomKey()
		}
	})
	return r.BindingKey
}

// RandomKey returns 32 random bytes.
func RandomKey() []byte {
	k := make([]byte, 32)
	if _, err := rand.Read(k); err != nil {
		panic(fmt.Sprintf("no randomness for the binding key: %v", err))
	}
	return k
}

// currentID resolves the certificate the resource serves without a
// spec.certificateId, and repairs the signed annotation when it is missing,
// stale or forged. typ is the type that goes with the returned ID.
func (r *CertDaxCertificateReconciler) currentID(ctx context.Context, cr *certdaxv1alpha1.CertDaxCertificate) (id int, typ string, repaired bool) {
	key := r.bindingKey()
	annID := annotationInt(cr, AnnCertificateID)
	typ = annotatedType(cr)
	if verify(key, cr, slotCurrent, typ, annID, cr.Annotations[AnnCertificateIDSig]) {
		return annID, typ, false
	}
	st := cr.Status.CertificateID
	if st == 0 {
		// Nothing trusted: an annotation without a valid signature is ignored
		// and replaced as soon as the operator requests a certificate.
		return 0, cr.Spec.Type, false
	}
	// The status is the operator's own record; an unsigned type annotation
	// is not believed (it could point the same ID at another certificate).
	typ = cr.Spec.Type
	if err := r.patchAnnotations(ctx, cr, map[string]string{
		AnnCertificateID:    strconv.Itoa(st),
		AnnCertificateType:  typ,
		AnnCertificateIDSig: Sign(key, cr, slotCurrent, typ, st),
	}); err != nil {
		return st, typ, false
	}
	return st, typ, true
}

// pendingID is the signed pending certificate, 0 if none (or forged).
func (r *CertDaxCertificateReconciler) pendingID(cr *certdaxv1alpha1.CertDaxCertificate) int {
	id := annotationInt(cr, AnnPendingID)
	if verify(r.bindingKey(), cr, slotPending, cr.Annotations[AnnPendingType], id, cr.Annotations[AnnPendingIDSig]) {
		return id
	}
	return 0
}

// specIDAllowed reports whether spec.certificateId may be used.
func (r *CertDaxCertificateReconciler) specIDAllowed(cr *certdaxv1alpha1.CertDaxCertificate) bool {
	return inList(r.Policy.CertificateIDNamespaces, cr.Namespace) || SpecIDSigned(r.bindingKey(), cr)
}

// secretNamespaceAllowed reports whether the Secret may go to spec.secretNamespace.
func (r *CertDaxCertificateReconciler) secretNamespaceAllowed(cr *certdaxv1alpha1.CertDaxCertificate) bool {
	ns := cr.Spec.SecretNamespace
	return ns == "" || ns == cr.Namespace || inList(r.Policy.SecretNamespaces, ns)
}

// secretTakeoverRefusal explains why an existing Secret must not be
// overwritten by this resource, "" if it may.
func secretTakeoverRefusal(existing *corev1.Secret, cr *certdaxv1alpha1.CertDaxCertificate, wantTLS bool) string {
	if existing.Labels[ManagedByLabel] != ManagedByValue {
		// Taking over a Secret from another tool (e.g. cert-manager) is fine
		// for a TLS Secret only; never for tokens, passwords or other data.
		if existing.Type != corev1.SecretTypeTLS || !wantTLS {
			return fmt.Sprintf("Secret %s/%s already exists (type %s) and is not managed by the CertDax operator; only kubernetes.io/tls Secrets are taken over", existing.Namespace, existing.Name, existing.Type)
		}
	}
	if owner := metav1.GetControllerOf(existing); owner != nil && owner.UID != cr.UID {
		return fmt.Sprintf("Secret %s/%s belongs to %s %s", existing.Namespace, existing.Name, owner.Kind, owner.Name)
	}
	return ""
}

// LoadBindingKey reads the binding key from Secret namespace/name, creating
// it with a random key when missing (first start, or after it was lost:
// resources are then signed again from their status).
func LoadBindingKey(ctx context.Context, c client.Client, reader client.Reader, namespace, name string) ([]byte, error) {
	s := &corev1.Secret{}
	err := reader.Get(ctx, types.NamespacedName{Namespace: namespace, Name: name}, s)
	if err == nil {
		if k := s.Data[BindingKeyField]; len(k) >= 32 {
			return k, nil
		}
		return nil, fmt.Errorf("secret %s/%s has no usable %q (32+ bytes)", namespace, name, BindingKeyField)
	}
	if !errors.IsNotFound(err) {
		return nil, err
	}
	s = &corev1.Secret{
		ObjectMeta: metav1.ObjectMeta{
			Name:      name,
			Namespace: namespace,
			Labels:    map[string]string{ManagedByLabel: ManagedByValue},
		},
		Type: corev1.SecretTypeOpaque,
		Data: map[string][]byte{BindingKeyField: RandomKey()},
	}
	if err := c.Create(ctx, s); err != nil {
		if errors.IsAlreadyExists(err) {
			// Another replica was first
			return LoadBindingKey(ctx, c, reader, namespace, name)
		}
		return nil, err
	}
	return s.Data[BindingKeyField], nil
}
