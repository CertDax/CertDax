import base64
import hashlib
import ipaddress
import json

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.x509.oid import NameOID
from cryptography import x509


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def base64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def base64url_decode(data: str) -> bytes:
    padding = 4 - len(data) % 4
    if padding != 4:
        data += "=" * padding
    return base64.urlsafe_b64decode(data)


def generate_ec_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def generate_rsa_key(key_size: int = 4096) -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=key_size)


def generate_certificate_key(algorithm: str | None):
    """Generate a leaf-certificate keypair.

    ``algorithm`` accepts:
      - ``"ecdsa"`` / ``"ec"`` / ``"ec-p256"`` → ECDSA P-256 (default,
        smaller + faster handshakes; supported by Let's Encrypt and
        every modern client)
      - ``"ec-p384"`` → ECDSA P-384
      - ``"rsa"`` / ``"rsa-2048"`` → RSA 2048
      - ``"rsa-4096"`` → RSA 4096
      - ``None`` or empty → ECDSA P-256
    """
    key = (algorithm or "ecdsa").strip().lower()
    if key in ("ecdsa", "ec", "ec-p256", "p256", "ecdsa-p256"):
        return ec.generate_private_key(ec.SECP256R1())
    if key in ("ec-p384", "p384", "ecdsa-p384"):
        return ec.generate_private_key(ec.SECP384R1())
    if key in ("rsa", "rsa-2048"):
        return rsa.generate_private_key(public_exponent=65537, key_size=2048)
    if key == "rsa-4096":
        return rsa.generate_private_key(public_exponent=65537, key_size=4096)
    # Unknown — fall back to the secure default rather than raising so
    # an old DB row with a stale value doesn't break renewals.
    return ec.generate_private_key(ec.SECP256R1())


def key_matches_algorithm(key, algorithm: str | None) -> bool:
    """True when ``key`` is what ``generate_certificate_key(algorithm)`` would make
    (same type, curve or size). Used to decide whether a stored key may be reused."""
    want = generate_certificate_key_spec(algorithm)
    if want[0] == "ec":
        return isinstance(key, ec.EllipticCurvePrivateKey) and key.curve.name == want[1]
    return isinstance(key, rsa.RSAPrivateKey) and key.key_size == want[1]


def generate_certificate_key_spec(algorithm: str | None) -> tuple[str, object]:
    """("ec", curve name) or ("rsa", bits) for an algorithm name, mirroring
    generate_certificate_key (unknown names fall back to ECDSA P-256)."""
    key = (algorithm or "ecdsa").strip().lower()
    if key in ("ec-p384", "p384", "ecdsa-p384"):
        return ("ec", "secp384r1")
    if key in ("rsa", "rsa-2048"):
        return ("rsa", 2048)
    if key == "rsa-4096":
        return ("rsa", 4096)
    return ("ec", "secp256r1")


def serialize_private_key(key) -> str:
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()


def load_private_key(pem_data: str):
    return serialization.load_pem_private_key(pem_data.encode(), password=None)


def get_jwk(key: ec.EllipticCurvePrivateKey) -> dict:
    public_key = key.public_key()
    numbers = public_key.public_numbers()
    return {
        "crv": "P-256",
        "kty": "EC",
        "x": base64url_encode(numbers.x.to_bytes(32, "big")),
        "y": base64url_encode(numbers.y.to_bytes(32, "big")),
    }


def jwk_thumbprint(key: ec.EllipticCurvePrivateKey) -> str:
    jwk = get_jwk(key)
    thumbprint_input = json.dumps(jwk, sort_keys=True, separators=(",", ":")).encode()
    digest = hashes.Hash(hashes.SHA256())
    digest.update(thumbprint_input)
    return base64url_encode(digest.finalize())


def sign_jws(
    key: ec.EllipticCurvePrivateKey,
    url: str,
    nonce: str,
    payload,
    jwk: dict | None = None,
    kid: str | None = None,
) -> dict:
    header = {"alg": "ES256", "nonce": nonce, "url": url}
    if jwk:
        header["jwk"] = jwk
    elif kid:
        header["kid"] = kid

    protected = base64url_encode(json.dumps(header).encode())

    if payload is None or payload == "":
        payload_b64 = ""
    else:
        payload_b64 = base64url_encode(json.dumps(payload).encode())

    signing_input = f"{protected}.{payload_b64}".encode()
    der_sig = key.sign(signing_input, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der_sig)
    sig_bytes = r.to_bytes(32, "big") + s.to_bytes(32, "big")

    return {
        "protected": protected,
        "payload": payload_b64,
        "signature": base64url_encode(sig_bytes),
    }


def create_csr(
    private_key: rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey,
    domains: list[str],
    custom_oids: list[dict] | None = None,
    country: str | None = None,
    state: str | None = None,
    locality: str | None = None,
    organization: str | None = None,
    organizational_unit: str | None = None,
) -> bytes:
    common_name = domains[0]
    builder = x509.CertificateSigningRequestBuilder()

    name_attrs = [x509.NameAttribute(NameOID.COMMON_NAME, common_name)]
    if country:
        name_attrs.append(x509.NameAttribute(NameOID.COUNTRY_NAME, country))
    if state:
        name_attrs.append(x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, state))
    if locality:
        name_attrs.append(x509.NameAttribute(NameOID.LOCALITY_NAME, locality))
    if organization:
        name_attrs.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME, organization))
    if organizational_unit:
        name_attrs.append(x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, organizational_unit))
    if custom_oids:
        for oid_entry in custom_oids:
            oid_obj = x509.ObjectIdentifier(oid_entry["oid"])
            name_attrs.append(x509.NameAttribute(oid_obj, oid_entry["value"]))
    builder = builder.subject_name(x509.Name(name_attrs))

    san_list = [x509.DNSName(d) for d in domains]
    builder = builder.add_extension(
        x509.SubjectAlternativeName(san_list), critical=False
    )

    if custom_oids:
        eku_oids = [
            e for e in custom_oids
            if e["oid"].startswith("1.3.6.1.5.5.7.3.")
            or e["oid"].startswith("1.3.6.1.4.1.")
        ]
        if eku_oids:
            eku_list = [x509.ObjectIdentifier(e["oid"]) for e in eku_oids]
            builder = builder.add_extension(
                x509.ExtendedKeyUsage(eku_list), critical=False
            )

    csr = builder.sign(private_key, _csr_hash_for_key(private_key))
    return csr.public_bytes(serialization.Encoding.DER)


def _csr_hash_for_key(private_key) -> hashes.HashAlgorithm:
    """Pick a sensible hash for the CSR signature based on the key.

    ECDSA keys must be signed with a hash whose digest is at least the
    curve size (RFC 5480 / SEC1). For RSA we keep SHA-256 — every CA in
    the wild accepts that, while SHA-1 is dead.
    """
    if isinstance(private_key, ec.EllipticCurvePrivateKey):
        bits = private_key.curve.key_size
        if bits >= 384:
            return hashes.SHA384()
    return hashes.SHA256()


def san_entry(value: str) -> x509.GeneralName:
    """Subject Alternative Name for one name: an IP address becomes an
    iPAddress entry, anything else a dNSName.

    TLS clients (browsers, Go, OpenSSL) only match a connection to an IP
    against iPAddress entries, so an IP stored as a dNSName never validates.
    """
    try:
        return x509.IPAddress(ipaddress.ip_address(value))
    except ValueError:
        return x509.DNSName(value)


def authority_key_identifier(ca_cert: x509.Certificate) -> x509.AuthorityKeyIdentifier:
    """Authority Key Identifier for a certificate signed by ca_cert.

    It must equal the CA's own Subject Key Identifier: OpenSSL looks the
    issuer up by that value. CAs made elsewhere (e.g. cert-manager with a
    recent Go, which uses truncated SHA-256) compute their SKI differently
    than cryptography's SHA-1 default, so take it from the CA when present.
    """
    try:
        ski = ca_cert.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value
        return x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(ski)
    except x509.ExtensionNotFound:
        return x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_cert.public_key())  # type: ignore[arg-type]


def san_names(san: x509.SubjectAlternativeName) -> list[str]:
    """DNS names and IP addresses of a SAN extension, as plain strings."""
    return list(san.get_values_for_type(x509.DNSName)) + [
        str(ip) for ip in san.get_values_for_type(x509.IPAddress)
    ]


def parse_certificate_dates(pem_data: str) -> tuple:
    cert = x509.load_pem_x509_certificate(pem_data.encode())
    return cert.not_valid_before_utc, cert.not_valid_after_utc


def parse_certificate_domains(pem_data: str) -> list[str]:
    cert = x509.load_pem_x509_certificate(pem_data.encode())
    domains = []
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        domains = san_names(san.value)
    except x509.ExtensionNotFound:
        cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        if cn:
            domains = [cn[0].value]
    return domains


def parse_certificate_subject_fields(pem_data: str) -> dict[str, str | None] | None:
    """Return certificate subject fields used by UI/API, or None on parse errors."""
    try:
        cert = x509.load_pem_x509_certificate(pem_data.encode())

        def _first_value(oid: x509.ObjectIdentifier) -> str | None:
            attrs = cert.subject.get_attributes_for_oid(oid)
            if not attrs:
                return None
            value = (attrs[0].value or "").strip()
            return value or None

        return {
            "country": _first_value(NameOID.COUNTRY_NAME),
            "state": _first_value(NameOID.STATE_OR_PROVINCE_NAME),
            "locality": _first_value(NameOID.LOCALITY_NAME),
            "organization": _first_value(NameOID.ORGANIZATION_NAME),
            "organizational_unit": _first_value(NameOID.ORGANIZATIONAL_UNIT_NAME),
        }
    except Exception:
        return None
