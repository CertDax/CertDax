"""One-time setup token that protects the creation of the first admin.

Until the first user exists, ``POST /api/setup/complete`` and
``POST /api/auth/register`` create an admin account without any other
authentication. Without a token, whoever reaches a fresh install first
could claim it. Both endpoints therefore require this token.

The token is:

1. ``CERTDAX_SETUP_TOKEN`` when set. ``bootstrap.sh`` / ``install.sh``
   generate one in ``.env`` and print it with the dashboard URL.
2. Otherwise derived from ``SECRET_KEY`` with HMAC. Every backend
   replica shares ``SECRET_KEY``, so all replicas accept the same token
   without storing anything, and knowing the token reveals nothing about
   ``SECRET_KEY``. The backend logs it at startup while no user exists.

Once the first user exists both endpoints are closed for good, so the
token no longer grants anything.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging

from fastapi import HTTPException, status

from app.config import settings

logger = logging.getLogger(__name__)

_PURPOSE = b"certdax-setup-token-v1"

MISSING_TOKEN_DETAIL = (
    "A valid setup token is required to create the first admin account. "
    "Find it in the output of the installer, as CERTDAX_SETUP_TOKEN in .env, "
    "or in the backend log (docker compose logs backend | grep 'Setup token')."
)


def expected_token() -> str:
    """The token this installation accepts ("" if none can be built)."""
    explicit = (settings.CERTDAX_SETUP_TOKEN or "").strip()
    if explicit:
        return explicit
    key = (settings.SECRET_KEY or "").encode()
    if not key:
        return ""
    digest = hmac.new(key, _PURPOSE, hashlib.sha256).digest()[:24]
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def is_valid(presented: str | None) -> bool:
    expected = expected_token()
    if not expected or not presented:
        return False
    return hmac.compare_digest(expected.encode(), presented.strip().encode())


def require_valid(presented: str | None) -> None:
    """Raise 403 unless ``presented`` is this installation's setup token."""
    if not is_valid(presented):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=MISSING_TOKEN_DETAIL)


def log_if_setup_pending(has_users: bool) -> None:
    """Print the token at startup while the first admin is still missing."""
    if has_users:
        return
    token = expected_token()
    if not token:
        return
    source = "CERTDAX_SETUP_TOKEN" if (settings.CERTDAX_SETUP_TOKEN or "").strip() else "derived from SECRET_KEY"
    logger.warning(
        "CertDax has no admin account yet. Open the dashboard and enter this "
        "setup token in the setup wizard. Setup token: %s (%s)",
        token,
        source,
    )
