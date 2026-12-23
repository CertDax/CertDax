package v1alpha1

import (
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
)

// CertDaxCertificateSpec defines the desired state of CertDaxCertificate.
type CertDaxCertificateSpec struct {
	// CertificateID is the ID of the certificate in CertDax.
	// When set to 0 with a Request block, the operator will request a new certificate.
	// +optional
	// +kubebuilder:default=0
	CertificateID int `json:"certificateId"`

	// Type is the certificate type: "selfsigned" or "acme".
	// +kubebuilder:validation:Enum=selfsigned;acme
	// +kubebuilder:default=selfsigned
	Type string `json:"type"`

	// Request triggers an automatic certificate request via the CertDax API.
	// Only used when certificateId is 0.
	// +optional
	Request *CertificateRequest `json:"request,omitempty"`

	// SecretName is the name of the Kubernetes TLS secret to create/update.
	// +kubebuilder:validation:Required
	SecretName string `json:"secretName"`

	// SecretNamespace overrides the namespace for the TLS secret.
	// Defaults to the namespace of the CertDaxCertificate resource.
	// +optional
	SecretNamespace string `json:"secretNamespace,omitempty"`

	// SyncInterval is how often to check for certificate updates (e.g. "1h", "30m").
	// Defaults to "1h".
	// +optional
	// +kubebuilder:default="1h"
	SyncInterval string `json:"syncInterval,omitempty"`

	// IncludeCA includes the CA certificate in the secret's ca.crt field.
	// +optional
	// +kubebuilder:default=true
	IncludeCA bool `json:"includeCA,omitempty"`

	// SecretLabels are additional labels to apply to the created TLS secret.
	// +optional
	SecretLabels map[string]string `json:"secretLabels,omitempty"`

	// SecretAnnotations are additional annotations to apply to the created TLS secret.
	// +optional
	SecretAnnotations map[string]string `json:"secretAnnotations,omitempty"`

	// DeletePolicy decides what happens in CertDax when this resource is
	// deleted, or when a changed request replaced the certificate: "Retain"
	// (default) keeps the certificate in CertDax, "Delete" removes the
	// certificates this resource requested, unless another
	// CertDaxCertificate still uses them. Certificates set via certificateId
	// and CA certificates are never deleted.
	// +optional
	// +kubebuilder:validation:Enum=Retain;Delete
	// +kubebuilder:default=Retain
	DeletePolicy string `json:"deletePolicy,omitempty"`

	// Keystores adds keystore files next to tls.crt and tls.key, for
	// software that cannot read PEM (Windows, IIS, Java). Same shape as
	// cert-manager's Certificate spec.keystores.
	// +optional
	Keystores *CertificateKeystores `json:"keystores,omitempty"`
}

// CertificateKeystores lists the keystore formats to write into the Secret.
type CertificateKeystores struct {
	// PKCS12 writes keystore.p12 (private key, certificate and chain) and,
	// when a CA is known, truststore.p12 (the CA only).
	// +optional
	PKCS12 *PKCS12Keystore `json:"pkcs12,omitempty"`
}

// PKCS12Keystore configures the PKCS#12 (PFX) keystore.
type PKCS12Keystore struct {
	// Create turns the keystore on.
	Create bool `json:"create"`

	// Password protects the keystore. Set this or PasswordSecretRef.
	// +optional
	Password string `json:"password,omitempty"`

	// PasswordSecretRef reads the password from a Secret in the namespace
	// of this resource. Set this or Password.
	// +optional
	PasswordSecretRef *SecretKeySelector `json:"passwordSecretRef,omitempty"`

	// Profile is the encryption of the keystore: LegacyRC2 (default, read
	// by everything), LegacyDES (Windows Server 2016 and older) or
	// Modern2023 (AES-256, OpenSSL 3 and Windows Server 2019+).
	// +optional
	// +kubebuilder:validation:Enum=LegacyRC2;LegacyDES;Modern2023
	Profile string `json:"profile,omitempty"`
}

// SecretKeySelector points at one key of a Secret.
type SecretKeySelector struct {
	// Name of the Secret.
	Name string `json:"name"`
	// Key in the Secret; defaults to "password".
	// +optional
	Key string `json:"key,omitempty"`
}

// CertificateRequest defines parameters for requesting a new certificate via the CertDax API.
type CertificateRequest struct {
	// CommonName is the primary domain / CN for the certificate.
	// +kubebuilder:validation:Required
	CommonName string `json:"commonName"`

	// SANDomains is a comma-separated list of Subject Alternative Names.
	// +optional
	SANDomains string `json:"sanDomains,omitempty"`

	// ProviderID is the CertDax ACME provider ID (required for type=acme).
	// +optional
	ProviderID int `json:"providerId,omitempty"`

	// DnsProviderID is the CertDax DNS provider ID (required for ACME dns-01 challenges).
	// +optional
	DnsProviderID int `json:"dnsProviderId,omitempty"`

	// CaID is the CertDax CA certificate ID to sign with (for type=selfsigned).
	// +optional
	CaID int `json:"caId,omitempty"`

	// IsCA creates a CA certificate instead of a regular certificate.
	// +optional
	IsCA bool `json:"isCA,omitempty"`

	// AutoRenew enables automatic renewal of the certificate.
	// +optional
	// +kubebuilder:default=true
	AutoRenew bool `json:"autoRenew,omitempty"`
	// ReuseKey keeps the private key on renewal (type=acme), for a key that is
	// pinned elsewhere, e.g. a DANE TLSA "3 1 1" record of a mail server.
	// +optional
	ReuseKey bool `json:"reuseKey,omitempty"`

	// ValidityDays is the number of days the self-signed certificate is valid.
	// +optional
	// +kubebuilder:default=365
	ValidityDays int `json:"validityDays,omitempty"`

	// KeyType is the private key algorithm for self-signed certificates: "rsa" or "ec".
	// Empty means the CertDax default (rsa).
	// +optional
	// +kubebuilder:validation:Enum=rsa;ec
	KeyType string `json:"keyType,omitempty"`

	// KeySize is the key size: 2048/3072/4096 for rsa, 256/384 for ec.
	// Empty means 4096 for rsa and 256 for ec.
	// +optional
	KeySize int `json:"keySize,omitempty"`

	// Country is the ISO 3166-1 alpha-2 country code for the certificate subject (e.g. "NL").
	// +optional
	Country string `json:"country,omitempty"`

	// State is the state or province for the certificate subject.
	// +optional
	State string `json:"state,omitempty"`

	// Locality is the city or locality for the certificate subject.
	// +optional
	Locality string `json:"locality,omitempty"`

	// Organization is the organization name for the certificate subject.
	// +optional
	Organization string `json:"organization,omitempty"`

	// OrganizationalUnit is the department or OU for the certificate subject.
	// +optional
	OrganizationalUnit string `json:"organizational_unit,omitempty"`
}

// CertDaxCertificateStatus defines the observed state of CertDaxCertificate.
type CertDaxCertificateStatus struct {
	// Ready indicates whether the TLS secret has been successfully created.
	Ready bool `json:"ready"`

	// CertificateID is the CertDax certificate ID (set by operator after a request).
	// +optional
	CertificateID int `json:"certificateId,omitempty"`

	// SecretName is the name of the created TLS secret.
	// +optional
	SecretName string `json:"secretName,omitempty"`

	// CommonName is the common name from the certificate.
	// +optional
	CommonName string `json:"commonName,omitempty"`

	// ExpiresAt is the certificate expiry timestamp.
	// +optional
	ExpiresAt string `json:"expiresAt,omitempty"`

	// LastSyncedAt is the last time the certificate was synced.
	// +optional
	LastSyncedAt string `json:"lastSyncedAt,omitempty"`

	// Message contains a human-readable status message.
	// +optional
	Message string `json:"message,omitempty"`

	// CertDaxStatus is the certificate's state in CertDax: valid, pending,
	// processing, renewing or error.
	// +optional
	CertDaxStatus string `json:"certdaxStatus,omitempty"`

	// Conditions represent the latest available observations.
	// +optional
	Conditions []metav1.Condition `json:"conditions,omitempty"`
}

// +kubebuilder:object:root=true
// +kubebuilder:subresource:status
// +kubebuilder:printcolumn:name="Type",type=string,JSONPath=`.spec.type`
// +kubebuilder:printcolumn:name="Secret",type=string,JSONPath=`.spec.secretName`
// +kubebuilder:printcolumn:name="Ready",type=boolean,JSONPath=`.status.ready`
// +kubebuilder:printcolumn:name="Expires",type=string,JSONPath=`.status.expiresAt`
// +kubebuilder:printcolumn:name="Age",type=date,JSONPath=`.metadata.creationTimestamp`

// CertDaxCertificate is the Schema for the certdaxcertificates API.
type CertDaxCertificate struct {
	metav1.TypeMeta   `json:",inline"`
	metav1.ObjectMeta `json:"metadata,omitempty"`

	Spec   CertDaxCertificateSpec   `json:"spec,omitempty"`
	Status CertDaxCertificateStatus `json:"status,omitempty"`
}

// +kubebuilder:object:root=true

// CertDaxCertificateList contains a list of CertDaxCertificate.
type CertDaxCertificateList struct {
	metav1.TypeMeta `json:",inline"`
	metav1.ListMeta `json:"metadata,omitempty"`
	Items           []CertDaxCertificate `json:"items"`
}
