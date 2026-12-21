import os
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import init_db
from app.api.router import api_router
from app.services.scheduler import start_scheduler, stop_scheduler
from app.services.vault import vault, VaultUnavailable
from app.services.seed import seed_default_cas


def _configure_logging() -> None:
    """Attach a stdout handler to the ``app`` logger hierarchy.

    FastAPI/uvicorn only configure their own loggers, so without this
    the application's ``logging.getLogger(__name__)`` calls (all under
    the ``app.*`` namespace) have no handler: INFO/DEBUG vanish and
    only WARNING+ leak out via the stdlib "last resort" handler. That
    hid background/scheduler activity from `docker compose logs`.

    We configure the ``app`` logger (not root) with ``propagate=False``
    so uvicorn's access logs are untouched and messages aren't
    duplicated. Idempotent: safe to call once per worker process.
    """
    import logging

    level_name = str(getattr(settings, "LOG_LEVEL", "INFO") or "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)

    app_logger = logging.getLogger("app")
    app_logger.setLevel(level)
    app_logger.propagate = False
    # Reuse an existing handler if this runs twice (e.g. reload).
    if not any(getattr(h, "_certdax_stdout", False) for h in app_logger.handlers):
        handler = logging.StreamHandler()  # stderr by default → captured by Docker
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s [%(name)s] %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S%z",
            )
        )
        handler._certdax_stdout = True  # type: ignore[attr-defined]
        app_logger.addHandler(handler)


_configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Validate required settings
    if not settings.SECRET_KEY:
        raise RuntimeError("SECRET_KEY is not set. Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(64))\"")
    os.makedirs("data", exist_ok=True)
    # Vault is mandatory — refuse to start without it. There is no
    # local-crypto fallback; see RFC 0001.
    try:
        vault.connect()
    except VaultUnavailable as exc:
        raise RuntimeError(
            f"Vault is unreachable and required for startup: {exc}"
        ) from exc
    init_db()
    seed_default_cas()
    _log_setup_token()
    _sync_acme_marker()
    _refresh_acme_dns_resolver()
    start_scheduler()
    yield
    stop_scheduler()


def _log_setup_token() -> None:
    """Log the one-time setup token while no admin account exists yet."""
    from app.database import SessionLocal
    from app.models.user import User
    from app.services import setup_token

    with SessionLocal() as db:
        has_users = db.query(User.id).first() is not None
    setup_token.log_if_setup_pending(has_users)


def _sync_acme_marker() -> None:
    """Reconcile the ACME marker file with the DB state on boot.

    The marker volume can be stale across container restarts (volume
    is shared rw with the frontend, so its content survives), and the
    DB is the source of truth. If the operator left ACME on, restore
    the marker; if off, ensure no leftover marker grants access.
    Best-effort: failure is logged but does not abort boot.
    """
    try:
        from app.database import SessionLocal
        from app.models.app_settings import AppSettings
        from app.services import internal_acme_service

        db = SessionLocal()
        try:
            row = db.query(AppSettings).first()
            enabled = bool(row.internal_acme_enabled) if row else False
        finally:
            db.close()
        internal_acme_service._set_marker(enabled)
    except Exception:
        import logging
        logging.getLogger(__name__).exception(
            "Failed to sync ACME marker on startup"
        )


def _refresh_acme_dns_resolver() -> None:
    """Re-resolve the ACME ``dns_resolver`` host on every boot.

    OpenBao only accepts IP literals, so we cache one. Cluster IPs
    are stable for a Service's lifetime but can change across
    deletes/recreates (Helm release replaces, namespace migrations,
    manual ``kubectl delete svc``). Doing this at startup makes
    those events self-healing without operator action; the
    user-triggered EAB path and a periodic scheduler tick close
    the residual gap.

    Best-effort: a failure here must not block boot.
    """
    try:
        from app.services import internal_acme_service
        internal_acme_service.ensure_dns_resolver_fresh()
    except Exception:
        import logging
        logging.getLogger(__name__).exception(
            "Failed to refresh ACME dns_resolver on startup"
        )


app = FastAPI(
    title=settings.APP_NAME,
    description="SSL Certificate Management Dashboard",
    version=os.getenv("APP_VERSION", "0.0.0-dev"),
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
)

# CORS: if CORS_ORIGINS is set in the environment, restrict to that list.
# Otherwise allow any origin. Auth uses bearer tokens (Authorization header),
# not cookies, so allow_credentials=False is safe and lets us use "*".
if settings.CORS_ORIGINS:
    _cors_origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(api_router, prefix="/api")


@app.get("/health")
def health_check():
    # Public, unauthenticated endpoint — used by container/load-balancer
    # health probes and reachable from the internet on port 10443.
    # Intentionally minimal: do NOT leak vault address, auth method,
    # token TTL, or any other internal topology information here.
    # Detailed vault status is available to authenticated callers via
    # /api/settings/* (admin-only).
    return {"status": "ok"}


@app.get("/version")
def get_version():
    return {"version": app.version}


_version_cache: dict = {"data": None, "expires": 0.0}


def _version_gt(a: str, b: str) -> bool:
    """Returns True if version a is greater than version b."""
    def parse(v: str):
        return tuple(int(x) for x in v.lstrip("v").split(".") if x.isdigit())
    try:
        return parse(a) > parse(b)
    except Exception:
        return False


@app.get("/version/check")
async def check_version():
    now = time.time()
    if _version_cache["data"] and now < _version_cache["expires"]:
        return _version_cache["data"]

    current = app.version
    latest = current
    update_available = False
    release_url = ""
    release_name = ""
    release_notes = ""
    security_patch_recommended = False
    security_notice = ""

    if settings.UPDATE_CHECK_URL:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(settings.UPDATE_CHECK_URL)
                resp.raise_for_status()
                data = resp.json()
                if data:
                    release = data[0]
                    latest_tag = release.get("tag_name", current)
                    release_url = release.get("html_url", "")
                    release_name = release.get("name", "") or latest_tag
                    release_notes = release.get("body", "") or ""
                    latest = latest_tag.lstrip("v")
                    update_available = _version_gt(latest, current)
                    if update_available:
                        # Heuristic: mark update as security-relevant when the
                        # latest release metadata mentions CVEs/security terms.
                        # This keeps the UI subtle for regular updates while
                        # clearly nudging operators on likely patch releases.
                        text = " ".join([
                            str(release.get("name", "")),
                            str(release.get("body", "")),
                            str(latest_tag),
                        ]).lower()
                        security_keywords = (
                            "cve",
                            "security",
                            "vulnerability",
                            "patch",
                            "hotfix",
                        )
                        security_patch_recommended = any(k in text for k in security_keywords)
                        if security_patch_recommended:
                            security_notice = "Security patch recommended"
        except Exception:
            pass

    result = {
        "current": current,
        "latest": latest,
        "update_available": update_available,
        "release_url": release_url,
        "release_name": release_name,
        "release_notes": release_notes,
        "security_patch_recommended": security_patch_recommended,
        "security_notice": security_notice,
        "self_update_available": bool(settings.UPDATER_URL and settings.UPDATER_TOKEN),
    }
    _version_cache["data"] = result
    _version_cache["expires"] = now + 3600  # cache for 1 hour
    return result
