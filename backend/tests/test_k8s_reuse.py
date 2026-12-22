"""Reuse of an existing self-signed certificate for a K8s operator request.

    cd backend && python -m unittest tests.test_k8s_reuse
"""

import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.api.k8s import _same_selfsigned_request  # noqa: E402

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


def record(sans, key_type="ec", key_size=256, validity_days=365, age_days=1, naive=False):
    issued = NOW - timedelta(days=age_days)
    expires = issued + timedelta(days=validity_days)
    if naive:
        issued, expires = issued.replace(tzinfo=None), expires.replace(tzinfo=None)
    return SimpleNamespace(san_domains=json.dumps(sans) if sans is not None else None,
                           key_type=key_type, key_size=key_size, validity_days=validity_days,
                           issued_at=issued, expires_at=expires)


def same(rec, cn, sans, key_type="ec", key_size=256, validity_days=365):
    return _same_selfsigned_request(rec, cn, sans, key_type, key_size, validity_days, now=NOW)


class ReuseTests(unittest.TestCase):
    def test_same_request_is_reused(self):
        rec = record(["nas.lab", "10.0.0.5"])
        self.assertTrue(same(rec, "nas.lab", ["10.0.0.5", "nas.lab"]))
        # Order, case and the common name in the list do not matter
        self.assertTrue(same(rec, "nas.lab", ["10.0.0.5"]))
        self.assertTrue(same(record(["A.LAB"]), "x", ["a.lab"]))
        # Dates stored without a time zone (SQLite) count as UTC
        self.assertTrue(same(record(["a.lab"], naive=True), "x", ["a.lab"]))

    def test_changed_ip_gets_a_new_certificate(self):
        rec = record(["nas.lab", "10.0.0.5"])
        self.assertFalse(same(rec, "nas.lab", ["nas.lab", "10.0.0.6"]))
        self.assertFalse(same(rec, "nas.lab", ["nas.lab"]))

    def test_changed_key_or_validity_gets_a_new_certificate(self):
        rec = record(["a.svc"])
        self.assertFalse(same(rec, "a", ["a.svc"], key_type="rsa", key_size=2048))
        self.assertFalse(same(rec, "a", ["a.svc"], key_size=384))
        self.assertFalse(same(rec, "a", ["a.svc"], validity_days=1095))

    def test_ageing_certificate_is_not_handed_out_again(self):
        self.assertTrue(same(record(["a"], validity_days=1095, age_days=500), "x", ["a"], validity_days=1095))
        self.assertFalse(same(record(["a"], validity_days=1095, age_days=600), "x", ["a"], validity_days=1095))
        self.assertFalse(same(record(["a"], age_days=400), "x", ["a"]))  # expired

    def test_no_sans_on_both_sides(self):
        self.assertTrue(same(record(None), "a", None))
        self.assertFalse(same(record(None), "a", ["b"]))

    def test_broken_stored_sans_are_not_reused(self):
        rec = record(None)
        rec.san_domains = "not json"
        self.assertFalse(same(rec, "a", None))


if __name__ == "__main__":
    unittest.main()
