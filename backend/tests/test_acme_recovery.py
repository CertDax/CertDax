"""ACME certificates from the operator: failures stay visible and recover.

- The operator fetch serves the last issued certificate while a renewal runs
  or after it failed, and reports a failure without a certificate as 409.
- The operator request checks the CA and DNS provider like the dashboard.
- Re-applying a failed request retries it instead of ordering a second one.
- The scheduler releases interrupted issuances and retries failed ones.
- Concurrent first requests share one ACME account row.

Runs against an in-memory SQLite database:

    cd backend && python -m unittest tests.test_acme_recovery
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402,F401  (registers every table on Base)
from app.api import k8s  # noqa: E402
from app.database import Base  # noqa: E402
from app.models.ca_group_account import CaGroupAccount  # noqa: E402
from app.models.certificate import Certificate, CertificateAuthority  # noqa: E402
from app.models.provider import DnsProvider  # noqa: E402
from app.services import certificate_service, scheduler  # noqa: E402

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
OLD = NOW - timedelta(hours=2)


class DbTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine)
        self.db = self.Session()
        self.addCleanup(self.db.close)

    def add(self, obj):
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    def cert(self, **kw):
        base = dict(common_name="web.example.nl", ca_id=1, dns_provider_id=1, status="valid",
                    group_id=1, auto_renew=True, created_at=OLD, updated_at=OLD)
        base.update(kw)
        return self.add(Certificate(**base))


class FetchTests(DbTest):
    def setUp(self):
        super().setUp()
        for target, value in (
            ("visible_group_ids", lambda db, user, kind: [1]),
        ):
            p = mock.patch.object(k8s, target, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(k8s.secret_store, "decrypt_private_key", return_value="KEY")
        p.start()
        self.addCleanup(p.stop)
        self.user = SimpleNamespace(id=1, group_id=1)

    def fetch(self, cert):
        return k8s.get_acme_certificate(cert.id, db=self.db, user=self.user)

    def material(self, **kw):
        return self.cert(certificate_pem="LEAF", chain_pem="INTER", private_key_pem_encrypted="enc", **kw)

    def test_valid_is_served(self):
        got = self.fetch(self.material())
        self.assertEqual((got["certificate_pem"], got["chain_pem"], got["status"]), ("LEAF", "INTER", "valid"))
        self.assertIsNone(got["error_message"])

    def test_renewal_in_progress_serves_last_certificate(self):
        for status in ("renewing", "processing", "pending"):
            got = self.fetch(self.material(status=status))
            self.assertEqual((got["certificate_pem"], got["status"]), ("LEAF", status))

    def test_failed_renewal_serves_last_certificate_with_reason(self):
        got = self.fetch(self.material(status="error", error_message="RFC 2136 UPDATE failed: REFUSED"))
        self.assertEqual(got["certificate_pem"], "LEAF")
        self.assertEqual(got["error_message"], "RFC 2136 UPDATE failed: REFUSED")

    def test_failed_first_request_is_409_with_reason(self):
        with self.assertRaises(HTTPException) as e:
            self.fetch(self.cert(status="error", error_message="No contact email address configured."))
        self.assertEqual(e.exception.status_code, 409)
        self.assertIn("No contact email", e.exception.detail)

    def test_not_yet_issued_stays_400(self):
        # The operator (also older versions) recognises this text.
        with self.assertRaises(HTTPException) as e:
            self.fetch(self.cert(status="processing"))
        self.assertEqual(e.exception.status_code, 400)
        self.assertIn("not yet issued", e.exception.detail)

    def test_revoked_and_expired_are_not_served(self):
        for status in ("revoked", "expired"):
            with self.assertRaises(HTTPException) as e:
                self.fetch(self.material(status=status))
            self.assertEqual(e.exception.status_code, 400)


class RequestTests(DbTest):
    def setUp(self):
        super().setUp()
        self.trigger = mock.Mock()
        patches = [
            mock.patch.object(k8s, "visible_group_ids", lambda db, user, kind: [user.group_id] if user.group_id else []),
            mock.patch.object(certificate_service, "trigger_certificate_request", self.trigger),
            mock.patch("app.services.email_service.notify_certificate_requested"),
            mock.patch("app.services.notification_service.create_notification"),
            mock.patch("app.utils.time.format_now", return_value="now"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.add(CertificateAuthority(id=1, name="LE staging", directory_url="https://le/1", group_id=None, is_active=True))
        self.add(CertificateAuthority(id=2, name="Other group CA", directory_url="https://le/2", group_id=2, is_active=True))
        self.add(CertificateAuthority(id=3, name="Disabled", directory_url="https://le/3", group_id=None, is_active=False))
        self.add(DnsProvider(id=1, name="Technitium", provider_type="technitium", group_id=1))
        self.add(DnsProvider(id=2, name="Not ours", provider_type="technitium", group_id=2))
        self.user = SimpleNamespace(id=1, group_id=1, display_name="op", username="op")

    def request(self, user=None, **kw):
        body = dict(type="acme", common_name="web.example.nl", provider_id=1, dns_provider_id=1)
        body.update(kw)
        return k8s.request_certificate_from_operator(
            k8s.K8sCertificateRequestBody(**body), db=self.db, user=user or self.user)

    def status_of(self, call):
        with self.assertRaises(HTTPException) as e:
            call()
        return e.exception.status_code, e.exception.detail

    def test_allowed_request_is_created(self):
        got = self.request()
        self.assertEqual(got["status"], "pending")
        self.trigger.assert_called_once_with(got["id"])

    def test_ca_of_another_group_is_refused(self):
        self.assertEqual(self.status_of(lambda: self.request(provider_id=2))[0], 404)

    def test_disabled_ca_is_refused(self):
        code, detail = self.status_of(lambda: self.request(provider_id=3))
        self.assertEqual(code, 400)
        self.assertIn("disabled", detail)

    def test_dns_provider_of_another_group_is_refused(self):
        self.assertEqual(self.status_of(lambda: self.request(dns_provider_id=2))[0], 404)

    def test_dns_provider_is_required(self):
        self.assertEqual(self.status_of(lambda: self.request(dns_provider_id=None))[0], 400)

    def test_user_without_group_gets_a_clear_403(self):
        code, detail = self.status_of(lambda: self.request(user=SimpleNamespace(id=2, group_id=None)))
        self.assertEqual(code, 403)
        self.assertIn("group", detail)
        self.trigger.assert_not_called()

    def test_reapplying_a_failed_request_retries_it(self):
        first = self.request()
        row = self.db.get(Certificate, first["id"])
        row.status, row.error_message = "error", "timeout"
        self.db.commit()
        self.trigger.reset_mock()
        again = self.request()
        self.assertEqual(again["id"], first["id"])
        self.assertEqual(again["status"], "renewing")
        self.trigger.assert_called_once_with(first["id"])
        self.assertEqual(self.db.query(Certificate).count(), 1)


class RecoveryTests(DbTest):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(scheduler, "SessionLocal", self.Session)
        p.start()
        self.addCleanup(p.stop)
        self.trigger = mock.Mock()

    def run_recovery(self):
        return scheduler._do_recover_acme_certificates(now=NOW, _trigger=self.trigger)

    def status(self, cert):
        self.db.expire_all()
        return self.db.get(Certificate, cert.id).status

    def test_interrupted_issuance_is_released_and_retried(self):
        stuck = self.cert(status="processing")
        done = self.run_recovery()
        self.assertEqual(done["interrupted"], [stuck.id])
        self.assertEqual(done["retried"], [stuck.id])
        self.assertEqual(self.status(stuck), "renewing")
        self.trigger.assert_called_once_with(stuck.id)

    def test_interrupted_without_auto_renew_waits_for_renew_button(self):
        stuck = self.cert(status="processing", auto_renew=False)
        self.run_recovery()
        self.assertEqual(self.status(stuck), "error")
        self.assertIn("press Renew", self.db.get(Certificate, stuck.id).error_message)
        self.trigger.assert_not_called()

    def test_running_issuance_is_left_alone(self):
        busy = self.cert(status="processing", updated_at=NOW - timedelta(minutes=5))
        self.assertEqual(self.run_recovery(), {"interrupted": [], "restarted": [], "retried": []})
        self.assertEqual(self.status(busy), "processing")

    def test_never_started_request_is_started(self):
        lost = self.cert(status="pending")
        self.assertEqual(self.run_recovery()["restarted"], [lost.id])
        self.trigger.assert_called_once_with(lost.id)
        # Not again on the next tick right away
        self.trigger.reset_mock()
        self.assertEqual(scheduler._do_recover_acme_certificates(
            now=NOW + timedelta(minutes=15), _trigger=self.trigger)["restarted"], [])

    def test_failed_request_is_retried_after_backoff(self):
        recent = self.cert(status="error", last_renewal_attempt=NOW - timedelta(hours=1))
        due = self.cert(status="error", last_renewal_attempt=NOW - timedelta(hours=13))
        manual = self.cert(status="error", auto_renew=False, last_renewal_attempt=OLD - timedelta(days=2))
        self.assertEqual(self.run_recovery()["retried"], [due.id])
        self.assertEqual((self.status(recent), self.status(due), self.status(manual)),
                         ("error", "renewing", "error"))

    def test_valid_revoked_and_ownership_wait_are_untouched(self):
        for status in ("valid", "revoked", "expired", "awaiting_dns_ownership"):
            self.cert(status=status)
        self.assertEqual(self.run_recovery(), {"interrupted": [], "restarted": [], "retried": []})
        self.trigger.assert_not_called()

    def test_status_transition_bumps_updated_at(self):
        # process_certificate_request moves to "processing" with a bulk
        # update; the stale check relies on that refreshing updated_at.
        c = self.cert(status="pending")
        self.db.query(Certificate).filter(Certificate.id == c.id).update(
            {"status": "processing"}, synchronize_session="fetch")
        self.db.commit()
        self.db.expire_all()
        updated = scheduler._ensure_utc(self.db.get(Certificate, c.id).updated_at)
        self.assertNotEqual(updated, OLD)


class GroupAccountTests(DbTest):
    def test_creates_when_missing(self):
        acct = certificate_service._claim_group_account(self.db, 1, 1)
        self.db.commit()
        self.assertIsNotNone(acct.id)

    def test_concurrent_creation_uses_the_existing_row(self):
        other = self.Session()
        winner = CaGroupAccount(ca_id=1, group_id=1, account_key_pem="vault:ref", account_url="https://acct/1")
        other.add(winner)
        other.commit()
        winner_id = winner.id
        other.close()
        # This session has not seen the row yet, like a second worker.
        acct = certificate_service._claim_group_account(self.db, 1, 1)
        self.assertEqual((acct.id, acct.account_key_pem, acct.account_url), (winner_id, "vault:ref", "https://acct/1"))
        # The session is still usable after the failed insert.
        self.db.commit()
        self.assertEqual(self.db.query(CaGroupAccount).count(), 1)


if __name__ == "__main__":
    unittest.main()
