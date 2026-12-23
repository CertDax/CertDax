package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/json"
	"encoding/pem"
	"math/big"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

// A plain-HTTP vault_addr that redirects to an HTTPS listener signed by
// the internal CA must still verify against the CA chain from the
// config. CertDax in direct mode redirects :8081 to :10443.
func TestVaultClientTrustsCAAfterHTTPRedirect(t *testing.T) {
	tlsSrv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.URL.Path != "/v1/sys/wrapping/unwrap" {
			http.Error(w, "unexpected "+r.Method+" "+r.URL.Path, http.StatusNotFound)
			return
		}
		if r.Header.Get("X-Vault-Token") != "wrap-token" {
			http.Error(w, "missing token", http.StatusForbidden)
			return
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"data": map[string]string{"secret_id": "sid"}})
	}))
	defer tlsSrv.Close()

	plain := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, tlsSrv.URL+r.URL.RequestURI(), http.StatusPermanentRedirect)
	}))
	defer plain.Close()

	caPEM := pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: tlsSrv.Certificate().Raw})

	sid, err := newVaultClient(plain.URL, caPEM).Unwrap("wrap-token")
	if err != nil {
		t.Fatalf("unwrap via redirect: %v", err)
	}
	if sid != "sid" {
		t.Fatalf("secret_id = %q, want sid", sid)
	}

	// Without the CA chain the redirected request must fail, so the test
	// really exercises the trust setup.
	if _, err := newVaultClient(plain.URL, nil).Unwrap("wrap-token"); err == nil {
		t.Fatal("unwrap without CA chain succeeded; expected a certificate error")
	}
}

// After the first issuance ca.pem holds only Vault's internal chain. A
// vault_addr behind a proxy with a certificate from another CA (listed in
// the config's ca_chain_pem) must keep working.
func TestVaultTrustIncludesConfigChain(t *testing.T) {
	srv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]any{"data": map[string]string{"secret_id": "sid"}})
	}))
	defer srv.Close()
	proxyCA := string(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: srv.Certificate().Raw}))

	internal := selfSignedPEM(t)

	if _, err := newVaultClient(srv.URL, internal).Unwrap("w"); err == nil {
		t.Fatal("state chain alone should not trust the proxy certificate")
	}
	cfg := &Config{CAChainPEM: proxyCA}
	if _, err := newVaultClient(srv.URL, vaultTrustPEM(internal, cfg)).Unwrap("w"); err != nil {
		t.Fatalf("with config chain: %v", err)
	}
	if got := vaultTrustPEM(internal, &Config{}); string(got) != string(internal) {
		t.Fatal("empty config chain must leave the state chain as is")
	}
}

func selfSignedPEM(t *testing.T) []byte {
	t.Helper()
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	tpl := &x509.Certificate{
		SerialNumber:          big.NewInt(1),
		Subject:               pkix.Name{CommonName: "internal test CA"},
		NotBefore:             time.Now().Add(-time.Hour),
		NotAfter:              time.Now().Add(time.Hour),
		IsCA:                  true,
		BasicConstraintsValid: true,
		KeyUsage:              x509.KeyUsageCertSign,
	}
	der, err := x509.CreateCertificate(rand.Reader, tpl, tpl, &key.PublicKey, key)
	if err != nil {
		t.Fatal(err)
	}
	return pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der})
}
