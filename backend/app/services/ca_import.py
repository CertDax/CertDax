"""Import an existing CA (certificate + private key) into CertDax.

Used to move a CA that already exists elsewhere (for example a cert-manager
lab CA that every machine already trusts) into CertDax without changing the
trust chain: CertDax keeps the same key, so certificates it signs chain to
the CA the clients already trust.

Only self-signed root CAs are accepted. An intermediate would need its parent
in every chain CertDax hands out, which the self-signed model does not track.

This module only parses and validates; it never logs or returns key material.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509.oid import NameOID

# Same sizes CertDax can generate (and sign with) itself, plus RSA 3072.
RSA_SIZES = (2048, 3072, 4096)
EC_SIZES = (256, 384)

MAX_PEM_BYTES = 64 * 1024


class CaImportError(ValueError):
    """The supplied certificate or key cannot be imported (message is safe to show)."""


@dataclass
class ParsedCa:
    common_name: str
    organization: str | None
    organizational_unit: str | None
    country: str | None
    state: str | None
    locality: str | None
    key_type: str  # "rsa" or "ec"
    key_size: int
    validity_days: int
    not_before: datetime
    not_after: datetime
    fingerprint_sha256: str
    certificate_pem: str
    private_key_pem: str  # unencrypted PKCS#8, to be encrypted by secret_store


def _attr(name: x509.Name, oid: x509.ObjectIdentifier) -> str | None:
    values = name.get_attributes_for_oid(oid)
    if not values:
        return None
    value = values[0].value
    return value if isinstance(value, str) else value.decode(errors="replace")


def _load_single_cert(pem: str) -> x509.Certificate:
    if len(pem.encode()) > MAX_PEM_BYTES:
        raise CaImportError("Certificate PEM is too large")
    try:
        certs = x509.load_pem_x509_certificates(pem.strip().encode())
    except ValueError as exc:
        raise CaImportError("The certificate is not a valid PEM certificate") from exc
    if len(certs) != 1:
        raise CaImportError(
            f"Expected exactly one certificate, found {len(certs)}: paste only the CA certificate itself"
        )
    return certs[0]


def _load_key(pem: str, password: str | None):
    if len(pem.encode()) > MAX_PEM_BYTES:
        raise CaImportError("Private key PEM is too large")
    try:
        return serialization.load_pem_private_key(
            pem.strip().encode(), password=password.encode() if password else None
        )
    except TypeError as exc:
        # Encrypted key without password, or a password for an unencrypted key
        raise CaImportError(
            "The private key is encrypted: enter its password"
            if not password
            else "The private key is not encrypted: leave the password empty"
        ) from exc
    except ValueError as exc:
        raise CaImportError(
            "The private key cannot be read (wrong password, or not a PEM private key)"
        ) from exc


def _verify_self_signed(cert: x509.Certificate) -> None:
    if cert.issuer != cert.subject:
        raise CaImportError(
            "Only self-signed root CAs can be imported (this certificate was issued by another CA)"
        )
    public_key = cert.public_key()
    sig_hash = cert.signature_hash_algorithm
    if sig_hash is None:
        raise CaImportError("Unsupported signature algorithm")
    try:
        if isinstance(public_key, rsa.RSAPublicKey):
            public_key.verify(cert.signature, cert.tbs_certificate_bytes, padding.PKCS1v15(), sig_hash)
        elif isinstance(public_key, ec.EllipticCurvePublicKey):
            public_key.verify(cert.signature, cert.tbs_certificate_bytes, ec.ECDSA(sig_hash))
        else:
            raise CaImportError("Only RSA and EC keys are supported")
    except InvalidSignature as exc:
        raise CaImportError("The certificate's self-signature is invalid") from exc


def parse_ca_import(
    certificate_pem: str,
    private_key_pem: str,
    private_key_password: str | None = None,
    now: datetime | None = None,
) -> ParsedCa:
    """Validate a CA certificate and its private key. Raises CaImportError."""
    now = now or datetime.now(timezone.utc)
    cert = _load_single_cert(certificate_pem)

    try:
        bc = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
    except x509.ExtensionNotFound as exc:
        raise CaImportError("This is not a CA certificate (no Basic Constraints)") from exc
    if not bc.ca:
        raise CaImportError("This is not a CA certificate (Basic Constraints CA:FALSE)")
    try:
        ku = cert.extensions.get_extension_for_class(x509.KeyUsage).value
        if not ku.key_cert_sign:
            raise CaImportError("This CA certificate may not sign certificates (Key Usage without keyCertSign)")
    except x509.ExtensionNotFound:
        pass  # Key Usage is optional for a root

    _verify_self_signed(cert)

    if cert.not_valid_after_utc <= now:
        raise CaImportError("This CA certificate has expired")

    key = _load_key(private_key_pem, private_key_password)
    if isinstance(key, rsa.RSAPrivateKey):
        key_type, key_size = "rsa", key.key_size
        if key_size not in RSA_SIZES:
            raise CaImportError(f"RSA key size {key_size} is not supported (2048, 3072 or 4096)")
    elif isinstance(key, ec.EllipticCurvePrivateKey):
        key_type, key_size = "ec", key.curve.key_size
        if key_size not in EC_SIZES or not isinstance(key.curve, (ec.SECP256R1, ec.SECP384R1)):
            raise CaImportError("Only EC keys on P-256 or P-384 are supported")
    else:
        raise CaImportError("Only RSA and EC keys are supported")

    pub = serialization.PublicFormat.SubjectPublicKeyInfo
    der = serialization.Encoding.DER
    if key.public_key().public_bytes(der, pub) != cert.public_key().public_bytes(der, pub):
        raise CaImportError("The private key does not belong to this certificate")

    subject = cert.subject
    fingerprint = cert.fingerprint(hashes.SHA256()).hex()
    common_name = _attr(subject, NameOID.COMMON_NAME) or f"Imported CA {fingerprint[:12]}"
    country = _attr(subject, NameOID.COUNTRY_NAME)

    return ParsedCa(
        common_name=common_name[:255],
        organization=_attr(subject, NameOID.ORGANIZATION_NAME),
        organizational_unit=_attr(subject, NameOID.ORGANIZATIONAL_UNIT_NAME),
        country=country[:2] if country else None,
        state=_attr(subject, NameOID.STATE_OR_PROVINCE_NAME),
        locality=_attr(subject, NameOID.LOCALITY_NAME),
        key_type=key_type,
        key_size=key_size,
        validity_days=max(1, (cert.not_valid_after_utc - cert.not_valid_before_utc).days),
        not_before=cert.not_valid_before_utc,
        not_after=cert.not_valid_after_utc,
        fingerprint_sha256=fingerprint,
        certificate_pem=cert.public_bytes(serialization.Encoding.PEM).decode(),
        private_key_pem=key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode(),
    )


def fingerprint_of(certificate_pem: str | None) -> str | None:
    """SHA-256 fingerprint (hex) of a stored PEM certificate, or None if unreadable."""
    if not certificate_pem:
        return None
    try:
        return x509.load_pem_x509_certificate(certificate_pem.encode()).fingerprint(hashes.SHA256()).hex()
    except ValueError:
        return None
