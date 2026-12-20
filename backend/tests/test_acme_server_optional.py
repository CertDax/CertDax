"""The ACME-DNS server (certdax-acme-server) is optional in Docker Compose.

When it is not installed, OpenBao must not be pointed at the missing
resolver (it would reject the ACME config), the Internal DNS switch must
refuse to turn on, and the APIs must tell the dashboard.

Pure stdlib ``unittest``:

    cd backend && python -m unittest tests.test_acme_server_optional
"""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import HTTPException  # noqa: E402

from app.api import internal_dns  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import internal_acme_service as svc  # noqa: E402


class DefaultResolverTests(unittest.TestCase):
    def _resolver(self, explicit, *, installed, env=""):
        with mock.patch.object(settings, "CERTDAX_ACME_SERVER_ENABLED", installed), \
                mock.patch.object(settings, "CERTDAX_ACME_DNS_RESOLVER", env):
            return svc._default_dns_resolver(explicit)

    def test_bundled_resolver_when_installed(self):
        self.assertEqual(self._resolver(None, installed=True), "certdax-acme-server:53")

    def test_system_resolver_when_not_installed(self):
        self.assertEqual(self._resolver(None, installed=False), "")
        self.assertEqual(self._resolver("  ", installed=False), "")

    def test_explicit_values_always_win(self):
        self.assertEqual(self._resolver("10.0.0.5:53", installed=False), "10.0.0.5:53")
        self.assertEqual(self._resolver(None, installed=False, env="10.0.0.6:53"), "10.0.0.6:53")
        self.assertEqual(self._resolver("10.0.0.5:53", installed=True, env="10.0.0.6:53"), "10.0.0.5:53")

    def test_empty_resolver_is_written_as_empty(self):
        self.assertEqual(svc._resolve_dns_resolver(""), "")


class _FakeDB:
    def commit(self):
        pass


class InternalDnsServerTests(unittest.TestCase):
    def setUp(self):
        self.row = SimpleNamespace(internal_dns_enabled=False)
        patcher = mock.patch.object(internal_dns, "_settings", return_value=self.row)
        patcher.start()
        self.addCleanup(patcher.stop)
        audit = mock.patch.object(internal_dns.audit_service, "log_action")
        audit.start()
        self.addCleanup(audit.stop)

    def _set(self, enabled, *, installed):
        with mock.patch.object(settings, "CERTDAX_ACME_SERVER_ENABLED", installed):
            return internal_dns.set_server_state(
                internal_dns.ServerStateRequest(enabled=enabled),
                request=None, admin=None, db=_FakeDB(),
            )

    def test_enabling_without_server_is_refused(self):
        with self.assertRaises(HTTPException) as ctx:
            self._set(True, installed=False)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertIn("ACME_DNS_SERVER=1", ctx.exception.detail)
        self.assertFalse(self.row.internal_dns_enabled)

    def test_disabling_without_server_is_allowed(self):
        self.row.internal_dns_enabled = True
        res = self._set(False, installed=False)
        self.assertFalse(res.enabled)
        self.assertFalse(res.installed)

    def test_enabling_with_server(self):
        res = self._set(True, installed=True)
        self.assertTrue(res.enabled)
        self.assertTrue(res.installed)

    def test_state_reports_installed(self):
        with mock.patch.object(settings, "CERTDAX_ACME_SERVER_ENABLED", False):
            res = internal_dns.get_server_state(admin=None, db=_FakeDB())
        self.assertFalse(res.installed)


class SettingParsingTests(unittest.TestCase):
    """Compose passes ACME_DNS_SERVER (0 or 1) straight through."""

    def test_zero_and_one(self):
        from app.config import Settings

        for raw, want in (("0", False), ("1", True)):
            with mock.patch.dict(os.environ, {"CERTDAX_ACME_SERVER_ENABLED": raw}):
                self.assertIs(Settings().CERTDAX_ACME_SERVER_ENABLED, want)


if __name__ == "__main__":
    unittest.main()
