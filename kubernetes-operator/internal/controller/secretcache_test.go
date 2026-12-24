package controller

import (
	"context"
	"testing"

	corev1 "k8s.io/api/core/v1"
	apierrors "k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/labels"
	"k8s.io/apimachinery/pkg/runtime/schema"
	"k8s.io/apimachinery/pkg/types"
	"sigs.k8s.io/controller-runtime/pkg/client"

	certdaxv1alpha1 "github.com/certdax/kubernetes-operator/api/v1alpha1"
)

// cacheLike behaves like the manager's label-filtered cache: a Secret
// without the operator's label is "not found".
type cacheLike struct{ client.Client }

func (c cacheLike) Get(ctx context.Context, key client.ObjectKey, obj client.Object, opts ...client.GetOption) error {
	if err := c.Client.Get(ctx, key, obj, opts...); err != nil {
		return err
	}
	if s, ok := obj.(*corev1.Secret); ok && s.Labels[ManagedByLabel] != ManagedByValue {
		return apierrors.NewNotFound(schema.GroupResource{Resource: "secrets"}, key.Name)
	}
	return nil
}

// withFilteredCache gives the reconciler a cache-like client and the real
// (unfiltered) client as its direct reader, as in the manager.
func withFilteredCache(r *CertDaxCertificateReconciler, c client.Client) {
	r.Client = cacheLike{c}
	r.APIReader = c
}

func rawSecret(t *testing.T, c client.Client) *corev1.Secret {
	t.Helper()
	s := &corev1.Secret{}
	if err := c.Get(context.Background(), types.NamespacedName{Name: "web-tls", Namespace: "test"}, s); err != nil {
		t.Fatal(err)
	}
	return s
}

func TestCacheOptionsOnlyOwnSecrets(t *testing.T) {
	for _, ns := range []string{"", "certdax-system"} {
		opts := CacheOptions(ns)
		var sel labels.Selector
		for obj, by := range opts.ByObject {
			if _, ok := obj.(*corev1.Secret); ok {
				sel = by.Label
			}
		}
		if sel == nil {
			t.Fatal("no label selector for Secrets: the operator would cache every Secret in the cluster")
		}
		if !sel.Matches(labels.Set{ManagedByLabel: ManagedByValue}) || sel.Matches(labels.Set{}) || sel.Matches(labels.Set{ManagedByLabel: "helm"}) {
			t.Fatalf("selector %q must match only the operator's own Secrets", sel)
		}
		if _, ok := opts.DefaultNamespaces[ns]; (ns != "") != ok {
			t.Fatalf("namespace %q: DefaultNamespaces %v", ns, opts.DefaultNamespaces)
		}
	}
}

// A Secret another tool made (same name, no operator label) is taken over:
// read directly, updated in place (not created again), labelled, and the
// other tool's labels stay.
func TestUnlabelledSecretIsTakenOverNotRecreated(t *testing.T) {
	old := &corev1.Secret{
		ObjectMeta: metav1.ObjectMeta{Name: "web-tls", Namespace: "test", Labels: map[string]string{"team": "a"}},
		Type:       corev1.SecretTypeTLS,
		Data:       map[string][]byte{corev1.TLSCertKey: []byte("OLD"), corev1.TLSPrivateKeyKey: []byte("OLDKEY")},
	}
	r, c := newReconciler(t, nil, testCert(), old)
	withFilteredCache(r, c)
	reconcileOK(t, r)
	s := rawSecret(t, c)
	if string(s.Data[corev1.TLSCertKey]) != "CERT" {
		t.Fatalf("Secret not updated: %q", s.Data[corev1.TLSCertKey])
	}
	if s.Labels[ManagedByLabel] != ManagedByValue || s.Labels["team"] != "a" {
		t.Fatalf("want the operator label added and the team label kept, got %v", s.Labels)
	}
	if !readCert(t, c).Status.Ready {
		t.Fatalf("status: %q", readCert(t, c).Status.Message)
	}
}

// Someone removes the operator label while the data is current: the next
// sync puts it back, so the Secret does not drop out of the cache for good.
func TestMissingLabelIsRestoredEvenWhenDataIsCurrent(t *testing.T) {
	r, c := newReconciler(t, nil, testCert())
	withFilteredCache(r, c)
	reconcileOK(t, r)
	s := rawSecret(t, c)
	delete(s.Labels, ManagedByLabel)
	if err := c.Update(context.Background(), s); err != nil {
		t.Fatal(err)
	}
	reconcileOK(t, r)
	if got := rawSecret(t, c).Labels[ManagedByLabel]; got != ManagedByValue {
		t.Fatalf("label not restored: %q", got)
	}
}

func TestSecretLabelsCannotHideTheSecret(t *testing.T) {
	cr := testCert()
	cr.Spec.SecretLabels = map[string]string{ManagedByLabel: "something-else", "tier": "web"}
	r, c := newReconciler(t, nil, cr)
	withFilteredCache(r, c)
	reconcileOK(t, r)
	s := rawSecret(t, c)
	if s.Labels[ManagedByLabel] != ManagedByValue || s.Labels["tier"] != "web" {
		t.Fatalf("labels: %v", s.Labels)
	}
}

// The keystore password Secret is the user's (no operator label): it must
// still be found with the filtered cache.
func TestKeystorePasswordSecretReadWithFilteredCache(t *testing.T) {
	p := newTestPKI(t, "vm.test")
	pw := &corev1.Secret{ObjectMeta: metav1.ObjectMeta{Name: "pfx", Namespace: "test"}, Data: map[string][]byte{"password": []byte("one")}}
	cr := keystoreCR(&certdaxv1alpha1.PKCS12Keystore{Create: true, PasswordSecretRef: &certdaxv1alpha1.SecretKeySelector{Name: "pfx"}})
	r, c := newReconciler(t, nil, cr, pw)
	pemAPI(t, r, &p)
	withFilteredCache(r, c)
	reconcileOK(t, r)
	if len(rawSecret(t, c).Data[KeystoreP12Key]) == 0 {
		t.Fatalf("keystore missing: %q", readCert(t, c).Status.Message)
	}
}
