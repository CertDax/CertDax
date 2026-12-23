package main

// Minimal Vault HTTP client for the agent. We deliberately do not pull
// in the official Vault Go SDK: it has a large transitive dependency
// graph (gRPC, observability libraries, ...) that would dominate the
// agent binary size for the tiny subset of endpoints we actually call.
//
// Endpoints used:
//   - sys/wrapping/unwrap          — unwrap the operator's wrap token to
//                                    obtain the AppRole secret_id.
//   - auth/approle/login           — exchange role_id+secret_id for a
//                                    Vault client token.
//   - auth/token/renew-self        — extend the Vault token's TTL.
//   - auth/token/lookup-self       — inspect token metadata (periodic
//                                    vs legacy max_ttl-bound token).
//   - <pki>/issue/<role>           — issue a fresh mTLS client cert.

import (
	"bytes"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net/http"
	"strings"
	"time"
)

// errVaultPermissionDenied is returned when Vault rejects a request
// with HTTP 403. Callers can use errors.Is() to detect a token that
// has been revoked or has hit its max_ttl, so they can stop retrying
// instead of spamming the audit log every renewal tick.
var errVaultPermissionDenied = errors.New("vault: permission denied")

// vaultClient is a thin wrapper around the Vault HTTP API. The CA chain
// is optional: when the Vault server runs over plaintext (dev mode) we
// connect with a vanilla http.Client. In production it is reachable
// over TLS using the same internal CA chain that signs our agent cert.
type vaultClient struct {
	addr string
	hc   *http.Client
}

// vaultTrustPEM is the CA bundle for talking to Vault: the internal chain
// in <state_dir>/ca.pem plus the ca_chain_pem from the config. The state
// file is replaced by Vault's own chain after every issuance, but
// vault_addr can sit behind a proxy whose certificate comes from another
// CA (e.g. a lab CA that the installer added to ca_chain_pem via
// Settings → CA for agents). Without the config chain every Vault call
// after the first issuance failed with "certificate signed by unknown
// authority" until the agent was re-enrolled.
func vaultTrustPEM(statePEM []byte, cfg *Config) []byte {
	if cfg == nil || strings.TrimSpace(cfg.CAChainPEM) == "" {
		return statePEM
	}
	out := append([]byte(nil), statePEM...)
	if len(out) > 0 && out[len(out)-1] != '\n' {
		out = append(out, '\n')
	}
	return append(out, []byte(cfg.CAChainPEM)...)
}

func newVaultClient(addr string, caPEM []byte) *vaultClient {
	tr := &http.Transport{
		// Per-request timeout is enforced by http.Client.Timeout; the
		// transport defaults are sane for short-lived API calls.
		ResponseHeaderTimeout: 15 * time.Second,
	}
	// Start from the system trust store so public CAs (e.g. Let's
	// Encrypt) protecting the bootstrap URL are accepted, then add the
	// operator-supplied CA chain (used for the internal mTLS endpoint).
	// Set this up for http:// addresses too: a plain-HTTP vault_addr
	// can redirect to the HTTPS listener (CertDax in direct mode sends
	// :8081 to :10443), and that hop must still trust the internal CA.
	pool, err := x509.SystemCertPool()
	if err != nil || pool == nil {
		pool = x509.NewCertPool()
	}
	if len(caPEM) > 0 {
		pool.AppendCertsFromPEM(caPEM)
	}
	tr.TLSClientConfig = &tls.Config{RootCAs: pool, MinVersion: tls.VersionTLS12}
	return &vaultClient{
		addr: strings.TrimRight(addr, "/"),
		hc:   &http.Client{Timeout: 30 * time.Second, Transport: tr},
	}
}

// vaultDo issues a request with optional X-Vault-Token. Body is marshalled
// as JSON when non-nil. The returned vaultResponse is decoded for the
// caller.
type vaultResponse struct {
	Auth     *vaultAuth             `json:"auth"`
	Data     map[string]interface{} `json:"data"`
	WrapInfo map[string]interface{} `json:"wrap_info"`
	Errors   []string               `json:"errors"`
}

type vaultAuth struct {
	ClientToken   string `json:"client_token"`
	LeaseDuration int    `json:"lease_duration"`
	Renewable     bool   `json:"renewable"`
}

func (v *vaultClient) do(method, path, token string, body interface{}) (*vaultResponse, error) {
	url := v.addr + "/v1/" + strings.TrimLeft(path, "/")
	var br io.Reader
	if body != nil {
		buf, err := json.Marshal(body)
		if err != nil {
			return nil, fmt.Errorf("vault: marshal body: %w", err)
		}
		br = bytes.NewReader(buf)
	}
	req, err := http.NewRequest(method, url, br)
	if err != nil {
		return nil, err
	}
	if token != "" {
		req.Header.Set("X-Vault-Token", token)
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := v.hc.Do(req)
	if err != nil {
		return nil, fmt.Errorf("vault: %s %s: %w", method, path, err)
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	if resp.StatusCode >= 400 {
		msg := fmt.Sprintf("vault: %s %s: HTTP %d: %s", method, path, resp.StatusCode, strings.TrimSpace(string(raw)))
		if resp.StatusCode == http.StatusForbidden {
			return nil, fmt.Errorf("%w: %s", errVaultPermissionDenied, msg)
		}
		return nil, fmt.Errorf("%s", msg)
	}
	if len(raw) == 0 {
		return &vaultResponse{}, nil
	}
	var out vaultResponse
	if err := json.Unmarshal(raw, &out); err != nil {
		return nil, fmt.Errorf("vault: decode response: %w", err)
	}
	if len(out.Errors) > 0 {
		return nil, fmt.Errorf("vault: %s", strings.Join(out.Errors, "; "))
	}
	return &out, nil
}

// Unwrap exchanges a response-wrap token for its wrapped payload. The
// payload is the AppRole secret_id which Vault stored when the operator
// asked for a wrapped secret-id.
func (v *vaultClient) Unwrap(wrapToken string) (string, error) {
	resp, err := v.do("POST", "sys/wrapping/unwrap", wrapToken, nil)
	if err != nil {
		return "", err
	}
	if resp.Data == nil {
		return "", fmt.Errorf("vault: unwrap response missing data")
	}
	sid, _ := resp.Data["secret_id"].(string)
	if sid == "" {
		return "", fmt.Errorf("vault: unwrap response did not contain secret_id")
	}
	return sid, nil
}

// AppRoleLogin exchanges role_id+secret_id for a client token. The
// secret_id is single-use (configured num_uses=1 server-side) so we
// only ever do this once per enrolment.
func (v *vaultClient) AppRoleLogin(roleID, secretID string) (token string, ttl time.Duration, err error) {
	resp, err := v.do("POST", "auth/approle/login", "", map[string]string{
		"role_id":   roleID,
		"secret_id": secretID,
	})
	if err != nil {
		return "", 0, err
	}
	if resp.Auth == nil || resp.Auth.ClientToken == "" {
		return "", 0, fmt.Errorf("vault: approle login response missing auth")
	}
	return resp.Auth.ClientToken, time.Duration(resp.Auth.LeaseDuration) * time.Second, nil
}

// RenewToken extends the token's TTL by another lease period. The
// returned TTL is the new remaining lifetime.
func (v *vaultClient) RenewToken(token string) (ttl time.Duration, err error) {
	resp, err := v.do("POST", "auth/token/renew-self", token, nil)
	if err != nil {
		return 0, err
	}
	if resp.Auth == nil {
		return 0, fmt.Errorf("vault: renew response missing auth")
	}
	return time.Duration(resp.Auth.LeaseDuration) * time.Second, nil
}

// LookupTokenSelf returns the token's current TTL and period.
// period>0 indicates a periodic token (renew-self can continue
// indefinitely as long as renewals keep succeeding).
func (v *vaultClient) LookupTokenSelf(token string) (ttl time.Duration, period time.Duration, err error) {
	// lookup-self is a read operation; use GET so ACL capability
	// "read" is sufficient (POST would require "update").
	resp, err := v.do("GET", "auth/token/lookup-self", token, nil)
	if err != nil {
		return 0, 0, err
	}
	if resp.Data == nil {
		return 0, 0, fmt.Errorf("vault: lookup-self response missing data")
	}
	ttlSec, err := numberFieldAsInt64(resp.Data, "ttl")
	if err != nil {
		return 0, 0, err
	}
	periodSec, err := numberFieldAsInt64(resp.Data, "period")
	if err != nil {
		return 0, 0, err
	}
	return time.Duration(ttlSec) * time.Second, time.Duration(periodSec) * time.Second, nil
}

func numberFieldAsInt64(m map[string]interface{}, key string) (int64, error) {
	raw, ok := m[key]
	if !ok || raw == nil {
		return 0, nil
	}
	switch v := raw.(type) {
	case float64:
		if math.IsNaN(v) || math.IsInf(v, 0) {
			return 0, fmt.Errorf("vault: invalid numeric field %s", key)
		}
		return int64(v), nil
	case int:
		return int64(v), nil
	case int64:
		return v, nil
	case json.Number:
		n, err := v.Int64()
		if err != nil {
			return 0, fmt.Errorf("vault: parse numeric field %s: %w", key, err)
		}
		return n, nil
	default:
		return 0, fmt.Errorf("vault: unexpected type for %s: %T", key, raw)
	}
}

// IssueCert asks the configured PKI role to issue a fresh client cert
// for “commonName“. The Vault role must allow this CN — the backend
// scopes the per-agent policy so each agent can only issue its own.
type issuedCert struct {
	CertPEM    string
	KeyPEM     string
	IssuingCA  string
	CAChainPEM string
	Serial     string
}

func (v *vaultClient) IssueCert(token, pkiMount, role, commonName, ttl string) (*issuedCert, error) {
	body := map[string]string{
		"common_name":        commonName,
		"ttl":                ttl,
		"format":             "pem",
		"private_key_format": "pkcs8",
	}
	resp, err := v.do("POST", pkiMount+"/issue/"+role, token, body)
	if err != nil {
		return nil, err
	}
	if resp.Data == nil {
		return nil, fmt.Errorf("vault: issue response missing data")
	}
	cert, _ := resp.Data["certificate"].(string)
	key, _ := resp.Data["private_key"].(string)
	if cert == "" || key == "" {
		return nil, fmt.Errorf("vault: issue response missing certificate/private_key")
	}
	issuingCA, _ := resp.Data["issuing_ca"].(string)
	serial, _ := resp.Data["serial_number"].(string)

	// ca_chain is a JSON array of PEM strings.
	var chain string
	if rawChain, ok := resp.Data["ca_chain"].([]interface{}); ok {
		var pieces []string
		for _, item := range rawChain {
			if s, ok := item.(string); ok {
				pieces = append(pieces, s)
			}
		}
		chain = strings.Join(pieces, "\n")
	}

	return &issuedCert{
		CertPEM:    cert,
		KeyPEM:     key,
		IssuingCA:  issuingCA,
		CAChainPEM: chain,
		Serial:     serial,
	}, nil
}
