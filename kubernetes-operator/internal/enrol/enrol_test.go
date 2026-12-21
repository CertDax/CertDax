package enrol

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"errors"
	"math/big"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/certdax/kubernetes-operator/internal/vault"
)

// ---- fakes -----------------------------------------------------------------

type fakeVault struct {
	validTokens map[string]bool
	wrapTokens  map[string]string // wrap token -> secret id (single use)
	logins      int
	issued      int
	lifetime    time.Duration
	notBefore   time.Time
	operatorID  string // policy operator-<id>; IssueCert only allows <id>.operators.certdax.internal
	lookups     int
}

func newFakeVault() *fakeVault {
	return &fakeVault{
		validTokens: map[string]bool{},
		wrapTokens:  map[string]string{"wrap-1": "sid-1"},
		lifetime:    24 * time.Hour,
		operatorID:  "4",
	}
}

func (f *fakeVault) Unwrap(w string) (string, error) {
	sid, ok := f.wrapTokens[w]
	if !ok {
		return "", errors.New("wrapping token is not valid or does not exist")
	}
	delete(f.wrapTokens, w)
	return sid, nil
}

func (f *fakeVault) AppRoleLogin(roleID, secretID string) (string, time.Duration, error) {
	f.logins++
	tok := "tok-" + secretID
	f.validTokens[tok] = true
	return tok, time.Hour, nil
}

func (f *fakeVault) RenewToken(token string) (time.Duration, error) {
	if !f.validTokens[token] {
		return 0, errors.New("permission denied")
	}
	return time.Hour, nil
}

func (f *fakeVault) LookupSelfPolicies(token string) ([]string, error) {
	if !f.validTokens[token] {
		return nil, errors.New("permission denied")
	}
	f.lookups++
	return []string{"default", "operator-" + f.operatorID}, nil
}

func (f *fakeVault) IssueCert(token, _, _, cn, _ string) (*vault.IssuedCert, error) {
	if !f.validTokens[token] || cn != f.operatorID+".operators.certdax.internal" {
		return nil, errors.New("permission denied")
	}
	f.issued++
	nb := f.notBefore
	if nb.IsZero() {
		nb = time.Now().Add(-time.Minute)
	}
	certPEM, keyPEM := selfSigned(cn, nb, nb.Add(f.lifetime))
	return &vault.IssuedCert{CertPEM: certPEM, KeyPEM: keyPEM, Serial: "s"}, nil
}

type memStore struct {
	data  map[string][]byte
	saves int
}

func (m *memStore) Load() (map[string][]byte, error) {
	out := map[string][]byte{}
	for k, v := range m.data {
		out[k] = v
	}
	return out, nil
}

func (m *memStore) Save(d map[string][]byte) error {
	m.saves++
	m.data = map[string][]byte{}
	for k, v := range d {
		m.data[k] = v
	}
	return nil
}

func selfSigned(cn string, nb, na time.Time) (string, string) {
	key, _ := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	tmpl := &x509.Certificate{
		SerialNumber: big.NewInt(time.Now().UnixNano()),
		Subject:      pkix.Name{CommonName: cn},
		NotBefore:    nb,
		NotAfter:     na,
	}
	der, _ := x509.CreateCertificate(rand.Reader, tmpl, tmpl, &key.PublicKey, key)
	kder, _ := x509.MarshalPKCS8PrivateKey(key)
	return string(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der})),
		string(pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: kder}))
}

func testCA() string {
	c, _ := selfSigned("ca", time.Now().Add(-time.Hour), time.Now().Add(time.Hour))
	return c
}

func useFake(t *testing.T, f *fakeVault) {
	t.Helper()
	orig := vaultFactory
	vaultFactory = func(string, []byte) vaultAPI { return f }
	t.Cleanup(func() { vaultFactory = orig })
}

func baseConfig(dir string, store Store) *Config {
	return &Config{
		StateDir:   dir,
		RoleID:     "role-1",
		WrapToken:  "wrap-1",
		CAChainPEM: testCA(),
		CommonName: "4.operators.certdax.internal",
		CertTTL:    "24h",
		Store:      store,
	}
}

// ---- tests -----------------------------------------------------------------

func TestFirstEnrolmentPersistsToStore(t *testing.T) {
	f := newFakeVault()
	useFake(t, f)
	store := &memStore{}
	res, err := EnsureCertificate(baseConfig(t.TempDir(), store))
	if err != nil {
		t.Fatal(err)
	}
	if res.Certificate.Leaf == nil && len(res.Certificate.Certificate) == 0 {
		t.Fatal("no certificate")
	}
	for _, name := range []string{stateCertPEM, stateCertKey, stateVaultToken, stateBootstrap, stateCAPEM} {
		if len(store.data[name]) == 0 {
			t.Errorf("store is missing %s", name)
		}
	}
}

// A rescheduled pod starts with an empty emptyDir and an already used
// wrap token. The stored state must carry it without touching Vault.
func TestRescheduledPodRestoresFromStore(t *testing.T) {
	f := newFakeVault()
	useFake(t, f)
	store := &memStore{}
	if _, err := EnsureCertificate(baseConfig(t.TempDir(), store)); err != nil {
		t.Fatal(err)
	}
	logins := f.logins

	res, err := EnsureCertificate(baseConfig(t.TempDir(), store)) // fresh dir = new pod
	if err != nil {
		t.Fatalf("restart after reschedule failed: %v", err)
	}
	if f.logins != logins {
		t.Errorf("expected no new AppRole login, got %d more", f.logins-logins)
	}
	if res.NotAfter.IsZero() {
		t.Error("restored result has no expiry")
	}
}

func TestWithoutStoreRescheduleNeedsReEnrolment(t *testing.T) {
	f := newFakeVault()
	useFake(t, f)
	if _, err := EnsureCertificate(baseConfig(t.TempDir(), nil)); err != nil {
		t.Fatal(err)
	}
	if _, err := EnsureCertificate(baseConfig(t.TempDir(), nil)); err == nil {
		t.Fatal("expected failure: wrap token already used and no stored state")
	}
}

func TestNewEnrolmentBundleDiscardsOldState(t *testing.T) {
	f := newFakeVault()
	useFake(t, f)
	store := &memStore{}
	dir := t.TempDir()
	if _, err := EnsureCertificate(baseConfig(dir, store)); err != nil {
		t.Fatal(err)
	}
	f.wrapTokens["wrap-2"] = "sid-2"
	cfg := baseConfig(t.TempDir(), store)
	cfg.RoleID, cfg.WrapToken = "role-2", "wrap-2"
	if _, err := EnsureCertificate(cfg); err != nil {
		t.Fatal(err)
	}
	if got := string(store.data[stateVaultToken]); got != "tok-sid-2" {
		t.Errorf("expected token from the new bundle, got %q", got)
	}
	if got := string(store.data[stateBootstrap]); got != "role-2|4.operators.certdax.internal" {
		t.Errorf("bootstrap marker not updated: %q", got)
	}
}

func TestMaintainRecoversExpiredTokenViaMTLS(t *testing.T) {
	f := newFakeVault()
	useFake(t, f)
	store := &memStore{}
	cfg := baseConfig(t.TempDir(), store)
	res, err := EnsureCertificate(cfg)
	if err != nil {
		t.Fatal(err)
	}

	// Token died (e.g. operator down longer than the token period).
	f.validTokens = map[string]bool{}
	recovered := false
	cfg.Recover = func(cert tls.Certificate, _ *x509.CertPool) (string, string, error) {
		if len(cert.Certificate) == 0 {
			t.Error("recover called without client cert")
		}
		recovered = true
		f.wrapTokens["wrap-r"] = "sid-r"
		return "role-r", "wrap-r", nil
	}
	got, err := Maintain(cfg, res)
	if err != nil {
		t.Fatal(err)
	}
	if !recovered {
		t.Fatal("expected mTLS recovery")
	}
	if got != res {
		t.Error("cert was not due, result should be unchanged")
	}
	if string(store.data[stateVaultToken]) != "tok-sid-r" {
		t.Errorf("recovered token not persisted: %q", store.data[stateVaultToken])
	}
	// The bootstrap marker keeps pointing at the original bundle, so a
	// restart with the same Helm values keeps the recovered state.
	if string(store.data[stateBootstrap]) != "role-1|4.operators.certdax.internal" {
		t.Errorf("bootstrap marker changed: %q", store.data[stateBootstrap])
	}
}

func TestMaintainRenewsCertAtHalfLife(t *testing.T) {
	f := newFakeVault()
	f.notBefore = time.Now().Add(-13 * time.Hour) // 24h cert, 11h left
	useFake(t, f)
	cfg := baseConfig(t.TempDir(), &memStore{})
	res, err := EnsureCertificate(cfg)
	if err != nil {
		t.Fatal(err)
	}
	f.notBefore = time.Time{}
	issued := f.issued
	got, err := Maintain(cfg, res)
	if err != nil {
		t.Fatal(err)
	}
	if got == res || f.issued != issued+1 {
		t.Fatal("expected a renewed certificate")
	}
	if expiringSoon(got.NotBefore, got.NotAfter, time.Now()) {
		t.Error("renewed cert should not be due again")
	}
}

func TestConfiguredCABundleWinsOverStoredCopy(t *testing.T) {
	f := newFakeVault()
	useFake(t, f)
	dir := t.TempDir()
	if err := os.WriteFile(filepath.Join(dir, stateCAPEM), []byte("old"), 0644); err != nil {
		t.Fatal(err)
	}
	cfg := baseConfig(dir, nil)
	if _, err := EnsureCertificate(cfg); err != nil {
		t.Fatal(err)
	}
	b, _ := os.ReadFile(filepath.Join(dir, stateCAPEM))
	if string(b) != cfg.CAChainPEM {
		t.Error("configured CA bundle was not used")
	}
}

func TestExpiringSoon(t *testing.T) {
	now := time.Now()
	cases := []struct {
		nb, na time.Time
		want   bool
	}{
		{now.Add(-time.Hour), now.Add(23 * time.Hour), false},
		{now.Add(-13 * time.Hour), now.Add(11 * time.Hour), true},
		{now.Add(-2 * time.Hour), now.Add(-time.Hour), true},
		{now.Add(-10 * time.Minute), now.Add(50 * time.Minute), false}, // 1h cert, 50m left
	}
	for i, c := range cases {
		if got := expiringSoon(c.nb, c.na, now); got != c.want {
			t.Errorf("case %d: got %v want %v", i, got, c.want)
		}
	}
}

func TestCommonNameDerivedFromTokenPolicy(t *testing.T) {
	f := newFakeVault()
	f.operatorID = "5"
	useFake(t, f)
	store := &memStore{}
	cfg := baseConfig(t.TempDir(), store)
	cfg.CommonName = ""
	res, err := EnsureCertificate(cfg)
	if err != nil {
		t.Fatal(err)
	}
	if res.CommonName != "5.operators.certdax.internal" {
		t.Fatalf("got CN %q", res.CommonName)
	}
	if string(store.data[stateCommonName]) != "5.operators.certdax.internal" {
		t.Errorf("derived CN not persisted: %q", store.data[stateCommonName])
	}

	// A rescheduled pod renewing its cert re-uses the stored CN.
	cfg2 := baseConfig(t.TempDir(), store)
	cfg2.CommonName = ""
	res2, err := EnsureCertificate(cfg2)
	if err != nil {
		t.Fatal(err)
	}
	f.notBefore = time.Now().Add(-13 * time.Hour)
	res2.NotBefore = f.notBefore
	lookups := f.lookups
	if _, err := Maintain(cfg2, res2); err != nil {
		t.Fatal(err)
	}
	if f.lookups != lookups {
		t.Error("expected the stored CN to be reused without another lookup")
	}
}

func TestConfiguredCommonNameWins(t *testing.T) {
	f := newFakeVault() // policy operator-4
	useFake(t, f)
	cfg := baseConfig(t.TempDir(), nil)
	cfg.CommonName = "5.operators.certdax.internal"
	if _, err := EnsureCertificate(cfg); err == nil {
		t.Fatal("a wrong explicit CN must still be refused (it is not silently replaced)")
	}
	if f.lookups != 0 {
		t.Error("no lookup expected when the CN is configured")
	}
}

func TestCNFromPolicies(t *testing.T) {
	cases := []struct {
		in   []string
		want string
		ok   bool
	}{
		{[]string{"default", "operator-5"}, "5.operators.certdax.internal", true},
		{[]string{"operator-12", "default"}, "12.operators.certdax.internal", true},
		{[]string{"default"}, "", false},
		{[]string{"operator-1", "operator-2"}, "", false},
		{[]string{"operator-x", "operator-"}, "", false},
		{[]string{"agent-3"}, "", false},
	}
	for _, c := range cases {
		got, err := cnFromPolicies(c.in)
		if (err == nil) != c.ok || got != c.want {
			t.Errorf("%v: got %q, %v", c.in, got, err)
		}
	}
}
