"""Keeping the private key on ACME renewal, and ACME requests from the operator.

    cd backend && python -m unittest tests.test_acme_reuse_key
"""

import asyncio
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, rsa  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from app.api import k8s  # noqa: E402
from app.services import certificate_service  # noqa: E402
from app.services.acme_service import AcmeClient  # noqa: E402
from app.utils.crypto import key_matches_algorithm, serialize_private_key  # noqa: E402


def pub(key):
    return key.public_key().public_bytes(serialization.Encoding.DER,
                                         serialization.PublicFormat.SubjectPublicKeyInfo)


class KeyMatchTests(unittest.TestCase):
    def test_matches(self):
        p256 = ec.generate_private_key(ec.SECP256R1())
        p384 = ec.generate_private_key(ec.SECP384R1())
        r2048 = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.assertTrue(key_matches_algorithm(p256, "ecdsa"))
        self.assertTrue(key_matches_algorithm(p256, None))
        self.assertFalse(key_matches_algorithm(p256, "ec-p384"))
        self.assertTrue(key_matches_algorithm(p384, "ec-p384"))
        self.assertTrue(key_matches_algorithm(r2048, "rsa-2048"))
        self.assertTrue(key_matches_algorithm(r2048, "rsa"))
        self.assertFalse(key_matches_algorithm(r2048, "rsa-4096"))
        self.assertFalse(key_matches_algorithm(r2048, "ecdsa"))


def cert_row(**kw):
    base = dict(id=7, reuse_key=True, private_key_pem_encrypted="enc", status="valid", key_algorithm="ecdsa")
    base.update(kw)
    return SimpleNamespace(**base)


class ReusableKeyTests(unittest.TestCase):
    def setUp(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.pem = serialize_private_key(self.key)
        p = mock.patch.object(certificate_service.secret_store, "decrypt_private_key", return_value=self.pem)
        self.decrypt = p.start()
        self.addCleanup(p.stop)

    def test_reuses_stored_key(self):
        got = certificate_service.reusable_private_key(cert_row())
        self.assertEqual(pub(got), pub(self.key))

    def test_off_means_new_key(self):
        self.assertIsNone(certificate_service.reusable_private_key(cert_row(reuse_key=False)))
        self.decrypt.assert_not_called()

    def test_first_issuance_has_no_key(self):
        self.assertIsNone(certificate_service.reusable_private_key(cert_row(private_key_pem_encrypted=None)))

    def test_revoked_never_reuses(self):
        self.assertIsNone(certificate_service.reusable_private_key(cert_row(status="revoked")))

    def test_changed_algorithm_gets_new_key(self):
        self.assertIsNone(certificate_service.reusable_private_key(cert_row(key_algorithm="rsa-2048")))

    def test_unreadable_key_gets_new_key(self):
        self.decrypt.side_effect = RuntimeError("vault down")
        with self.assertLogs(certificate_service.logger, level="WARNING"):
            self.assertIsNone(certificate_service.reusable_private_key(cert_row()))


class AcmeCsrKeyTests(unittest.TestCase):
    """request_certificate signs the CSR with the given key."""

    def _run(self, private_key):
        client = AcmeClient("https://acme.test/directory")
        client.directory = {"newOrder": "x"}
        seen = {}

        async def create_order(domains, replaces=None):
            return "https://acme.test/order/1", {"authorizations": [], "finalize": "https://acme.test/fin"}

        async def finalize(url, csr_der):
            seen["csr"] = x509.load_der_x509_csr(csr_der)
            return {}

        async def poll(url):
            return {"certificate": "https://acme.test/cert"}

        async def download(url):
            return "-----BEGIN CERTIFICATE-----\nAA==\n-----END CERTIFICATE-----\n"

        with mock.patch.object(client, "create_order", create_order), \
             mock.patch.object(client, "finalize_order", finalize), \
             mock.patch.object(client, "poll_order", poll), \
             mock.patch.object(client, "download_certificate", download):
            key_pem, _, _ = asyncio.run(client.request_certificate(["mail.example.nl"], private_key=private_key))
        return seen["csr"], key_pem

    def test_given_key_is_used(self):
        key = ec.generate_private_key(ec.SECP256R1())
        csr, key_pem = self._run(key)
        self.assertEqual(pub(csr), pub(key))
        self.assertEqual(key_pem, serialize_private_key(key))

    def test_without_key_a_new_one(self):
        key = ec.generate_private_key(ec.SECP256R1())
        csr, _ = self._run(None)
        self.assertNotEqual(pub(csr), pub(key))


def body(**kw):
    data = {"common_name": "mail.example.nl", "type": "acme", "provider_id": 3}
    data.update(kw)
    return k8s.K8sCertificateRequestBody(**data)


class OperatorAcmeTests(unittest.TestCase):
    def test_key_algorithm_defaults_to_ecdsa(self):
        self.assertEqual(k8s._acme_key_algorithm(body()), "ecdsa")

    def test_key_algorithm_mapping(self):
        self.assertEqual(k8s._acme_key_algorithm(body(key_type="ec", key_size=384)), "ec-p384")
        self.assertEqual(k8s._acme_key_algorithm(body(key_type="rsa")), "rsa-2048")
        self.assertEqual(k8s._acme_key_algorithm(body(key_type="rsa", key_size=4096)), "rsa-4096")
        with self.assertRaises(HTTPException):
            k8s._acme_key_algorithm(body(key_type="rsa", key_size=3072))

    def test_reuse_key_field(self):
        self.assertFalse(body().reuse_key)
        self.assertTrue(body(reuse_key=True).reuse_key)

    def test_same_request_matching(self):
        rec = SimpleNamespace(common_name="example.nl", san_domains=json.dumps(["example.nl", "*.example.nl"]),
                              dns_provider_id=4, key_algorithm="ecdsa")
        self.assertTrue(k8s._same_acme_request(rec, ["example.nl", "*.EXAMPLE.nl"], 4, "ec"))
        self.assertFalse(k8s._same_acme_request(rec, ["example.nl"], 4, "ecdsa"))
        self.assertFalse(k8s._same_acme_request(rec, ["example.nl", "*.example.nl"], 5, "ecdsa"))
        self.assertFalse(k8s._same_acme_request(rec, ["example.nl", "*.example.nl"], 4, "rsa-2048"))

    def test_valid_status_is_reusable(self):
        # the old check only looked at "issued"/"pending" while issued certificates are "valid"
        self.assertIn("valid", k8s._ACME_REUSABLE_STATUSES)


if __name__ == "__main__":
    unittest.main()
