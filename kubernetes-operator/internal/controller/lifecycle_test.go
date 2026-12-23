package controller

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"sync"
	"testing"

	corev1 "k8s.io/api/core/v1"
	apierrors "k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/types"
	"sigs.k8s.io/controller-runtime/pkg/client"
	"sigs.k8s.io/controller-runtime/pkg/client/interceptor"

	certdaxv1alpha1 "github.com/certdax/kubernetes-operator/api/v1alpha1"
	certdaxclient "github.com/certdax/kubernetes-operator/internal/certdax"
)

// fakeAPI is a CertDax backend with certificates in memory.
type fakeAPI struct {
	mu       sync.Mutex
	issued   map[string]bool // "type/id" -> issued
	nextID   int
	requests int
	renewals []string
	deletes  []string
	renewErr string
}

func newFakeAPI(t *testing.T, r *CertDaxCertificateReconciler) *fakeAPI {
	t.Helper()
	f := &fakeAPI{issued: map[string]bool{}, nextID: 9}
	srv := httptest.NewServer(http.HandlerFunc(f.serve))
	t.Cleanup(srv.Close)
	r.CertDaxAPI = certdaxclient.NewClient(srv.URL, "k")
	return f
}

func (f *fakeAPI) serve(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	defer f.mu.Unlock()
	p := strings.TrimPrefix(r.URL.Path, "/k8s/")
	switch {
	case r.Method == "POST" && p == "certificates/request":
		var body certdaxclient.CertificateRequestPayload
		_ = json.NewDecoder(r.Body).Decode(&body)
		f.requests++
		id := f.nextID
		f.nextID++
		_ = json.NewEncoder(w).Encode(map[string]any{"id": id, "type": body.Type, "status": "pending"})
	case r.Method == "POST" && strings.HasSuffix(p, "/renew"):
		key := strings.TrimSuffix(strings.TrimPrefix(p, "certificate/"), "/renew")
		if f.renewErr != "" {
			w.WriteHeader(http.StatusBadRequest)
			_ = json.NewEncoder(w).Encode(map[string]string{"detail": f.renewErr})
			return
		}
		f.renewals = append(f.renewals, key)
		_, _ = w.Write([]byte(`{"status":"renewing"}`))
	case r.Method == "DELETE":
		f.deletes = append(f.deletes, strings.TrimPrefix(p, "certificate/"))
		_, _ = w.Write([]byte(`{"detail":"Certificate deleted"}`))
	case r.Method == "GET":
		key := strings.TrimPrefix(p, "certificate/")
		if !f.issued[key] {
			w.WriteHeader(http.StatusBadRequest)
			_, _ = w.Write([]byte(`{"detail":"Certificate is not yet issued"}`))
			return
		}
		id, _ := strconv.Atoi(key[strings.Index(key, "/")+1:])
		_ = json.NewEncoder(w).Encode(certdaxclient.CertificateResponse{
			ID: id, CommonName: "web.test", CertificatePEM: "CERT-" + key, PrivateKeyPEM: "KEY", Status: "valid",
		})
	default:
		http.NotFound(w, r)
	}
}

func (f *fakeAPI) issue(key string) { f.mu.Lock(); f.issued[key] = true; f.mu.Unlock() }

func requested(typ string, req *certdaxv1alpha1.CertificateRequest, ann map[string]string) *certdaxv1alpha1.CertDaxCertificate {
	return &certdaxv1alpha1.CertDaxCertificate{
		ObjectMeta: metav1.ObjectMeta{Name: "web", Namespace: "test", Annotations: ann},
		Spec:       certdaxv1alpha1.CertDaxCertificateSpec{Type: typ, SecretName: "web-tls", Request: req},
	}
}

var labReq = &certdaxv1alpha1.CertificateRequest{CommonName: "web.test", CaID: 2}
var acmeReq = &certdaxv1alpha1.CertificateRequest{CommonName: "web.test", ProviderID: 1, DnsProviderID: 1}

func secretCrt(t *testing.T, r *CertDaxCertificateReconciler) string {
	t.Helper()
	s := &corev1.Secret{}
	if err := r.Get(context.Background(), types.NamespacedName{Name: "web-tls", Namespace: "test"}, s); err != nil {
		t.Fatal(err)
	}
	return string(s.Data[corev1.TLSCertKey])
}

func reconcileOK(t *testing.T, r *CertDaxCertificateReconciler) {
	t.Helper()
	if _, err := r.Reconcile(context.Background(), req); err != nil {
		t.Fatal(err)
	}
}

func TestExistingCertificateIsAdoptedWithoutNewRequest(t *testing.T) {
	cr := requested("selfsigned", labReq, map[string]string{AnnCertificateID: "7"})
	r, c := newReconciler(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")
	reconcileOK(t, r)
	reconcileOK(t, r)
	if api.requests != 0 {
		t.Fatalf("an existing certificate must not be requested again, got %d requests", api.requests)
	}
	got := readCert(t, c)
	if got.Annotations[AnnRequestHash] != RequestHash(&cr.Spec) || !got.Status.Ready {
		t.Fatalf("expected the request to be adopted and synced, got %v ready=%v", got.Annotations, got.Status.Ready)
	}
}

func TestChangedRequestSwitchesOnlyWhenIssued(t *testing.T) {
	old := requested("selfsigned", labReq, nil)
	cr := requested("acme", acmeReq, map[string]string{
		AnnCertificateID: "7", AnnCertificateType: "selfsigned", AnnRequestHash: RequestHash(&old.Spec),
	})
	cr.Spec.DeletePolicy = DeletePolicyDelete
	r, c := newReconciler(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")

	reconcileOK(t, r) // orders id 9, still serves 7
	got := readCert(t, c)
	if api.requests != 1 || got.Annotations[AnnPendingID] != "9" {
		t.Fatalf("expected one new request pending as 9, got %d requests, %v", api.requests, got.Annotations)
	}
	if crt := secretCrt(t, r); crt != "CERT-selfsigned/7" {
		t.Fatalf("the current certificate must stay until the new one is issued, got %q", crt)
	}
	if !got.Status.Ready || !strings.Contains(got.Status.Message, "is being issued") {
		t.Fatalf("status should say the new one is coming, got %v %q", got.Status.Ready, got.Status.Message)
	}

	reconcileOK(t, r) // still pending: no second order
	if api.requests != 1 {
		t.Fatalf("the change must be ordered once, got %d", api.requests)
	}

	api.issue("acme/9")
	reconcileOK(t, r)
	got = readCert(t, c)
	if got.Annotations[AnnCertificateID] != "9" || got.Annotations[AnnCertificateType] != "acme" || got.Annotations[AnnPendingID] != "" {
		t.Fatalf("expected the switch to 9/acme, got %v", got.Annotations)
	}
	if got.Status.CertificateID != 9 {
		t.Fatalf("status certificateId should follow, got %d", got.Status.CertificateID)
	}
	if crt := secretCrt(t, r); !strings.HasPrefix(crt, "CERT-acme/9") {
		t.Fatalf("secret should hold the new certificate, got %q", crt)
	}
	if fmt.Sprint(api.deletes) != "[selfsigned/7]" {
		t.Fatalf("deletePolicy Delete should remove the replaced certificate, got %v", api.deletes)
	}
}

func TestChangeUndoneBeforeIssuanceDropsThePendingOne(t *testing.T) {
	cr := requested("selfsigned", labReq, nil)
	cr.Annotations = map[string]string{
		AnnCertificateID: "7", AnnCertificateType: "selfsigned", AnnRequestHash: RequestHash(&cr.Spec),
		AnnPendingID: "9", AnnPendingType: "acme", AnnPendingHash: "whatever",
	}
	cr.Spec.DeletePolicy = DeletePolicyDelete
	r, c := newReconciler(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")
	reconcileOK(t, r)
	if got := readCert(t, c); got.Annotations[AnnPendingID] != "" {
		t.Fatalf("pending should be forgotten, got %v", got.Annotations)
	}
	if fmt.Sprint(api.deletes) != "[acme/9]" || api.requests != 0 {
		t.Fatalf("expected only the abandoned certificate removed, deletes=%v requests=%d", api.deletes, api.requests)
	}
}

func TestRenewAnnotationRenewsOnce(t *testing.T) {
	cr := requested("acme", acmeReq, map[string]string{AnnCertificateID: "7", AnnCertificateType: "acme", AnnRenewRequested: "t1"})
	cr.Annotations[AnnRequestHash] = RequestHash(&cr.Spec)
	r, c := newReconciler(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("acme/7")
	reconcileOK(t, r)
	reconcileOK(t, r)
	got := readCert(t, c)
	if fmt.Sprint(api.renewals) != "[acme/7]" {
		t.Fatalf("expected exactly one renewal, got %v", api.renewals)
	}
	if got.Annotations[AnnRenewHandled] != "t1" || got.Annotations[AnnRenewResult] != "requested" {
		t.Fatalf("renewal not recorded: %v", got.Annotations)
	}
}

func TestRefusedRenewalShowsReason(t *testing.T) {
	cr := requested("acme", acmeReq, map[string]string{AnnCertificateID: "7", AnnCertificateType: "acme", AnnRenewRequested: "t1"})
	cr.Annotations[AnnRequestHash] = RequestHash(&cr.Spec)
	r, c := newReconciler(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("acme/7")
	api.renewErr = "This certificate was issued 2 day(s) ago."
	reconcileOK(t, r)
	got := readCert(t, c)
	if !strings.Contains(got.Annotations[AnnRenewResult], "refused: ") || !strings.Contains(got.Annotations[AnnRenewResult], "2 day(s) ago") {
		t.Fatalf("expected the refusal reason, got %q", got.Annotations[AnnRenewResult])
	}
	if !strings.Contains(got.Status.Message, "Renewal refused") {
		t.Fatalf("status should mention it, got %q", got.Status.Message)
	}
}

func TestDeletePolicyDeleteRemovesRequestedCertificate(t *testing.T) {
	cr := requested("acme", acmeReq, map[string]string{AnnCertificateID: "7", AnnCertificateType: "acme"})
	cr.Annotations[AnnRequestHash] = RequestHash(&cr.Spec)
	cr.Spec.DeletePolicy = DeletePolicyDelete
	r, c := newReconciler(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("acme/7")
	reconcileOK(t, r) // adds the finalizer
	if got := readCert(t, c); len(got.Finalizers) != 1 {
		t.Fatalf("expected the cleanup finalizer, got %v", got.Finalizers)
	}
	if err := c.Delete(context.Background(), readCert(t, c)); err != nil {
		t.Fatal(err)
	}
	reconcileOK(t, r)
	if fmt.Sprint(api.deletes) != "[acme/7]" {
		t.Fatalf("expected the certificate removed in CertDax, got %v", api.deletes)
	}
	err := c.Get(context.Background(), req.NamespacedName, &certdaxv1alpha1.CertDaxCertificate{})
	if !apierrors.IsNotFound(err) {
		t.Fatalf("resource should be gone after the finalizer, got %v", err)
	}
}

// Foreground deletion of an owner (e.g. a VM) puts foregroundDeletion on the
// resource and the garbage collector removes it again. Releasing our finalizer
// from a copy read before that must not re-add it: it has to retry quietly.
func TestStaleCopyDuringForegroundDeletionRetries(t *testing.T) {
	cr := requested("acme", acmeReq, map[string]string{AnnCertificateID: "7", AnnCertificateType: "acme"})
	cr.Annotations[AnnRequestHash] = RequestHash(&cr.Spec)
	cr.Spec.DeletePolicy = DeletePolicyDelete
	cr.Finalizers = []string{CleanupFinalizer, "foregroundDeletion"}
	r, c := newReconciler(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("acme/7")
	ctx := context.Background()
	if err := c.Delete(ctx, readCert(t, c)); err != nil {
		t.Fatal(err)
	}
	stale := readCert(t, c)
	gc := readCert(t, c)
	gc.Finalizers = []string{CleanupFinalizer}
	if err := c.Update(ctx, gc); err != nil {
		t.Fatal(err)
	}

	served := false
	r.Client = interceptor.NewClient(c.(client.WithWatch), interceptor.Funcs{
		Get: func(ctx context.Context, cl client.WithWatch, key client.ObjectKey, obj client.Object, opts ...client.GetOption) error {
			if o, ok := obj.(*certdaxv1alpha1.CertDaxCertificate); ok && !served {
				served = true
				stale.DeepCopyInto(o)
				return nil
			}
			return cl.Get(ctx, key, obj, opts...)
		},
	})
	res, err := r.Reconcile(ctx, req)
	if err != nil || res.RequeueAfter == 0 {
		t.Fatalf("a stale copy must give a quiet retry, got %v %v", res, err)
	}
	if got := readCert(t, c); fmt.Sprint(got.Finalizers) != "[certdax.com/cleanup]" {
		t.Fatalf("the removed finalizer must not come back, got %v", got.Finalizers)
	}

	reconcileOK(t, r)
	if err := c.Get(ctx, req.NamespacedName, &certdaxv1alpha1.CertDaxCertificate{}); !apierrors.IsNotFound(err) {
		t.Fatalf("resource should be gone after the retry, got %v", err)
	}
	if fmt.Sprint(api.deletes) != "[acme/7 acme/7]" {
		t.Fatalf("expected the (idempotent) delete on both attempts, got %v", api.deletes)
	}
}

func TestSharedCertificateIsKept(t *testing.T) {
	cr := requested("acme", acmeReq, map[string]string{AnnCertificateID: "7", AnnCertificateType: "acme"})
	cr.Annotations[AnnRequestHash] = RequestHash(&cr.Spec)
	cr.Spec.DeletePolicy = DeletePolicyDelete
	other := requested("acme", acmeReq, map[string]string{AnnCertificateID: "7", AnnCertificateType: "acme"})
	other.Name = "vps"
	other.Spec.SecretName = "vps-tls"
	r, c := newReconciler(t, nil, cr, other)
	api := newFakeAPI(t, r)
	api.issue("acme/7")
	reconcileOK(t, r)
	_ = c.Delete(context.Background(), readCert(t, c))
	reconcileOK(t, r)
	if len(api.deletes) != 0 {
		t.Fatalf("a certificate another resource uses must stay, got %v", api.deletes)
	}
}

func TestExplicitCertificateIdIsNeverDeleted(t *testing.T) {
	cr := testCert() // spec.certificateId 7, no request
	cr.Spec.DeletePolicy = DeletePolicyDelete
	r, c := newReconciler(t, nil, cr)
	api := newFakeAPI(t, r)
	api.issue("selfsigned/7")
	reconcileOK(t, r)
	_ = c.Delete(context.Background(), readCert(t, c))
	reconcileOK(t, r)
	if len(api.deletes) != 0 {
		t.Fatalf("an id given in spec.certificateId must never be deleted, got %v", api.deletes)
	}
}
