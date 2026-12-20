// certdax-acme-server is a small DNS authoritative resolver paired
// with an acme-dns-compatible HTTP API, intended to live alongside
// the CertDax backend on a trusted internal network.
//
// Architecture (RFC 0002):
//
//	lego ──/update──▶ certdax-acme-server :8053
//	                       │ (forwards POST /api/internal-acme/txt
//	                       │  with the same X-Api-User/X-Api-Key
//	                       │  headers; backend verifies the EAB)
//	                       ▼
//	                  CertDax backend ◀── DB ── certdax-acme-server :53
//	                                              (Bearer server token,
//	                                               GET /txt/{fqdn})
//
// The resolver itself stores no state. Both the inbound TXT push and
// the outbound DNS lookup go through the backend, which owns the
// database. Any number of replicas can run side-by-side.
package main

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"strings"
	"sync"
	"time"

	"github.com/miekg/dns"
)

// ---------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------

type config struct {
	BackendURL     string
	ServerToken    string
	DNSAddr        string // e.g. ":53"
	HTTPAddr       string // e.g. ":8053"
	MetricsAddr    string // e.g. ":9090"
	ResolverDomain string // e.g. "acme.certdax.intern"
	ResolverIPs    []net.IP
	// RecursionAllow: client networks whose queries for names outside
	// CertDax's own zones may be forwarded to the configured
	// forwarders. Everyone else gets REFUSED, so a server reachable
	// from the internet (for ACME-DNS) is never an open resolver.
	RecursionAllow     []*net.IPNet
	AcmednsAuthZone    string // e.g. "auth.certdax.example.com" (RFC 0003)
	InsecureSkipVerify bool
	HTTPClientTimeout  time.Duration

	// mTLS enrolment (Phase 2 — RFC 0002 §4.1).
	VaultAddr  string // CERTDAX_VAULT_ADDR — OpenBao/Vault URL
	RoleID     string // CERTDAX_VAULT_ROLE_ID
	WrapToken  string // CERTDAX_VAULT_WRAP_TOKEN (one-time; cleared after first use)
	SecretID   string // CERTDAX_VAULT_SECRET_ID (alternative to wrap token)
	PKIMount   string // CERTDAX_VAULT_PKI_MOUNT (default: pki_internal)
	PKIRole    string // CERTDAX_VAULT_PKI_ROLE  (default: acme-server)
	PKICertCN  string // CERTDAX_VAULT_PKI_CN    (default: acme-server.certdax.internal)
	StateDir   string // CERTDAX_ACME_STATE_DIR  (default: /var/lib/certdax-acme-server)
	CertTTL    time.Duration
	CAChainPEM string // CERTDAX_VAULT_CA_CHAIN_PEM — bootstrap CA chain (PEM)
}

// mtlsEnabled returns true when the mTLS enrolment config is present.
func (c *config) mtlsEnabled() bool {
	return c.VaultAddr != "" && c.RoleID != ""
}

// configured returns true when the resolver has either a bearer token
// or mTLS credentials — i.e. it can actually talk to the backend.
func (c *config) configured() bool {
	return c.ServerToken != "" || c.mtlsEnabled()
}

func loadConfig() (*config, error) {
	certTTL := 24 * time.Hour
	if raw := os.Getenv("CERTDAX_VAULT_CERT_TTL"); raw != "" {
		if d, err := time.ParseDuration(raw); err == nil {
			certTTL = d
		}
	}
	c := &config{
		BackendURL:         env("CERTDAX_BACKEND_URL", "http://backend:8000"),
		ServerToken:        os.Getenv("CERTDAX_ACME_SERVER_TOKEN"),
		DNSAddr:            env("CERTDAX_ACME_DNS_ADDR", ":53"),
		HTTPAddr:           env("CERTDAX_ACME_HTTP_ADDR", ":8053"),
		MetricsAddr:        env("CERTDAX_ACME_METRICS_ADDR", ":9090"),
		ResolverDomain:     env("CERTDAX_ACME_RESOLVER_DOMAIN", ""),
		AcmednsAuthZone:    strings.ToLower(strings.Trim(env("CERTDAX_ACMEDNS_AUTH_ZONE", ""), ". ")),
		InsecureSkipVerify: env("CERTDAX_TLS_INSECURE_SKIP_VERIFY", "0") == "1",
		HTTPClientTimeout:  5 * time.Second,
		// mTLS
		VaultAddr:  os.Getenv("CERTDAX_VAULT_ADDR"),
		RoleID:     os.Getenv("CERTDAX_VAULT_ROLE_ID"),
		WrapToken:  os.Getenv("CERTDAX_VAULT_WRAP_TOKEN"),
		SecretID:   os.Getenv("CERTDAX_VAULT_SECRET_ID"),
		PKIMount:   env("CERTDAX_VAULT_PKI_MOUNT", "pki_internal"),
		PKIRole:    env("CERTDAX_VAULT_PKI_ROLE", "acme-server"),
		PKICertCN:  env("CERTDAX_VAULT_PKI_CN", "acme-server.certdax.internal"),
		StateDir:   env("CERTDAX_ACME_STATE_DIR", "/var/lib/certdax-acme-server"),
		CertTTL:    certTTL,
		CAChainPEM: os.Getenv("CERTDAX_VAULT_CA_CHAIN_PEM"),
	}
	// CERTDAX_ACME_RESOLVER_IP is the resolver's own reachable address
	// (comma-separated allowed for v4+v6). When set, we synthesize A/AAAA
	// glue for ``ns.<zone>``, the in-zone NS hostname we hand out in SOA
	// and NS responses. Without it lego's pre-flight "resolve the
	// authoritative NS" step fails on networks where the LAN resolver
	// can't reach us by name.
	for _, raw := range strings.Split(env("CERTDAX_ACME_RESOLVER_IP", ""), ",") {
		raw = strings.TrimSpace(raw)
		if raw == "" {
			continue
		}
		if ip := net.ParseIP(raw); ip != nil {
			c.ResolverIPs = append(c.ResolverIPs, ip)
		}
	}
	allow, err := parseRecursionAllow(env("CERTDAX_DNS_RECURSION_ALLOW", ""))
	if err != nil {
		return nil, err
	}
	c.RecursionAllow = allow
	// Empty ServerToken is allowed: the resolver still starts and
	// answers /health so Compose / Helm probes stay green, but every
	// backend call is short-circuited and DNS lookups return NXDOMAIN
	// until the operator configures the shared token on both sides.
	return c, nil
}

func env(key, def string) string {
	if v, ok := os.LookupEnv(key); ok {
		return v
	}
	return def
}

// defaultRecursionAllow: loopback, private and carrier-grade NAT
// ranges. Docker keeps the real client address on published ports, and
// containers on the Compose network use private addresses.
const defaultRecursionAllow = "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,::1/128,fc00::/7"

// parseRecursionAllow reads CERTDAX_DNS_RECURSION_ALLOW: IPs or CIDRs
// separated by commas or spaces. Empty means the private defaults;
// "none" turns forwarding off for every client.
func parseRecursionAllow(raw string) ([]*net.IPNet, error) {
	raw = strings.TrimSpace(raw)
	if strings.EqualFold(raw, "none") {
		return nil, nil
	}
	if raw == "" {
		raw = defaultRecursionAllow
	}
	var nets []*net.IPNet
	for _, item := range strings.FieldsFunc(raw, func(r rune) bool { return r == ',' || r == ' ' || r == '\t' }) {
		if !strings.Contains(item, "/") {
			ip := net.ParseIP(item)
			if ip == nil {
				return nil, fmt.Errorf("CERTDAX_DNS_RECURSION_ALLOW: %q is not an IP or CIDR", item)
			}
			bits := 128
			if ip.To4() != nil {
				ip, bits = ip.To4(), 32
			}
			item = fmt.Sprintf("%s/%d", ip, bits)
		}
		_, n, err := net.ParseCIDR(item)
		if err != nil {
			return nil, fmt.Errorf("CERTDAX_DNS_RECURSION_ALLOW: %q is not an IP or CIDR", item)
		}
		nets = append(nets, n)
	}
	return nets, nil
}

// recursionAllowed reports whether queries from “addr“ may be
// forwarded. Behind a stream proxy every query arrives from the proxy,
// so its address decides for all clients behind it.
func (c *config) recursionAllowed(addr net.Addr) bool {
	var ip net.IP
	switch a := addr.(type) {
	case *net.UDPAddr:
		ip = a.IP
	case *net.TCPAddr:
		ip = a.IP
	default:
		if addr == nil {
			return false
		}
		host, _, err := net.SplitHostPort(addr.String())
		if err != nil {
			return false
		}
		ip = net.ParseIP(host)
	}
	if ip == nil {
		return false
	}
	if v4 := ip.To4(); v4 != nil {
		ip = v4
	}
	for _, n := range c.RecursionAllow {
		if n.Contains(ip) {
			return true
		}
	}
	return false
}

// ---------------------------------------------------------------------
// Backend client
// ---------------------------------------------------------------------

type backendClient struct {
	cfg  *config
	http *http.Client
	mt   *mtlsTransport // non-nil when mTLS is active; used by cert renewal
}

func newBackendClient(cfg *config) *backendClient {
	if cfg.mtlsEnabled() {
		// mTLS path: ensureCertificate() has already populated StateDir.
		tr, err := buildMTLSTransport(cfg.StateDir)
		if err != nil {
			// Should not happen — ensureCertificate() succeeded — but
			// be defensive and fall back to a plain transport.
			log.Printf("[WARN] mTLS: could not build transport: %v — falling back to plain TLS", err)
			tr = http.DefaultTransport.(*http.Transport).Clone()
		}
		mt := &mtlsTransport{tr: tr}
		return &backendClient{
			cfg:  cfg,
			http: &http.Client{Timeout: cfg.HTTPClientTimeout, Transport: mt},
			mt:   mt,
		}
	}
	// Legacy bearer-token path.
	tr := http.DefaultTransport.(*http.Transport).Clone()
	if cfg.InsecureSkipVerify {
		// Internal-only deployments often run with a self-signed backend
		// cert. Plain TLS-skip is acceptable on a trusted network; use
		// mTLS (Phase 2) when the threat model demands it.
		tr.TLSClientConfig = &tls.Config{InsecureSkipVerify: true} //nolint:gosec
	}
	return &backendClient{
		cfg:  cfg,
		http: &http.Client{Timeout: cfg.HTTPClientTimeout, Transport: tr},
	}
}

// addAuth attaches the server token as a Bearer header when set. With
// mTLS the client cert already authenticates the request; the header
// is still sent when a token is configured so mixed deployments and
// transition periods work without a flag day on the backend.
func (b *backendClient) addAuth(req *http.Request) {
	if b.cfg.ServerToken != "" {
		req.Header.Set("Authorization", "Bearer "+b.cfg.ServerToken)
	}
}

// LookupTXT calls GET /api/internal-acme/txt/{fqdn}.
// Returns the active TXT values for the FQDN (may be empty).
func (b *backendClient) LookupTXT(ctx context.Context, fqdn string) ([]string, error) {
	if !b.cfg.configured() {
		// Resolver running unconfigured — surface as "no records"
		// so DNS returns NXDOMAIN instead of SERVFAIL.
		return nil, nil
	}
	url := strings.TrimRight(b.cfg.BackendURL, "/") + "/api/internal-acme/txt/" + fqdn
	req, err := http.NewRequestWithContext(ctx, "GET", url, nil)
	if err != nil {
		return nil, err
	}
	b.addAuth(req)
	resp, err := b.http.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		body, _ := io.ReadAll(resp.Body)
		return nil, fmt.Errorf("backend returned %d: %s", resp.StatusCode, string(body))
	}
	var out struct {
		FQDN   string   `json:"fqdn"`
		Values []string `json:"values"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		return nil, err
	}
	return out.Values, nil
}

// ResolvedAnswer mirrors the backend's /api/internal-dns/resolve
// response shape.
type ResolvedAnswer struct {
	Name  string `json:"name"`
	Type  string `json:"type"`
	Value string `json:"value"`
	TTL   int    `json:"ttl"`
}

type resolveResponse struct {
	Name       string           `json:"name"`
	Type       string           `json:"type"`
	Answers    []ResolvedAnswer `json:"answers"`
	Forwarders []string         `json:"forwarders"`
}

// Resolve calls GET /api/internal-dns/resolve which returns the
// matching authoritative records (if any) for “name“ and “qtype“,
// alongside the operator-configured upstream forwarders. We fetch
// both in one call so a single backend round-trip drives both the
// answer and the fallback decision.
func (b *backendClient) Resolve(ctx context.Context, name, qtype string) (*resolveResponse, error) {
	if !b.cfg.configured() {
		return &resolveResponse{Name: name, Type: qtype}, nil
	}
	url := strings.TrimRight(b.cfg.BackendURL, "/") +
		"/api/internal-dns/resolve?name=" + name + "&type=" + qtype
	req, err := http.NewRequestWithContext(ctx, "GET", url, nil)
	if err != nil {
		return nil, err
	}
	b.addAuth(req)
	resp, err := b.http.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		body, _ := io.ReadAll(resp.Body)
		return nil, fmt.Errorf("backend returned %d: %s", resp.StatusCode, string(body))
	}
	var out resolveResponse
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ForwardUpdate proxies an acme-dns /update payload to the backend's
// /api/internal-acme/txt endpoint, preserving the EAB headers so the
// backend can verify the credential.
func (b *backendClient) ForwardUpdate(ctx context.Context, kid, hmacKey string, body []byte) (int, []byte, error) {
	url := strings.TrimRight(b.cfg.BackendURL, "/") + "/api/internal-acme/txt"
	req, err := http.NewRequestWithContext(ctx, "POST", url, strings.NewReader(string(body)))
	if err != nil {
		return 0, nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Api-User", kid)
	req.Header.Set("X-Api-Key", hmacKey)
	b.addAuth(req)
	resp, err := b.http.Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()
	respBody, _ := io.ReadAll(resp.Body)
	return resp.StatusCode, respBody, nil
}

// AcmednsUpdate forwards a UUID-mode /update payload to the backend
// (RFC 0003). The backend verifies the argon2id password and persists
// the TXT atomically; the resolver never touches password material.
func (b *backendClient) AcmednsUpdate(ctx context.Context, username, password, subdomain, txt string) (int, []byte, error) {
	if !b.cfg.configured() {
		return 0, nil, fmt.Errorf("resolver not configured (no server token or mTLS credentials)")
	}
	body, _ := json.Marshal(map[string]string{
		"username":  username,
		"password":  password,
		"subdomain": subdomain,
		"txt":       txt,
	})
	url := strings.TrimRight(b.cfg.BackendURL, "/") + "/api/internal-acme/acmedns/update"
	req, err := http.NewRequestWithContext(ctx, "POST", url, strings.NewReader(string(body)))
	if err != nil {
		return 0, nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	b.addAuth(req)
	resp, err := b.http.Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()
	respBody, _ := io.ReadAll(resp.Body)
	return resp.StatusCode, respBody, nil
}

// AcmednsLookupTXT calls GET /api/internal-acme/acmedns/txt/{uuid}
// to fetch the active TXT values the DNS handler should serve. A
// 404 is translated to (nil, nil) — caller renders NXDOMAIN.
func (b *backendClient) AcmednsLookupTXT(ctx context.Context, uuid string) ([]string, error) {
	if !b.cfg.configured() {
		return nil, nil
	}
	url := strings.TrimRight(b.cfg.BackendURL, "/") + "/api/internal-acme/acmedns/txt/" + uuid
	req, err := http.NewRequestWithContext(ctx, "GET", url, nil)
	if err != nil {
		return nil, err
	}
	b.addAuth(req)
	resp, err := b.http.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode == 404 {
		return nil, nil
	}
	if resp.StatusCode != 200 {
		body, _ := io.ReadAll(resp.Body)
		return nil, fmt.Errorf("backend returned %d: %s", resp.StatusCode, string(body))
	}
	var out struct {
		UUID   string   `json:"uuid"`
		Values []string `json:"values"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		return nil, err
	}
	return out.Values, nil
}

// ---------------------------------------------------------------------
// HTTP listener (acme-dns compatible)
// ---------------------------------------------------------------------

type httpHandler struct {
	cfg     *config
	backend *backendClient
}

func (h *httpHandler) update(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	kid := r.Header.Get("X-Api-User")
	key := r.Header.Get("X-Api-Key")
	if kid == "" || key == "" {
		http.Error(w, "missing X-Api-User / X-Api-Key", http.StatusUnauthorized)
		return
	}
	body, err := io.ReadAll(io.LimitReader(r.Body, 64*1024))
	if err != nil {
		http.Error(w, "bad body", http.StatusBadRequest)
		return
	}
	// Validate JSON shape (acme-dns format) before forwarding.
	var payload struct {
		Subdomain string `json:"subdomain"`
		Txt       string `json:"txt"`
	}
	if err := json.Unmarshal(body, &payload); err != nil ||
		payload.Subdomain == "" || payload.Txt == "" {
		http.Error(w, "expected {subdomain, txt}", http.StatusBadRequest)
		return
	}
	// Joohoi-mode (RFC 0003) vs EAB-mode (RFC 0002) discriminator.
	//
	// We dispatch on the ``subdomain`` field of the lego payload, not
	// on the X-Api-User header: joohoi-style usernames are random
	// 32-char hex (no UUID shape), so checking the header would
	// mis-route every joohoi /update into the EAB path. Joohoi
	// payloads set ``subdomain`` to the account UUID; EAB payloads
	// set it to the FQDN. UUID shape is a reliable signal because
	// FQDNs contain dots and joohoi UUIDs do not.
	if isUUID(payload.Subdomain) {
		ctx := r.Context()
		status, respBody, err := h.backend.AcmednsUpdate(ctx, kid, key, payload.Subdomain, payload.Txt)
		if err != nil {
			log.Printf("acmedns update: %v", err)
			http.Error(w, "backend unreachable", http.StatusBadGateway)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(status)
		w.Write(respBody)
		return
	}
	status, respBody, err := h.backend.ForwardUpdate(r.Context(), kid, key, body)
	if err != nil {
		log.Printf("forward /update: %v", err)
		http.Error(w, "backend unreachable", http.StatusBadGateway)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	w.Write(respBody)
}

// isUUID returns true for canonical 8-4-4-4-12 lowercase/uppercase
// hex UUIDs. Used to discriminate joohoi-mode credentials from
// EAB-mode KIDs in the /update path without parsing imports.
func isUUID(s string) bool {
	if len(s) != 36 {
		return false
	}
	for i, c := range s {
		switch i {
		case 8, 13, 18, 23:
			if c != '-' {
				return false
			}
		default:
			if !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')) {
				return false
			}
		}
	}
	return true
}

func (h *httpHandler) health(w http.ResponseWriter, _ *http.Request) {
	w.WriteHeader(http.StatusOK)
	w.Write([]byte(`{"status":"ok"}`))
}

func (h *httpHandler) register() *http.ServeMux {
	mux := http.NewServeMux()
	mux.HandleFunc("/update", h.update)
	// acme-dns also exposes /register; we don't need it (registration
	// happens via the EAB workflow in the dashboard) but a 200 keeps
	// any tooling that probes it happy without leaking implementation.
	mux.HandleFunc("/register", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusGone)
		w.Write([]byte(`{"error":"registration is handled by the CertDax dashboard"}`))
	})
	mux.HandleFunc("/health", h.health)
	mux.HandleFunc("/", func(w http.ResponseWriter, _ *http.Request) {
		http.Error(w, "not found", http.StatusNotFound)
	})
	return mux
}

// ---------------------------------------------------------------------
// DNS handler
// ---------------------------------------------------------------------

type dnsHandler struct {
	cfg     *config
	backend *backendClient

	// Tiny in-process TTL cache so repeated polls from the validator
	// don't flood the backend. 5 s is well under the TXT TTL and
	// imperceptible to lego.
	mu    sync.Mutex
	cache map[string]cacheEntry

	// Resolver cache for authoritative A/AAAA/CNAME/TXT lookups
	// (anything beyond the legacy _acme-challenge TXT path). Keyed
	// by "name|qtype". 30 s TTL — short enough that operator edits
	// in the dashboard show up quickly.
	zmu    sync.Mutex
	zcache map[string]zoneCacheEntry
}

// maxCacheEntries bounds both caches. Every queried name gets an
// entry, so without a bound a flood of random names would grow memory
// without limit.
const maxCacheEntries = 10000

// pruneCache drops expired entries once a cache is full, and empties it
// if everything is still fresh. Callers hold the cache's lock.
func pruneCache[V any](m map[string]V, expires func(V) time.Time) {
	if len(m) < maxCacheEntries {
		return
	}
	now := time.Now()
	for k, v := range m {
		if !now.Before(expires(v)) {
			delete(m, k)
		}
	}
	if len(m) >= maxCacheEntries {
		clear(m)
	}
}

type cacheEntry struct {
	values  []string
	expires time.Time
}

type zoneCacheEntry struct {
	resp    *resolveResponse
	expires time.Time
}

func newDNSHandler(cfg *config, b *backendClient) *dnsHandler {
	return &dnsHandler{
		cfg:     cfg,
		backend: b,
		cache:   map[string]cacheEntry{},
		zcache:  map[string]zoneCacheEntry{},
	}
}

// resolveZone returns the authoritative answer set + forwarder list
// for “name“ / “qtype“ from the backend, with a 30 s in-process
// cache. Falls open on error so the caller can choose the next step
// (forwarder fallback / NXDOMAIN).
func (h *dnsHandler) resolveZone(ctx context.Context, name, qtype string) (*resolveResponse, error) {
	key := strings.ToLower(strings.TrimSuffix(name, ".")) + "|" + qtype
	h.zmu.Lock()
	if e, ok := h.zcache[key]; ok && time.Now().Before(e.expires) {
		v := e.resp
		h.zmu.Unlock()
		return v, nil
	}
	h.zmu.Unlock()

	resp, err := h.backend.Resolve(ctx, strings.TrimSuffix(name, "."), qtype)
	if err != nil {
		return nil, err
	}
	h.zmu.Lock()
	pruneCache(h.zcache, func(e zoneCacheEntry) time.Time { return e.expires })
	h.zcache[key] = zoneCacheEntry{resp: resp, expires: time.Now().Add(30 * time.Second)}
	h.zmu.Unlock()
	return resp, nil
}

// forwardQuery sends “q“ to the configured upstream resolvers in
// order, returning the first response received. Each forwarder gets
// a 2 s budget; failures fall through to the next slot. Empty list
// → returns nil so the caller renders NXDOMAIN.
func (h *dnsHandler) forwardQuery(forwarders []string, q dns.Question) *dns.Msg {
	if len(forwarders) == 0 {
		return nil
	}
	c := &dns.Client{Net: "udp", Timeout: 2 * time.Second}
	m := new(dns.Msg)
	m.SetQuestion(q.Name, q.Qtype)
	m.RecursionDesired = true
	for _, fw := range forwarders {
		addr := fw
		if !strings.Contains(addr, ":") {
			addr = addr + ":53"
		}
		in, _, err := c.Exchange(m, addr)
		if err != nil {
			log.Printf("forwarder %s failed for %s: %v", fw, q.Name, err)
			continue
		}
		return in
	}
	return nil
}

func (h *dnsHandler) lookup(ctx context.Context, name string) ([]string, error) {
	key := strings.ToLower(strings.TrimSuffix(name, "."))
	h.mu.Lock()
	if e, ok := h.cache[key]; ok && time.Now().Before(e.expires) {
		v := e.values
		h.mu.Unlock()
		return v, nil
	}
	h.mu.Unlock()

	values, err := h.backend.LookupTXT(ctx, key)
	if err != nil {
		return nil, err
	}
	h.mu.Lock()
	pruneCache(h.cache, func(e cacheEntry) time.Time { return e.expires })
	h.cache[key] = cacheEntry{values: values, expires: time.Now().Add(5 * time.Second)}
	h.mu.Unlock()
	return values, nil
}

// ServeDNS answers exactly one zone of records: TXT for any name
// matching `_acme-challenge.*`. Everything else returns NXDOMAIN.
// SOA/NS for the configured ResolverDomain are answered locally so
// pre-flight checks succeed.
func (h *dnsHandler) ServeDNS(w dns.ResponseWriter, r *dns.Msg) {
	m := new(dns.Msg)
	m.SetReply(r)
	m.Authoritative = true
	m.RecursionAvailable = false

	if len(r.Question) == 0 {
		w.WriteMsg(m)
		return
	}
	q := r.Question[0]
	name := strings.ToLower(q.Name)

	// ANY answers are large, which makes them the favourite query for
	// DNS amplification. Nothing CertDax serves needs them (RFC 8482).
	if q.Qtype == dns.TypeANY {
		m.Rcode = dns.RcodeNotImplemented
		w.WriteMsg(m)
		return
	}
	// Only trusted networks may use the forwarders; see RecursionAllow.
	mayForward := h.cfg.recursionAllowed(w.RemoteAddr())

	// ----- joohoi-mode auth-zone (RFC 0003) -----
	// When CERTDAX_ACMEDNS_AUTH_ZONE is set, we are authoritative for
	// the entire zone. A TXT query for `<uuid>.<auth-zone>` resolves
	// to the account's current TXT slots; SOA/NS for the apex are
	// served locally so resolvers can reach us.
	if zone := h.cfg.AcmednsAuthZone; zone != "" {
		fz := dns.Fqdn(zone)
		if name == fz || strings.HasSuffix(name, "."+fz) {
			h.serveAuthZone(w, m, r, q, name, fz)
			return
		}
	}

	switch q.Qtype {
	case dns.TypeSOA:
		// Try the backend first so any zone the operator added in the
		// dashboard (e.g. example.home) gets an authoritative SOA. The
		// hard-coded ResolverDomain branch below is a fallback for the
		// resolver's own apex, which doesn't live in the zones table.
		ctx, cancel := context.WithTimeout(context.Background(), 1500*time.Millisecond)
		defer cancel()
		if resp, err := h.resolveZone(ctx, name, "SOA"); err == nil && len(resp.Answers) > 0 {
			apex := dns.Fqdn(resp.Answers[0].Value)
			// Always hand out an in-zone NS hostname so a single
			// query path (the same resolver) can produce both the SOA
			// and the A glue for the NS — lego's pre-flight resolves
			// the NS via its own configured DNS, which won't know
			// CERTDAX_ACME_RESOLVER_DOMAIN if that's an org-private name.
			ns := "ns." + apex
			soa := &dns.SOA{
				Hdr:     dns.RR_Header{Name: apex, Rrtype: dns.TypeSOA, Class: dns.ClassINET, Ttl: 60},
				Ns:      ns,
				Mbox:    "hostmaster." + apex,
				Serial:  uint32(time.Now().Unix()),
				Refresh: 3600, Retry: 600, Expire: 86400, Minttl: 60,
			}
			m.Answer = append(m.Answer, soa)
			w.WriteMsg(m)
			return
		}
		if h.cfg.ResolverDomain != "" && strings.HasSuffix(name, dns.Fqdn(h.cfg.ResolverDomain)) {
			soa := &dns.SOA{
				Hdr:     dns.RR_Header{Name: q.Name, Rrtype: dns.TypeSOA, Class: dns.ClassINET, Ttl: 60},
				Ns:      dns.Fqdn(h.cfg.ResolverDomain),
				Mbox:    "hostmaster." + dns.Fqdn(h.cfg.ResolverDomain),
				Serial:  uint32(time.Now().Unix()),
				Refresh: 3600, Retry: 600, Expire: 86400, Minttl: 60,
			}
			m.Answer = append(m.Answer, soa)
			w.WriteMsg(m)
			return
		}
	case dns.TypeNS:
		ctx, cancel := context.WithTimeout(context.Background(), 1500*time.Millisecond)
		defer cancel()
		if resp, err := h.resolveZone(ctx, name, "NS"); err == nil && len(resp.Answers) > 0 {
			apex := dns.Fqdn(resp.Answers[0].Value)
			target := "ns." + apex
			ns := &dns.NS{
				Hdr: dns.RR_Header{Name: apex, Rrtype: dns.TypeNS, Class: dns.ClassINET, Ttl: 60},
				Ns:  target,
			}
			m.Answer = append(m.Answer, ns)
			w.WriteMsg(m)
			return
		}
		if h.cfg.ResolverDomain != "" && strings.HasSuffix(name, dns.Fqdn(h.cfg.ResolverDomain)) {
			ns := &dns.NS{
				Hdr: dns.RR_Header{Name: q.Name, Rrtype: dns.TypeNS, Class: dns.ClassINET, Ttl: 60},
				Ns:  dns.Fqdn(h.cfg.ResolverDomain),
			}
			m.Answer = append(m.Answer, ns)
			w.WriteMsg(m)
			return
		}
	case dns.TypeTXT:
		if strings.HasPrefix(name, "_acme-challenge.") {
			ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
			defer cancel()
			values, err := h.lookup(ctx, name)
			if err != nil {
				log.Printf("backend lookup failed for %s: %v", name, err)
				m.Rcode = dns.RcodeServerFailure
				w.WriteMsg(m)
				return
			}
			if len(values) == 0 {
				m.Rcode = dns.RcodeNameError
				w.WriteMsg(m)
				return
			}
			for _, v := range values {
				rr := &dns.TXT{
					Hdr: dns.RR_Header{Name: q.Name, Rrtype: dns.TypeTXT, Class: dns.ClassINET, Ttl: 30},
					Txt: []string{v},
				}
				m.Answer = append(m.Answer, rr)
			}
			w.WriteMsg(m)
			return
		}
		// Non-acme TXT falls through to the authoritative-zone path.
		fallthrough
	case dns.TypeA, dns.TypeAAAA, dns.TypeCNAME:
		qtype := dns.TypeToString[q.Qtype]
		// Synthetic glue: A/AAAA for ``ns.<zone>`` returns the
		// resolver's own configured IP(s) so lego (or any other
		// recursor) can reach us when following the NS we just
		// handed out in SOA/NS responses.
		if (q.Qtype == dns.TypeA || q.Qtype == dns.TypeAAAA) && len(h.cfg.ResolverIPs) > 0 && strings.HasPrefix(name, "ns.") {
			zoneName := strings.TrimPrefix(name, "ns.")
			ctx, cancel := context.WithTimeout(context.Background(), 1500*time.Millisecond)
			defer cancel()
			if resp, err := h.resolveZone(ctx, zoneName, "SOA"); err == nil && len(resp.Answers) > 0 {
				for _, ip := range h.cfg.ResolverIPs {
					if q.Qtype == dns.TypeA && ip.To4() != nil {
						m.Answer = append(m.Answer, &dns.A{
							Hdr: dns.RR_Header{Name: q.Name, Rrtype: dns.TypeA, Class: dns.ClassINET, Ttl: 60},
							A:   ip.To4(),
						})
					} else if q.Qtype == dns.TypeAAAA && ip.To4() == nil {
						m.Answer = append(m.Answer, &dns.AAAA{
							Hdr:  dns.RR_Header{Name: q.Name, Rrtype: dns.TypeAAAA, Class: dns.ClassINET, Ttl: 60},
							AAAA: ip,
						})
					}
				}
				if len(m.Answer) > 0 {
					w.WriteMsg(m)
					return
				}
			}
		}
		ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		defer cancel()
		resp, err := h.resolveZone(ctx, name, qtype)
		if err != nil {
			log.Printf("backend resolve failed for %s/%s: %v", name, qtype, err)
			// Don't SERVFAIL — try the forwarders so a backend
			// hiccup doesn't take the LAN's DNS down with it.
			resp = &resolveResponse{}
		}
		if len(resp.Answers) > 0 {
			m.Authoritative = true
			for _, a := range resp.Answers {
				rr := buildRR(q.Name, a)
				if rr != nil {
					m.Answer = append(m.Answer, rr)
				}
			}
			w.WriteMsg(m)
			return
		}
		// No authoritative answer — try forwarders if configured,
		// otherwise NXDOMAIN. Forwarded responses are NOT
		// authoritative, so clear the AA bit before relaying. Clients
		// outside RecursionAllow get REFUSED instead of a forward.
		if len(resp.Forwarders) > 0 && !mayForward {
			refuse(w, m)
			return
		}
		if fwResp := h.forwardQuery(resp.Forwarders, q); fwResp != nil {
			fwResp.Id = r.Id
			fwResp.Authoritative = false
			fwResp.RecursionAvailable = true
			w.WriteMsg(fwResp)
			return
		}
		m.Rcode = dns.RcodeNameError
		w.WriteMsg(m)
		return
	}

	// Fall-through: unsupported qtype. If forwarders are configured
	// we proxy the query so MX / SRV / PTR / etc. still work for
	// LAN clients pointing at us as their primary resolver. Nobody
	// else gets these forwarded.
	if !mayForward {
		refuse(w, m)
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), 1500*time.Millisecond)
	defer cancel()
	if resp, err := h.resolveZone(ctx, name, "A"); err == nil && len(resp.Forwarders) > 0 {
		if fwResp := h.forwardQuery(resp.Forwarders, q); fwResp != nil {
			fwResp.Id = r.Id
			fwResp.Authoritative = false
			fwResp.RecursionAvailable = true
			w.WriteMsg(fwResp)
			return
		}
	}
	m.Rcode = dns.RcodeNameError
	w.WriteMsg(m)
}

// refuse answers REFUSED: the name is not ours and this client may not
// use the forwarders.
func refuse(w dns.ResponseWriter, m *dns.Msg) {
	m.Authoritative = false
	m.Rcode = dns.RcodeRefused
	w.WriteMsg(m)
}

// serveAuthZone answers queries inside the joohoi auth-zone (RFC 0003).
//
// Layout:
//
//	<auth-zone>            SOA, NS, optional A/AAAA glue
//	ns.<auth-zone>         A/AAAA → CERTDAX_ACME_RESOLVER_IP
//	<uuid>.<auth-zone>     TXT    → backend lookup by uuid
//
// Anything else inside the zone returns NXDOMAIN; we never forward
// queries from inside our own zone.
func (h *dnsHandler) serveAuthZone(w dns.ResponseWriter, m *dns.Msg, _ *dns.Msg, q dns.Question, name, fz string) {
	apex := strings.TrimSuffix(fz, ".")
	nsName := "ns." + fz

	switch q.Qtype {
	case dns.TypeSOA:
		if name == fz {
			m.Answer = append(m.Answer, &dns.SOA{
				Hdr:     dns.RR_Header{Name: fz, Rrtype: dns.TypeSOA, Class: dns.ClassINET, Ttl: 60},
				Ns:      nsName,
				Mbox:    "hostmaster." + fz,
				Serial:  uint32(time.Now().Unix()),
				Refresh: 3600, Retry: 600, Expire: 86400, Minttl: 60,
			})
			w.WriteMsg(m)
			return
		}
	case dns.TypeNS:
		if name == fz {
			m.Answer = append(m.Answer, &dns.NS{
				Hdr: dns.RR_Header{Name: fz, Rrtype: dns.TypeNS, Class: dns.ClassINET, Ttl: 60},
				Ns:  nsName,
			})
			w.WriteMsg(m)
			return
		}
	case dns.TypeA, dns.TypeAAAA:
		if name == nsName && len(h.cfg.ResolverIPs) > 0 {
			for _, ip := range h.cfg.ResolverIPs {
				if q.Qtype == dns.TypeA && ip.To4() != nil {
					m.Answer = append(m.Answer, &dns.A{
						Hdr: dns.RR_Header{Name: q.Name, Rrtype: dns.TypeA, Class: dns.ClassINET, Ttl: 60},
						A:   ip.To4(),
					})
				} else if q.Qtype == dns.TypeAAAA && ip.To4() == nil {
					m.Answer = append(m.Answer, &dns.AAAA{
						Hdr:  dns.RR_Header{Name: q.Name, Rrtype: dns.TypeAAAA, Class: dns.ClassINET, Ttl: 60},
						AAAA: ip,
					})
				}
			}
			w.WriteMsg(m)
			return
		}
	case dns.TypeTXT:
		// Strip the trailing zone (with separating dot) to recover
		// the host label, which must be a UUID.
		host := strings.TrimSuffix(strings.TrimSuffix(name, fz), ".")
		if host != "" && isUUID(host) {
			ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
			defer cancel()
			values, err := h.backend.AcmednsLookupTXT(ctx, host)
			if err != nil {
				log.Printf("acmedns lookup %s: %v", host, err)
				m.Rcode = dns.RcodeServerFailure
				w.WriteMsg(m)
				return
			}
			if len(values) == 0 {
				// NOERROR/NODATA — record exists conceptually but has
				// no current value. NXDOMAIN would also work for lego
				// but NODATA is more accurate.
				m.Ns = append(m.Ns, &dns.SOA{
					Hdr:     dns.RR_Header{Name: fz, Rrtype: dns.TypeSOA, Class: dns.ClassINET, Ttl: 30},
					Ns:      nsName,
					Mbox:    "hostmaster." + fz,
					Serial:  uint32(time.Now().Unix()),
					Refresh: 3600, Retry: 600, Expire: 86400, Minttl: 30,
				})
				w.WriteMsg(m)
				return
			}
			for _, v := range values {
				m.Answer = append(m.Answer, &dns.TXT{
					Hdr: dns.RR_Header{Name: q.Name, Rrtype: dns.TypeTXT, Class: dns.ClassINET, Ttl: 30},
					Txt: []string{v},
				})
			}
			w.WriteMsg(m)
			return
		}
	}

	// Anything else under our zone is NXDOMAIN with an authoritative
	// SOA in the authority section so resolvers cache the negative.
	m.Rcode = dns.RcodeNameError
	m.Ns = append(m.Ns, &dns.SOA{
		Hdr:     dns.RR_Header{Name: fz, Rrtype: dns.TypeSOA, Class: dns.ClassINET, Ttl: 30},
		Ns:      nsName,
		Mbox:    "hostmaster." + fz,
		Serial:  uint32(time.Now().Unix()),
		Refresh: 3600, Retry: 600, Expire: 86400, Minttl: 30,
	})
	_ = apex
	w.WriteMsg(m)
}

// buildRR converts a backend ResolvedAnswer into a miekg/dns RR.
// Returns nil for malformed answers; the caller drops them silently
// rather than failing the whole response.
func buildRR(qname string, a ResolvedAnswer) dns.RR {
	hdr := dns.RR_Header{
		Name:  qname,
		Class: dns.ClassINET,
		Ttl:   uint32(a.TTL),
	}
	switch strings.ToUpper(a.Type) {
	case "A":
		ip := net.ParseIP(a.Value)
		if ip == nil || ip.To4() == nil {
			return nil
		}
		hdr.Rrtype = dns.TypeA
		return &dns.A{Hdr: hdr, A: ip.To4()}
	case "AAAA":
		ip := net.ParseIP(a.Value)
		if ip == nil || ip.To4() != nil {
			return nil
		}
		hdr.Rrtype = dns.TypeAAAA
		return &dns.AAAA{Hdr: hdr, AAAA: ip}
	case "CNAME":
		hdr.Rrtype = dns.TypeCNAME
		return &dns.CNAME{Hdr: hdr, Target: dns.Fqdn(a.Value)}
	case "TXT":
		hdr.Rrtype = dns.TypeTXT
		return &dns.TXT{Hdr: hdr, Txt: []string{a.Value}}
	}
	return nil
}

// ---------------------------------------------------------------------
// main
// ---------------------------------------------------------------------

func main() {
	log.SetFlags(log.LstdFlags | log.Lmicroseconds | log.LUTC)

	cfg, err := loadConfig()
	if err != nil {
		log.Fatalf("config: %v", err)
	}
	log.Printf("certdax-acme-server starting: dns=%s http=%s backend=%s domain=%s acmedns_zone=%s mtls=%v",
		cfg.DNSAddr, cfg.HTTPAddr, cfg.BackendURL, cfg.ResolverDomain, cfg.AcmednsAuthZone, cfg.mtlsEnabled())

	// Phase 2 mTLS: enrol against OpenBao and obtain a client cert before
	// building the backend client so the transport has a cert from the start.
	if cfg.mtlsEnabled() {
		if err := ensureCertificate(cfg); err != nil {
			log.Fatalf("mTLS: initial enrolment failed: %v", err)
		}
	}

	backend := newBackendClient(cfg)

	// Start the cert renewal goroutine (checks every hour; renews when
	// cert is past 50% lifetime). No-op when mTLS is not configured.
	if cfg.mtlsEnabled() && backend.mt != nil {
		startCertRenewal(cfg, backend.mt, 1*time.Hour)
	}

	// HTTP (acme-dns compatible)
	httpH := &httpHandler{cfg: cfg, backend: backend}
	httpServer := &http.Server{
		Addr:              cfg.HTTPAddr,
		Handler:           httpH.register(),
		ReadHeaderTimeout: 5 * time.Second,
	}
	go func() {
		if err := httpServer.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatalf("http: %v", err)
		}
	}()

	// Metrics + healthz (:9090 by default, RFC 0002 §4.1)
	// Serves /healthz for liveness probes and /metrics as a stub for
	// future Prometheus instrumentation. Disabled when MetricsAddr is
	// empty.
	if cfg.MetricsAddr != "" {
		metricsMux := http.NewServeMux()
		metricsMux.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) {
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(http.StatusOK)
			w.Write([]byte(`{"status":"ok"}`))
		})
		metricsMux.HandleFunc("/metrics", func(w http.ResponseWriter, _ *http.Request) {
			// Prometheus text format stub — no instrumentation yet.
			w.Header().Set("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
			w.WriteHeader(http.StatusOK)
		})
		metricsServer := &http.Server{
			Addr:              cfg.MetricsAddr,
			Handler:           metricsMux,
			ReadHeaderTimeout: 5 * time.Second,
		}
		go func() {
			if err := metricsServer.ListenAndServe(); err != nil && err != http.ErrServerClosed {
				log.Printf("metrics: %v", err)
			}
		}()
	}

	// DNS UDP + TCP
	dnsH := newDNSHandler(cfg, backend)
	dns.HandleFunc(".", dnsH.ServeDNS)

	udp := &dns.Server{Addr: cfg.DNSAddr, Net: "udp", Handler: dns.DefaultServeMux}
	tcp := &dns.Server{Addr: cfg.DNSAddr, Net: "tcp", Handler: dns.DefaultServeMux}

	errCh := make(chan error, 2)
	go func() { errCh <- udp.ListenAndServe() }()
	go func() { errCh <- tcp.ListenAndServe() }()

	// Probe that the backend is reachable. Non-fatal — the resolver
	// can still serve cached entries — but we log a clear message so
	// operators see misconfiguration immediately. We retry with
	// backoff to avoid false alarms during normal Compose startup
	// ordering, where the backend may not have bound :8000 yet by the
	// time we boot.
	go func() {
		delays := []time.Duration{
			0,
			2 * time.Second,
			5 * time.Second,
			10 * time.Second,
			20 * time.Second,
		}
		var lastErr error
		for i, d := range delays {
			if d > 0 {
				time.Sleep(d)
			}
			ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
			_, err := backend.LookupTXT(ctx, "_acme-challenge.startup-probe.invalid")
			cancel()
			if err == nil || isHTTPStatusError(err) {
				// 404/empty is fine; we only flag transport errors.
				if i > 0 {
					log.Printf("backend probe ok after %d retries", i)
				}
				return
			}
			lastErr = err
		}
		log.Printf("WARN: backend probe failed after retries: %v", lastErr)
	}()

	if err := <-errCh; err != nil {
		log.Fatalf("dns: %v", err)
	}
	_ = net.IPv4zero
}

func isHTTPStatusError(err error) bool {
	return strings.Contains(err.Error(), "backend returned ")
}
