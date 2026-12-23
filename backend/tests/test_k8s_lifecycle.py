"""Renew and delete on behalf of the Kubernetes operator.

The operator renews on a renew-requested annotation and deletes what it
requested with deletePolicy Delete. The endpoints reuse the dashboard's
handlers: same visibility, in-progress and 7-day rules, never a forced
delete, and never a CA certificate.

    cd backend && python -m unittest tests.test_k8s_lifecycle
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
from app.api import certificates, k8s, selfsigned  # noqa: E402
from app.database import Base  # noqa: E402
from app.models.certificate import Certificate  # noqa: E402
from app.models.deployment import AgentCertificate, DeploymentTarget  # noqa: E402
from app.models.selfsigned import SelfSignedCertificate  # noqa: E402

NOW = datetime.now(timezone.utc)


class LifecycleTest(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.addCleanup(self.db.close)
        self.trigger = mock.Mock()
        visible = lambda db, user, kind: [user.group_id]  # noqa: E731
        for p in (
            mock.patch.object(k8s, "visible_group_ids", visible),
            mock.patch.object(certificates, "visible_group_ids", visible),
            mock.patch.object(selfsigned, "visible_group_ids", visible),
            mock.patch.object(certificates, "trigger_certificate_request", self.trigger),
            mock.patch("app.services.email_service.notify_certificate_deleted"),
            mock.patch("app.services.email_service.notify_selfsigned_deleted"),
            mock.patch("app.services.notification_service.create_notification"),
            mock.patch("app.utils.time.format_now", return_value="now"),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.user = SimpleNamespace(id=1, group_id=1, display_name="op", username="op")

    def add(self, obj):
        self.db.add(obj)
        self.db.commit()
        self.db.refresh(obj)
        return obj

    def acme(self, **kw):
        base = dict(common_name="web.example.nl", ca_id=1, status="valid", group_id=1,
                    issued_at=NOW - timedelta(days=30), expires_at=NOW + timedelta(days=60))
        base.update(kw)
        return self.add(Certificate(**base))

    def ss(self, **kw):
        base = dict(common_name="web.lab", group_id=1, is_ca=False)
        base.update(kw)
        return self.add(SelfSignedCertificate(**base))

    def refused(self, call):
        with self.assertRaises(HTTPException) as e:
            call()
        return e.exception.status_code, str(e.exception.detail)

    # ---- renew
    def test_acme_renew_starts_a_renewal(self):
        c = self.acme()
        self.assertEqual(k8s.renew_for_operator("acme", c.id, db=self.db, user=self.user)["status"], "renewing")
        self.trigger.assert_called_once_with(c.id)
        self.db.expire_all()
        self.assertEqual(self.db.get(Certificate, c.id).status, "renewing")

    def test_acme_renew_keeps_the_dashboard_rules(self):
        fresh = self.acme(issued_at=NOW - timedelta(days=2))
        code, detail = self.refused(lambda: k8s.renew_for_operator("acme", fresh.id, db=self.db, user=self.user))
        self.assertEqual(code, 400)
        self.assertIn("7 days", detail)
        busy = self.acme(status="processing")
        self.assertEqual(self.refused(lambda: k8s.renew_for_operator("acme", busy.id, db=self.db, user=self.user))[0], 400)
        theirs = self.acme(group_id=2)
        self.assertEqual(self.refused(lambda: k8s.renew_for_operator("acme", theirs.id, db=self.db, user=self.user))[0], 404)
        self.trigger.assert_not_called()

    def test_selfsigned_renew_uses_the_dashboard_handler(self):
        c = self.ss()
        with mock.patch.object(selfsigned, "renew_self_signed") as renew:
            k8s.renew_for_operator("selfsigned", c.id, db=self.db, user=self.user)
        renew.assert_called_once()
        self.assertEqual(renew.call_args.args[0], c.id)

    def test_ca_is_never_renewed_or_deleted(self):
        ca = self.ss(common_name="lab CA", is_ca=True)
        self.assertEqual(self.refused(lambda: k8s.renew_for_operator("selfsigned", ca.id, db=self.db, user=self.user))[0], 409)
        self.assertEqual(self.refused(lambda: k8s.delete_for_operator("selfsigned", ca.id, db=self.db, user=self.user))[0], 409)
        self.assertIsNotNone(self.db.get(SelfSignedCertificate, ca.id))

    def test_unknown_type_is_404(self):
        self.assertEqual(self.refused(lambda: k8s.renew_for_operator("x", 1, db=self.db, user=self.user))[0], 404)
        self.assertEqual(self.refused(lambda: k8s.delete_for_operator("x", 1, db=self.db, user=self.user))[0], 404)

    # ---- delete
    def test_acme_delete_removes_it(self):
        c = self.acme()
        k8s.delete_for_operator("acme", c.id, db=self.db, user=self.user)
        self.db.expire_all()
        self.assertIsNone(self.db.get(Certificate, c.id))

    def test_delete_of_another_groups_certificate_is_404(self):
        c = self.acme(group_id=2)
        self.assertEqual(self.refused(lambda: k8s.delete_for_operator("acme", c.id, db=self.db, user=self.user))[0], 404)
        self.assertIsNotNone(self.db.get(Certificate, c.id))

    def test_certificate_used_by_an_agent_is_never_forced(self):
        c = self.acme()
        target = self.add(DeploymentTarget(name="nas", hostname="nas.lab", group_id=1))
        self.add(AgentCertificate(target_id=target.id, certificate_id=c.id))
        code, _ = self.refused(lambda: k8s.delete_for_operator("acme", c.id, db=self.db, user=self.user))
        self.assertEqual(code, 409)
        self.assertIsNotNone(self.db.get(Certificate, c.id))

    def test_selfsigned_leaf_delete_removes_it(self):
        c = self.ss()
        k8s.delete_for_operator("selfsigned", c.id, db=self.db, user=self.user)
        self.db.expire_all()
        self.assertIsNone(self.db.get(SelfSignedCertificate, c.id))


if __name__ == "__main__":
    unittest.main()
