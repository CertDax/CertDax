"""CA certificates that agents trust next to the internal CertDax chain.

An agent trusts the internal CA chain from its enrolment bundle for Vault and
the mTLS backend, plus (for Vault) the host's system store. The installer
downloads the agent binary from the dashboard. A dashboard or Vault URL with a
certificate from a private CA (a home lab CA, a company CA) is trusted by
neither, so the install fails.

CertDax works out which CA that is by itself: it connects to its own
configured URL and looks at the certificate it serves.

* Trusted by the public roots (certifi): nothing extra is needed.
* Otherwise the root is taken from the served chain (if the server sends it)
  or from the CAs CertDax already holds (an imported lab CA, for instance),
  matched by issuer name and signature.
* If neither works, the CA an admin pasted under Settings is the fallback.
  It is always added when set.

The result goes into the enrolment bundle's CA chain (agent config
``ca_chain_pem``), the installer's download bundle and the install one-liner.
Only public certificates are handled here; a PEM with a private key is refused.
"""

from __future__ import annotations

import logging
import socket
import ssl
import threading
import time
from datetime import datetime, timezone
from ipaddress import ip_address
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

logger = logging.getLogger(__name__)

MAX_PEM_BYTES = 64 * 1024
MAX_CERTS = 10

CONNECT_TIMEOUT = 4.0
CACHE_TTL = 600          # seconds, for a usable answer
CACHE_TTL_FAILED = 60    # seconds, for "unreachable", so a fix shows up soon

STATUS_PUBLIC = "public"            # trusted by the public roots: nothing extra needed
STATUS_PRIVATE = "private"          # private CA, found: ca_pem is set
STATUS_UNKNOWN = "unknown"          # private CA, not found: the manual CA is needed
STATUS_UNREACHABLE = "unreachable"  # no TLS connection to the URL
STATUS_NOT_HTTPS = "not_https"      # no URL configured, or plain http

_cache: dict[str, tuple[float, dict]] = {}
_cache_lock = threading.Lock()
_public_roots: list[x509.Certificate] | None = None


# ---------------------------------------------------------------------------
# Manual CA (Settings)
# ---------------------------------------------------------------------------


def normalize_extra_ca_pem(raw: str | None) -> str | None:
    """Validate and normalise admin input. Returns None for empty input.

    Raises ValueError with a readable reason for anything that is not a short
    list of PEM certificates.
    """
    text = (raw or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None
    if len(text.encode("utf-8")) > MAX_PEM_BYTES:
        raise ValueError("too large (max 64 KiB)")
    if "PRIVATE KEY" in text:
        raise ValueError("contains a private key; paste only the CA certificate")
    try:
        certs = x509.load_pem_x509_certificates(text.encode("utf-8"))
    except ValueError:
        raise ValueError("not a valid PEM certificate (expected -----BEGIN CERTIFICATE-----)")
    if len(certs) > MAX_CERTS:
        raise ValueError(f"too many certificates (max {MAX_CERTS})")
    return "\n".join(_pem(c) for c in certs) + "\n"


def count_certificates(pem: str | None) -> int:
    if not pem:
        return 0
    try:
        return len(x509.load_pem_x509_certificates(pem.encode("utf-8")))
    except ValueError:
        return 0


def extra_ca_pem() -> str:
    """The CA pasted under Settings, or "" (also when the database is unreachable)."""
    try:
        from app.database import SessionLocal
        from app.models.app_settings import AppSettings

        with SessionLocal() as db:
            row = db.query(AppSettings).first()
            return (row.agent_extra_ca_pem or "") if row else ""
    except Exception:  # pragma: no cover - enrolment must not fail on this
        logger.warning("Could not read the extra agent CA from app settings", exc_info=True)
        return ""


def with_extra_trust(chain_pem: str, extra_pem: str | None) -> str:
    """Append the certificates from ``extra_pem`` that are not already in ``chain_pem``."""
    chain = (chain_pem or "").strip()
    if not extra_pem:
        return chain_pem
    try:
        extra = x509.load_pem_x509_certificates(extra_pem.encode("utf-8"))
    except ValueError:
        logger.warning("Ignoring the extra agent CA: not valid PEM")
        return chain_pem
    have: set[bytes] = set()
    if chain:
        try:
            have = {c.public_bytes(Encoding.DER) for c in x509.load_pem_x509_certificates(chain.encode("utf-8"))}
        except ValueError:
            have = set()
    parts = [chain] if chain else []
    for cert in extra:
        der = cert.public_bytes(Encoding.DER)
        if der in have:
            continue
        have.add(der)
        parts.append(_pem(cert))
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------


def configured_dashboard_url() -> str:
    """The dashboard URL from configuration only (never from request headers),
    in the order the installer uses: INSTALL_BOOTSTRAP_URL, API_BASE_URL, the
    Setup Wizard URL. "" when none is set."""
    from app.config import settings

    url = (settings.INSTALL_BOOTSTRAP_URL or "").strip() or (settings.API_BASE_URL or "").strip()
    if not url:
        try:
            from app.database import SessionLocal
            from app.models.app_settings import AppSettings

            with SessionLocal() as db:
                row = db.query(AppSettings).first()
                url = ((row.api_base_url or "") if row else "").strip()
        except Exception:  # pragma: no cover
            url = ""
    return url.rstrip("/")


def _pem(cert: x509.Certificate) -> str:
    return cert.public_bytes(Encoding.PEM).decode("ascii").strip()


def _https_origin(url: str) -> tuple[str, int] | None:
    try:
        parts = urlsplit((url or "").strip())
        if parts.scheme.lower() != "https" or not parts.hostname:
            return None
        return parts.hostname, parts.port or 443
    except ValueError:
        return None


def fetch_served_chain(host: str, port: int, timeout: float = CONNECT_TIMEOUT) -> list[x509.Certificate]:
    """The certificates the server sends, leaf first, without verifying them."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection((host, port), timeout=timeout) as raw:
        with ctx.wrap_socket(raw, server_hostname=host) as tls:
            ders: list[bytes] = []
            getter = getattr(tls, "get_unverified_chain", None)  # Python 3.13+
            if getter is not None:
                for item in getter() or []:
                    ders.append(item if isinstance(item, (bytes, bytearray)) else item.public_bytes(ssl.ENCODING_DER))
            if not ders:
                leaf = tls.getpeercert(binary_form=True)
                if leaf:
                    ders.append(leaf)
    return [x509.load_der_x509_certificate(bytes(d)) for d in ders]


def _load_public_roots() -> list[x509.Certificate]:
    global _public_roots
    if _public_roots is None:
        try:
            import certifi

            with open(certifi.where(), "rb") as fh:
                _public_roots = x509.load_pem_x509_certificates(fh.read())
        except Exception:  # pragma: no cover - certifi ships with requests/httpx
            logger.warning("No public root store (certifi) available", exc_info=True)
            _public_roots = []
    return _public_roots


def publicly_trusted(chain: list[x509.Certificate], host: str,
                     roots: list[x509.Certificate] | None = None) -> bool:
    """True when ``chain`` validates for ``host`` against the public roots."""
    from cryptography.x509 import verification as v

    roots = _load_public_roots() if roots is None else roots
    if not chain or not roots:
        return False
    try:
        try:
            subject = v.IPAddress(ip_address(host))
        except ValueError:
            subject = v.DNSName(host)
        verifier = v.PolicyBuilder().store(v.Store(roots)).build_server_verifier(subject)
        verifier.verify(chain[0], chain[1:])
        return True
    except Exception:
        return False


def _issued_by(cert: x509.Certificate, issuer: x509.Certificate) -> bool:
    try:
        cert.verify_directly_issued_by(issuer)
        return True
    except Exception:
        return False


def find_root(chain: list[x509.Certificate],
              known: list[tuple[str, x509.Certificate]]) -> tuple[x509.Certificate, str, str] | None:
    """The CA that anchors ``chain``: (certificate, display name, source).

    Source "chain": a self-signed certificate the server sent along (or a
    self-signed server certificate itself).
    Source "certdax": a CA CertDax holds that signed the top of the chain.
    """
    for cert in chain:
        if cert.subject == cert.issuer and _issued_by(cert, cert):
            return cert, _display_name(cert), "chain"
    if not chain:
        return None
    top = chain[-1]
    for name, ca in known:
        if ca.subject == top.issuer and _issued_by(top, ca):
            return ca, name or _display_name(ca), "certdax"
    return None


def _display_name(cert: x509.Certificate) -> str:
    try:
        cn = cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
        if cn:
            return str(cn[0].value)
    except Exception:
        pass
    return cert.subject.rfc4514_string()


def _known_cas() -> list[tuple[str, x509.Certificate]]:
    """All CA certificates CertDax holds (public parts only)."""
    out: list[tuple[str, x509.Certificate]] = []
    try:
        from app.database import SessionLocal
        from app.models.selfsigned import SelfSignedCertificate

        with SessionLocal() as db:
            rows = (
                db.query(SelfSignedCertificate.common_name, SelfSignedCertificate.certificate_pem)
                .filter(SelfSignedCertificate.is_ca == True)  # noqa: E712
                .all()
            )
        for name, pem in rows:
            if not pem:
                continue
            try:
                for cert in x509.load_pem_x509_certificates(pem.encode("utf-8")):
                    out.append((name, cert))
            except ValueError:
                continue
    except Exception:  # pragma: no cover
        logger.warning("Could not read CertDax CAs for trust detection", exc_info=True)
    # The internal CA (OpenBao PKI) may sign the dashboard too
    try:
        from app.services.vault import vault

        for cert in x509.load_pem_x509_certificates(vault.pki_ca_chain_pem().encode("utf-8")):
            out.append(("CertDax internal CA", cert))
    except Exception:  # pragma: no cover
        pass
    return out


def detect(url: str, force: bool = False, *, _fetch=None, _known=None, _roots=None) -> dict:
    """Which CA (if any) a host needs to trust ``url``. Cached per URL."""
    url = (url or "").strip().rstrip("/")
    now = time.monotonic()
    if not force and _fetch is None:
        with _cache_lock:
            hit = _cache.get(url)
        if hit and hit[0] > now:
            return dict(hit[1])

    result = {
        "url": url,
        "status": STATUS_NOT_HTTPS,
        "ca_pem": "",
        "ca_name": "",
        "source": "",
        "detail": "",
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    origin = _https_origin(url)
    if origin is None:
        result["detail"] = "No https URL configured" if not url else "Not an https URL"
        return result
    host, port = origin
    try:
        chain = (_fetch or fetch_served_chain)(host, port)
    except Exception as exc:
        result["status"] = STATUS_UNREACHABLE
        result["detail"] = f"Could not connect to {host}:{port}: {exc}"
        _store(url, result, CACHE_TTL_FAILED, _fetch)
        return result
    if not chain:
        result["status"] = STATUS_UNREACHABLE
        result["detail"] = "The server sent no certificate"
        _store(url, result, CACHE_TTL_FAILED, _fetch)
        return result

    if publicly_trusted(chain, host, _roots):
        result["status"] = STATUS_PUBLIC
        result["detail"] = f"Issued by {_display_name_issuer(chain[-1])}, a publicly trusted CA"
    else:
        found = find_root(chain, _known_cas() if _known is None else _known)
        if found:
            ca, name, source = found
            result.update(status=STATUS_PRIVATE, ca_pem=_pem(ca) + "\n", ca_name=name, source=source)
            result["detail"] = (
                f"Private CA {name}, sent along by the server" if source == "chain"
                else f"Private CA {name}, found among the CAs in CertDax"
            )
        else:
            result["status"] = STATUS_UNKNOWN
            result["detail"] = (
                f"Issued by {_display_name_issuer(chain[-1])}, which is not publicly trusted "
                "and not among the CAs in CertDax"
            )
    _store(url, result, CACHE_TTL, _fetch)
    return result


def _display_name_issuer(cert: x509.Certificate) -> str:
    try:
        cn = cert.issuer.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
        if cn:
            return str(cn[0].value)
    except Exception:
        pass
    return cert.issuer.rfc4514_string()


def _store(url: str, result: dict, ttl: int, fetch) -> None:
    if fetch is not None:  # tests
        return
    with _cache_lock:
        _cache[url] = (time.monotonic() + ttl, dict(result))


def detected_ca_pem(url: str) -> str:
    """The detected private CA for ``url``, or "". Never raises."""
    try:
        return detect(url).get("ca_pem") or ""
    except Exception:  # pragma: no cover
        logger.warning("CA detection for %s failed", url, exc_info=True)
        return ""


def extra_trust_for(urls: list[str]) -> str:
    """Everything an agent needs on top of the internal chain to reach ``urls``:
    the CA pasted under Settings plus the detected CA of each https URL."""
    combined = with_extra_trust("", extra_ca_pem())
    seen: set[tuple[str, int]] = set()
    for url in urls:
        origin = _https_origin(url)
        if origin is None or origin in seen:
            continue
        seen.add(origin)
        host, port = origin
        if ":" in host:  # IPv6 literal
            host = f"[{host}]"
        combined = with_extra_trust(combined, detected_ca_pem(f"https://{host}:{port}"))
    return combined.strip() and combined or ""
