"""Authority Key Identifier of CA-signed certificates must match the CA's SKI.

    cd backend && python -m unittest tests.test_aki
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

from app.api.selfsigned import _generate_ca_signed  # noqa: E402
from app.schemas.selfsigned import SelfSignedRequest  # noqa: E402
from app.utils.crypto import authority_key_identifier  # noqa: E402


def go_style_ca(with_ski=True):
    """A CA like cert-manager makes it with a recent Go: the SKI is the
    leftmost 160 bits of SHA-256 over the public key (RFC 7093), not SHA-1."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "lab lab"),
                      x509.NameAttribute(NameOID.COMMON_NAME, "lab lab CA")])
    spki = key.public_key().public_bytes(serialization.Encoding.X962,
                                         serialization.PublicFormat.UncompressedPoint)
    now = datetime.now(timezone.utc)
    b = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
         .not_valid_after(now + timedelta(days=3650))
         .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
         .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=False, content_commitment=False,
                                      data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                      crl_sign=True, encipher_only=False, decipher_only=False), critical=True))
    ski = hashlib.sha256(spki).digest()[:20]
    if with_ski:
        b = b.add_extension(x509.SubjectKeyIdentifier(ski), critical=False)
    cert = b.sign(key, hashes.SHA256())
    key_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
    return cert, cert.public_bytes(serialization.Encoding.PEM).decode(), key_pem, ski


def leaf_for(ca_pem, ca_key):
    req = SelfSignedRequest(common_name="lab-headlamp.headlamp.svc", key_type="ec", key_size=256)
    cert_pem, _ = _generate_ca_signed(req, ca_pem, ca_key)
    return cert_pem, x509.load_pem_x509_certificate(cert_pem.encode())


class AkiTests(unittest.TestCase):
    def test_aki_is_the_ca_ski(self):
        _, ca_pem, ca_key, ski = go_style_ca()
        _, leaf = leaf_for(ca_pem, ca_key)
        aki = leaf.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier).value
        self.assertEqual(aki.key_identifier, ski)

    def test_ca_without_ski_falls_back_to_its_public_key(self):
        ca, ca_pem, ca_key, _ = go_style_ca(with_ski=False)
        _, leaf = leaf_for(ca_pem, ca_key)
        aki = leaf.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier).value
        self.assertEqual(aki, x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()))
        self.assertEqual(authority_key_identifier(ca), aki)

    @unittest.skipUnless(shutil.which("openssl"), "openssl not installed")
    def test_openssl_verifies_the_chain(self):
        _, ca_pem, ca_key, _ = go_style_ca()
        leaf_pem, _ = leaf_for(ca_pem, ca_key)
        with tempfile.TemporaryDirectory() as d:
            ca_file, leaf_file = os.path.join(d, "ca.crt"), os.path.join(d, "leaf.crt")
            with open(ca_file, "w") as f:
                f.write(ca_pem)
            with open(leaf_file, "w") as f:
                f.write(leaf_pem)
            r = subprocess.run(["openssl", "verify", "-CAfile", ca_file, leaf_file], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
