package main

// First-time and ongoing enrolment against Vault.
//
// Boot-time decision tree:
//
//   1. If <state>/cert.pem exists and is not yet at 50% lifetime, use
//      it as-is. Skip Vault entirely.
//   2. Otherwise we need a fresh certificate. Acquire a Vault token:
//      - Prefer the cached <state>/vault_token if it still works
//        (renew-self succeeds).
//      - Else perform an AppRole login. If config.WrapToken is set
//        we first unwrap it to obtain the secret_id; otherwise we use
//        config.SecretID (set only by tests).
//   3. Use the Vault token to issue a new mTLS client cert from the
//      configured PKI role. Persist cert + key + token to disk.
//   4. After a successful first-time enrolment, scrub the wrap_token
//      from the on-disk config so a subsequent restart does not try to
//      unwrap it again (it is single-use anyway, but failing loud on
//      the second boot would mask the real cause).

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// ensureCertificate makes sure <state>/cert.pem and <state>/cert.key
// hold a valid, fresh mTLS client cert. Returns the path to the cert
// and key files for the caller to load into a tls.Config.
func ensureCertificate(cfg *Config) error {
	if err := ensureStateDir(cfg.StateDir); err != nil {
		return err
	}

	// Step 1: do we already have a usable cert on disk?
	if cert, _, _, err := loadCert(cfg.StateDir); err == nil {
		if !certExpiringSoon(cert, time.Now()) {
			log.Printf("[INFO] Using existing mTLS cert (CN=%s, expires %s)", cert.Subject.CommonName, cert.NotAfter.Format(time.RFC3339))
			return nil
		}
		log.Printf("[INFO] Existing mTLS cert is past 50%% lifetime; renewing")
	}

	// Step 2: get a Vault token.
	caPEM, _ := readStateFile(cfg.StateDir, stateCAPEM)
	if len(caPEM) == 0 && cfg.CAChainPEM != "" {
		// First boot: the installer wrote the CA chain into the config
		// rather than the state dir. Persist it now so future boots
		// don't depend on the config file containing it.
		if err := writeStateFile(cfg.StateDir, stateCAPEM, []byte(cfg.CAChainPEM), 0644); err != nil {
			return fmt.Errorf("persist ca chain: %w", err)
		}
		caPEM = []byte(cfg.CAChainPEM)
	}

	vc := newVaultClient(cfg.VaultAddr, vaultTrustPEM(caPEM, cfg))
	token, err := acquireVaultToken(cfg, vc)
	if err != nil {
		return err
	}

	// Step 3: issue the client cert.
	log.Printf("[INFO] Requesting new mTLS client cert from Vault (CN=%s)", cfg.CommonName)
	issued, err := vc.IssueCert(token, cfg.PKIMount, cfg.PKIRole, cfg.CommonName, cfg.CertTTL)
	if err != nil {
		return fmt.Errorf("issue client cert: %w", err)
	}

	if err := writeStateFile(cfg.StateDir, stateCertPEM, []byte(issued.CertPEM), 0644); err != nil {
		return fmt.Errorf("write cert.pem: %w", err)
	}
	if err := writeStateFile(cfg.StateDir, stateCertKey, []byte(issued.KeyPEM), 0600); err != nil {
		return fmt.Errorf("write cert.key: %w", err)
	}
	if err := writeStateFile(cfg.StateDir, stateCertSerial, []byte(issued.Serial), 0644); err != nil {
		return fmt.Errorf("write cert.serial: %w", err)
	}
	if err := writeStateFile(cfg.StateDir, stateVaultToken, []byte(token), 0600); err != nil {
		return fmt.Errorf("write vault_token: %w", err)
	}
	// Refresh the local CA bundle from the chain Vault returned with this
	// issuance. Without this, a rotation of the internal Root/Intermediate
	// CA would leave us with a stale ca.pem and break TLS to the backend
	// (whose server cert is signed by the new chain) until the agent is
	// manually re-enrolled. ca_chain may be empty for a root-only PKI; in
	// that case fall back to issuing_ca so we still always have something.
	chain := strings.TrimSpace(issued.CAChainPEM)
	if chain == "" {
		chain = strings.TrimSpace(issued.IssuingCA)
	}
	if chain != "" {
		if err := writeStateFile(cfg.StateDir, stateCAPEM, []byte(chain), 0644); err != nil {
			// Don't abort the renewal — the existing ca.pem may still be
			// valid. Just warn so operators see chain refresh is failing.
			log.Printf("[WARN] could not refresh ca.pem from issuance: %v", err)
		}
	}
	log.Printf("[INFO] mTLS cert issued (serial=%s)", issued.Serial)

	// Step 4: clear the wrap_token from the on-disk config. Best-effort:
	// failure to rewrite the config does not break the agent.
	if cfg.WrapToken != "" {
		clearWrapTokenFromConfig(cfg.configPath)
		cfg.WrapToken = ""
	}
	return nil
}

func acquireVaultToken(cfg *Config, vc *vaultClient) (string, error) {
	// Try the cached token first.
	if cached, err := readStateFile(cfg.StateDir, stateVaultToken); err == nil && len(cached) > 0 {
		token := strings.TrimSpace(string(cached))
		if _, err := vc.RenewToken(token); err == nil {
			token = ensurePeriodicToken(cfg, vc, token)
			log.Printf("[INFO] Reused cached Vault token")
			return token, nil
		}
		log.Printf("[INFO] Cached Vault token rejected; attempting mTLS-authenticated recovery")
		// The cert+key in the state dir are still our identity; if
		// they're valid the backend will mint a fresh AppRole +
		// wrap_token for us. This closes the gap where a long
		// offline period exhausted the token's max_ttl but left the
		// mTLS cert intact (cert TTL <= 24h, same as token max_ttl).
		if token, err := recoverVaultTokenViaMTLS(cfg, vc); err == nil {
			return token, nil
		} else {
			log.Printf("[INFO] mTLS token recovery failed (%v); falling back to AppRole login", err)
		}
	}

	// Need to obtain a secret_id.
	secretID := cfg.SecretID
	if secretID == "" {
		if cfg.WrapToken == "" {
			return "", errors.New("no cached vault token, no wrap_token in config, and no secret_id supplied — agent must be re-enrolled")
		}
		log.Printf("[INFO] Unwrapping operator-supplied wrap token")
		s, err := vc.Unwrap(cfg.WrapToken)
		if err != nil {
			return "", fmt.Errorf("unwrap wrap_token: %w", err)
		}
		secretID = s
	}

	if cfg.RoleID == "" {
		return "", errors.New("config.role_id is empty — cannot perform AppRole login")
	}
	log.Printf("[INFO] Performing AppRole login")
	token, ttl, err := vc.AppRoleLogin(cfg.RoleID, secretID)
	if err != nil {
		return "", fmt.Errorf("approle login: %w", err)
	}
	log.Printf("[INFO] Vault AppRole login OK (token TTL %s)", ttl)
	if err := writeStateFile(cfg.StateDir, stateVaultToken, []byte(token), 0600); err != nil {
		log.Printf("[WARN] Could not persist vault token: %v", err)
	}
	return token, nil
}

// ensurePeriodicToken proactively migrates a legacy max_ttl-bound token
// to a periodic token by triggering the mTLS recover-token flow.
// This avoids the eventual renew-self 403 once max_ttl is exhausted.
func ensurePeriodicToken(cfg *Config, vc *vaultClient, token string) string {
	ttl, period, err := vc.LookupTokenSelf(token)
	if err != nil {
		log.Printf("[WARN] Vault token lookup-self failed: %v", err)
		return token
	}
	if period > 0 {
		return token
	}
	log.Printf("[INFO] Detected legacy non-periodic Vault token (ttl=%s); rotating via mTLS recovery", ttl)
	newToken, err := recoverVaultTokenViaMTLS(cfg, vc)
	if err != nil {
		log.Printf("[WARN] Could not rotate legacy Vault token (%v); keeping current token", err)
		return token
	}
	return newToken
}

// recoverVaultTokenViaMTLS asks the backend for a fresh AppRole +
// wrapped secret_id, using the agent's existing mTLS client cert as
// proof of identity. The backend's “/api/agent/recover-token“
// endpoint mints a new AppRole and returns the wrap_token; we unwrap
// it locally and perform a fresh AppRole login to obtain a usable
// Vault token.
//
// This is the recovery path for agents whose Vault token has been
// revoked or hit its “max_ttl“ while the host was offline. As long
// as the mTLS cert is still valid (up to 24h after issuance) the
// agent can heal itself without operator intervention. Once the cert
// also expires, full re-enrolment via a fresh wrap-token bundle is
// the only path back online.
func recoverVaultTokenViaMTLS(cfg *Config, vc *vaultClient) (string, error) {
	hc, err := buildHTTPClient(cfg.StateDir)
	if err != nil {
		return "", fmt.Errorf("build mtls client: %w", err)
	}
	url := strings.TrimRight(cfg.BackendURL, "/") + "/api/agent/recover-token"
	req, err := http.NewRequest("POST", url, bytes.NewReader([]byte("{}")))
	if err != nil {
		return "", err
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := hc.Do(req)
	if err != nil {
		return "", fmt.Errorf("recover-token request: %w", err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	if resp.StatusCode >= 400 {
		return "", fmt.Errorf("recover-token HTTP %d: %s", resp.StatusCode, strings.TrimSpace(string(body)))
	}
	var out struct {
		RoleID    string `json:"role_id"`
		WrapToken string `json:"wrap_token"`
	}
	if err := json.Unmarshal(body, &out); err != nil {
		return "", fmt.Errorf("decode recover-token response: %w", err)
	}
	if out.WrapToken == "" || out.RoleID == "" {
		return "", errors.New("recover-token response missing role_id or wrap_token")
	}
	secretID, err := vc.Unwrap(out.WrapToken)
	if err != nil {
		return "", fmt.Errorf("unwrap recovered secret_id: %w", err)
	}
	token, ttl, err := vc.AppRoleLogin(out.RoleID, secretID)
	if err != nil {
		return "", fmt.Errorf("approle login (recovery): %w", err)
	}
	log.Printf("[INFO] Vault token recovered via mTLS re-enrol (token TTL %s)", ttl)
	if err := writeStateFile(cfg.StateDir, stateVaultToken, []byte(token), 0600); err != nil {
		log.Printf("[WARN] Could not persist recovered vault token: %v", err)
	}
	return token, nil
}

// clearWrapTokenFromConfig removes the “wrap_token:“ line from the
// on-disk YAML config. We do not fully re-serialise the file because
// that would lose comments and operator-specific formatting; a simple
// line-based filter is enough for our use case.
func clearWrapTokenFromConfig(path string) {
	if path == "" {
		return
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return
	}
	lines := strings.Split(string(raw), "\n")
	out := make([]string, 0, len(lines))
	stripped := false
	for _, l := range lines {
		t := strings.TrimSpace(l)
		if !stripped && strings.HasPrefix(t, "wrap_token:") {
			stripped = true
			continue
		}
		out = append(out, l)
	}
	if !stripped {
		return
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, []byte(strings.Join(out, "\n")), 0600); err != nil {
		log.Printf("[WARN] Could not rewrite config without wrap_token: %v", err)
		return
	}
	if err := os.Rename(tmp, path); err != nil {
		log.Printf("[WARN] Could not replace config: %v", err)
		_ = os.Remove(tmp)
		return
	}
	log.Printf("[INFO] wrap_token consumed and removed from %s", path)
}

// renewLoop is run as a goroutine for the lifetime of the agent. It
// renews the Vault token at 50% TTL and re-issues the mTLS cert at
// 50% lifetime. Both operations are idempotent and safe to retry.
//
// Scheduling uses wall-clock time (monotonic stripped via Round(0))
// rather than a long-period ticker, because a long-period ticker
// freezes during system suspend on laptops. Without that, an agent
// that resumes after a multi-hour sleep would silently postpone the
// next renewal check by however long the suspend lasted.
func (a *Agent) renewLoop(stop <-chan struct{}) {
	const renewCheckInterval = 15 * time.Minute
	check := time.NewTicker(1 * time.Minute)
	defer check.Stop()
	last := time.Now().Round(0)
	for {
		select {
		case <-stop:
			return
		case <-check.C:
		}
		if time.Since(last) < renewCheckInterval {
			continue
		}
		last = time.Now().Round(0)
		// Skip renewal entirely while the network is known to be down.
		// Both maybeRenewVaultToken and maybeRenewCert ultimately talk
		// to Vault / the backend; while DNS fails or the link is down
		// they only produce misleading WARN spam (e.g. "agent must be
		// re-enrolled") that worries operators about a transient
		// outage. The heartbeat loop is responsible for flipping
		// networkDown back to false once connectivity returns; the
		// next 15-minute tick after that will resume normal renewal.
		if a.networkDown {
			continue
		}
		// Keep the cached Vault token alive independently of cert
		// renewal. Without this, a token TTL shorter than the cert
		// lifetime (default Vault token TTL is 1h, cert TTL is days)
		// would expire between renewals and force a re-enrolment —
		// which is impossible once the single-use wrap_token has been
		// consumed.
		a.maybeRenewVaultToken()
		a.maybeRenewCert()
	}
}

// maybeRenewVaultToken refreshes the cached Vault token's TTL. Best
// effort: failures are logged but never propagated. If the token is
// already gone the next cert renewal will surface the real error.
//
// On a permission-denied response (HTTP 403) the agent first tries
// to recover by asking the backend for a fresh AppRole + wrapped
// secret_id over its existing mTLS connection (see
// :func:`recoverVaultTokenViaMTLS`). If that also fails, the cached
// token is removed so the next cert-renewal tick fails fast with a
// clear "agent must be re-enrolled" message instead of the same 403
// every 15 minutes.
func (a *Agent) maybeRenewVaultToken() {
	cached, err := readStateFile(a.config.StateDir, stateVaultToken)
	if err != nil || len(cached) == 0 {
		return
	}
	caPEM, _ := readStateFile(a.config.StateDir, stateCAPEM)
	vc := newVaultClient(a.config.VaultAddr, vaultTrustPEM(caPEM, &a.config))
	token := strings.TrimSpace(string(cached))
	if _, err := vc.RenewToken(token); err != nil {
		// Permanent failure modes that warrant a fresh AppRole instead of
		// retrying the same dead token forever:
		//   - 403 permission-denied: token revoked or past max_ttl.
		//   - "role ... does not exist during renewal": Vault returns
		//     HTTP 500 when the per-agent AppRole has been deleted or
		//     recreated server-side, so the cached token references a
		//     role entry that no longer exists. The token cannot be
		//     renewed and cannot issue certs — recovery is the only path.
		errMsg := err.Error()
		permanent := errors.Is(err, errVaultPermissionDenied) ||
			strings.Contains(errMsg, "does not exist during renewal") ||
			strings.Contains(errMsg, "failed to renew entry")
		if permanent {
			log.Printf("[WARN] Vault token permanently rejected (%v); attempting mTLS-authenticated recovery", err)
			if _, recErr := recoverVaultTokenViaMTLS(&a.config, vc); recErr != nil {
				log.Printf("[WARN] mTLS token recovery failed (%v); discarding cached token — agent will need re-enrolment", recErr)
				_ = os.Remove(filepath.Join(a.config.StateDir, stateVaultToken))
			}
			return
		}
		log.Printf("[WARN] Vault token renew failed: %v", err)
		return
	}
	ensurePeriodicToken(&a.config, vc, token)
}

func (a *Agent) maybeRenewCert() {
	cert, _, _, err := loadCert(a.config.StateDir)
	if err != nil {
		log.Printf("[WARN] renew check: cannot load cert: %v", err)
		return
	}
	if !certExpiringSoon(cert, time.Now()) {
		return
	}
	log.Printf("[INFO] Renewing mTLS client cert")
	if err := ensureCertificate(&a.config); err != nil {
		log.Printf("[WARN] cert renewal failed (will retry): %v", err)
		return
	}
	// Rebuild the HTTP client with the new cert+key.
	if err := a.rebuildHTTPClient(); err != nil {
		log.Printf("[WARN] could not rebuild mTLS client after renewal: %v", err)
	}
}
