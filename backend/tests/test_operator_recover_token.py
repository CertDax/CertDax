"""K8s operator Vault token recovery and periodic-token enrolment.

Pure stdlib ``unittest``:

    cd backend && python -m unittest tests.test_operator_recover_token
"""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import HTTPException  # noqa: E402

from app.api import k8s_operator  # noqa: E402
from app.services import operator_enrolment  # noqa: E402


class _FakeQuery:
    def __init__(self, row):
        self._row = row

    def filter(self, *_a, **_k):
        return self

    def first(self):
        return self._row


class _FakeDB:
    def __init__(self, row):
        self._row = row
        self.committed = False

    def query(self, _model):
        return _FakeQuery(self._row)

    def commit(self):
        self.committed = True


def _request(headers=None, scope_cn=None):
    scope = {"client_cert_cn": scope_cn} if scope_cn else {}
    return SimpleNamespace(scope=scope, headers=headers or {})


class GetOperatorMtlsTests(unittest.TestCase):
    def test_requires_client_cert(self):
        with self.assertRaises(HTTPException) as ctx:
            k8s_operator.get_k8s_operator_mtls(_request(), _FakeDB(SimpleNamespace(id=4)))
        self.assertEqual(ctx.exception.status_code, 401)

    def test_bearer_header_alone_is_not_enough(self):
        req = _request(headers={"authorization": "Bearer k8s_whatever"})
        with self.assertRaises(HTTPException) as ctx:
            k8s_operator.get_k8s_operator_mtls(req, _FakeDB(SimpleNamespace(id=4)))
        self.assertEqual(ctx.exception.status_code, 401)

    def test_failed_verification_is_rejected(self):
        req = _request(headers={
            "x-ssl-client-verify": "FAILED:unable to verify",
            "x-ssl-client-s-dn": "CN=4.operators.certdax.internal",
        })
        with self.assertRaises(HTTPException):
            k8s_operator.get_k8s_operator_mtls(req, _FakeDB(SimpleNamespace(id=4)))

    def test_agent_cert_is_rejected(self):
        req = _request(scope_cn="4.agents.certdax.internal")
        with self.assertRaises(HTTPException):
            k8s_operator.get_k8s_operator_mtls(req, _FakeDB(SimpleNamespace(id=4)))

    def test_unknown_operator_is_rejected(self):
        req = _request(scope_cn="4.operators.certdax.internal")
        with self.assertRaises(HTTPException) as ctx:
            k8s_operator.get_k8s_operator_mtls(req, _FakeDB(None))
        self.assertEqual(ctx.exception.status_code, 401)

    def test_valid_cert_resolves_operator(self):
        op = SimpleNamespace(id=4)
        req = _request(headers={
            "x-ssl-client-verify": "SUCCESS",
            "x-ssl-client-s-dn": "CN=4.operators.certdax.internal",
        })
        self.assertIs(k8s_operator.get_k8s_operator_mtls(req, _FakeDB(op)), op)


class RecoverTokenTests(unittest.TestCase):
    def test_returns_fresh_bundle_and_commits(self):
        op = SimpleNamespace(id=4)
        db = _FakeDB(op)
        bundle = SimpleNamespace(role_id="r", wrap_token="w", wrap_ttl_seconds=600)
        with mock.patch.object(operator_enrolment, "enrol_operator", return_value=bundle) as enrol:
            out = k8s_operator.operator_recover_token(db=db, operator=op)
        enrol.assert_called_once_with(op)
        self.assertTrue(db.committed)
        self.assertEqual(out, {"role_id": "r", "wrap_token": "w", "wrap_ttl_seconds": 600})


class PeriodicTokenTests(unittest.TestCase):
    def test_operator_approle_uses_periodic_token(self):
        op = SimpleNamespace(id=4, vault_role_name=None)
        fake_vault = mock.MagicMock()
        fake_vault.approle_create.return_value = "role-id"
        fake_vault.approle_generate_wrapped_secret_id.return_value = "wrap"
        fake_vault.pki_ca_chain_pem.return_value = "PEM"
        with mock.patch.object(operator_enrolment, "vault", fake_vault), \
                mock.patch.object(operator_enrolment, "_ensure_backend_url", return_value="https://x"), \
                mock.patch.object(operator_enrolment, "_resolve_vault_addr", return_value="https://x/openbao"):
            operator_enrolment.enrol_operator(op)
        kwargs = fake_vault.approle_create.call_args.kwargs
        self.assertEqual(kwargs["token_period"], operator_enrolment.TOKEN_PERIOD)
        self.assertEqual(kwargs["token_max_ttl"], "0")
        self.assertEqual(kwargs["secret_id_num_uses"], 1)


if __name__ == "__main__":
    unittest.main()
