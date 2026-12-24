package controller

import (
	"context"
	"fmt"
	"strings"
	"testing"

	corev1 "k8s.io/api/core/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
	"k8s.io/apimachinery/pkg/types"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/client/fake"

	certdaxv1alpha1 "github.com/certdax/kubernetes-operator/api/v1alpha1"
)

func secretOrNil(t *testing.T, c client.Client, ns, name string) *corev1.Secret {
	t.Helper()
	s := &corev1.Secret{}
	if err := c.Get(context.Background(), types.NamespacedName{Namespace: ns, Name: name}, s); err != nil {
		return nil
	}
	return s
}

func expectRefused(t *testing.T, c client.Client, reason string) *certdaxv1alpha1.CertDaxCertificate {
	t.Helper()
	got := readCert(t, c)
	if got.Status.Ready {
		t.Fatalf("expected the resource refused (%s), it is ready: %q", reason, got.Status.Message)
	}
	for _, cond := range got.Status.Conditions {
		if cond.Reason == reason {
			return got
		}
	}
	t.Fatalf("expected reason %s, got %q %+v", reason, got.Status.Message, got.Status.Conditions)
	return nil
}

// ---- spec.certificateId ----

func TestSpecCertificateIdRefusedByDefault(t *testing.T) {
	r, c := newReconcilerRaw(t, nil, testCert())
	reconcileOK(t, r)
	got := expectRefused(t, c, ReasonCertificateIDNotAllowed)
	if !strings.Contains(got.Status.Message, "certificateIdNamespaces") {
		t.Fatalf("the message should say how to allow it, got %q", got.Status.Message)
	}
	if s := secretOrNil(t, c, "test", "web-tls"); s != nil {
		t.Fatalf("no certificate may be fetched, got a Secret %v", s.Data)
	}
}

func TestSpecCertificateIdAllowedByNamespacePolicy(t *testing.T) {
	for _, allow := range []string{"test", "*"} {
		r, c := newReconcilerRaw(t, nil, testCert())
		r.Policy = Policy{CertificateIDNamespaces: ParseNamespaceList("other, " + allow)}
		reconcileOK(t, r)
		if s := secretOrNil(t, c, "test", "web-tls"); s == nil || string(s.Data[corev1.TLSPrivateKeyKey]) != "KEY" {
			t.Fatalf("allow %q: expected the certificate served, got %v", allow, s)
		}
	}
}

func TestDashboardSignedSpecIdAllowedButNotAfterAChange(t *testing.T) {
	cr := testCert()
	withUID(cr)
	cr.Annotations = SignSpec(testBindingKey, cr)
	r, c := newReconcilerRaw(t, nil, cr)
	reconcileOK(t, r)
	if secretOrNil(t, c, "test", "web-tls") == nil {
		t.Fatal("a certificate deployed from the dashboard must be served")
	}

	// Someone points the dashboard resource at another certificate
	got := readCert(t, c)
	got.Spec.CertificateID = 8
	if err := c.Update(context.Background(), got); err != nil {
		t.Fatal(err)
	}
	reconcileOK(t, r)
	expectRefused(t, c, ReasonCertificateIDNotAllowed)
}

// ---- certificate-id annotations ----

func TestForgedAnnotationIsNotServed(t *testing.T) {
	r, c := newReconcilerRaw(t, nil, requested("selfsigned", labReq, map[string]string{AnnCertificateID: "7"}))
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")
	api.issue("selfsigned/9")
	reconcileOK(t, r)
	reconcileOK(t, r)
	if api.requests != 1 {
		t.Fatalf("a forged id must be ignored and a certificate requested, got %d requests", api.requests)
	}
	if crt := secretCrt(t, r); crt != "CERT-selfsigned/9" {
		t.Fatalf("expected the requested certificate, got %q", crt)
	}
	got := readCert(t, c)
	if got.Annotations[AnnCertificateID] != "9" || got.Annotations[AnnCertificateIDSig] == "" {
		t.Fatalf("the forged annotation should be replaced by a signed one, got %v", got.Annotations)
	}
}

func TestForgedAnnotationWithoutRequestFetchesNothing(t *testing.T) {
	cr := requested("selfsigned", nil, map[string]string{AnnCertificateID: "7"})
	r, c := newReconcilerRaw(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")
	reconcileOK(t, r)
	if secretOrNil(t, c, "test", "web-tls") != nil {
		t.Fatal("a forged id must not be fetched")
	}
	if got := readCert(t, c); got.Status.Ready || !strings.Contains(got.Status.Message, "no request block") {
		t.Fatalf("expected the nothing-to-do status, got %q", got.Status.Message)
	}
}

func TestSignatureDoesNotTransferToAnotherResource(t *testing.T) {
	victim := requested("selfsigned", labReq, map[string]string{AnnCertificateID: "7"})
	victim.UID = "victim-uid"
	victim.Annotations[AnnCertificateIDSig] = Sign(testBindingKey, victim, slotCurrent, "selfsigned", 7)

	copied := requested("selfsigned", labReq, map[string]string{})
	for k, v := range victim.Annotations {
		copied.Annotations[k] = v
	}
	copied.UID = "attacker-uid"
	r, _ := newReconcilerRaw(t, nil, copied)
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")
	api.issue("selfsigned/9")
	reconcileOK(t, r)
	reconcileOK(t, r)
	if crt := secretCrt(t, r); crt != "CERT-selfsigned/9" {
		t.Fatalf("a copied signature must not give the other resource's certificate, got %q", crt)
	}
}

func TestLegacyAnnotationMatchingStatusIsSigned(t *testing.T) {
	cr := requested("selfsigned", labReq, map[string]string{AnnCertificateID: "7", AnnCertificateType: "selfsigned"})
	cr.Annotations[AnnRequestHash] = RequestHash(&cr.Spec)
	cr.Status.CertificateID = 7
	r, c := newReconcilerRaw(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")
	reconcileOK(t, r)
	reconcileOK(t, r)
	if api.requests != 0 {
		t.Fatalf("a resource from before signing must keep its certificate, got %d requests", api.requests)
	}
	if crt := secretCrt(t, r); crt != "CERT-selfsigned/7" {
		t.Fatalf("expected certificate 7, got %q", crt)
	}
	got := readCert(t, c)
	if got.Annotations[AnnCertificateIDSig] != Sign(testBindingKey, got, slotCurrent, "selfsigned", 7) {
		t.Fatalf("the annotation should be signed now, got %v", got.Annotations)
	}
}

func TestEditedAnnotationFallsBackToStatus(t *testing.T) {
	cr := requested("selfsigned", labReq, map[string]string{AnnCertificateType: "selfsigned"})
	withUID(cr)
	cr.Annotations[AnnRequestHash] = RequestHash(&cr.Spec)
	cr.Annotations[AnnCertificateIDSig] = Sign(testBindingKey, cr, slotCurrent, "selfsigned", 7)
	cr.Annotations[AnnCertificateID] = "8" // edited by hand, signature is for 7
	cr.Status.CertificateID = 7
	r, c := newReconcilerRaw(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")
	api.issue("selfsigned/8")
	reconcileOK(t, r)
	if crt := secretCrt(t, r); crt != "CERT-selfsigned/7" {
		t.Fatalf("an edited id must not be served, got %q", crt)
	}
	if got := readCert(t, c); got.Annotations[AnnCertificateID] != "7" {
		t.Fatalf("the annotation should be put back, got %v", got.Annotations)
	}
}

func TestUnsignedTypeAnnotationCannotSwitchTable(t *testing.T) {
	cr := requested("selfsigned", labReq, map[string]string{AnnCertificateID: "7", AnnCertificateType: "acme"})
	cr.Annotations[AnnRequestHash] = RequestHash(&cr.Spec)
	cr.Status.CertificateID = 7
	r, _ := newReconcilerRaw(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")
	api.issue("acme/7")
	reconcileOK(t, r)
	if crt := secretCrt(t, r); crt != "CERT-selfsigned/7" {
		t.Fatalf("an unsigned type annotation must not select acme/7, got %q", crt)
	}
}

func TestForgedPendingIsNeverDeleted(t *testing.T) {
	cr := requested("selfsigned", labReq, map[string]string{
		AnnCertificateType: "selfsigned",
		AnnPendingID:       "5", AnnPendingType: "acme", AnnPendingHash: "whatever",
	})
	withUID(cr)
	cr.Annotations[AnnRequestHash] = RequestHash(&cr.Spec)
	cr.Annotations[AnnCertificateID] = "7"
	cr.Annotations[AnnCertificateIDSig] = Sign(testBindingKey, cr, slotCurrent, "selfsigned", 7)
	cr.Spec.DeletePolicy = DeletePolicyDelete
	r, c := newReconcilerRaw(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")
	reconcileOK(t, r)
	if got := readCert(t, c); got.Annotations[AnnPendingID] != "" {
		t.Fatalf("the forged pending id should be dropped, got %v", got.Annotations)
	}
	if err := c.Delete(context.Background(), readCert(t, c)); err != nil {
		t.Fatal(err)
	}
	reconcileOK(t, r)
	if fmt.Sprint(api.deletes) != "[selfsigned/7]" {
		t.Fatalf("only the resource's own certificate may be deleted in CertDax, got %v", api.deletes)
	}
}

func TestForgedAnnotationIsNeverDeletedInCertDax(t *testing.T) {
	cr := requested("acme", acmeReq, map[string]string{AnnCertificateID: "5", AnnCertificateType: "acme"})
	cr.Annotations[AnnRequestHash] = RequestHash(&cr.Spec)
	cr.Spec.DeletePolicy = DeletePolicyDelete
	cr.Finalizers = []string{CleanupFinalizer}
	r, c := newReconcilerRaw(t, nil, cr)
	api := newFakeAPI(t, r)
	if err := c.Delete(context.Background(), readCert(t, c)); err != nil {
		t.Fatal(err)
	}
	reconcileOK(t, r)
	if len(api.deletes) != 0 {
		t.Fatalf("a hand-written id must never be deleted in CertDax, got %v", api.deletes)
	}
}

// ---- spec.secretNamespace and existing Secrets ----

func TestSecretNamespaceElsewhereRefusedByDefault(t *testing.T) {
	cr := testCert()
	cr.Spec.SecretNamespace = "kube-system"
	r, c := newReconciler(t, nil, cr)
	reconcileOK(t, r)
	expectRefused(t, c, ReasonSecretNamespaceDenied)
	if secretOrNil(t, c, "kube-system", "web-tls") != nil {
		t.Fatal("no Secret may be written to another namespace")
	}

	r.Policy.SecretNamespaces = []string{"kube-system"}
	reconcileOK(t, r)
	if secretOrNil(t, c, "kube-system", "web-tls") == nil {
		t.Fatal("an allowed namespace should get the Secret")
	}
}

func TestUnlabelledNonTLSSecretIsNotTakenOver(t *testing.T) {
	existing := &corev1.Secret{
		ObjectMeta: metav1.ObjectMeta{Name: "web-tls", Namespace: "test"},
		Type:       corev1.SecretTypeOpaque,
		Data:       map[string][]byte{"password": []byte("s3cret")},
	}
	r, c := newReconciler(t, nil, testCert(), existing)
	reconcileOK(t, r)
	expectRefused(t, c, ReasonSecretNotOwned)
	if s := secretOrNil(t, c, "test", "web-tls"); string(s.Data["password"]) != "s3cret" || s.Data[corev1.TLSPrivateKeyKey] != nil {
		t.Fatalf("another tool's Secret must stay untouched, got %v", s.Data)
	}
}

func TestSecretOfAnotherResourceIsNotTaken(t *testing.T) {
	ctrlTrue := true
	existing := &corev1.Secret{
		ObjectMeta: metav1.ObjectMeta{
			Name: "web-tls", Namespace: "test",
			Labels: map[string]string{ManagedByLabel: ManagedByValue},
			OwnerReferences: []metav1.OwnerReference{{
				APIVersion: "certdax.com/v1alpha1", Kind: "CertDaxCertificate", Name: "other", UID: "other-uid", Controller: &ctrlTrue,
			}},
		},
		Type: corev1.SecretTypeTLS,
		Data: map[string][]byte{corev1.TLSCertKey: []byte("OTHER"), corev1.TLSPrivateKeyKey: []byte("OTHERKEY")},
	}
	r, c := newReconciler(t, nil, testCert(), existing)
	reconcileOK(t, r)
	got := expectRefused(t, c, ReasonSecretNotOwned)
	if !strings.Contains(got.Status.Message, "belongs to CertDaxCertificate other") {
		t.Fatalf("expected the owner in the message, got %q", got.Status.Message)
	}
	if s := secretOrNil(t, c, "test", "web-tls"); string(s.Data[corev1.TLSCertKey]) != "OTHER" {
		t.Fatalf("the other resource's Secret must stay, got %q", s.Data[corev1.TLSCertKey])
	}
}

// ---- configuration ----

func TestLoadBindingKeyCreatesOnceAndReuses(t *testing.T) {
	scheme := runtime.NewScheme()
	_ = corev1.AddToScheme(scheme)
	c := fake.NewClientBuilder().WithScheme(scheme).Build()
	ctx := context.Background()
	k1, err := LoadBindingKey(ctx, c, c, "certdax-system", "binding")
	if err != nil || len(k1) != 32 {
		t.Fatalf("expected a new 32-byte key, got %d bytes, %v", len(k1), err)
	}
	k2, err := LoadBindingKey(ctx, c, c, "certdax-system", "binding")
	if err != nil || string(k1) != string(k2) {
		t.Fatalf("the stored key must be reused, %v", err)
	}
	s := secretOrNil(t, c, "certdax-system", "binding")
	if s == nil || s.Labels[ManagedByLabel] != ManagedByValue {
		t.Fatalf("the key Secret should be labelled for the operator, got %v", s)
	}
}

func TestParseNamespaceList(t *testing.T) {
	if got := fmt.Sprint(ParseNamespaceList(" a,b  c,,\n*")); got != "[a b c *]" {
		t.Fatalf("got %s", got)
	}
	if ParseNamespaceList("") != nil {
		t.Fatal("empty means none")
	}
	if inList(nil, "a") || !inList([]string{"*"}, "a") || inList([]string{"b"}, "a") {
		t.Fatal("inList")
	}
}
