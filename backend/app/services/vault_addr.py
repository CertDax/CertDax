"""The OpenBao URL shipped to remote agents and Kubernetes operators.

Shared by :mod:`app.services.agent_enrolment` and
:mod:`app.services.operator_enrolment`.
"""

from __future__ import annotations

from app.config import settings


def _setup_wizard_url() -> str:
    try:
        from app.database import SessionLocal
        from app.models.app_settings import AppSettings
        with SessionLocal() as db:
            row = db.query(AppSettings).first()
            if row and row.api_base_url:
                return row.api_base_url.strip()
    except Exception:
        pass
    return ""


def resolve_vault_addr(backend_url: str) -> str:
    """Pick the Vault URL for an enrolment bundle.

    Order of precedence:
      1. ``VAULT_AGENT_ADDR`` (explicit override, e.g. when Vault lives
         on its own subdomain). Used as is.
      2. The first HTTPS URL among ``INSTALL_BOOTSTRAP_URL``,
         ``API_BASE_URL``, the Setup Wizard URL and ``backend_url``
         (``AGENT_BACKEND_URL``), plus ``/openbao``.
      3. The first of those URLs that is set at all, plus ``/openbao``
         (plain-HTTP development setups).
      4. ``VAULT_ADDR`` (Docker-internal) so the field is never empty.

    OpenBao traffic uses AppRole auth, not client mTLS, so the bootstrap
    and dashboard URLs come before the agent port. A plain-HTTP URL is
    skipped while an HTTPS one exists: in direct mode
    ``INSTALL_BOOTSTRAP_URL`` is ``http://host:8081``, which only
    redirects to ``https://host:10443``. An agent pointed there would
    send the wrap token and Vault token in clear text, and would not
    trust the internal CA after the redirect.
    """
    explicit = (settings.VAULT_AGENT_ADDR or "").strip()
    if explicit:
        return explicit

    candidates = [
        (settings.INSTALL_BOOTSTRAP_URL or "").strip(),
        (settings.API_BASE_URL or "").strip(),
    ]
    if not any(candidates):
        candidates.append(_setup_wizard_url())
    candidates.append((backend_url or "").strip())
    candidates = [c.rstrip("/") for c in candidates if c]

    for url in candidates:
        if url.lower().startswith("https://"):
            return url + "/openbao"
    if candidates:
        return candidates[0] + "/openbao"
    return settings.VAULT_ADDR
