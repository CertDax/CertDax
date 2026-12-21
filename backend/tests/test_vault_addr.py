"""Regression tests for the OpenBao URL in agent/operator enrolment bundles.

In direct mode INSTALL_BOOTSTRAP_URL is plain HTTP (``http://host:8081``),
which only redirects to ``https://host:10443``. The bundle must point
agents at HTTPS, or the wrap token travels in clear text and the agent
does not trust the internal CA after the redirect.

Pure stdlib ``unittest``:

    cd backend && python -m unittest tests.test_vault_addr
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import settings  # noqa: E402
from app.services import agent_enrolment, operator_enrolment, vault_addr  # noqa: E402

AGENT_URL = "https://certdax-test.example:10443"


class ResolveVaultAddrTests(unittest.TestCase):
    def _call(self, backend_url=AGENT_URL, wizard="", **env):
        values = {
            "VAULT_AGENT_ADDR": "",
            "INSTALL_BOOTSTRAP_URL": "",
            "API_BASE_URL": "",
            "VAULT_ADDR": "http://openbao:8200",
        }
        values.update(env)
        with mock.patch.multiple(settings, **values), \
                mock.patch.object(vault_addr, "_setup_wizard_url", return_value=wizard):
            return vault_addr.resolve_vault_addr(backend_url)

    def test_direct_mode_skips_plain_http_bootstrap(self):
        r = self._call(INSTALL_BOOTSTRAP_URL="http://certdax-test.example:8081")
        self.assertEqual(r, AGENT_URL + "/openbao")

    def test_https_bootstrap_wins_over_agent_port(self):
        r = self._call(INSTALL_BOOTSTRAP_URL="https://certdax.example/")
        self.assertEqual(r, "https://certdax.example/openbao")

    def test_https_api_base_url_before_agent_port(self):
        r = self._call(
            INSTALL_BOOTSTRAP_URL="http://certdax-test.example:8081",
            API_BASE_URL="https://certdax.example",
        )
        self.assertEqual(r, "https://certdax.example/openbao")

    def test_setup_wizard_url_when_env_is_empty(self):
        r = self._call(wizard="https://wizard.example/")
        self.assertEqual(r, "https://wizard.example/openbao")

    def test_explicit_override_is_used_as_is(self):
        r = self._call(
            VAULT_AGENT_ADDR="http://vault.internal:8200",
            INSTALL_BOOTSTRAP_URL="https://certdax.example",
        )
        self.assertEqual(r, "http://vault.internal:8200")

    def test_plain_http_only_dev_setup(self):
        r = self._call(backend_url="http://localhost:8000", INSTALL_BOOTSTRAP_URL="http://localhost:8081")
        self.assertEqual(r, "http://localhost:8081/openbao")

    def test_nothing_configured_falls_back_to_vault_addr(self):
        self.assertEqual(self._call(backend_url=""), "http://openbao:8200")

    def test_agent_and_operator_bundles_use_the_same_rules(self):
        env = {"INSTALL_BOOTSTRAP_URL": "http://certdax-test.example:8081"}
        with mock.patch.multiple(settings, VAULT_AGENT_ADDR="", API_BASE_URL="", **env):
            self.assertEqual(agent_enrolment._resolve_vault_addr(AGENT_URL), AGENT_URL + "/openbao")
            self.assertEqual(operator_enrolment._resolve_vault_addr(AGENT_URL), AGENT_URL + "/openbao")


if __name__ == "__main__":
    unittest.main()
