package controller

import (
	"context"
	"encoding/json"
	stderrors "errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	corev1 "k8s.io/api/core/v1"
	apierrors "k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/runtime"
	"k8s.io/apimachinery/pkg/runtime/schema"
	"k8s.io/apimachinery/pkg/types"
	ctrl "sigs.k8s.io/controller-runtime"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/client/fake"
	"sigs.k8s.io/controller-runtime/pkg/client/interceptor"

	certdaxv1alpha1 "github.com/certdax/kubernetes-operator/api/v1alpha1"
	certdaxclient "github.com/certdax/kubernetes-operator/internal/certdax"
)

// terminatingErr is what the API server returns when an object is created in
// a namespace that is being deleted.
func terminatingErr() error {
	err := apierrors.NewForbidden(schema.GroupResource{Resource: "secrets"}, "web-tls",
		stderrors.New("unable to create new content in namespace test because it is being terminated"))
	err.ErrStatus.Details.Causes = []metav1.StatusCause{{
		Type:    corev1.NamespaceTerminatingCause,
		Message: "namespace test is being terminated",
		Field:   "metadata.namespace",
	}}
	return err
}

func fakeCertDax(t *testing.T) *certdaxclient.Client {
	t.Helper()
	return fakeCertDaxWith(t, func(w http.ResponseWriter) {
		_ = json.NewEncoder(w).Encode(certdaxclient.CertificateResponse{
			ID: 7, CommonName: "web.test", CertificatePEM: "CERT", PrivateKeyPEM: "KEY",
			ExpiresAt: "2027-12-22T00:00:00Z",
		})
	})
}

// fakeCertDaxWith serves the certificate fetch with the given handler.
func fakeCertDaxWith(t *testing.T, fetch func(w http.ResponseWriter)) *certdaxclient.Client {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !strings.HasPrefix(r.URL.Path, "/k8s/certificate/") {
			http.NotFound(w, r)
			return
		}
		fetch(w)
	}))
	t.Cleanup(srv.Close)
	return certdaxclient.NewClient(srv.URL, "test-key")
}

// testBindingKey signs the fixtures newReconciler hands over.
var testBindingKey = []byte("test-binding-key-0123456789abcdef")

// newReconciler models resources this operator version wrote: their
// certificate-id annotations are signed, and spec.certificateId is allowed in
// the test namespace (an administrator's allowlist). Policy tests use
// newReconcilerRaw.
func newReconciler(t *testing.T, createErr error, objs ...client.Object) (*CertDaxCertificateReconciler, client.Client) {
	t.Helper()
	for _, o := range objs {
		cr, ok := o.(*certdaxv1alpha1.CertDaxCertificate)
		if !ok {
			continue
		}
		withUID(cr)
		if id := annotationInt(cr, AnnCertificateID); id != 0 && cr.Annotations[AnnCertificateIDSig] == "" {
			cr.Annotations[AnnCertificateIDSig] = Sign(testBindingKey, cr, slotCurrent, annotatedType(cr), id)
		}
		if id := annotationInt(cr, AnnPendingID); id != 0 && cr.Annotations[AnnPendingIDSig] == "" {
			cr.Annotations[AnnPendingIDSig] = Sign(testBindingKey, cr, slotPending, cr.Annotations[AnnPendingType], id)
		}
	}
	r, c := newReconcilerRaw(t, createErr, objs...)
	r.Policy = Policy{CertificateIDNamespaces: []string{"test"}}
	return r, c
}

func withUID(cr *certdaxv1alpha1.CertDaxCertificate) {
	if cr.UID == "" {
		cr.UID = types.UID("uid-" + cr.Namespace + "-" + cr.Name)
	}
}

// newReconcilerRaw takes the objects as they are, with the strict default policy.
func newReconcilerRaw(t *testing.T, createErr error, objs ...client.Object) (*CertDaxCertificateReconciler, client.Client) {
	t.Helper()
	for _, o := range objs {
		if cr, ok := o.(*certdaxv1alpha1.CertDaxCertificate); ok {
			withUID(cr)
		}
	}
	scheme := runtime.NewScheme()
	if err := corev1.AddToScheme(scheme); err != nil {
		t.Fatal(err)
	}
	if err := certdaxv1alpha1.AddToScheme(scheme); err != nil {
		t.Fatal(err)
	}
	c := fake.NewClientBuilder().
		WithScheme(scheme).
		WithObjects(objs...).
		WithStatusSubresource(&certdaxv1alpha1.CertDaxCertificate{}).
		WithInterceptorFuncs(interceptor.Funcs{
			Create: func(ctx context.Context, cl client.WithWatch, obj client.Object, opts ...client.CreateOption) error {
				if _, ok := obj.(*corev1.Secret); ok && createErr != nil {
					return createErr
				}
				return cl.Create(ctx, obj, opts...)
			},
		}).
		Build()
	return &CertDaxCertificateReconciler{
		Client: c, Scheme: scheme, CertDaxAPI: fakeCertDax(t), DefaultSync: time.Hour,
		BindingKey: testBindingKey,
	}, c
}

func testCert() *certdaxv1alpha1.CertDaxCertificate {
	return &certdaxv1alpha1.CertDaxCertificate{
		ObjectMeta: metav1.ObjectMeta{Name: "web", Namespace: "test"},
		Spec: certdaxv1alpha1.CertDaxCertificateSpec{
			CertificateID: 7, Type: "selfsigned", SecretName: "web-tls",
		},
	}
}

var req = ctrl.Request{NamespacedName: types.NamespacedName{Name: "web", Namespace: "test"}}

func readCert(t *testing.T, c client.Client) *certdaxv1alpha1.CertDaxCertificate {
	t.Helper()
	got := &certdaxv1alpha1.CertDaxCertificate{}
	if err := c.Get(context.Background(), req.NamespacedName, got); err != nil {
		t.Fatal(err)
	}
	return got
}

func TestReconcileTerminatingNamespaceIsQuiet(t *testing.T) {
	r, c := newReconciler(t, terminatingErr(), testCert())
	res, err := r.Reconcile(context.Background(), req)
	if err != nil {
		t.Fatalf("expected no error for a terminating namespace, got %v", err)
	}
	if res != (ctrl.Result{}) {
		t.Fatalf("expected no requeue, got %+v", res)
	}
	if msg := readCert(t, c).Status.Message; strings.Contains(msg, "Failed") {
		t.Fatalf("status should not record a failure, got %q", msg)
	}
}

func TestReconcileSecretErrorReturnsErrorWithoutRequeueAfter(t *testing.T) {
	r, c := newReconciler(t, apierrors.NewInternalError(stderrors.New("etcd unavailable")), testCert())
	res, err := r.Reconcile(context.Background(), req)
	if err == nil {
		t.Fatal("expected the error to be returned so controller-runtime backs off")
	}
	if res != (ctrl.Result{}) {
		t.Fatalf("expected an empty result together with the error, got %+v", res)
	}
	if msg := readCert(t, c).Status.Message; !strings.HasPrefix(msg, "Failed to create secret") {
		t.Fatalf("status should record the failure, got %q", msg)
	}
}

func TestReconcileCreatesSecret(t *testing.T) {
	r, c := newReconciler(t, nil, testCert())
	res, err := r.Reconcile(context.Background(), req)
	if err != nil {
		t.Fatal(err)
	}
	if res.RequeueAfter != time.Hour {
		t.Fatalf("expected requeue after the sync interval, got %+v", res)
	}
	sec := &corev1.Secret{}
	if err := c.Get(context.Background(), types.NamespacedName{Name: "web-tls", Namespace: "test"}, sec); err != nil {
		t.Fatal(err)
	}
	if string(sec.Data[corev1.TLSCertKey]) != "CERT" || !readCert(t, c).Status.Ready {
		t.Fatal("secret or status not synced")
	}
}

func TestReconcileSkipsObjectBeingDeleted(t *testing.T) {
	cert := testCert()
	now := metav1.Now()
	cert.DeletionTimestamp = &now
	cert.Finalizers = []string{"test.certdax.com/hold"} // the fake client needs one for a deletionTimestamp
	r, c := newReconciler(t, stderrors.New("must not be called"), cert)
	if res, err := r.Reconcile(context.Background(), req); err != nil || res != (ctrl.Result{}) {
		t.Fatalf("expected a quiet skip, got %+v, %v", res, err)
	}
	if readCert(t, c).Status.Message != "" {
		t.Fatal("status must not be touched while the object is being deleted")
	}
}

func acmeCert() *certdaxv1alpha1.CertDaxCertificate {
	c := testCert()
	c.Spec.Type = "acme"
	return c
}

func TestTLSCertificatePEM(t *testing.T) {
	resp := &certdaxclient.CertificateResponse{CertificatePEM: "LEAF", ChainPEM: "INTER\n"}
	if got := TLSCertificatePEM("acme", resp); got != "LEAF\nINTER\n" {
		t.Fatalf("acme: expected leaf + chain, got %q", got)
	}
	if got := TLSCertificatePEM("selfsigned", resp); got != "LEAF" {
		t.Fatalf("selfsigned: expected the leaf only, got %q", got)
	}
	if got := TLSCertificatePEM("acme", &certdaxclient.CertificateResponse{CertificatePEM: "LEAF\n"}); got != "LEAF\n" {
		t.Fatalf("acme without chain: expected the leaf, got %q", got)
	}
}

func TestReconcileACMEWritesFullChain(t *testing.T) {
	r, c := newReconciler(t, nil, acmeCert())
	r.CertDaxAPI = fakeCertDaxWith(t, func(w http.ResponseWriter) {
		_ = json.NewEncoder(w).Encode(certdaxclient.CertificateResponse{
			ID: 7, CommonName: "web.test", CertificatePEM: "LEAF\n", ChainPEM: "INTER\n", PrivateKeyPEM: "KEY",
			Status: "valid",
		})
	})
	if _, err := r.Reconcile(context.Background(), req); err != nil {
		t.Fatal(err)
	}
	sec := &corev1.Secret{}
	if err := c.Get(context.Background(), types.NamespacedName{Name: "web-tls", Namespace: "test"}, sec); err != nil {
		t.Fatal(err)
	}
	if got := string(sec.Data[corev1.TLSCertKey]); got != "LEAF\nINTER\n" {
		t.Fatalf("tls.crt should hold the full chain, got %q", got)
	}
	if _, ok := sec.Data["ca.crt"]; ok {
		t.Fatal("ca.crt only with includeCA")
	}
	// A second sync with the same material must not rewrite the Secret.
	rv := sec.ResourceVersion
	if _, err := r.Reconcile(context.Background(), req); err != nil {
		t.Fatal(err)
	}
	_ = c.Get(context.Background(), types.NamespacedName{Name: "web-tls", Namespace: "test"}, sec)
	if sec.ResourceVersion != rv {
		t.Fatal("unchanged certificate rewrote the Secret")
	}
}

func TestReconcileRequestFailedShowsReason(t *testing.T) {
	r, c := newReconciler(t, nil, acmeCert())
	r.CertDaxAPI = fakeCertDaxWith(t, func(w http.ResponseWriter) {
		w.WriteHeader(http.StatusConflict)
		_, _ = w.Write([]byte(`{"detail":"RFC 2136 UPDATE failed: REFUSED"}`))
	})
	res, err := r.Reconcile(context.Background(), req)
	if err != nil {
		t.Fatal(err)
	}
	if res.RequeueAfter != 5*time.Minute {
		t.Fatalf("expected a 5m retry, got %+v", res)
	}
	got := readCert(t, c)
	if got.Status.Ready || !strings.Contains(got.Status.Message, "RFC 2136 UPDATE failed: REFUSED") {
		t.Fatalf("status should show CertDax's reason, got ready=%v %q", got.Status.Ready, got.Status.Message)
	}
}

func TestReconcileFailedRenewalKeepsCertificate(t *testing.T) {
	r, c := newReconciler(t, nil, acmeCert())
	r.CertDaxAPI = fakeCertDaxWith(t, func(w http.ResponseWriter) {
		_ = json.NewEncoder(w).Encode(certdaxclient.CertificateResponse{
			ID: 7, CommonName: "web.test", CertificatePEM: "LEAF\n", PrivateKeyPEM: "KEY",
			Status: "error", ErrorMessage: "timeout",
		})
	})
	res, err := r.Reconcile(context.Background(), req)
	if err != nil {
		t.Fatal(err)
	}
	if res.RequeueAfter != 5*time.Minute {
		t.Fatalf("expected a sooner look, got %+v", res)
	}
	got := readCert(t, c)
	if !got.Status.Ready || !strings.Contains(got.Status.Message, "renewal failed in CertDax: timeout") {
		t.Fatalf("expected ready with a renewal warning, got ready=%v %q", got.Status.Ready, got.Status.Message)
	}
}
