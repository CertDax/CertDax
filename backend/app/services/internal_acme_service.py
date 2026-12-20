"""Internal ACME server management.

Wraps OpenBao's ACME engine on the dedicated ``pki_acme`` mount. The
mount and CA hierarchy are provisioned by ``app.bootstrap.vault``; this
module is responsible only for the runtime config that flips the
server on/off and the EAB credential CRUD that drives the Settings
page.

Trust scope: ACME-issued certs chain to the ``pki_acme_root`` CA,
which is intentionally distinct from the internal mTLS chain on
``pki_internal``. Operators wanting to trust ACME certs must
explicitly install that root.
"""

from __future__ import annotations

import logging
import os
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.config import settings
from app.services.vault import vault

logger = logging.getLogger(__name__)

# In-memory cache of the IP we last wrote into OpenBao's pki_acme
# ``dns_resolver`` field. Used by ``ensure_dns_resolver_fresh()`` to
# decide whether a re-push to Vault is actually necessary, so the
# pre-flight check on the EAB-creation path stays at a single cheap
# DNS lookup in the steady state.
_last_written_resolver: str | None = None


def _default_dns_resolver(explicit: str | None) -> str:
    """The ``host:port`` OpenBao should use for ``dns-01`` lookups.

    An explicit value (dashboard setting, then the
    ``CERTDAX_ACME_DNS_RESOLVER`` env var) always wins. Otherwise the
    bundled ACME-DNS server, but only when it runs in this deployment:
    pointing OpenBao at a resolver that does not exist would make it
    reject the whole ACME config (it needs an IP literal). An empty
    value means OpenBao's own system resolver.
    """
    return (
        (explicit or "").strip()
        or settings.CERTDAX_ACME_DNS_RESOLVER
        or ("certdax-acme-server:53" if settings.CERTDAX_ACME_SERVER_ENABLED else "")
    )


def _acme_mount() -> str:
    return settings.VAULT_PKI_ACME_MOUNT


def _resolve_dns_resolver(value: str) -> str:
    """OpenBao's pki_acme config rejects hostnames for ``dns_resolver``
    with ``expected IPv4/IPv6 address, likely got hostname``. Accept
    a ``host[:port]`` here and resolve the host to an IP at write
    time. Falls back to the original value on lookup failure so the
    error message OpenBao surfaces still makes sense to the operator.
    """
    v = (value or "").strip()
    if not v:
        return ""
    host, sep, port = v.rpartition(":")
    if not sep or not port.isdigit():
        host, port = v, ""
    # Already an IP literal? Pass through.
    try:
        socket.inet_aton(host)
        return v
    except OSError:
        pass
    if ":" in host:  # crude IPv6 literal check
        return v
    try:
        ip = socket.gethostbyname(host)
    except OSError:
        logger.warning("Could not resolve dns_resolver host %r; passing through", host)
        return v
    return f"{ip}:{port}" if port else ip


def _marker_path() -> Path:
    """Path to the marker file the frontend's ACME listener checks.

    Presence of the file means the dedicated ACME port serves the
    allow-list; absence means every request returns 404 regardless of
    OpenBao state. We use a single file rather than a JSON state blob
    because nginx's ``-f`` test is the simplest gate available.
    """
    return Path(settings.ACME_RUNTIME_DIR) / "enabled"


def _set_marker(enabled: bool) -> None:
    """Create or remove the ACME-enabled marker file. Best-effort.

    Failure to update the marker is logged but doesn't abort the
    OpenBao config write — the OpenBao-level ``enabled=false`` is
    already authoritative for ACME-protocol behaviour. The marker is
    a defence-in-depth so the dedicated port is also dead.
    """
    path = _marker_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if enabled:
            # touch + atomic replace so concurrent reads never see a
            # half-written file (nginx polls for existence, not content).
            tmp = path.with_suffix(".tmp")
            tmp.write_text("1\n", encoding="utf-8")
            os.replace(tmp, path)
        else:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
    except OSError:
        logger.exception("Failed to update ACME marker at %s", path)


def configure_acme(
    *,
    enabled: bool,
    public_domain: str | None,
    dns_resolver: str | None = None,
) -> None:
    """Apply runtime ACME config to OpenBao.

    When ``enabled`` is True, ``public_domain`` must be a hostname
    that ACME clients will use to reach this server (the value the
    operator's reverse proxy serves TLS for). The cluster path
    OpenBao stores in directory responses is derived from it.

    ``dns_resolver`` is an optional ``ip:port`` string. When set,
    OpenBao uses it for ``dns-01`` challenge lookups instead of the
    container's system resolver. Empty/None falls back to system
    DNS. Operators wanting to self-host ``acme-dns`` typically point
    this at their internal DNS that hosts the challenge zone.

    When ``enabled`` is False, ACME is disabled at the Vault level —
    clients hitting the directory endpoint will get an error
    response.
    """
    client = vault.hvac
    mount = _acme_mount()

    if enabled:
        if not public_domain:
            raise ValueError("public_domain is required when enabling ACME")
        # Strip scheme if the operator pasted a full URL.
        host = public_domain.strip()
        if "://" in host:
            host = urlparse(host).netloc or host
        host = host.rstrip("/")
        cluster_url = f"https://{host}/v1/{mount}"

        # NOTE: hvac.Client.write() reserves `path` as the URL parameter,
        # so we can't pass body field `path=` as a kwarg — that's a name
        # collision. Use write_data() which takes the body as a dict.
        client.write_data(
            f"{mount}/config/cluster",
            data={"path": cluster_url, "aia_path": cluster_url},
        )
        # Restrict ACME challenge types. Default is tls-alpn-01 only:
        # operators don't need to open port 80 anywhere, and there is
        # no DNS-server requirement. Override via the
        # CERTDAX_ACME_ALLOWED_CHALLENGES env var if wildcards
        # (dns-01) or http-01 are required.
        challenges = [
            c.strip()
            for c in (settings.CERTDAX_ACME_ALLOWED_CHALLENGES or "").split(",")
            if c.strip()
        ] or ["tls-alpn-01"]
        acme_config: dict[str, Any] = {
            "enabled": True,
            "allowed_issuers": "*",
            "allowed_roles": "acme",
            "default_directory_policy": "role:acme",
            "eab_policy": "always-required",
            "allowed_challenges": challenges,
            # OpenBao validates each ``_acme-challenge.*`` TXT itself
            # before issuing the cert. By default it asks the
            # container's system DNS (``127.0.0.11`` under Docker),
            # which doesn't know about operator-managed private
            # zones served by the bundled resolver. Default to the
            # in-cluster service name so the validation just works
            # out of the box; the operator can override via the
            # ``CERTDAX_ACME_DNS_RESOLVER`` env var for non-Compose
            # deployments.
            "dns_resolver": _resolve_dns_resolver(_default_dns_resolver(dns_resolver)),
        }
        client.write_data(f"{mount}/config/acme", data=acme_config)
        global _last_written_resolver
        _last_written_resolver = acme_config["dns_resolver"]
        _set_marker(True)
    else:
        # Disable but keep config so re-enabling is a single flag flip.
        try:
            client.write_data(
                f"{mount}/config/acme",
                data={"enabled": False},
            )
        except Exception:
            logger.exception("Failed to disable ACME on %s", mount)
            raise
        _set_marker(False)


def get_acme_runtime_status() -> dict[str, Any]:
    """Read current ACME config from Vault. Best-effort, never raises."""
    client = vault.hvac
    mount = _acme_mount()
    out: dict[str, Any] = {"enabled": False, "cluster_path": None}
    try:
        resp = client.read(f"{mount}/config/acme")
        if resp and resp.get("data"):
            out["enabled"] = bool(resp["data"].get("enabled"))
    except Exception:
        pass
    try:
        resp = client.read(f"{mount}/config/cluster")
        if resp and resp.get("data"):
            out["cluster_path"] = resp["data"].get("path")
    except Exception:
        pass
    return out


def ensure_dns_resolver_fresh() -> bool:
    """Pre-flight: make sure the ``dns_resolver`` IP we last handed to
    OpenBao still resolves to the same address.

    The periodic scheduler tick covers the steady state, but a
    Service IP change can happen between ticks. Calling this from
    user-triggered ACME entry points (notably ``create_eab()``,
    which always precedes a ``lego`` run) closes that window: by
    the time lego asks OpenBao to validate ``_acme-challenge.*``,
    the resolver IP we cached is guaranteed to be current.

    Cheap in the common case — a single ``gethostbyname`` plus a
    string compare — and only re-pushes the Vault config when the
    resolved IP actually drifted. Best-effort: failures are logged
    and swallowed so a transient DNS hiccup can't block EAB
    minting (the scheduled refresh remains as a safety net).

    Returns True iff a re-push was performed.
    """
    global _last_written_resolver
    try:
        from app.database import SessionLocal
        from app.models.app_settings import AppSettings

        db = SessionLocal()
        try:
            row = db.query(AppSettings).first()
            if not row or not row.internal_acme_enabled:
                return False
            domain = (row.internal_acme_domain or "").strip()
            if not domain:
                return False
            raw = _default_dns_resolver(row.internal_acme_dns_resolver)
            resolved = _resolve_dns_resolver(raw)
            # An empty value (no ACME-DNS server) is compared too, so a
            # resolver left over from before the server was turned off
            # is cleared once.
            if resolved == _last_written_resolver:
                return False
            configure_acme(
                enabled=True,
                public_domain=domain,
                dns_resolver=(row.internal_acme_dns_resolver or None),
            )
            return True
        finally:
            db.close()
    except Exception:
        logger.exception("ACME dns_resolver freshness check failed")
        return False


def create_eab() -> dict[str, str]:
    """Generate a new EAB credential via OpenBao.

    Returns a dict with ``id`` (the KID), ``key`` (HMAC key), and
    ``acme_directory`` URL. The HMAC key is returned **once** — the
    caller is responsible for surfacing it to the user immediately
    and never persisting it.
    """
    # An EAB is minted right before the operator runs lego, which is
    # exactly when a stale ``dns_resolver`` IP would bite. Re-resolve
    # and re-push if it drifted, so the next OpenBao DNS-01
    # validation hits the right address.
    ensure_dns_resolver_fresh()
    client = vault.hvac
    mount = _acme_mount()
    # OpenBao binds EAB tokens to the exact directory URL they were
    # generated under. We always use the **default** directory
    # (``<mount>/acme/...``) which, with ``default_directory_policy =
    # role:acme``, routes to the same acme role anyway. This keeps
    # the URL handed to the user identical for EAB and lego.
    resp = client.write(f"{mount}/acme/new-eab")
    if not resp or "data" not in resp:
        raise RuntimeError("OpenBao did not return EAB credentials")
    data = resp["data"]
    # OpenBao returns ``acme_directory`` as a relative path the
    # client would have to combine with its own host. We rebuild it
    # from the configured public ACME domain so the dashboard can
    # show a copy-pasteable absolute URL in the lego example.
    return {
        "id": data.get("id", ""),
        "key": data.get("key", ""),
        "acme_directory": _public_directory_url(),
    }


def _public_directory_url() -> str:
    """Build the absolute ACME directory URL from app settings.

    Reads ``internal_acme_domain`` from the DB and produces
    ``https://<domain>/v1/<mount>/acme/directory``. Falls back to an
    empty string if no domain is configured (the toggle requires
    one, so this is mostly defensive).
    """
    try:
        from app.database import SessionLocal
        from app.models.app_settings import AppSettings

        db = SessionLocal()
        try:
            row = db.query(AppSettings).first()
            domain = (row.internal_acme_domain or "").strip() if row else ""
        finally:
            db.close()
    except Exception:
        logger.exception("Failed reading internal_acme_domain")
        return ""
    if not domain:
        return ""
    domain = domain.rstrip("/")
    mount = _acme_mount()
    if "://" in domain:
        return f"{domain}/v1/{mount}/acme/directory"
    return f"https://{domain}/v1/{mount}/acme/directory"


def delete_eab(kid: str) -> None:
    """Revoke an EAB credential in OpenBao. Idempotent."""
    if not kid:
        return
    client = vault.hvac
    mount = _acme_mount()
    try:
        client.delete(f"{mount}/eab/{kid}")
    except Exception:
        logger.exception("Failed to delete EAB %s", kid)
        raise
