// Package enrol implements the operator's first-time and ongoing
// authentication against Vault (RFC 0001 §6.3, AppRole shape).
//
// On startup the operator pod has, via Helm values:
//
//	VAULT_ADDR        — URL of the OpenBao instance
//	VAULT_ROLE_ID     — AppRole role_id assigned by the CertDax backend
//	VAULT_WRAP_TOKEN  — single-use response-wrap token containing the secret_id
//	CERTDAX_CA_BUNDLE — PEM chain of the internal CA, also signs the backend cert
//	OPERATOR_CN       — common_name to request from pki_internal/issue/operator
//
// On every restart we either re-use a cached cert (when it still has
// more than half its lifetime left) or perform the full dance:
// unwrap → AppRole login → PKI issue → persist. The cached Vault token
// is used for renew-self when present so a restart does not spend the
// (single-use) wrap token again.
//
// The state lives in a directory (an emptyDir in the chart) and, when a
// Store is configured, is mirrored into a Kubernetes Secret. Without
// that mirror a rescheduled pod (eviction, node drain, VPA) would lose
// its identity, and the already-consumed wrap token cannot bring it back.
//
// While running, Maintain keeps the periodic Vault token alive and
// renews the client cert at half its lifetime. When the token can no
// longer be renewed, the still-valid client cert proves our identity to
// the backend's mTLS-only recover-token endpoint (the Recover callback),
// which hands out a fresh wrapped secret_id.
package enrol

import (
	"crypto/tls"
	"crypto/x509"
	"encoding/pem"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/go-logr/logr"

	"github.com/certdax/kubernetes-operator/internal/vault"
)

const (
	stateCertPEM    = "cert.pem"
	stateCertKey    = "cert.key"
	stateCertSerial = "cert.serial"
	stateVaultToken = "vault_token"
	stateCAPEM      = "ca.pem"
	// Identity of the enrolment bundle this state was created from
	// ("<role_id>|<common_name>"). A different bundle in the env means the
	// operator was re-enrolled, so the old state is discarded.
	stateBootstrap = "bootstrap"
	// CN derived from the Vault token when OPERATOR_CN is not configured.
	stateCommonName = "common_name"

	// Policy the backend attaches to an operator's AppRole: operator-<id>.
	operatorPolicyPrefix = "operator-"
	operatorCNDomain     = "operators.certdax.internal"

	// Renew when ≤50% of lifetime remains.
	renewThreshold = 0.5
)

var stateFiles = []string{stateCertPEM, stateCertKey, stateCertSerial, stateVaultToken, stateCAPEM, stateBootstrap, stateCommonName}

// Store mirrors the state directory somewhere that outlives the pod.
type Store interface {
	// Load returns the stored files, or an empty map when nothing is stored yet.
	Load() (map[string][]byte, error)
	Save(map[string][]byte) error
}

// RecoverFunc asks the backend for a fresh role_id + wrapped secret_id,
// authenticating with the given (still valid) client certificate.
type RecoverFunc func(cert tls.Certificate, roots *x509.CertPool) (roleID, wrapToken string, err error)

// Config is everything the enrolment flow needs from the environment.
type Config struct {
	StateDir   string
	VaultAddr  string
	RoleID     string
	WrapToken  string
	SecretID   string // only used by tests; in prod the wrap_token is consumed instead
	CAChainPEM string
	PKIMount   string
	PKIRole    string
	CommonName string // optional: derived from the Vault token when empty
	CertTTL    string

	Store   Store       // optional: persist state beyond the pod's lifetime
	Recover RecoverFunc // optional: mTLS-authenticated token recovery
	Log     logr.Logger // zero value discards
}

// Result is what the operator pod ultimately needs to talk mTLS to
// the backend: a tls.Certificate to present, and a CA pool to verify
// the backend's server cert against.
type Result struct {
	Certificate tls.Certificate
	RootCAs     *x509.CertPool
	CAPEM       []byte
	Serial      string
	CommonName  string
	NotBefore   time.Time
	NotAfter    time.Time
}

type vaultAPI interface {
	Unwrap(wrapToken string) (string, error)
	AppRoleLogin(roleID, secretID string) (string, time.Duration, error)
	RenewToken(token string) (time.Duration, error)
	LookupSelfPolicies(token string) ([]string, error)
	IssueCert(token, pkiMount, role, commonName, ttl string) (*vault.IssuedCert, error)
}

// vaultFactory is swapped in tests.
var vaultFactory = func(addr string, caPEM []byte) vaultAPI { return vault.New(addr, caPEM) }

// EnsureCertificate loads or refreshes the operator's mTLS client
// certificate and returns it ready to plug into a tls.Config.
func EnsureCertificate(cfg *Config) (*Result, error) {
	if err := ensureStateDir(cfg.StateDir); err != nil {
		return nil, err
	}
	if err := restoreState(cfg); err != nil {
		return nil, err
	}

	// The configured bundle wins: it comes from a Secret the admin
	// manages (e.g. a private CA for the API plus the internal CA).
	// Fall back to the stored copy.
	caPEM := []byte(cfg.CAChainPEM)
	if len(caPEM) == 0 {
		caPEM, _ = readStateFile(cfg.StateDir, stateCAPEM)
	} else if err := writeStateFile(cfg.StateDir, stateCAPEM, caPEM, 0644); err != nil {
		return nil, fmt.Errorf("persist ca chain: %w", err)
	}
	if len(caPEM) == 0 {
		return nil, errors.New("no CA chain available — set CERTDAX_CA_BUNDLE on the operator pod")
	}
	pool := x509.NewCertPool()
	pool.AppendCertsFromPEM(caPEM)

	cached, haveCached := loadCachedCert(cfg.StateDir)
	if haveCached {
		cached.RootCAs, cached.CAPEM = pool, caPEM
		if !expiringSoon(cached.NotBefore, cached.NotAfter, time.Now()) {
			persist(cfg)
			return cached, nil
		}
	}

	vc := vaultFactory(cfg.VaultAddr, caPEM)
	var current *Result
	if haveCached && time.Now().Before(cached.NotAfter) {
		current = cached
	}
	token, err := acquireToken(cfg, vc, current)
	if err != nil {
		return nil, err
	}
	res, err := issue(cfg, vc, token, pool, caPEM)
	if err != nil {
		return nil, err
	}
	persist(cfg)
	return res, nil
}

// Maintain keeps the Vault token alive and renews the client cert when
// half its lifetime has passed. Call it periodically, well within the
// token period. It returns the result to use from now on: the same
// pointer when the cert did not change.
func Maintain(cfg *Config, current *Result) (*Result, error) {
	vc := vaultFactory(cfg.VaultAddr, current.CAPEM)
	token, err := acquireToken(cfg, vc, current)
	if err != nil {
		return current, err
	}
	if !expiringSoon(current.NotBefore, current.NotAfter, time.Now()) {
		return current, nil
	}
	res, err := issue(cfg, vc, token, current.RootCAs, current.CAPEM)
	if err != nil {
		return current, err
	}
	persist(cfg)
	cfg.Log.Info("Renewed operator client certificate", "serial", res.Serial, "notAfter", res.NotAfter.Format(time.RFC3339))
	return res, nil
}

func issue(cfg *Config, vc vaultAPI, token string, pool *x509.CertPool, caPEM []byte) (*Result, error) {
	cn, err := commonName(cfg, vc, token)
	if err != nil {
		return nil, err
	}
	issued, err := vc.IssueCert(token, cfg.PKIMount, cfg.PKIRole, cn, cfg.CertTTL)
	if err != nil {
		return nil, fmt.Errorf("issue client cert: %w", err)
	}
	tlsCert, err := tls.X509KeyPair([]byte(issued.CertPEM), []byte(issued.KeyPEM))
	if err != nil {
		return nil, fmt.Errorf("parse issued cert: %w", err)
	}
	parsed, err := x509.ParseCertificate(tlsCert.Certificate[0])
	if err != nil {
		return nil, fmt.Errorf("parse issued cert: %w", err)
	}
	if err := writeStateFile(cfg.StateDir, stateCertPEM, []byte(issued.CertPEM), 0644); err != nil {
		return nil, fmt.Errorf("write cert.pem: %w", err)
	}
	if err := writeStateFile(cfg.StateDir, stateCertKey, []byte(issued.KeyPEM), 0600); err != nil {
		return nil, fmt.Errorf("write cert.key: %w", err)
	}
	if err := writeStateFile(cfg.StateDir, stateCertSerial, []byte(issued.Serial), 0644); err != nil {
		return nil, fmt.Errorf("write cert.serial: %w", err)
	}
	return &Result{
		Certificate: tlsCert,
		RootCAs:     pool,
		CAPEM:       caPEM,
		Serial:      issued.Serial,
		CommonName:  parsed.Subject.CommonName,
		NotBefore:   parsed.NotBefore,
		NotAfter:    parsed.NotAfter,
	}, nil
}

// acquireToken returns a usable Vault token, in order of preference:
// the cached token (renewed), a token recovered via mTLS with the
// still-valid current cert, or a fresh AppRole login with the wrap token.
func acquireToken(cfg *Config, vc vaultAPI, current *Result) (string, error) {
	if cached, err := readStateFile(cfg.StateDir, stateVaultToken); err == nil && len(cached) > 0 {
		token := strings.TrimSpace(string(cached))
		_, renewErr := vc.RenewToken(token)
		if renewErr == nil {
			return token, nil
		}
		cfg.Log.Info("Cached Vault token can no longer be renewed", "error", renewErr.Error())
	}

	if current != nil && cfg.Recover != nil && time.Now().Before(current.NotAfter) {
		roleID, wrapToken, err := cfg.Recover(current.Certificate, current.RootCAs)
		if err == nil {
			token, loginErr := login(vc, roleID, wrapToken)
			if loginErr == nil {
				cfg.Log.Info("Vault token recovered via mTLS")
				return token, saveToken(cfg, token)
			}
			cfg.Log.Info("Login with recovered credentials failed", "error", loginErr.Error())
		} else {
			cfg.Log.Info("mTLS token recovery failed", "error", err.Error())
		}
	}

	if cfg.SecretID != "" {
		token, _, err := vc.AppRoleLogin(cfg.RoleID, cfg.SecretID)
		if err != nil {
			return "", fmt.Errorf("approle login: %w", err)
		}
		return token, saveToken(cfg, token)
	}
	if cfg.WrapToken == "" {
		return "", errors.New("no usable vault token and no wrap_token — operator must be re-enrolled")
	}
	if cfg.RoleID == "" {
		return "", errors.New("VAULT_ROLE_ID is required for AppRole login")
	}
	token, err := login(vc, cfg.RoleID, cfg.WrapToken)
	if err != nil {
		return "", fmt.Errorf("%w (a used or expired wrap token needs a new enrolment bundle from the dashboard)", err)
	}
	return token, saveToken(cfg, token)
}

func login(vc vaultAPI, roleID, wrapToken string) (string, error) {
	if roleID == "" || wrapToken == "" {
		return "", errors.New("role_id and wrap_token are required")
	}
	secretID, err := vc.Unwrap(wrapToken)
	if err != nil {
		return "", fmt.Errorf("unwrap wrap_token: %w", err)
	}
	token, _, err := vc.AppRoleLogin(roleID, secretID)
	if err != nil {
		return "", fmt.Errorf("approle login: %w", err)
	}
	return token, nil
}

func saveToken(cfg *Config, token string) error {
	if err := writeStateFile(cfg.StateDir, stateVaultToken, []byte(token), 0600); err != nil {
		return fmt.Errorf("write vault_token: %w", err)
	}
	persist(cfg)
	return nil
}

// commonName returns the CN to request: the configured one, the one
// derived earlier, or one derived now from the token's operator-<id>
// policy. The backend binds that policy to exactly this CN, so deriving
// it cannot widen what the token may issue.
func commonName(cfg *Config, vc vaultAPI, token string) (string, error) {
	if cfg.CommonName != "" {
		return cfg.CommonName, nil
	}
	if b, err := readStateFile(cfg.StateDir, stateCommonName); err == nil && len(strings.TrimSpace(string(b))) > 0 {
		return strings.TrimSpace(string(b)), nil
	}
	policies, err := vc.LookupSelfPolicies(token)
	if err != nil {
		return "", fmt.Errorf("look up own token to derive the operator id: %w", err)
	}
	cn, err := cnFromPolicies(policies)
	if err != nil {
		return "", err
	}
	if err := writeStateFile(cfg.StateDir, stateCommonName, []byte(cn), 0644); err != nil {
		return "", fmt.Errorf("write common_name: %w", err)
	}
	cfg.Log.Info("Derived operator identity from Vault token", "commonName", cn)
	return cn, nil
}

func cnFromPolicies(policies []string) (string, error) {
	var ids []string
	for _, p := range policies {
		id := strings.TrimPrefix(p, operatorPolicyPrefix)
		if id == p || id == "" || strings.Trim(id, "0123456789") != "" {
			continue
		}
		ids = append(ids, id)
	}
	if len(ids) != 1 {
		return "", fmt.Errorf("cannot derive the operator id: expected one operator-<id> policy on the Vault token, found %d (%s); set vault.commonName", len(ids), strings.Join(policies, ","))
	}
	return ids[0] + "." + operatorCNDomain, nil
}

func bootstrapID(cfg *Config) string {
	return cfg.RoleID + "|" + cfg.CommonName
}

// restoreState fills an empty state dir from the Store and discards
// state that belongs to a different enrolment bundle.
func restoreState(cfg *Config) error {
	marker, _ := readStateFile(cfg.StateDir, stateBootstrap)
	if len(marker) == 0 && cfg.Store != nil {
		stored, err := cfg.Store.Load()
		if err != nil {
			return fmt.Errorf("load enrolment state: %w", err)
		}
		for _, name := range stateFiles {
			data, ok := stored[name]
			if !ok || len(data) == 0 {
				continue
			}
			mode := os.FileMode(0644)
			if name == stateCertKey || name == stateVaultToken {
				mode = 0600
			}
			if err := writeStateFile(cfg.StateDir, name, data, mode); err != nil {
				return fmt.Errorf("restore %s: %w", name, err)
			}
		}
		if len(stored) > 0 {
			cfg.Log.Info("Restored enrolment state from Secret")
		}
		marker, _ = readStateFile(cfg.StateDir, stateBootstrap)
	}

	want := bootstrapID(cfg)
	if len(marker) > 0 && strings.TrimSpace(string(marker)) != want {
		cfg.Log.Info("Enrolment bundle changed; discarding previous enrolment state")
		for _, name := range stateFiles {
			_ = os.Remove(filepath.Join(cfg.StateDir, name))
		}
	}
	return writeStateFile(cfg.StateDir, stateBootstrap, []byte(want), 0644)
}

// persist mirrors the state dir into the Store. A failure is logged, not
// returned: the operator keeps working, it only loses the state on a
// reschedule.
func persist(cfg *Config) {
	if cfg.Store == nil {
		return
	}
	data := map[string][]byte{}
	for _, name := range stateFiles {
		if b, err := readStateFile(cfg.StateDir, name); err == nil && len(b) > 0 {
			data[name] = b
		}
	}
	if err := cfg.Store.Save(data); err != nil {
		cfg.Log.Error(err, "Could not save enrolment state; a rescheduled pod will need re-enrolment")
	}
}

// loadCachedCert returns the on-disk cert if both files parse.
func loadCachedCert(dir string) (*Result, bool) {
	certPEM, err := readStateFile(dir, stateCertPEM)
	if err != nil || len(certPEM) == 0 {
		return nil, false
	}
	keyPEM, err := readStateFile(dir, stateCertKey)
	if err != nil || len(keyPEM) == 0 {
		return nil, false
	}
	cert, err := tls.X509KeyPair(certPEM, keyPEM)
	if err != nil {
		return nil, false
	}
	parsed, err := x509.ParseCertificate(cert.Certificate[0])
	if err != nil {
		return nil, false
	}
	serialBytes, _ := readStateFile(dir, stateCertSerial)
	return &Result{
		Certificate: cert,
		Serial:      strings.TrimSpace(string(serialBytes)),
		CommonName:  parsed.Subject.CommonName,
		NotBefore:   parsed.NotBefore,
		NotAfter:    parsed.NotAfter,
	}, true
}

// expiringSoon reports whether at most half of the cert's lifetime remains.
func expiringSoon(notBefore, notAfter, now time.Time) bool {
	if !now.Before(notAfter) {
		return true
	}
	lifetime := notAfter.Sub(notBefore)
	if lifetime <= 0 {
		return true
	}
	return notAfter.Sub(now) <= time.Duration(float64(lifetime)*renewThreshold)
}

func ensureStateDir(dir string) error {
	if dir == "" {
		return errors.New("state dir is empty")
	}
	return os.MkdirAll(dir, 0700)
}

func readStateFile(dir, name string) ([]byte, error) {
	return os.ReadFile(filepath.Join(dir, name))
}

func writeStateFile(dir, name string, data []byte, mode os.FileMode) error {
	return os.WriteFile(filepath.Join(dir, name), data, mode)
}

// PEMSanityCheck verifies the supplied data is at least one PEM block.
// Used at startup to fail fast on a malformed CERTDAX_CA_BUNDLE.
func PEMSanityCheck(data []byte) error {
	block, _ := pem.Decode(data)
	if block == nil {
		return errors.New("no PEM block found")
	}
	return nil
}
