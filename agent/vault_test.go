package main

import (
	"encoding/json"
	"encoding/pem"
	"net/http"
	"net/http/httptest"
	"testing"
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
