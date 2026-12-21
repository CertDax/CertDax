"""The first admin can only be created with the one-time setup token.

Runs the real setup and auth routers against an in-memory SQLite
database. Pure stdlib ``unittest``:

    cd backend && python -m unittest tests.test_setup_token
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402,F401  (registers every table on Base)
from app.api import auth, setup  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services import setup_token  # noqa: E402

ADMIN = {"username": "admin", "email": "admin@example.com", "password": "correct horse"}


class SetupTokenTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(engine)
        self.Session = sessionmaker(bind=engine)

        def _db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app = FastAPI()
        app.include_router(setup.router, prefix="/api/setup")
        app.include_router(auth.router, prefix="/api/auth")
        app.dependency_overrides[get_db] = _db
        self.client = TestClient(app)

        patcher = mock.patch.multiple(settings, SECRET_KEY="test-secret-key", CERTDAX_SETUP_TOKEN="")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _users(self):
        with self.Session() as db:
            return db.query(User).count()

    # -- the token itself -------------------------------------------------

    def test_token_is_derived_from_secret_key_and_stable(self):
        t = setup_token.expected_token()
        self.assertGreaterEqual(len(t), 32)
        self.assertEqual(t, setup_token.expected_token())
        with mock.patch.object(settings, "SECRET_KEY", "another-key"):
            self.assertNotEqual(t, setup_token.expected_token())

    def test_explicit_token_wins(self):
        with mock.patch.object(settings, "CERTDAX_SETUP_TOKEN", "  from-env  "):
            self.assertEqual(setup_token.expected_token(), "from-env")
            self.assertTrue(setup_token.is_valid("from-env"))
            self.assertFalse(setup_token.is_valid(setup_token.expected_token() + "x"))

    def test_no_secret_key_accepts_nothing(self):
        with mock.patch.object(settings, "SECRET_KEY", ""):
            self.assertFalse(setup_token.is_valid(""))
            self.assertFalse(setup_token.is_valid("anything"))

    # -- setup wizard -----------------------------------------------------

    def test_status_says_token_is_required(self):
        data = self.client.get("/api/setup/status").json()
        self.assertTrue(data["needs_setup"])
        self.assertTrue(data["setup_token_required"])

    def test_check_token(self):
        ok = self.client.post("/api/setup/check-token", json={"setup_token": setup_token.expected_token()})
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.client.post("/api/setup/check-token", json={"setup_token": "wrong"}).status_code, 403)
        self.assertEqual(self.client.post("/api/setup/check-token", json={}).status_code, 403)

    def test_complete_without_or_with_wrong_token_is_refused(self):
        for body in ({"admin": ADMIN}, {"admin": ADMIN, "setup_token": "wrong"}):
            r = self.client.post("/api/setup/complete", json=body)
            self.assertEqual(r.status_code, 403, r.text)
            self.assertIn("setup token", r.json()["detail"])
        self.assertEqual(self._users(), 0)

    def test_complete_with_token_works_once(self):
        body = {"admin": ADMIN, "setup_token": setup_token.expected_token()}
        r = self.client.post("/api/setup/complete", json=body)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("access_token", r.json())
        self.assertEqual(self._users(), 1)

        again = self.client.post("/api/setup/complete", json=body)
        self.assertEqual(again.status_code, 400)
        self.assertEqual(self.client.post("/api/setup/check-token", json=body).status_code, 400)
        self.assertFalse(self.client.get("/api/setup/status").json()["setup_token_required"])
        self.assertEqual(self._users(), 1)

    # -- register ---------------------------------------------------------

    def test_register_needs_the_token(self):
        r = self.client.post("/api/auth/register", json=ADMIN)
        self.assertEqual(r.status_code, 403, r.text)
        r = self.client.post("/api/auth/register", json={**ADMIN, "setup_token": "wrong"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self._users(), 0)

        r = self.client.post("/api/auth/register", json={**ADMIN, "setup_token": setup_token.expected_token()})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self._users(), 1)

        r = self.client.post(
            "/api/auth/register",
            json={**ADMIN, "username": "second", "setup_token": setup_token.expected_token()},
        )
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self._users(), 1)

    # -- startup log ------------------------------------------------------

    def test_token_is_logged_only_while_setup_is_pending(self):
        with self.assertLogs("app.services.setup_token", level="WARNING") as logs:
            setup_token.log_if_setup_pending(has_users=False)
        self.assertIn(setup_token.expected_token(), logs.output[0])
        with mock.patch.object(setup_token.logger, "warning") as warn:
            setup_token.log_if_setup_pending(has_users=True)
        warn.assert_not_called()


if __name__ == "__main__":
    unittest.main()
