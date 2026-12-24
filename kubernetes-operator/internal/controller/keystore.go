package controller

import (
	"bytes"
	"context"
	"crypto/x509"
	"encoding/pem"
	"fmt"

	corev1 "k8s.io/api/core/v1"
	"k8s.io/apimachinery/pkg/types"
	pkcs12 "software.sslmate.com/src/go-pkcs12"

	certdaxv1alpha1 "github.com/certdax/kubernetes-operator/api/v1alpha1"
)

// Secret keys and annotation for the PKCS#12 keystore (same names as
// cert-manager, so tools that read a cert-manager Secret keep working).
const (
	KeystoreP12Key         = "keystore.p12"
	TruststoreP12Key       = "truststore.p12"
	PKCS12ProfileAnnot     = "certdax.com/pkcs12-profile"
	defaultPasswordKey     = "password"
	defaultPKCS12Profile   = "LegacyRC2"
	pkcs12ProfileLegacyDES = "LegacyDES"
	pkcs12ProfileModern    = "Modern2023"
)

// pkcs12Spec returns the PKCS#12 settings when the keystore is turned on.
func pkcs12Spec(cr *certdaxv1alpha1.CertDaxCertificate) *certdaxv1alpha1.PKCS12Keystore {
	if cr.Spec.Keystores == nil || cr.Spec.Keystores.PKCS12 == nil || !cr.Spec.Keystores.PKCS12.Create {
		return nil
	}
	return cr.Spec.Keystores.PKCS12
}

// PKCS12Profile is the profile name to use ("" means the default).
func PKCS12Profile(p string) string {
	if p == "" {
		return defaultPKCS12Profile
	}
	return p
}

func pkcs12Encoder(profile string) (*pkcs12.Encoder, error) {
	switch PKCS12Profile(profile) {
	case defaultPKCS12Profile:
		return pkcs12.LegacyRC2, nil
	case pkcs12ProfileLegacyDES:
		return pkcs12.LegacyDES, nil
	case pkcs12ProfileModern:
		return pkcs12.Modern2023, nil
	}
	return nil, fmt.Errorf("unknown PKCS#12 profile %q (use LegacyRC2, LegacyDES or Modern2023)", profile)
}

// keystorePassword reads the keystore password from the spec or from the
// referenced Secret in the namespace of the resource.
func (r *CertDaxCertificateReconciler) keystorePassword(ctx context.Context, cr *certdaxv1alpha1.CertDaxCertificate, ks *certdaxv1alpha1.PKCS12Keystore) (string, error) {
	if ks.PasswordSecretRef == nil {
		if ks.Password == "" {
			return "", fmt.Errorf("keystores.pkcs12 needs password or passwordSecretRef")
		}
		return ks.Password, nil
	}
	if ks.Password != "" {
		return "", fmt.Errorf("keystores.pkcs12: set password or passwordSecretRef, not both")
	}
	key := ks.PasswordSecretRef.Key
	if key == "" {
		key = defaultPasswordKey
	}
	var s corev1.Secret
	// Directly: the password Secret is the user's and not in the operator's cache
	if err := r.secretReader().Get(ctx, types.NamespacedName{Namespace: cr.Namespace, Name: ks.PasswordSecretRef.Name}, &s); err != nil {
		return "", fmt.Errorf("password Secret %s: %v", ks.PasswordSecretRef.Name, err)
	}
	pw, ok := s.Data[key]
	if !ok {
		return "", fmt.Errorf("password Secret %s has no key %q", ks.PasswordSecretRef.Name, key)
	}
	return string(pw), nil
}

// parseCerts returns all certificates in a PEM bundle, in order.
func parseCerts(pemData []byte) ([]*x509.Certificate, error) {
	var out []*x509.Certificate
	for {
		var block *pem.Block
		block, pemData = pem.Decode(pemData)
		if block == nil {
			break
		}
		if block.Type != "CERTIFICATE" {
			continue
		}
		c, err := x509.ParseCertificate(block.Bytes)
		if err != nil {
			return nil, err
		}
		out = append(out, c)
	}
	return out, nil
}

// parsePrivateKey reads a PKCS#8, PKCS#1 (RSA) or SEC 1 (EC) PEM key.
func parsePrivateKey(pemData []byte) (interface{}, error) {
	for {
		var block *pem.Block
		block, pemData = pem.Decode(pemData)
		if block == nil {
			return nil, fmt.Errorf("no private key found")
		}
		switch block.Type {
		case "PRIVATE KEY":
			return x509.ParsePKCS8PrivateKey(block.Bytes)
		case "RSA PRIVATE KEY":
			return x509.ParsePKCS1PrivateKey(block.Bytes)
		case "EC PRIVATE KEY":
			return x509.ParseECPrivateKey(block.Bytes)
		}
	}
}

// keystoreInput is what goes into the keystore: the key, the leaf, the rest
// of the chain from tls.crt plus ca.crt (without duplicates), and the CA
// certificates for the truststore.
type keystoreInput struct {
	key   interface{}
	leaf  *x509.Certificate
	chain []*x509.Certificate
	ca    []*x509.Certificate
}

func newKeystoreInput(tlsCrt, tlsKey, caCrt []byte) (*keystoreInput, error) {
	certs, err := parseCerts(tlsCrt)
	if err != nil {
		return nil, fmt.Errorf("tls.crt: %v", err)
	}
	if len(certs) == 0 {
		return nil, fmt.Errorf("tls.crt holds no certificate")
	}
	key, err := parsePrivateKey(tlsKey)
	if err != nil {
		return nil, fmt.Errorf("tls.key: %v", err)
	}
	ca, err := parseCerts(caCrt)
	if err != nil {
		return nil, fmt.Errorf("ca.crt: %v", err)
	}
	in := &keystoreInput{key: key, leaf: certs[0], ca: ca}
	for _, c := range append(append([]*x509.Certificate(nil), certs[1:]...), ca...) {
		dup := false
		for _, have := range in.chain {
			if bytes.Equal(have.Raw, c.Raw) {
				dup = true
				break
			}
		}
		if !dup && !bytes.Equal(c.Raw, in.leaf.Raw) {
			in.chain = append(in.chain, c)
		}
	}
	return in, nil
}

// BuildPKCS12 encodes keystore.p12 and, when a CA is known, truststore.p12.
func BuildPKCS12(tlsCrt, tlsKey, caCrt []byte, password, profile string) (keystore, truststore []byte, err error) {
	enc, err := pkcs12Encoder(profile)
	if err != nil {
		return nil, nil, err
	}
	in, err := newKeystoreInput(tlsCrt, tlsKey, caCrt)
	if err != nil {
		return nil, nil, err
	}
	keystore, err = enc.Encode(in.key, in.leaf, in.chain, password)
	if err != nil {
		return nil, nil, fmt.Errorf("encode keystore.p12: %v", err)
	}
	if len(in.ca) > 0 {
		truststore, err = enc.EncodeTrustStore(in.ca, password)
		if err != nil {
			return nil, nil, fmt.Errorf("encode truststore.p12: %v", err)
		}
	}
	return keystore, truststore, nil
}

// PKCS12Current reports whether the existing keystore files still match the
// certificate, key, CA, password and profile. PKCS#12 encoding uses a random
// salt, so rebuilding on every sync would rewrite the Secret (and restart
// whatever watches it) each time; this keeps the old bytes when nothing
// changed.
func PKCS12Current(existing *corev1.Secret, tlsCrt, tlsKey, caCrt []byte, password, profile string) bool {
	if existing == nil || existing.Annotations[PKCS12ProfileAnnot] != PKCS12Profile(profile) {
		return false
	}
	ks := existing.Data[KeystoreP12Key]
	if len(ks) == 0 {
		return false
	}
	want, err := newKeystoreInput(tlsCrt, tlsKey, caCrt)
	if err != nil {
		return false
	}
	key, leaf, chain, err := pkcs12.DecodeChain(ks, password)
	if err != nil || !bytes.Equal(leaf.Raw, want.leaf.Raw) || !sameCerts(chain, want.chain) {
		return false
	}
	haveKey, err1 := x509.MarshalPKCS8PrivateKey(key)
	wantKey, err2 := x509.MarshalPKCS8PrivateKey(want.key)
	if err1 != nil || err2 != nil || !bytes.Equal(haveKey, wantKey) {
		return false
	}
	ts := existing.Data[TruststoreP12Key]
	if len(want.ca) == 0 {
		return len(ts) == 0
	}
	if len(ts) == 0 {
		return false
	}
	trust, err := pkcs12.DecodeTrustStore(ts, password)
	return err == nil && sameCerts(trust, want.ca)
}

func sameCerts(a, b []*x509.Certificate) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if !bytes.Equal(a[i].Raw, b[i].Raw) {
			return false
		}
	}
	return true
}

// applyPKCS12 adds keystore.p12/truststore.p12 and the profile annotation to
// a TLS secret that is about to be written. When the existing files are
// still valid they are kept byte for byte. On a problem (bad password
// reference, unknown profile) it keeps any keystore that is already there
// and returns a notice for the status message.
func (r *CertDaxCertificateReconciler) applyPKCS12(ctx context.Context, cr *certdaxv1alpha1.CertDaxCertificate, secret, existing *corev1.Secret) string {
	ks := pkcs12Spec(cr)
	if ks == nil {
		return ""
	}
	keepOld := func() {
		if existing == nil {
			return
		}
		for _, k := range []string{KeystoreP12Key, TruststoreP12Key} {
			if v, ok := existing.Data[k]; ok {
				secret.Data[k] = v
			}
		}
		if p, ok := existing.Annotations[PKCS12ProfileAnnot]; ok {
			secret.Annotations[PKCS12ProfileAnnot] = p
		}
	}
	password, err := r.keystorePassword(ctx, cr, ks)
	if err != nil {
		keepOld()
		return "PKCS#12 keystore not updated: " + err.Error()
	}
	profile := PKCS12Profile(ks.Profile)
	tlsCrt, tlsKey, caCrt := secret.Data[corev1.TLSCertKey], secret.Data[corev1.TLSPrivateKeyKey], secret.Data["ca.crt"]
	if PKCS12Current(existing, tlsCrt, tlsKey, caCrt, password, profile) {
		keepOld()
		return ""
	}
	keystore, truststore, err := BuildPKCS12(tlsCrt, tlsKey, caCrt, password, profile)
	if err != nil {
		keepOld()
		return "PKCS#12 keystore not updated: " + err.Error()
	}
	secret.Data[KeystoreP12Key] = keystore
	if truststore != nil {
		secret.Data[TruststoreP12Key] = truststore
	}
	secret.Annotations[PKCS12ProfileAnnot] = profile
	return ""
}
