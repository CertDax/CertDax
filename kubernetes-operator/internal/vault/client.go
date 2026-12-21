// Package vault is a small Vault HTTP client for the operator's
// enrolment flow. It is intentionally minimal — only the endpoints
// the operator needs (sys/wrapping/unwrap, auth/approle/login,
// auth/token/renew-self, <pki>/issue/<role>) so we don't drag in the
// full Vault SDK.
//
// The shape of this package mirrors agent/vault.go in the same repo
// (RFC 0001 §6.2 / §6.3). When that file gains features (e.g. more
// detailed retry logic) it should be ported over here too.
package vault

import (
	"bytes"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

type Client struct {
	addr string
	hc   *http.Client
}

func New(addr string, caPEM []byte) *Client {
	tr := &http.Transport{ResponseHeaderTimeout: 15 * time.Second}
	if strings.HasPrefix(addr, "https://") {
		// Start from the system trust store so public CAs (e.g. Let's
		// Encrypt) protecting an externally-published OpenBao endpoint
		// are accepted, then append the operator-supplied CA chain
		// (used for the internal mTLS endpoint). Mirrors agent/vault.go.
		pool, err := x509.SystemCertPool()
		if err != nil || pool == nil {
			pool = x509.NewCertPool()
		}
		if len(caPEM) > 0 {
			pool.AppendCertsFromPEM(caPEM)
		}
		tr.TLSClientConfig = &tls.Config{RootCAs: pool, MinVersion: tls.VersionTLS12}
	}
	return &Client{
		addr: strings.TrimRight(addr, "/"),
		hc:   &http.Client{Timeout: 30 * time.Second, Transport: tr},
	}
}

type response struct {
	Auth     *auth                  `json:"auth"`
	Data     map[string]interface{} `json:"data"`
	WrapInfo map[string]interface{} `json:"wrap_info"`
	Errors   []string               `json:"errors"`
}

type auth struct {
	ClientToken   string `json:"client_token"`
	LeaseDuration int    `json:"lease_duration"`
	Renewable     bool   `json:"renewable"`
}

func (c *Client) do(method, path, token string, body interface{}) (*response, error) {
	url := c.addr + "/v1/" + strings.TrimLeft(path, "/")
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
	resp, err := c.hc.Do(req)
	if err != nil {
		return nil, fmt.Errorf("vault: %s %s: %w", method, path, err)
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	if resp.StatusCode >= 400 {
		return nil, fmt.Errorf("vault: %s %s: HTTP %d: %s", method, path, resp.StatusCode, strings.TrimSpace(string(raw)))
	}
	if len(raw) == 0 {
		return &response{}, nil
	}
	var out response
	if err := json.Unmarshal(raw, &out); err != nil {
		return nil, fmt.Errorf("vault: decode response: %w", err)
	}
	if len(out.Errors) > 0 {
		return nil, fmt.Errorf("vault: %s", strings.Join(out.Errors, "; "))
	}
	return &out, nil
}

// Unwrap exchanges a response-wrap token for its wrapped payload (the
// AppRole secret_id).
func (c *Client) Unwrap(wrapToken string) (string, error) {
	resp, err := c.do("POST", "sys/wrapping/unwrap", wrapToken, nil)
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

func (c *Client) AppRoleLogin(roleID, secretID string) (string, time.Duration, error) {
	resp, err := c.do("POST", "auth/approle/login", "", map[string]string{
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

func (c *Client) RenewToken(token string) (time.Duration, error) {
	resp, err := c.do("POST", "auth/token/renew-self", token, nil)
	if err != nil {
		return 0, err
	}
	if resp.Auth == nil {
		return 0, fmt.Errorf("vault: renew response missing auth")
	}
	return time.Duration(resp.Auth.LeaseDuration) * time.Second, nil
}

// LookupSelfPolicies returns the policies attached to the token.
func (c *Client) LookupSelfPolicies(token string) ([]string, error) {
	resp, err := c.do("GET", "auth/token/lookup-self", token, nil)
	if err != nil {
		return nil, err
	}
	raw, _ := resp.Data["policies"].([]interface{})
	out := make([]string, 0, len(raw))
	for _, p := range raw {
		if s, ok := p.(string); ok {
			out = append(out, s)
		}
	}
	return out, nil
}

type IssuedCert struct {
	CertPEM    string
	KeyPEM     string
	IssuingCA  string
	CAChainPEM string
	Serial     string
}

func (c *Client) IssueCert(token, pkiMount, role, commonName, ttl string) (*IssuedCert, error) {
	body := map[string]string{
		"common_name":        commonName,
		"ttl":                ttl,
		"format":             "pem",
		"private_key_format": "pkcs8",
	}
	resp, err := c.do("POST", pkiMount+"/issue/"+role, token, body)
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
	return &IssuedCert{
		CertPEM:    cert,
		KeyPEM:     key,
		IssuingCA:  issuingCA,
		CAChainPEM: chain,
		Serial:     serial,
	}, nil
}
