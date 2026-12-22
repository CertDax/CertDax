"""Key type/size for certificates requested by the K8s operator.

    cd backend && python -m unittest tests.test_k8s_key_type
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, rsa  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from app.api import k8s  # noqa: E402
from app.api.selfsigned import _generate_ca_signed, _generate_self_signed  # noqa: E402
from app.schemas.selfsigned import SelfSignedRequest  # noqa: E402


class KeyParamsTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(k8s._key_params(None, None), ("rsa", 4096))
        self.assertEqual(k8s._key_params("rsa", None), ("rsa", 4096))
        self.assertEqual(k8s._key_params("ec", None), ("ec", 256))
        self.assertEqual(k8s._key_params(" EC ", 384), ("ec", 384))
        self.assertEqual(k8s._key_params("rsa", 2048), ("rsa", 2048))

    def test_rejects_bad_combinations(self):
        for kt, size in (("dsa", None), ("ec", 2048), ("rsa", 256), ("rsa", 1024), ("ec", 521)):
            with self.assertRaises(HTTPException, msg=f"{kt}/{size}") as ctx:
                k8s._key_params(kt, size)
            self.assertEqual(ctx.exception.status_code, 400)

    def test_body_defaults_keep_old_behaviour(self):
        body = k8s.K8sCertificateRequestBody(common_name="x.example")
        self.assertEqual(k8s._key_params(body.key_type, body.key_size), ("rsa", 4096))


class GenerationTests(unittest.TestCase):
    """The key params reach the generator: an EC leaf signed by an RSA CA."""

    def _key(self, pem: str):
        return serialization.load_pem_private_key(pem.encode(), password=None)

    def test_ec_leaf_signed_by_ca(self):
        ca_req = SelfSignedRequest(common_name="test CA", is_ca=True, key_type="rsa", key_size=2048)
        ca_cert_pem, ca_key_pem = _generate_self_signed(ca_req)

        kt, size = k8s._key_params("ec", None)
        leaf_req = SelfSignedRequest(common_name="svc.example", san_domains=["svc.example"], key_type=kt, key_size=size)
        cert_pem, key_pem = _generate_ca_signed(leaf_req, ca_cert_pem, ca_key_pem)

        key = self._key(key_pem)
        self.assertIsInstance(key, ec.EllipticCurvePrivateKey)
        self.assertEqual(key.curve.name, "secp256r1")
        leaf = x509.load_pem_x509_certificate(cert_pem.encode())
        ca = x509.load_pem_x509_certificate(ca_cert_pem.encode())
        leaf.verify_directly_issued_by(ca)

    def test_rsa_2048_leaf(self):
        kt, size = k8s._key_params("rsa", 2048)
        _, key_pem = _generate_self_signed(SelfSignedRequest(common_name="ceph.example", key_type=kt, key_size=size))
        key = self._key(key_pem)
        self.assertIsInstance(key, rsa.RSAPrivateKey)
        self.assertEqual(key.key_size, 2048)


if __name__ == "__main__":
    unittest.main()
