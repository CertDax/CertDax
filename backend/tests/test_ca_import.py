"""CA import: only a valid self-signed root CA with its own key is accepted.

Pure stdlib ``unittest``:

    cd backend && python -m unittest tests.test_ca_import
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import NameOID

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.ca_import import CaImportError, fingerprint_of, parse_ca_import  # noqa: E402

NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)


def _name(cn: str) -> x509.Name:
    return x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, cn),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "lab"),
    ])


def _cert(key, issuer_key=None, issuer_name=None, *, ca=True, cn="lab CA", days=3650, key_cert_sign=True, start=None):
    start = start or NOW - timedelta(days=1)
    issuer_key = issuer_key or key
    builder = (
        x509.CertificateBuilder()
        .subject_name(_name(cn))
        .issuer_name(issuer_name or _name(cn))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(start + timedelta(days=days))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, key_encipherment=False, content_commitment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=key_cert_sign,
                crl_sign=key_cert_sign, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
    )
    return builder.sign(issuer_key, hashes.SHA256())


def _pem(cert) -> str:
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def _key_pem(key, password: bytes | None = None) -> str:
    enc = serialization.BestAvailableEncryption(password) if password else serialization.NoEncryption()
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, enc).decode()


class CaImportTest(unittest.TestCase):
    def test_ec_root_like_cert_manager_lab_ca(self):
        key = ec.generate_private_key(ec.SECP256R1())
        cert = _cert(key)
        parsed = parse_ca_import(_pem(cert), _key_pem(key), now=NOW)
        assert parsed.common_name == "lab CA"
        assert parsed.organization == "lab"
        assert (parsed.key_type, parsed.key_size) == ("ec", 256)
        assert parsed.validity_days == 3650
        assert parsed.fingerprint_sha256 == fingerprint_of(_pem(cert))
        # Stored key is unencrypted PKCS#8 of the same key (secret_store encrypts it)
        reloaded = serialization.load_pem_private_key(parsed.private_key_pem.encode(), None)
        assert reloaded.private_numbers() == key.private_numbers()


    def test_rsa_root_with_encrypted_key(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cert = _cert(key)
        parsed = parse_ca_import(_pem(cert), _key_pem(key, b"geheim"), "geheim", now=NOW)
        assert (parsed.key_type, parsed.key_size) == ("rsa", 2048)
        with self.assertRaisesRegex(CaImportError, "encrypted"):
            parse_ca_import(_pem(cert), _key_pem(key, b"geheim"), now=NOW)
        with self.assertRaisesRegex(CaImportError, "cannot be read"):
            parse_ca_import(_pem(cert), _key_pem(key, b"geheim"), "fout", now=NOW)


    def test_key_must_match_certificate(self):
        key = ec.generate_private_key(ec.SECP256R1())
        other = ec.generate_private_key(ec.SECP256R1())
        with self.assertRaisesRegex(CaImportError, "does not belong"):
            parse_ca_import(_pem(_cert(key)), _key_pem(other), now=NOW)


    def test_not_a_ca(self):
        key = ec.generate_private_key(ec.SECP256R1())
        with self.assertRaisesRegex(CaImportError, "CA:FALSE"):
            parse_ca_import(_pem(_cert(key, ca=False)), _key_pem(key), now=NOW)
        with self.assertRaisesRegex(CaImportError, "keyCertSign"):
            parse_ca_import(_pem(_cert(key, key_cert_sign=False)), _key_pem(key), now=NOW)


    def test_intermediate_is_refused(self):
        root_key = ec.generate_private_key(ec.SECP256R1())
        inter_key = ec.generate_private_key(ec.SECP256R1())
        inter = _cert(inter_key, issuer_key=root_key, issuer_name=_name("root"), cn="intermediate")
        with self.assertRaisesRegex(CaImportError, "self-signed root"):
            parse_ca_import(_pem(inter), _key_pem(inter_key), now=NOW)


    def test_expired_and_multiple_certificates(self):
        key = ec.generate_private_key(ec.SECP256R1())
        old = _cert(key, start=NOW - timedelta(days=20), days=10)
        with self.assertRaisesRegex(CaImportError, "expired"):
            parse_ca_import(_pem(old), _key_pem(key), now=NOW)
        cert = _cert(key)
        with self.assertRaisesRegex(CaImportError, "exactly one"):
            parse_ca_import(_pem(cert) + _pem(cert), _key_pem(key), now=NOW)
        with self.assertRaisesRegex(CaImportError, "not a valid PEM"):
            parse_ca_import("geen certificaat", _key_pem(key), now=NOW)


    def test_unsupported_curve(self):
        key = ec.generate_private_key(ec.SECP521R1())
        with self.assertRaisesRegex(CaImportError, "P-256 or P-384"):
            parse_ca_import(_pem(_cert(key)), _key_pem(key), now=NOW)


if __name__ == '__main__':
    unittest.main()


class ImportedCaSignsTest(unittest.TestCase):
    """CertDax signs with the imported key: the leaf must verify against the ORIGINAL CA cert."""

    def test_leaf_chains_to_original_ca(self):
        try:
            from app.api.selfsigned import _generate_ca_signed
            from app.schemas.selfsigned import SelfSignedRequest
        except Exception as exc:  # pragma: no cover - needs the backend's settings
            self.skipTest(f"backend not importable here: {exc}")
        key = ec.generate_private_key(ec.SECP256R1())
        original = _cert(key)
        parsed = parse_ca_import(_pem(original), _key_pem(key), now=NOW)
        leaf_pem, _ = _generate_ca_signed(
            SelfSignedRequest(common_name="portal.lab.example", key_type="ec", key_size=256, validity_days=90),
            parsed.certificate_pem,
            parsed.private_key_pem,
        )
        leaf = x509.load_pem_x509_certificate(leaf_pem.encode())
        self.assertEqual(leaf.issuer, original.subject)
        # Raises if the signature does not verify with the original CA's public key
        leaf.verify_directly_issued_by(original)
