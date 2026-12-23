// Package certdax provides an HTTP client for the CertDax backend API.
package certdax

import (
	"bytes"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	stderrors "errors"
	"fmt"
	"io"
	"net/http"
	"strings"
	"sync/atomic"
	"time"

	"github.com/certdax/kubernetes-operator/internal/usage"
)

// CertificateResponse is the JSON payload returned by the /api/k8s/certificate endpoints.
type CertificateResponse struct {
	ID             int    `json:"id"`
	CommonName     string `json:"common_name"`
	CertificatePEM string `json:"certificate_pem"`
	PrivateKeyPEM  string `json:"private_key_pem"`
	ChainPEM       string `json:"chain_pem,omitempty"`
	IsCA           bool   `json:"is_ca,omitempty"`
	IssuedAt       string `json:"issued_at,omitempty"`
	ExpiresAt      string `json:"expires_at,omitempty"`
	// ACME only (CertDax 7.11.1+): the certificate's state in CertDax and,
	// on "error", why the last attempt failed. A renewal that is running or
	// failed still returns the last issued certificate, with this status.
	Status       string `json:"status,omitempty"`
	ErrorMessage string `json:"error_message,omitempty"`
}

// Client communicates with the CertDax backend.
type Client struct {
	BaseURL    string
	APIKey     string
	HTTPClient *http.Client

	// mTLS clients only: the client certificate presented on new
	// connections, swappable while running (cert renewal).
	clientCert *atomic.Pointer[tls.Certificate]
	transport  *http.Transport
}

// NewClient creates a new CertDax API client.
func NewClient(baseURL, apiKey string) *Client {
	return &Client{
		BaseURL: baseURL,
		APIKey:  apiKey,
		HTTPClient: &http.Client{
			Timeout: 30 * time.Second,
		},
	}
}

// NewClientWithCA is like NewClient but additionally trusts the PEM-encoded
// CA chain in `extraCAPEM` when verifying the backend's TLS certificate.
// The trust pool is the union of the host's system roots and `extraCAPEM` —
// the cert-fetch endpoint usually lives on the public ingress (e.g. behind a
// Let's Encrypt cert), but the same client should still verify a backend
// fronted with an internal CA.
func NewClientWithCA(baseURL, apiKey string, extraCAPEM []byte) *Client {
	pool, err := x509.SystemCertPool()
	if err != nil || pool == nil {
		pool = x509.NewCertPool()
	}
	if len(extraCAPEM) > 0 {
		pool.AppendCertsFromPEM(extraCAPEM)
	}
	tr := &http.Transport{
		TLSClientConfig: &tls.Config{
			RootCAs:    pool,
			MinVersion: tls.VersionTLS12,
		},
		ResponseHeaderTimeout: 30 * time.Second,
	}
	return &Client{
		BaseURL:    baseURL,
		APIKey:     apiKey,
		HTTPClient: &http.Client{Timeout: 30 * time.Second, Transport: tr},
	}
}

// NewMTLSClient builds a CertDax API client that authenticates with a
// Vault-issued client certificate (RFC 0001 §6.3). The api token field
// is left blank; identity is asserted by the cert's CN (forwarded by
// the frontend nginx in X-SSL-Client-S-DN).
//
// The returned client trusts only “rootCAs“ for the backend's server
// cert — that pool MUST contain the CertDax internal CA, which is the
// same chain that signed our own client cert.
func NewMTLSClient(baseURL string, cert tls.Certificate, rootCAs *x509.CertPool) *Client {
	current := &atomic.Pointer[tls.Certificate]{}
	current.Store(&cert)
	tr := &http.Transport{
		TLSClientConfig: &tls.Config{
			GetClientCertificate: func(*tls.CertificateRequestInfo) (*tls.Certificate, error) {
				return current.Load(), nil
			},
			RootCAs:    rootCAs,
			MinVersion: tls.VersionTLS12,
		},
		ResponseHeaderTimeout: 30 * time.Second,
	}
	return &Client{
		BaseURL:    baseURL,
		HTTPClient: &http.Client{Timeout: 30 * time.Second, Transport: tr},
		clientCert: current,
		transport:  tr,
	}
}

// SetClientCertificate swaps the mTLS client certificate (after a
// renewal). Idle connections still carry the old cert, so they are
// closed; new requests handshake with the new one.
func (c *Client) SetClientCertificate(cert tls.Certificate) {
	if c.clientCert == nil {
		return
	}
	c.clientCert.Store(&cert)
	c.transport.CloseIdleConnections()
}

// RecoverToken asks the backend for a fresh AppRole role_id + wrapped
// secret_id. Only works on an mTLS client with a still-valid operator
// certificate; the backend has no bearer fallback for this endpoint.
func (c *Client) RecoverToken() (roleID, wrapToken string, err error) {
	url := fmt.Sprintf("%s/k8s-operator/recover-token", c.BaseURL)
	req, err := http.NewRequest("POST", url, bytes.NewReader([]byte("{}")))
	if err != nil {
		return "", "", fmt.Errorf("creating recover-token request: %w", err)
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return "", "", fmt.Errorf("sending recover-token request: %w", err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(io.LimitReader(resp.Body, 64*1024))
	if resp.StatusCode != http.StatusOK {
		return "", "", fmt.Errorf("recover-token returned %d", resp.StatusCode)
	}
	var out struct {
		RoleID    string `json:"role_id"`
		WrapToken string `json:"wrap_token"`
	}
	if err := json.Unmarshal(body, &out); err != nil {
		return "", "", fmt.Errorf("decoding recover-token response: %w", err)
	}
	if out.RoleID == "" || out.WrapToken == "" {
		return "", "", fmt.Errorf("recover-token response missing role_id or wrap_token")
	}
	return out.RoleID, out.WrapToken, nil
}

// ErrNotYetIssued is returned when the certificate exists but has not been issued yet.
var ErrNotYetIssued = fmt.Errorf("certificate is not yet issued")

// ErrNotFound is returned when the certificate does not exist (404).
var ErrNotFound = fmt.Errorf("certificate not found")

// RequestFailedError is returned when CertDax could not issue the certificate
// and has no earlier issued version to serve (409). Message is CertDax's reason.
type RequestFailedError struct {
	Message string
}

func (e *RequestFailedError) Error() string {
	return "certificate request failed in CertDax: " + e.Message
}

// FetchCertificate retrieves certificate material from CertDax.
// certType must be "selfsigned" or "acme".
func (c *Client) FetchCertificate(certType string, certID int) (*CertificateResponse, error) {
	url := fmt.Sprintf("%s/k8s/certificate/%s/%d", c.BaseURL, certType, certID)

	req, err := http.NewRequest("GET", url, nil)
	if err != nil {
		return nil, fmt.Errorf("creating request: %w", err)
	}
	if c.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+c.APIKey)
	}
	req.Header.Set("Accept", "application/json")

	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return nil, fmt.Errorf("requesting certificate: %w", err)
	}
	defer resp.Body.Close()

	body, err := io.ReadAll(resp.Body)
	if err != nil {
		return nil, fmt.Errorf("reading response: %w", err)
	}

	if resp.StatusCode != http.StatusOK {
		if resp.StatusCode == http.StatusBadRequest && strings.Contains(string(body), "not yet issued") {
			return nil, ErrNotYetIssued
		}
		if resp.StatusCode == http.StatusNotFound {
			return nil, ErrNotFound
		}
		if resp.StatusCode == http.StatusConflict {
			var detail struct {
				Detail string `json:"detail"`
			}
			msg := strings.TrimSpace(string(body))
			if json.Unmarshal(body, &detail) == nil && detail.Detail != "" {
				msg = detail.Detail
			}
			return nil, &RequestFailedError{Message: msg}
		}
		return nil, fmt.Errorf("API returned %d: %s", resp.StatusCode, string(body))
	}

	var certResp CertificateResponse
	if err := json.Unmarshal(body, &certResp); err != nil {
		return nil, fmt.Errorf("decoding response: %w", err)
	}

	return &certResp, nil
}

// ManagedCert describes a single CertDaxCertificate CR managed by the operator.
type ManagedCert struct {
	CertificateID    int      `json:"certificate_id"`
	Type             string   `json:"type"`
	SecretName       string   `json:"secret_name"`
	Namespace        string   `json:"namespace"`
	CommonName       string   `json:"common_name,omitempty"`
	Ready            bool     `json:"ready"`
	ExpiresAt        string   `json:"expires_at,omitempty"`
	LastSyncedAt     string   `json:"last_synced_at,omitempty"`
	Message          string   `json:"message,omitempty"`
	Ingresses        []string `json:"ingresses,omitempty"`
	CRName           string   `json:"cr_name,omitempty"`
	DashboardManaged bool     `json:"dashboard_managed"`

	// UsedBy lists every object that uses the secret: Ingresses, Traefik
	// IngressRoutes, Gateway API Gateways and HTTPRoutes, and workloads
	// that mount it. Ingresses is kept for older dashboards.
	UsedBy          []usage.Ref `json:"used_by,omitempty"`
	UsedByTruncated int         `json:"used_by_truncated,omitempty"`
}

// HeartbeatPayload is sent periodically to the CertDax backend.
type HeartbeatPayload struct {
	Namespace           string        `json:"namespace,omitempty"`
	DeploymentName      string        `json:"deployment_name,omitempty"`
	ClusterName         string        `json:"cluster_name,omitempty"`
	OperatorVersion     string        `json:"operator_version,omitempty"`
	KubernetesVersion   string        `json:"kubernetes_version,omitempty"`
	PodName             string        `json:"pod_name,omitempty"`
	PodIP               string        `json:"pod_ip,omitempty"`
	NodeName            string        `json:"node_name,omitempty"`
	ClusterExternalIP   string        `json:"cluster_external_ip,omitempty"`
	CPUUsage            string        `json:"cpu_usage,omitempty"`
	MemoryUsage         string        `json:"memory_usage,omitempty"`
	MemoryLimit         string        `json:"memory_limit,omitempty"`
	ManagedCertificates int           `json:"managed_certificates"`
	ReadyCertificates   int           `json:"ready_certificates"`
	PendingCertificates int           `json:"pending_certificates"`
	FailedCertificates  int           `json:"failed_certificates"`
	Certificates        []ManagedCert `json:"certificates"`
	AvailableNamespaces []string      `json:"available_namespaces,omitempty"`
	LastError           string        `json:"last_error,omitempty"`
	RecentLogs          []string      `json:"recent_logs,omitempty"`
}

// DesiredCertificate represents a certificate deployment requested via the dashboard.
type DesiredCertificate struct {
	ID            int    `json:"id"`
	CertificateID int    `json:"certificate_id"`
	Type          string `json:"type"`
	SecretName    string `json:"secret_name"`
	Namespace     string `json:"namespace"`
	SyncInterval  string `json:"sync_interval"`
	IncludeCA     bool   `json:"include_ca"`
}

// HeartbeatResponse is the JSON response from the heartbeat endpoint.
type HeartbeatResponse struct {
	Status              string               `json:"status"`
	DesiredCertificates []DesiredCertificate `json:"desired_certificates,omitempty"`
	DeleteCertificates  []DeleteCertificate  `json:"delete_certificates,omitempty"`
	PendingUninstall    bool                 `json:"pending_uninstall,omitempty"`
}

// DeleteCertificate represents a certificate CR to delete from the cluster.
type DeleteCertificate struct {
	CertificateID int    `json:"certificate_id"`
	Type          string `json:"type"`
}

// SendHeartbeat sends operator status to the CertDax backend.
// Returns the response containing any desired certificate deployments.
func (c *Client) SendHeartbeat(payload *HeartbeatPayload) (*HeartbeatResponse, error) {
	url := fmt.Sprintf("%s/k8s-operator/heartbeat", c.BaseURL)

	body, err := json.Marshal(payload)
	if err != nil {
		return nil, fmt.Errorf("marshalling heartbeat: %w", err)
	}

	req, err := http.NewRequest("POST", url, bytes.NewReader(body))
	if err != nil {
		return nil, fmt.Errorf("creating heartbeat request: %w", err)
	}
	if c.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+c.APIKey)
	}
	req.Header.Set("Content-Type", "application/json")

	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return nil, fmt.Errorf("sending heartbeat: %w", err)
	}
	defer resp.Body.Close()

	respBody, err := io.ReadAll(resp.Body)
	if err != nil {
		return nil, fmt.Errorf("reading heartbeat response: %w", err)
	}

	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("heartbeat returned %d: %s", resp.StatusCode, string(respBody))
	}

	var hbResp HeartbeatResponse
	if err := json.Unmarshal(respBody, &hbResp); err != nil {
		// Non-fatal: older backends may not return the new format
		return &HeartbeatResponse{Status: "ok"}, nil
	}

	return &hbResp, nil
}

// AckUninstalled tells the server the operator acknowledges the self-uninstall
// request. The server deletes the operator's DB record upon this call, so the
// operator's token becomes invalid immediately after.
func (c *Client) AckUninstalled() error {
	url := fmt.Sprintf("%s/k8s-operator/uninstalled", c.BaseURL)
	req, err := http.NewRequest("POST", url, bytes.NewReader([]byte("{}")))
	if err != nil {
		return fmt.Errorf("creating uninstall ack request: %w", err)
	}
	if c.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+c.APIKey)
	}
	req.Header.Set("Content-Type", "application/json")

	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return fmt.Errorf("sending uninstall ack: %w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		body, _ := io.ReadAll(resp.Body)
		return fmt.Errorf("uninstall ack returned %d: %s", resp.StatusCode, string(body))
	}
	return nil
}

// CertificateRequestPayload is sent to POST /k8s/certificates/request.
type CertificateRequestPayload struct {
	CommonName         string `json:"common_name"`
	SANDomains         string `json:"san_domains,omitempty"`
	Type               string `json:"type"`
	ProviderID         int    `json:"provider_id,omitempty"`
	DnsProviderID      int    `json:"dns_provider_id,omitempty"`
	CaID               int    `json:"ca_id,omitempty"`
	IsCA               bool   `json:"is_ca"`
	AutoRenew          bool   `json:"auto_renew"`
	ReuseKey           bool   `json:"reuse_key"`
	ValidityDays       int    `json:"validity_days,omitempty"`
	KeyType            string `json:"key_type,omitempty"`
	KeySize            int    `json:"key_size,omitempty"`
	Country            string `json:"country,omitempty"`
	State              string `json:"state,omitempty"`
	Locality           string `json:"locality,omitempty"`
	Organization       string `json:"organization,omitempty"`
	OrganizationalUnit string `json:"organizational_unit,omitempty"`
}

// RenewCertificate asks CertDax to renew a certificate (CertDax 7.12+).
// A refusal (e.g. a renewal already running, or issued less than 7 days ago)
// is returned as an error with CertDax's reason.
func (c *Client) RenewCertificate(certType string, certID int) error {
	_, err := c.send("POST", fmt.Sprintf("%s/k8s/certificate/%s/%d/renew", c.BaseURL, certType, certID))
	return err
}

// DeleteCertificate deletes a certificate in CertDax (CertDax 7.12+).
// A certificate that is already gone is not an error.
func (c *Client) DeleteCertificate(certType string, certID int) error {
	_, err := c.send("DELETE", fmt.Sprintf("%s/k8s/certificate/%s/%d", c.BaseURL, certType, certID))
	if stderrors.Is(err, ErrNotFound) {
		return nil
	}
	return err
}

// send makes a body-less call and turns a non-2xx answer into an error
// carrying CertDax's "detail".
func (c *Client) send(method, url string) ([]byte, error) {
	req, err := http.NewRequest(method, url, nil)
	if err != nil {
		return nil, fmt.Errorf("creating request: %w", err)
	}
	if c.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+c.APIKey)
	}
	req.Header.Set("Accept", "application/json")
	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return nil, fmt.Errorf("calling CertDax: %w", err)
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(resp.Body)
	if err != nil {
		return nil, fmt.Errorf("reading response: %w", err)
	}
	if resp.StatusCode == http.StatusNotFound {
		return nil, ErrNotFound
	}
	if resp.StatusCode < 200 || resp.StatusCode > 299 {
		var detail struct {
			Detail any `json:"detail"`
		}
		msg := strings.TrimSpace(string(body))
		if json.Unmarshal(body, &detail) == nil && detail.Detail != nil {
			if s, ok := detail.Detail.(string); ok {
				msg = s
			} else if b, err := json.Marshal(detail.Detail); err == nil {
				msg = string(b)
			}
		}
		return nil, fmt.Errorf("CertDax returned %d: %s", resp.StatusCode, msg)
	}
	return body, nil
}

// CertificateRequestResponse is the JSON response from the request endpoint.
type CertificateRequestResponse struct {
	ID     int    `json:"id"`
	Type   string `json:"type"`
	Status string `json:"status"`
}

// RequestCertificate asks the CertDax backend to create a new certificate
// and returns the assigned certificate ID.
func (c *Client) RequestCertificate(payload *CertificateRequestPayload) (*CertificateRequestResponse, error) {
	url := fmt.Sprintf("%s/k8s/certificates/request", c.BaseURL)

	body, err := json.Marshal(payload)
	if err != nil {
		return nil, fmt.Errorf("marshalling certificate request: %w", err)
	}

	req, err := http.NewRequest("POST", url, bytes.NewReader(body))
	if err != nil {
		return nil, fmt.Errorf("creating certificate request: %w", err)
	}
	if c.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+c.APIKey)
	}
	req.Header.Set("Content-Type", "application/json")

	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return nil, fmt.Errorf("sending certificate request: %w", err)
	}
	defer resp.Body.Close()

	respBody, err := io.ReadAll(resp.Body)
	if err != nil {
		return nil, fmt.Errorf("reading certificate request response: %w", err)
	}

	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("certificate request returned %d: %s", resp.StatusCode, string(respBody))
	}

	var result CertificateRequestResponse
	if err := json.Unmarshal(respBody, &result); err != nil {
		return nil, fmt.Errorf("decoding certificate request response: %w", err)
	}

	return &result, nil
}
