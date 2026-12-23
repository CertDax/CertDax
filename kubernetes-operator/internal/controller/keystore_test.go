package controller

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/asn1"
	"encoding/json"
	"encoding/pem"
	"math/big"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	corev1 "k8s.io/api/core/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/types"
	pkcs12 "software.sslmate.com/src/go-pkcs12"

	certdaxv1alpha1 "github.com/certdax/kubernetes-operator/api/v1alpha1"
	certdaxclient "github.com/certdax/kubernetes-operator/internal/certdax"
)

type testPKI struct {
	caPEM, leafPEM, keyPEM []byte
	ca, leaf               *x509.Certificate
}

// newTestPKI makes a CA and an RSA-2048 leaf signed by it (like a Windows
// VM certificate from the lab CA).
func newTestPKI(t *testing.T, cn string) testPKI {
	t.Helper()
	caKey, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	caTpl := &x509.Certificate{
		SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: "test CA"},
		NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().Add(24 * time.Hour),
		IsCA: true, BasicConstraintsValid: true, KeyUsage: x509.KeyUsageCertSign,
	}
	caDER, err := x509.CreateCertificate(rand.Reader, caTpl, caTpl, &caKey.PublicKey, caKey)
	if err != nil {
		t.Fatal(err)
	}
	ca, _ := x509.ParseCertificate(caDER)
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	tpl := &x509.Certificate{
		SerialNumber: big.NewInt(2), Subject: pkix.Name{CommonName: cn}, DNSNames: []string{cn},
		NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().Add(24 * time.Hour),
		ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
	}
	der, err := x509.CreateCertificate(rand.Reader, tpl, ca, &key.PublicKey, caKey)
	if err != nil {
		t.Fatal(err)
	}
	leaf, _ := x509.ParseCertificate(der)
	pk8, _ := x509.MarshalPKCS8PrivateKey(key)
	return testPKI{
		caPEM:   pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: caDER}),
		leafPEM: pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der}),
		keyPEM:  pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: pk8}),
		ca:      ca,
		leaf:    leaf,
	}
}

func oidBytes(t *testing.T, oid asn1.ObjectIdentifier) []byte {
	b, err := asn1.Marshal(oid)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func TestBuildPKCS12Profiles(t *testing.T) {
	p := newTestPKI(t, "vm.test")
	tripleDES := oidBytes(t, asn1.ObjectIdentifier{1, 2, 840, 113549, 1, 12, 1, 3})
	aes256 := oidBytes(t, asn1.ObjectIdentifier{2, 16, 840, 1, 101, 3, 4, 1, 42})
	for _, tc := range []struct {
		profile string
		oid     []byte
	}{{"", nil}, {"LegacyRC2", nil}, {"LegacyDES", tripleDES}, {"Modern2023", aes256}} {
		ks, ts, err := BuildPKCS12(p.leafPEM, p.keyPEM, p.caPEM, "lab-tls", tc.profile)
		if err != nil {
			t.Fatalf("%s: %v", tc.profile, err)
		}
		key, leaf, chain, err := pkcs12.DecodeChain(ks, "lab-tls")
		if err != nil {
			t.Fatalf("%s: decode keystore: %v", tc.profile, err)
		}
		if !bytes.Equal(leaf.Raw, p.leaf.Raw) || len(chain) != 1 || !bytes.Equal(chain[0].Raw, p.ca.Raw) {
			t.Fatalf("%s: wrong certificates in keystore", tc.profile)
		}
		if _, ok := key.(*rsa.PrivateKey); !ok {
			t.Fatalf("%s: key is %T", tc.profile, key)
		}
		trust, err := pkcs12.DecodeTrustStore(ts, "lab-tls")
		if err != nil || len(trust) != 1 || !bytes.Equal(trust[0].Raw, p.ca.Raw) {
			t.Fatalf("%s: truststore: %v", tc.profile, err)
		}
		if tc.oid != nil && !bytes.Contains(ks, tc.oid) {
			t.Fatalf("%s: keystore does not use the expected cipher", tc.profile)
		}
		if _, _, _, err := pkcs12.DecodeChain(ks, "wrong"); err == nil {
			t.Fatalf("%s: wrong password accepted", tc.profile)
		}
	}
	if _, _, err := BuildPKCS12(p.leafPEM, p.keyPEM, p.caPEM, "x", "Bogus"); err == nil {
		t.Fatal("unknown profile accepted")
	}
	// Without a CA: keystore only, and the leaf's chain from tls.crt is kept.
	ks, ts, err := BuildPKCS12(append(append([]byte(nil), p.leafPEM...), p.caPEM...), p.keyPEM, nil, "x", "")
	if err != nil || ts != nil {
		t.Fatalf("no CA: ts=%v err=%v", ts != nil, err)
	}
	if _, _, chain, err := pkcs12.DecodeChain(ks, "x"); err != nil || len(chain) != 1 {
		t.Fatalf("no CA: chain from tls.crt missing: %v", err)
	}
}

func TestPKCS12Current(t *testing.T) {
	p := newTestPKI(t, "vm.test")
	ks, ts, err := BuildPKCS12(p.leafPEM, p.keyPEM, p.caPEM, "pw", "LegacyDES")
	if err != nil {
		t.Fatal(err)
	}
	existing := &corev1.Secret{
		ObjectMeta: metav1.ObjectMeta{Annotations: map[string]string{PKCS12ProfileAnnot: "LegacyDES"}},
		Data:       map[string][]byte{KeystoreP12Key: ks, TruststoreP12Key: ts},
	}
	if !PKCS12Current(existing, p.leafPEM, p.keyPEM, p.caPEM, "pw", "LegacyDES") {
		t.Fatal("same input must count as current")
	}
	other := newTestPKI(t, "vm.test")
	for name, ok := range map[string]bool{
		"password": PKCS12Current(existing, p.leafPEM, p.keyPEM, p.caPEM, "new", "LegacyDES"),
		"profile":  PKCS12Current(existing, p.leafPEM, p.keyPEM, p.caPEM, "pw", "Modern2023"),
		"renewed":  PKCS12Current(existing, other.leafPEM, other.keyPEM, other.caPEM, "pw", "LegacyDES"),
		"no CA":    PKCS12Current(existing, p.leafPEM, p.keyPEM, nil, "pw", "LegacyDES"),
		"nil":      PKCS12Current(nil, p.leafPEM, p.keyPEM, p.caPEM, "pw", "LegacyDES"),
	} {
		if ok {
			t.Errorf("%s change must rebuild the keystore", name)
		}
	}
}

// pemAPI serves one certificate with real PEM data.
func pemAPI(t *testing.T, r *CertDaxCertificateReconciler, p *testPKI) {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		_ = json.NewEncoder(w).Encode(certdaxclient.CertificateResponse{
			ID: 7, CommonName: "vm.test", CertificatePEM: string(p.leafPEM), PrivateKeyPEM: string(p.keyPEM),
			ChainPEM: string(p.caPEM), Status: "valid",
		})
	}))
	t.Cleanup(srv.Close)
	r.CertDaxAPI = certdaxclient.NewClient(srv.URL, "k")
}

func keystoreCR(ks *certdaxv1alpha1.PKCS12Keystore) *certdaxv1alpha1.CertDaxCertificate {
	return &certdaxv1alpha1.CertDaxCertificate{
		ObjectMeta: metav1.ObjectMeta{Name: "web", Namespace: "test"},
		Spec: certdaxv1alpha1.CertDaxCertificateSpec{
			CertificateID: 7, Type: "selfsigned", SecretName: "web-tls", IncludeCA: true,
			Keystores: &certdaxv1alpha1.CertificateKeystores{PKCS12: ks},
		},
	}
}

func getSecret(t *testing.T, r *CertDaxCertificateReconciler) *corev1.Secret {
	t.Helper()
	s := &corev1.Secret{}
	if err := r.Get(context.Background(), types.NamespacedName{Name: "web-tls", Namespace: "test"}, s); err != nil {
		t.Fatal(err)
	}
	return s
}

func TestReconcileWritesPKCS12Once(t *testing.T) {
	p := newTestPKI(t, "vm.test")
	r, c := newReconciler(t, nil, keystoreCR(&certdaxv1alpha1.PKCS12Keystore{Create: true, Password: "lab-tls", Profile: "LegacyDES"}))
	pemAPI(t, r, &p)
	reconcileOK(t, r)
	s := getSecret(t, r)
	if _, _, _, err := pkcs12.DecodeChain(s.Data[KeystoreP12Key], "lab-tls"); err != nil {
		t.Fatalf("keystore.p12: %v", err)
	}
	if len(s.Data[TruststoreP12Key]) == 0 || s.Annotations[PKCS12ProfileAnnot] != "LegacyDES" {
		t.Fatalf("truststore or profile annotation missing: %v", s.Annotations)
	}
	if s.Type != corev1.SecretTypeTLS || len(s.Data[corev1.TLSCertKey]) == 0 {
		t.Fatal("the TLS data must stay")
	}
	// A second sync with the same certificate must not rewrite the Secret
	// (PKCS#12 uses a random salt; rewriting would restart consumers).
	rv := s.ResourceVersion
	reconcileOK(t, r)
	if s2 := getSecret(t, r); s2.ResourceVersion != rv || !bytes.Equal(s2.Data[KeystoreP12Key], s.Data[KeystoreP12Key]) {
		t.Fatal("unchanged certificate rewrote the keystore")
	}
	if got := readCert(t, c); !got.Status.Ready || strings.Contains(got.Status.Message, "PKCS#12") {
		t.Fatalf("status: ready=%v %q", got.Status.Ready, got.Status.Message)
	}
}

func TestReconcilePKCS12PasswordSecret(t *testing.T) {
	p := newTestPKI(t, "vm.test")
	cr := keystoreCR(&certdaxv1alpha1.PKCS12Keystore{Create: true, PasswordSecretRef: &certdaxv1alpha1.SecretKeySelector{Name: "pfx"}})
	r, c := newReconciler(t, nil, cr)
	pemAPI(t, r, &p)

	// Password Secret missing: TLS data is written, keystore not, and the
	// status says why.
	reconcileOK(t, r)
	if s := getSecret(t, r); len(s.Data[KeystoreP12Key]) != 0 || len(s.Data[corev1.TLSCertKey]) == 0 {
		t.Fatal("expected TLS data without keystore")
	}
	if got := readCert(t, c); !strings.Contains(got.Status.Message, "PKCS#12 keystore not updated") {
		t.Fatalf("status should explain the missing password: %q", got.Status.Message)
	}

	pw := &corev1.Secret{ObjectMeta: metav1.ObjectMeta{Name: "pfx", Namespace: "test"}, Data: map[string][]byte{"password": []byte("one")}}
	if err := c.Create(context.Background(), pw); err != nil {
		t.Fatal(err)
	}
	reconcileOK(t, r)
	if _, _, _, err := pkcs12.DecodeChain(getSecret(t, r).Data[KeystoreP12Key], "one"); err != nil {
		t.Fatalf("keystore with password from Secret: %v", err)
	}

	// Changed password: keystore is rebuilt with the new one.
	pw.Data["password"] = []byte("two")
	if err := c.Update(context.Background(), pw); err != nil {
		t.Fatal(err)
	}
	reconcileOK(t, r)
	if _, _, _, err := pkcs12.DecodeChain(getSecret(t, r).Data[KeystoreP12Key], "two"); err != nil {
		t.Fatalf("keystore after password change: %v", err)
	}
}

func TestReconcileDropsKeystoreWhenTurnedOff(t *testing.T) {
	p := newTestPKI(t, "vm.test")
	r, c := newReconciler(t, nil, keystoreCR(&certdaxv1alpha1.PKCS12Keystore{Create: true, Password: "x"}))
	pemAPI(t, r, &p)
	reconcileOK(t, r)
	cr := readCert(t, c)
	cr.Spec.Keystores = nil
	if err := c.Update(context.Background(), cr); err != nil {
		t.Fatal(err)
	}
	reconcileOK(t, r)
	s := getSecret(t, r)
	if len(s.Data[KeystoreP12Key]) != 0 || len(s.Data[TruststoreP12Key]) != 0 {
		t.Fatal("keystore files must go when keystores is removed")
	}
	if _, ok := s.Annotations[PKCS12ProfileAnnot]; ok {
		t.Fatal("profile annotation must go too")
	}
}
