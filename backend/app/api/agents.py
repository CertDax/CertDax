from datetime import datetime, timedelta, timezone
from typing import Optional
import os

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, resolve_user_from_raw_token, visible_group_ids

_optional_bearer = HTTPBearer(auto_error=False)
from app.config import settings
from app.database import get_db
from app.models.agent_log import AgentLog
from app.models.certificate import Certificate
from app.models.deployment import AgentCertificate, CertificateDeployment, DeploymentTarget
from app.models.agent_group import AgentGroup, AgentGroupMember
from app.models.selfsigned import SelfSignedCertificate
from app.models.user import User
from app.schemas.deployment import (
    AgentCertificateAssign,
    AgentCertificateResponse,
    AgentDetailResponse,
    AgentEnrolmentBundle,
    DeploymentTargetCreate,
    DeploymentTargetCreateResponse,
    DeploymentTargetResponse,
    DeploymentTargetUpdate,
    OrphanedRemovalResponse,
)
from app.services import agent_enrolment
from app.services import install_tokens
from app.utils.crypto import authority_key_identifier, hash_token

router = APIRouter()

OFFLINE_THRESHOLD_SECONDS = 120


# Public endpoint — the dashboard displays a one-liner that downloads
# the install script, but in dev/self-hosted shapes the dashboard is
# served from https://<host>:10443 with a self-signed cert that the
# agent host doesn't yet trust. The frontend uses this endpoint to
# discover the URL it should embed in the snippet.
@router.get("/install-bootstrap-url")
def install_bootstrap_url(request: Request, db: Session = Depends(get_db)):
    """Return the URL the dashboard should put in the install one-liner.

    ``bootstrap_url`` (where a new host downloads the install script)
    resolution order, matching the script's own binary download URL:
      1) ``INSTALL_BOOTSTRAP_URL`` env var (explicit override)
      2) ``API_BASE_URL`` env var
      3) The dashboard URL saved by the Setup Wizard
      4) The request's own origin (the dashboard the operator is using)

    It never falls back to ``AGENT_BACKEND_URL``: that is the mTLS port,
    which rejects the TLS handshake of a host that has no client
    certificate yet (``MTLS_ONLY_LISTENER``, the default).

    ``canonical_url`` is the URL agents use at runtime: AGENT_BACKEND_URL
    when set, otherwise the same as the bootstrap URL.
    """
    from app.models.app_settings import AppSettings

    app_settings = db.query(AppSettings).first()
    db_base_url = (app_settings.api_base_url or "").strip().rstrip("/") if app_settings else ""

    bootstrap = _resolve_bootstrap_url(request, db_base_url)
    canonical = (settings.AGENT_BACKEND_URL or "").strip().rstrip("/") or bootstrap
    return {
        "bootstrap_url": bootstrap,
        "canonical_url": canonical,
    }


@router.get("/install-trust")
def install_trust(user: User = Depends(get_current_user)):
    """CA the install one-liner needs to trust the dashboard, if any.

    Detected from the certificate the configured dashboard URL serves (see
    app.services.agent_trust). ``ca_pem`` is empty when the certificate is
    publicly trusted, or when CertDax could not work out the CA (then the
    CA pasted under Settings is used, when set). Public certificates only.
    """
    from app.services import agent_trust

    url = agent_trust.configured_dashboard_url()
    result = agent_trust.detect(url)
    ca_pem = result.get("ca_pem") or ""
    if not ca_pem and result.get("status") != agent_trust.STATUS_PUBLIC:
        # Not detected: the CA pasted under Settings, when set
        ca_pem = agent_trust.extra_ca_pem()
    return {
        "url": url,
        "status": result.get("status"),
        "ca_name": result.get("ca_name") or "",
        "ca_pem": ca_pem,
    }


def _request_origin(request: Request) -> str:
    forwarded_proto = request.headers.get("x-forwarded-proto", "https")
    forwarded_host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    if forwarded_host:
        return f"{forwarded_proto}://{forwarded_host}"
    return str(request.base_url).rstrip("/")


def _resolve_bootstrap_url(request: Request, db_base_url: str) -> str:
    """URL a new host downloads the install script, CA cert and binary from.

    Never AGENT_BACKEND_URL: that is the mTLS-only port, which rejects the
    handshake of a host that has no client certificate yet. Order:
    INSTALL_BOOTSTRAP_URL, API_BASE_URL, the Setup Wizard URL, then the
    request's own origin (reachable without a client certificate, since
    the caller just used it).
    """
    return (
        (settings.INSTALL_BOOTSTRAP_URL or "").strip().rstrip("/")
        or (settings.API_BASE_URL or "").strip().rstrip("/")
        or (db_base_url or "").strip().rstrip("/")
        or _request_origin(request)
    )


# ---------------------------------------------------------------------------
# Ansible / unattended bootstrap scripts.
#
# These serve the contents of ``agent/ansible/install.{sh,ps1}`` so that
# Ansible playbooks can fetch + execute them in a single step instead of
# vendoring the scripts. The scripts themselves contain no secrets — the
# operator passes ``CERTDAX_URL`` + ``CERTDAX_API_KEY`` (+ ``CERTDAX_CA_ID``
# on Windows) as environment variables.
#
# The download itself is *also* gated behind an API key / session JWT so the
# scripts cannot be enumerated anonymously. Ansible should send the same
# ``CERTDAX_API_KEY`` in the Authorization header when fetching the script.
# ---------------------------------------------------------------------------


_BOOTSTRAP_DIR = os.path.realpath(
    os.path.abspath(
        os.environ.get("CERTDAX_BOOTSTRAP_DIR")
        or os.path.join(os.path.dirname(__file__), "..", "..", "bootstrap")
    )
)


def _require_authenticated_request(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """Require a valid Bearer token (session JWT *or* API key).

    Used to gate the public bootstrap script endpoints so unauthenticated
    callers can't enumerate them. Mirrors the lookup done by
    ``_optional_current_user`` but raises 401 instead of returning ``None``.
    """
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = auth[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")

    # Try session JWT first.
    try:
        from jose import jwt as _jwt
        payload = _jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        uid = payload.get("sub")
        if uid:
            user = db.query(User).filter(User.id == int(uid)).first()
            if user:
                return user
    except Exception:
        pass

    # Fall back to API key.
    from app.models.api_key import ApiKey
    api_key = db.query(ApiKey).filter(ApiKey.key_hash == hash_token(token)).first()
    if api_key:
        user = db.query(User).filter(User.id == api_key.user_id).first()
        if user:
            return user

    raise HTTPException(status_code=401, detail="Invalid token")


def _serve_bootstrap(filename: str, content_type: str) -> PlainTextResponse:
    path = os.path.realpath(os.path.join(_BOOTSTRAP_DIR, filename))
    if os.path.commonpath([_BOOTSTRAP_DIR, path]) != _BOOTSTRAP_DIR:
        raise HTTPException(status_code=400, detail="Invalid bootstrap path")
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Bootstrap script not found")
    with open(path, "r", encoding="utf-8") as fh:
        body = fh.read()
    return PlainTextResponse(body, media_type=content_type)


@router.get("/install/ansible.sh", response_class=PlainTextResponse)
def ansible_bootstrap_sh(_: User = Depends(_require_authenticated_request)):
    """Serve the Linux Ansible bootstrap installer."""
    return _serve_bootstrap("install.sh", "text/x-shellscript; charset=utf-8")


@router.get("/install/ansible.ps1", response_class=PlainTextResponse)
def ansible_bootstrap_ps1(_: User = Depends(_require_authenticated_request)):
    """Serve the Windows Ansible bootstrap installer."""
    return _serve_bootstrap("install.ps1", "text/plain; charset=utf-8")


@router.get("/install/ansible-uninstall.sh", response_class=PlainTextResponse)
def ansible_uninstall_sh(_: User = Depends(_require_authenticated_request)):
    """Serve the Linux Ansible uninstaller."""
    return _serve_bootstrap("uninstall.sh", "text/x-shellscript; charset=utf-8")


@router.get("/install/ansible-uninstall.ps1", response_class=PlainTextResponse)
def ansible_uninstall_ps1(_: User = Depends(_require_authenticated_request)):
    """Serve the Windows Ansible uninstaller."""
    return _serve_bootstrap("uninstall.ps1", "text/plain; charset=utf-8")


# ---------------------------------------------------------------------------
# Install bearer token (one-shot, short-lived).
#
# The install script needs to download the (generic) agent binary and, on
# Windows, the CA cert + signed Windows binary. Those endpoints used to
# accept the per-agent static token from the deployment_targets table;
# that token went away in OpenBao Phase 4d. Phase 4e moved signing into
# Vault Transit (Ed25519 key ``install-tokens``) so the private key
# never lives in the backend process. See ``app.services.install_tokens``.
#
# The running agent does NOT use this token — it authenticates via mTLS.
# ---------------------------------------------------------------------------


_INSTALL_TOKEN_TTL_SECONDS = install_tokens.INSTALL_TOKEN_TTL_SECONDS


def _make_install_token(agent_id: int) -> str:
    return install_tokens.mint(agent_id)


def _verify_install_token(token: str) -> int | None:
    """Return the agent_id encoded in a valid install token, or None."""
    return install_tokens.verify(token)

_WINDOWS_AGENT_BINARIES = {
    "amd64": "certdax-agent-windows-amd64.exe",
    "arm64": "certdax-agent-windows-arm64.exe",
    "386": "certdax-agent-windows-386.exe",
}


def _resolve_windows_agent_binary_path(arch: str) -> str:
    binary_name = _WINDOWS_AGENT_BINARIES.get(arch)
    if not binary_name:
        supported = ", ".join(sorted(_WINDOWS_AGENT_BINARIES))
        raise HTTPException(status_code=400, detail=f"Unsupported arch '{arch}'. Must be one of: {supported}")

    binary_dir = os.path.realpath(os.path.abspath(settings.AGENT_BINARIES_DIR))
    binary_path = os.path.realpath(os.path.join(binary_dir, binary_name))
    if os.path.commonpath([binary_dir, binary_path]) != binary_dir:
        raise HTTPException(status_code=400, detail="Invalid architecture path")

    return binary_path


def _compute_status(target: DeploymentTarget) -> str:
    if not target.last_seen:
        return "offline"
    delta = datetime.now(timezone.utc) - target.last_seen.replace(tzinfo=timezone.utc) if target.last_seen.tzinfo is None else datetime.now(timezone.utc) - target.last_seen
    if delta < timedelta(seconds=OFFLINE_THRESHOLD_SECONDS):
        return "online"
    return "offline"


@router.get("", response_model=list[DeploymentTargetResponse])
def list_agents(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    targets = db.query(DeploymentTarget).filter(DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents"))).order_by(DeploymentTarget.name).all()
    result = []
    for t in targets:
        resp = DeploymentTargetResponse.model_validate(t)
        resp.status = _compute_status(t)
        result.append(resp)
    return result


@router.post("", response_model=DeploymentTargetCreateResponse)
def create_agent(
    req: DeploymentTargetCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target = DeploymentTarget(
        name=req.name,
        hostname=req.hostname,
        os_type=req.os_type,
        deploy_path=req.deploy_path,
        reload_command=req.reload_command,
        pre_deploy_script=req.pre_deploy_script,
        post_deploy_script=req.post_deploy_script,
        post_remove_script=req.post_remove_script,
        group_id=user.group_id,
    )
    db.add(target)
    # Need the primary key before talking to Vault — the per-agent
    # policy and common_name embed it.
    db.flush()

    bundle = agent_enrolment.enrol_agent(target)
    db.commit()
    db.refresh(target)

    data = {c.name: getattr(target, c.name) for c in target.__table__.columns}
    data["enrolment"] = bundle
    data["install_token"] = _make_install_token(target.id)
    data["install_token_expires_in"] = _INSTALL_TOKEN_TTL_SECONDS
    resp = DeploymentTargetCreateResponse.model_validate(data)
    resp.status = _compute_status(target)
    return resp


# Agent binary download endpoint

def _optional_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User | None:
    """Try to resolve a logged-in user from the Authorization header (JWT / API key).
    Returns None instead of raising 401 so the endpoint can fall back to agent-token auth."""
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth[7:]
    try:
        from jose import JWTError, jwt as _jwt
        payload = _jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        uid = payload.get("sub")
        if uid:
            user = db.query(User).filter(User.id == int(uid)).first()
            if user:
                return user
    except Exception:
        pass
    # Try API key
    from app.models.api_key import ApiKey
    token_hash = hash_token(token)
    api_key = db.query(ApiKey).filter(ApiKey.key_hash == token_hash).first()
    if api_key:
        return db.query(User).filter(User.id == api_key.user_id).first()
    return None


@router.get("/install/binary/{arch}")
def download_agent_binary(
    arch: str,
    request: Request,
    db: Session = Depends(get_db),
    user: User | None = Depends(_optional_current_user),
):
    import os
    from fastapi.responses import FileResponse

    valid_archs = {"amd64", "arm64", "arm", "386"}
    if arch not in valid_archs:
        raise HTTPException(status_code=400, detail=f"Invalid architecture. Use: {', '.join(valid_archs)}")

    # Authenticated via JWT / API key (logged-in user) — allow
    if not user:
        # Fallback: install bearer token (short-lived JWT minted at
        # install-script generation time).
        auth_header = request.headers.get("authorization", "")
        token = auth_header.replace("Bearer ", "") if auth_header.startswith("Bearer ") else ""
        if not token or _verify_install_token(token) is None:
            raise HTTPException(status_code=401, detail="Authorization required")

    binary_dir = os.path.abspath(settings.AGENT_BINARIES_DIR)
    binary_path = os.path.normpath(os.path.join(binary_dir, f"certdax-agent-linux-{arch}"))
    if not binary_path.startswith(binary_dir + os.sep) and binary_path != binary_dir:
        raise HTTPException(status_code=400, detail="Invalid path")

    if not os.path.isfile(binary_path):
        raise HTTPException(status_code=404, detail=f"Binary not found for architecture: {arch}")

    return FileResponse(
        path=binary_path,
        filename=f"certdax-agent-linux-{arch}",
        media_type="application/octet-stream",
    )


@router.get("/{agent_id}", response_model=AgentDetailResponse)
def get_agent(
    agent_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target = db.query(DeploymentTarget).filter(DeploymentTarget.id == agent_id, DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents"))).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    resp = AgentDetailResponse.model_validate(target)
    resp.status = _compute_status(target)

    # Parse stored recent_logs JSON
    if target.recent_logs:
        try:
            import json as _json
            resp.recent_logs = _json.loads(target.recent_logs)
        except (ValueError, TypeError):
            resp.recent_logs = []

    # Only show certificates the user has access to
    cert_gids = visible_group_ids(db, user, "certificates")
    ss_gids = visible_group_ids(db, user, "self_signed")

    # Assigned certificates
    assigns = (
        db.query(AgentCertificate)
        .filter(AgentCertificate.target_id == agent_id)
        .all()
    )
    cert_responses = []
    for ac in assigns:
        # Filter: only include certs the user can see
        if ac.certificate_id and ac.certificate:
            if ac.certificate.group_id not in cert_gids:
                continue
            cr = AgentCertificateResponse.model_validate(ac)
            cr.certificate_name = ac.certificate.common_name
            cr.certificate_status = ac.certificate.status
            cr.expires_at = ac.certificate.expires_at
            cr.certificate_type = "acme"
            from sqlalchemy import desc as _desc
            _dep = db.query(CertificateDeployment).filter(
                CertificateDeployment.target_id == agent_id,
                CertificateDeployment.certificate_id == ac.certificate_id,
            ).order_by(_desc(CertificateDeployment.created_at)).first()
            cr.deployment_status = _dep.status if _dep else "pending"
        elif ac.self_signed_certificate_id and ac.self_signed_certificate:
            if ac.self_signed_certificate.group_id not in ss_gids:
                continue
            cr = AgentCertificateResponse.model_validate(ac)
            cr.certificate_name = ac.self_signed_certificate.common_name
            cr.certificate_status = "valid"
            cr.expires_at = ac.self_signed_certificate.expires_at
            cr.certificate_type = "self-signed"
            from sqlalchemy import desc as _desc
            _dep = db.query(CertificateDeployment).filter(
                CertificateDeployment.target_id == agent_id,
                CertificateDeployment.self_signed_certificate_id == ac.self_signed_certificate_id,
            ).order_by(_desc(CertificateDeployment.created_at)).first()
            cr.deployment_status = _dep.status if _dep else "pending"
        else:
            continue
        cert_responses.append(cr)
    resp.assigned_certificates = cert_responses

    # Deployment stats — only count deployments for visible certs
    visible_cert_ids = [ac.certificate_id for ac in assigns if ac.certificate_id and ac.certificate and ac.certificate.group_id in cert_gids]
    visible_ss_ids = [ac.self_signed_certificate_id for ac in assigns if ac.self_signed_certificate_id and ac.self_signed_certificate and ac.self_signed_certificate.group_id in ss_gids]

    dep_query = (
        db.query(CertificateDeployment)
        .filter(CertificateDeployment.target_id == agent_id)
    )
    if visible_cert_ids or visible_ss_ids:
        from sqlalchemy import or_
        conditions = []
        if visible_cert_ids:
            conditions.append(CertificateDeployment.certificate_id.in_(visible_cert_ids))
        if visible_ss_ids:
            conditions.append(CertificateDeployment.self_signed_certificate_id.in_(visible_ss_ids))
        dep_query = dep_query.filter(or_(*conditions))
    else:
        from sqlalchemy import false as _false
        dep_query = dep_query.filter(_false())

    resp.deployment_count = dep_query.count()
    resp.deployed_count = dep_query.filter(CertificateDeployment.status == "deployed").count()
    resp.failed_count = dep_query.filter(CertificateDeployment.status == "failed").count()

    # Pending removal — certs the agent has been told to remove but hasn't confirmed yet
    pending_removals = (
        db.query(CertificateDeployment)
        .filter(
            CertificateDeployment.target_id == agent_id,
            CertificateDeployment.status == "pending_removal",
        )
        .all()
    )
    resp.pending_removal_cert_ids = [d.certificate_id for d in pending_removals if d.certificate_id]
    resp.pending_removal_ss_ids = [d.self_signed_certificate_id for d in pending_removals if d.self_signed_certificate_id]

    # Orphaned removals: deployments still being removed whose source
    # certificate was deleted (both cert ids are NULL). These no longer
    # surface under assigned_certificates, so expose them separately with
    # the common_name stored on the deployment at deletion time — otherwise
    # the operator has no way to see what is still physically on the agent.
    resp.orphaned_removals = [
        OrphanedRemovalResponse(
            id=d.id,
            common_name=d.common_name,
            certificate_type="self-signed",
            deploy_format=d.deploy_format,
            status=d.status,
            created_at=d.created_at,
        )
        for d in pending_removals
        if not d.certificate_id and not d.self_signed_certificate_id
    ]

    # Agent group memberships — only show groups the user can see
    agent_gids = visible_group_ids(db, user, "agents")
    memberships = (
        db.query(AgentGroupMember)
        .filter(AgentGroupMember.target_id == agent_id)
        .all()
    )
    group_refs = []
    for m in memberships:
        ag = db.query(AgentGroup).filter(AgentGroup.id == m.agent_group_id).first()
        if ag and ag.group_id in agent_gids:
            group_refs.append({"id": ag.id, "name": ag.name})
    resp.agent_groups = group_refs

    return resp


@router.get("/{agent_id}/logs/history")
def get_agent_log_history(
    agent_id: int,
    hours: int = Query(
        default=settings.AGENT_LOG_HISTORY_DEFAULT_HOURS,
        ge=1,
        le=settings.AGENT_LOG_HISTORY_MAX_HOURS,
    ),
    limit: int = Query(default=5000, ge=100, le=20000),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target = db.query(DeploymentTarget).filter(
        DeploymentTarget.id == agent_id,
        DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents")),
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = (
        db.query(AgentLog)
        .filter(
            AgentLog.target_id == agent_id,
            AgentLog.timestamp >= cutoff,
        )
        .order_by(AgentLog.timestamp.asc(), AgentLog.id.asc())
        .limit(limit)
        .all()
    )
    return {
        "hours": hours,
        "count": len(rows),
        "items": [
            {
                "timestamp": r.timestamp,
                "line": r.line,
            }
            for r in rows
        ],
    }


@router.get("/logs/history")
def get_all_agents_log_history(
    hours: int = Query(
        default=settings.AGENT_LOG_HISTORY_DEFAULT_HOURS,
        ge=1,
        le=settings.AGENT_LOG_HISTORY_MAX_HOURS,
    ),
    limit: int = Query(default=20000, ge=100, le=20000),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    agent_group_ids = visible_group_ids(db, user, "agents")
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = (
        db.query(AgentLog, DeploymentTarget)
        .join(DeploymentTarget, DeploymentTarget.id == AgentLog.target_id)
        .filter(
            DeploymentTarget.group_id.in_(agent_group_ids),
            AgentLog.timestamp >= cutoff,
        )
        .order_by(AgentLog.timestamp.asc(), AgentLog.id.asc())
        .limit(limit)
        .all()
    )
    return {
        "hours": hours,
        "count": len(rows),
        "items": [
            {
                "timestamp": log.timestamp,
                "line": log.line,
                "target_id": target.id,
                "target_name": target.name,
            }
            for log, target in rows
        ],
    }


@router.put("/{agent_id}", response_model=DeploymentTargetResponse)
def update_agent(
    agent_id: int,
    req: DeploymentTargetUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target = db.query(DeploymentTarget).filter(DeploymentTarget.id == agent_id, DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents"))).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    if req.name is not None:
        target.name = req.name
    if req.hostname is not None:
        target.hostname = req.hostname
    if req.deploy_path is not None:
        target.deploy_path = req.deploy_path
    if req.reload_command is not None:
        target.reload_command = req.reload_command or None
    if req.pre_deploy_script is not None:
        target.pre_deploy_script = req.pre_deploy_script or None
    if req.post_deploy_script is not None:
        target.post_deploy_script = req.post_deploy_script or None
    if req.post_remove_script is not None:
        target.post_remove_script = req.post_remove_script or None

    db.commit()
    db.refresh(target)
    return DeploymentTargetResponse.model_validate(target)


@router.delete("/{agent_id}")
def delete_agent(
    agent_id: int,
    force: bool = Query(default=False, description="Force immediate DB deletion without waiting for agent self-uninstall (admin only)"),
    delete_files: bool = Query(default=False, description="Also instruct the agent to delete deployed certificate files from the host"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target = db.query(DeploymentTarget).filter(DeploymentTarget.id == agent_id, DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents"))).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Protection lock: only admins may delete a protected agent.
    if target.protected and not user.is_admin:
        raise HTTPException(
            status_code=403,
            detail="This agent is locked. Ask an administrator to unlock it before deleting.",
        )

    if force and not user.is_admin:
        raise HTTPException(status_code=403, detail="Only administrators may force deletion.")

    # Determine if agent is reachable: online -> request remote self-uninstall.
    now = datetime.now(timezone.utc)
    is_online = False
    if target.last_seen is not None:
        last_seen = target.last_seen
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        is_online = (now - last_seen) < timedelta(seconds=OFFLINE_THRESHOLD_SECONDS)

    if is_online and not force:
        # Request remote self-uninstall. The DB row will be deleted once the
        # agent acknowledges via POST /api/agent/uninstalled.
        target.pending_uninstall = True
        target.pending_uninstall_delete_files = bool(delete_files)
        db.commit()
        return {
            "detail": "Uninstall requested. The agent will remove itself from the target host and then this record will be deleted.",
            "pending_uninstall": True,
            "delete_files": bool(delete_files),
        }

    # Explicitly clear children that may have NOT NULL FKs back to the target.
    db.query(CertificateDeployment).filter(CertificateDeployment.target_id == target.id).delete(synchronize_session=False)
    db.query(AgentCertificate).filter(AgentCertificate.target_id == target.id).delete(synchronize_session=False)
    agent_enrolment.revoke_agent(target)
    db.delete(target)
    db.commit()
    return {"detail": "Agent deleted"}


@router.put("/{agent_id}/protected")
def set_agent_protected(
    agent_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Toggle the protection lock on an agent. Admin only.

    When protected=True, non-admin users cannot delete the agent until the
    lock is cleared.
    """
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")

    target = db.query(DeploymentTarget).filter(
        DeploymentTarget.id == agent_id,
        DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents")),
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    value = payload.get("protected")
    if not isinstance(value, bool):
        raise HTTPException(status_code=400, detail="'protected' must be a boolean")

    target.protected = value
    db.commit()
    db.refresh(target)
    return {"protected": target.protected}


@router.post("/{agent_id}/re-enroll", response_model=AgentEnrolmentBundle)
def re_enroll_agent(
    agent_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generate a fresh enrolment bundle for an existing agent.

    Use cases: the operator lost the original wrap token, the agent
    host was reinstalled, or the agent's Vault credentials were
    compromised. The previous AppRole is dropped and any existing
    mTLS cert serial is revoked, so the old agent goes offline
    immediately.
    """
    target = db.query(DeploymentTarget).filter(
        DeploymentTarget.id == agent_id,
        DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents")),
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Revoke the existing cert serial up-front; enrol_agent rotates the
    # AppRole. Together this means the old agent process can no longer
    # reach the backend once 4d lands.
    if target.cert_serial:
        try:
            from app.services.vault import vault as _vault
            _vault.pki_revoke_serial(target.cert_serial)
        except Exception:
            pass
        target.cert_serial = None

    bundle = agent_enrolment.enrol_agent(target)
    db.commit()
    return bundle


@router.post("/{agent_id}/install-token")
def get_agent_install_token(
    agent_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return a short-lived install bearer token for ``agent_id``.

    Used by the install-command UI so the operator can paste a curl
    one-liner into the target host's shell. The token is scoped to
    the install script + binary download endpoints; the running agent
    never sees or uses it.
    """
    target = db.query(DeploymentTarget).filter(
        DeploymentTarget.id == agent_id,
        DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents")),
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {"install_token": _make_install_token(target.id), "expires_in": _INSTALL_TOKEN_TTL_SECONDS}


# Certificate assignment

@router.get("/{agent_id}/certificates", response_model=list[AgentCertificateResponse])
def list_agent_certificates(
    agent_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target = db.query(DeploymentTarget).filter(DeploymentTarget.id == agent_id, DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents"))).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    cert_gids = visible_group_ids(db, user, "certificates")
    ss_gids = visible_group_ids(db, user, "self_signed")

    assigns = (
        db.query(AgentCertificate)
        .filter(AgentCertificate.target_id == agent_id)
        .all()
    )
    result = []
    for ac in assigns:
        if ac.certificate_id and ac.certificate:
            if ac.certificate.group_id not in cert_gids:
                continue
            cr = AgentCertificateResponse.model_validate(ac)
            cr.certificate_name = ac.certificate.common_name
            cr.certificate_status = ac.certificate.status
            cr.expires_at = ac.certificate.expires_at
            cr.certificate_type = "acme"
        elif ac.self_signed_certificate_id and ac.self_signed_certificate:
            if ac.self_signed_certificate.group_id not in ss_gids:
                continue
            cr = AgentCertificateResponse.model_validate(ac)
            cr.certificate_name = ac.self_signed_certificate.common_name
            cr.certificate_status = "valid"
            cr.expires_at = ac.self_signed_certificate.expires_at
            cr.certificate_type = "self-signed"
        else:
            continue
        result.append(cr)
    return result


@router.post("/{agent_id}/certificates", response_model=AgentCertificateResponse)
def assign_certificate(
    agent_id: int,
    req: AgentCertificateAssign,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target = db.query(DeploymentTarget).filter(DeploymentTarget.id == agent_id, DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents"))).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    if not req.certificate_id and not req.self_signed_certificate_id:
        raise HTTPException(status_code=400, detail="Provide certificate_id or self_signed_certificate_id")

    if req.certificate_id and req.self_signed_certificate_id:
        raise HTTPException(status_code=400, detail="Provide only one of certificate_id or self_signed_certificate_id")

    cert = None
    ss_cert = None

    if req.certificate_id:
        cert = db.query(Certificate).filter(
            Certificate.id == req.certificate_id,
            Certificate.group_id.in_(visible_group_ids(db, user, "certificates")),
        ).first()
        if not cert:
            raise HTTPException(status_code=400, detail="Certificate not found")

        existing = (
            db.query(AgentCertificate)
            .filter(
                AgentCertificate.target_id == agent_id,
                AgentCertificate.certificate_id == req.certificate_id,
            )
            .first()
        )
        if existing:
            raise HTTPException(status_code=400, detail="Certificate already assigned")
    else:
        ss_cert = db.query(SelfSignedCertificate).filter(
            SelfSignedCertificate.id == req.self_signed_certificate_id,
            SelfSignedCertificate.group_id.in_(visible_group_ids(db, user, "self_signed")),
        ).first()
        if not ss_cert:
            raise HTTPException(status_code=400, detail="Self-signed certificate not found")

        # CA certificates may only be deployed with the public-only `ca-cert`
        # format. Any format that would write a private key (crt / pem / pfx)
        # is refused, because the CA's signing key is the trust anchor for
        # code-signing the agent binary and (when used as the internal CA) the
        # mTLS chain — it must never be written to a customer host filesystem.
        if ss_cert.is_ca and req.deploy_format != "ca-cert":
            raise HTTPException(
                status_code=400,
                detail=(
                    "CA certificates can only be deployed with deploy_format='ca-cert' "
                    "(public certificate only, no private key). The CA private key must "
                    "stay in the CertDax server."
                ),
            )
        if not ss_cert.is_ca and req.deploy_format == "ca-cert":
            raise HTTPException(
                status_code=400,
                detail="deploy_format='ca-cert' is only valid for CA certificates.",
            )

        existing = (
            db.query(AgentCertificate)
            .filter(
                AgentCertificate.target_id == agent_id,
                AgentCertificate.self_signed_certificate_id == req.self_signed_certificate_id,
            )
            .first()
        )
        if existing:
            raise HTTPException(status_code=400, detail="Certificate already assigned")

    ac = AgentCertificate(
        target_id=agent_id,
        certificate_id=req.certificate_id,
        self_signed_certificate_id=req.self_signed_certificate_id,
        auto_deploy=req.auto_deploy,
        deploy_format=req.deploy_format,
    )
    db.add(ac)
    db.commit()
    db.refresh(ac)

    # Auto-create pending deployment
    if req.auto_deploy:
        should_deploy = False
        if cert and cert.status == "valid":
            should_deploy = True
        elif ss_cert and ss_cert.certificate_pem:
            should_deploy = True

        if should_deploy:
            deployment = CertificateDeployment(
                certificate_id=req.certificate_id,
                self_signed_certificate_id=req.self_signed_certificate_id,
                target_id=agent_id,
                deploy_format=req.deploy_format,
                status="pending",
            )
            db.add(deployment)
            db.commit()

    resp = AgentCertificateResponse.model_validate(ac)
    if cert:
        resp.certificate_name = cert.common_name
        resp.certificate_status = cert.status
        resp.expires_at = cert.expires_at
        resp.certificate_type = "acme"
    elif ss_cert:
        resp.certificate_name = ss_cert.common_name
        resp.certificate_status = "valid"
        resp.expires_at = ss_cert.expires_at
        resp.certificate_type = "self-signed"
    return resp


@router.delete("/{agent_id}/certificates/{assignment_id}")
def unassign_certificate(
    agent_id: int,
    assignment_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target = db.query(DeploymentTarget).filter(DeploymentTarget.id == agent_id, DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents"))).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    ac = (
        db.query(AgentCertificate)
        .filter(
            AgentCertificate.id == assignment_id,
            AgentCertificate.target_id == agent_id,
        )
        .first()
    )
    if not ac:
        raise HTTPException(status_code=404, detail="Assignment not found")

    # Mark any active deployments for this cert+target as pending_removal
    if ac.certificate_id:
        active_deployments = (
            db.query(CertificateDeployment)
            .filter(
                CertificateDeployment.certificate_id == ac.certificate_id,
                CertificateDeployment.target_id == agent_id,
                CertificateDeployment.status.in_(["deployed", "pending", "failed"]),
            )
            .all()
        )
        cert = db.query(Certificate).filter(Certificate.id == ac.certificate_id).first()
        cn = cert.common_name if cert else None
    else:
        active_deployments = (
            db.query(CertificateDeployment)
            .filter(
                CertificateDeployment.self_signed_certificate_id == ac.self_signed_certificate_id,
                CertificateDeployment.target_id == agent_id,
                CertificateDeployment.status.in_(["deployed", "pending", "failed"]),
            )
            .all()
        )
        ss_cert = db.query(SelfSignedCertificate).filter(SelfSignedCertificate.id == ac.self_signed_certificate_id).first()
        cn = ss_cert.common_name if ss_cert else None

    has_deployed = False
    for dep in active_deployments:
        if dep.status == "deployed":
            dep.common_name = cn
            dep.status = "pending_removal"
            has_deployed = True
        else:
            db.delete(dep)

    if has_deployed:
        # Keep the AgentCertificate alive so the frontend can track removal.
        # It will be deleted when the agent reports "removed" for the last
        # pending_removal deployment.
        ac.pending_removal = True
    else:
        db.delete(ac)
    db.commit()
    return {"detail": "Certificate unassigned"}


@router.post("/{agent_id}/certificates/{assignment_id}/retry")
def retry_certificate_deployment(
    agent_id: int,
    assignment_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    target = db.query(DeploymentTarget).filter(
        DeploymentTarget.id == agent_id,
        DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents")),
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    ac = (
        db.query(AgentCertificate)
        .filter(
            AgentCertificate.id == assignment_id,
            AgentCertificate.target_id == agent_id,
        )
        .first()
    )
    if not ac:
        raise HTTPException(status_code=404, detail="Assignment not found")

    # Find the latest failed deployment for this cert+target
    from sqlalchemy import desc as _desc
    filters = [CertificateDeployment.target_id == agent_id]
    if ac.certificate_id:
        filters.append(CertificateDeployment.certificate_id == ac.certificate_id)
    else:
        filters.append(CertificateDeployment.self_signed_certificate_id == ac.self_signed_certificate_id)

    dep = (
        db.query(CertificateDeployment)
        .filter(*filters)
        .order_by(_desc(CertificateDeployment.created_at))
        .first()
    )

    if dep and dep.status == "failed":
        dep.status = "pending"
        dep.error_message = None
        db.commit()
        return {"detail": "Deployment retrying"}

    # No failed deployment — create a new pending one
    deployment = CertificateDeployment(
        certificate_id=ac.certificate_id,
        self_signed_certificate_id=ac.self_signed_certificate_id,
        target_id=agent_id,
        deploy_format=ac.deploy_format,
        status="pending",
    )
    db.add(deployment)
    db.commit()
    return {"detail": "Deployment retrying"}


# Install script endpoint

INSTALL_SCRIPT_TEMPLATE = r"""#!/bin/sh
# CertDax Agent Installer
# Generated for: {agent_name}
set -e

API_URL="{api_url}"
INSTALL_TOKEN="{install_token}"
INSTALL_DIR="/usr/local/bin"
BINARY_NAME="certdax-agent"
CONFIG_DIR="/etc/certdax"
STATE_DIR="/var/lib/certdax"

# Detect architecture
ARCH=$(uname -m)
case "$ARCH" in
  x86_64)  GOARCH="amd64" ;;
  aarch64) GOARCH="arm64" ;;
  armv7l|armv6l) GOARCH="arm" ;;
  i686|i386) GOARCH="386" ;;
  *) echo "Unsupported architecture: $ARCH"; exit 1 ;;
esac

echo "CertDax Agent Installer"
echo "==========================="
echo "Agent:        {agent_name}"
echo "Architecture: ${{ARCH}} (${{GOARCH}})"
echo "Backend URL:  ${{API_URL}}"
echo "Vault URL:    {vault_addr}"
echo ""

# CA bundle for the binary download. The bootstrap URL is the regular
# dashboard, whose certificate usually comes from a public or private CA,
# not from the internal CertDax CA. --cacert replaces curl's default trust
# store, so start from the host's own store and add the internal chain
# (which includes the dashboard's private CA, detected or from Settings).
CA_CERT_FILE="$(mktemp /tmp/certdax-ca.XXXXXX)"
for f in /etc/ssl/certs/ca-certificates.crt /etc/pki/tls/certs/ca-bundle.crt \
         /etc/ssl/ca-bundle.pem /etc/pki/tls/cacert.pem \
         /etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem /etc/ssl/cert.pem; do
  if [ -r "$f" ]; then cat "$f" > "${{CA_CERT_FILE}}"; break; fi
done
cat >> "${{CA_CERT_FILE}}" <<CAPEM
{ca_chain_raw}
CAPEM

# Download binary
# Use the bootstrap URL (regular HTTPS frontend) — NOT the mTLS pass-through
# port — because the installer has no client cert yet and the binary
# download endpoint uses bearer-token auth.
DOWNLOAD_URL="{bootstrap_url}/api/agents/install/binary/${{GOARCH}}"
echo "Downloading agent binary..."
if curl -fsSL --cacert "${{CA_CERT_FILE}}" -H "Authorization: Bearer ${{INSTALL_TOKEN}}" -o /tmp/${{BINARY_NAME}} "${{DOWNLOAD_URL}}"; then
  install -m 755 /tmp/${{BINARY_NAME}} "${{INSTALL_DIR}}/${{BINARY_NAME}}"
  rm -f /tmp/${{BINARY_NAME}}
  echo "Installed binary to ${{INSTALL_DIR}}/${{BINARY_NAME}}"
else
  echo "Error: could not download binary. Make sure the binaries are available on the server."
  echo "Alternative: manually copy the binary to ${{INSTALL_DIR}}/${{BINARY_NAME}}"
  if [ ! -x "${{INSTALL_DIR}}/${{BINARY_NAME}}" ]; then
    rm -f "${{CA_CERT_FILE}}"
    exit 1
  fi
  echo "Existing binary found, continuing with config setup..."
fi
rm -f "${{CA_CERT_FILE}}"

# Create config + state dirs
mkdir -p "${{CONFIG_DIR}}" "${{STATE_DIR}}"
chmod 700 "${{STATE_DIR}}"
# Fresh enrolment bundle implies fresh Vault/AppRole identity.
# Remove stale state from previous installs so the agent does not
# reuse an old cached vault_token/cert pair bound to an outdated role.
rm -f "${{STATE_DIR}}/vault_token" "${{STATE_DIR}}/cert.pem" "${{STATE_DIR}}/cert.key" "${{STATE_DIR}}/cert.serial" "${{STATE_DIR}}/ca.pem"
cat > "${{CONFIG_DIR}}/config.yaml" <<YAML
backend_url: "${{API_URL}}"
agent_id: {agent_id}
common_name: "{common_name}"
vault_addr: "{vault_addr}"
role_id: "{role_id}"
wrap_token: "{wrap_token}"
state_dir: "${{STATE_DIR}}"
poll_interval: 30
ca_chain_pem: |
{ca_chain_indented}
YAML
chmod 600 "${{CONFIG_DIR}}/config.yaml"
echo "Config written to ${{CONFIG_DIR}}/config.yaml"

# Create systemd service
if [ -d "/etc/systemd/system" ]; then
  cat > /etc/systemd/system/certdax-agent.service <<SERVICE
[Unit]
Description=CertDax Deploy Agent
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=${{INSTALL_DIR}}/${{BINARY_NAME}} --config ${{CONFIG_DIR}}/config.yaml
Restart=always
RestartSec=10
User=root

[Install]
WantedBy=multi-user.target
SERVICE
  systemctl daemon-reload
  systemctl enable certdax-agent
  systemctl restart certdax-agent
  echo "Systemd service installed and started"
fi

echo ""
echo "Done! Agent is running."
if [ -z "${{SKIP_BINARY}}" ]; then
  ${{INSTALL_DIR}}/${{BINARY_NAME}} --version
fi
"""


@router.get("/{agent_id}/install-script", response_class=PlainTextResponse)
def get_install_script(
    agent_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    """Return the Linux install script for ``agent_id``.

    Authentication: a logged-in user with access to the agent's group,
    OR a valid install-token JWT (used by the curl one-liner).
    """
    auth_header = request.headers.get("authorization", "")
    raw = auth_header[7:] if auth_header.startswith("Bearer ") else ""
    if not raw:
        raise HTTPException(status_code=401, detail="Authentication required")

    install_aid = _verify_install_token(raw)
    if install_aid == agent_id:
        target = db.query(DeploymentTarget).filter(DeploymentTarget.id == agent_id).first()
    else:
        user = resolve_user_from_raw_token(raw, db)
        if not user:
            raise HTTPException(status_code=401, detail="Invalid token")
        target = db.query(DeploymentTarget).filter(
            DeploymentTarget.id == agent_id,
            DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents")),
        ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Mint a fresh enrolment bundle (drops any old AppRole). The wrap_token
    # is single-use and short-lived; it must be embedded in the install
    # script and consumed by the agent on first start.
    bundle = agent_enrolment.enrol_agent(target)
    db.commit()

    # Short-lived bearer that authorises only the binary download.
    install_token = _make_install_token(target.id)

    # Determine API URL: AGENT_BACKEND_URL (mTLS port) takes priority, then DB
    # setting (frontend URL from Setup Wizard), then API_BASE_URL, then headers.
    from app.config import settings as _settings
    from app.models.app_settings import AppSettings
    _app = db.query(AppSettings).first()
    _db_base_url = (_app.api_base_url or "").strip().rstrip("/") if _app else ""
    if _settings.AGENT_BACKEND_URL:
        api_url = _settings.AGENT_BACKEND_URL.rstrip("/")
    elif _db_base_url:
        api_url = _db_base_url
    elif _settings.API_BASE_URL:
        api_url = _settings.API_BASE_URL.rstrip("/")
    else:
        forwarded_proto = request.headers.get("x-forwarded-proto", "https")
        forwarded_host = request.headers.get("x-forwarded-host") or request.headers.get("host")
        if forwarded_host:
            api_url = f"{forwarded_proto}://{forwarded_host}"
        else:
            api_url = str(request.base_url).rstrip("/")

    # Bootstrap URL for the binary download — must NOT be the mTLS
    # pass-through port: the host has no client certificate yet. Prefer
    # INSTALL_BOOTSTRAP_URL, fall back to API_BASE_URL / DB api_base_url,
    # and last to the origin this script was fetched from (which the
    # host evidently can reach without a client certificate).
    bootstrap_url = _resolve_bootstrap_url(request, _db_base_url)

    # A private CA on the dashboard: add it so the download (and anything
    # else on that host) works. Only for a configured URL, never for one
    # taken from request headers.
    from app.services import agent_trust
    ca_chain = bundle.ca_chain_pem
    if bootstrap_url == agent_trust.configured_dashboard_url():
        ca_chain = agent_trust.with_extra_trust(ca_chain, agent_trust.extra_trust_for([bootstrap_url]))

    ca_chain_indented = "\n".join(
        "    " + line for line in ca_chain.splitlines()
    )

    script = INSTALL_SCRIPT_TEMPLATE.format(
        agent_name=target.name,
        api_url=api_url,
        install_token=install_token,
        agent_id=bundle.agent_id,
        common_name=bundle.common_name,
        vault_addr=bundle.vault_addr,
        role_id=bundle.role_id,
        wrap_token=bundle.wrap_token,
        ca_chain_indented=ca_chain_indented,
        ca_chain_raw=ca_chain,
        bootstrap_url=bootstrap_url,
    )
    return PlainTextResponse(content=script, media_type="text/plain")


# ── Windows agent endpoints ──────────────────────────────────────────────────

def _get_ca_cert_and_key(ca_id: int, db: Session):
    """Return (cert_pem, key_pem) for a self-signed CA, decrypting the private key."""
    from app.models.selfsigned import SelfSignedCertificate
    from app.services import secret_store

    ca = db.query(SelfSignedCertificate).filter(
        SelfSignedCertificate.id == ca_id,
        SelfSignedCertificate.is_ca == True,
    ).first()
    if not ca:
        raise HTTPException(status_code=404, detail="CA not found or not a CA certificate")
    if not ca.certificate_pem or not ca.private_key_pem_encrypted:
        raise HTTPException(status_code=400, detail="CA certificate or private key not available")
    return ca.certificate_pem, secret_store.decrypt_private_key(ca.private_key_pem_encrypted)


def _resolve_agent_api_url(request: Request, db: Session) -> str:
    """URL the installed agent uses to reach the backend (embedded as ``backend_url``).

    Agents trust only the internal Vault CA for the backend's server cert, so this
    must be the agent (mTLS) endpoint, not the public dashboard URL. Order:
    AGENT_BACKEND_URL (mTLS port), then the DB setting (frontend URL from the
    Setup Wizard), then API_BASE_URL, then the request's own origin. The Linux and
    PowerShell install scripts use the same order.
    """
    from app.config import settings as _settings
    from app.models.app_settings import AppSettings

    if _settings.AGENT_BACKEND_URL:
        return _settings.AGENT_BACKEND_URL.rstrip("/")
    _app = db.query(AppSettings).first()
    db_base_url = (_app.api_base_url or "").strip().rstrip("/") if _app else ""
    if db_base_url:
        return db_base_url
    if _settings.API_BASE_URL:
        return _settings.API_BASE_URL.rstrip("/")
    forwarded_proto = request.headers.get("x-forwarded-proto", "https")
    forwarded_host = request.headers.get("x-forwarded-host") or request.headers.get("host")
    if forwarded_host:
        return f"{forwarded_proto}://{forwarded_host}"
    return str(request.base_url).rstrip("/")


def _generate_codesign_cert(ca_cert_pem: str, ca_key_pem: str, agent_name: str) -> tuple[str, str]:
    """Generate a code-signing certificate signed by the given CA. Returns (cert_pem, key_pem)."""
    from cryptography import x509 as cx509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID
    import datetime

    ca_cert = cx509.load_pem_x509_certificate(ca_cert_pem.encode())
    ca_key = serialization.load_pem_private_key(ca_key_pem.encode(), password=None)

    # Generate a new RSA key for the code-signing cert
    priv_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    subject = cx509.Name([
        cx509.NameAttribute(cx509.NameOID.COMMON_NAME, f"CertDax Agent - {agent_name}"),
        cx509.NameAttribute(cx509.NameOID.ORGANIZATION_NAME, "CertDax"),
    ])

    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        cx509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(priv_key.public_key())
        .serial_number(cx509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(
            cx509.BasicConstraints(ca=False, path_length=None), critical=True
        )
        .add_extension(
            cx509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            cx509.ExtendedKeyUsage([ExtendedKeyUsageOID.CODE_SIGNING]),
            critical=False,
        )
        # SubjectKeyIdentifier allows Windows to identify this cert in the chain
        .add_extension(
            cx509.SubjectKeyIdentifier.from_public_key(priv_key.public_key()),
            critical=False,
        )
        # AuthorityKeyIdentifier links this cert back to the CA — required for chain building
        .add_extension(
            authority_key_identifier(ca_cert),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())  # type: ignore[arg-type]
    )

    cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    # PKCS#8 format ("BEGIN PRIVATE KEY") is more universally supported by osslsigncode
    key_pem = priv_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return cert_pem, key_pem


def _osslsign(cs_cert_pem: str, ca_cert_pem: str, cs_key_pem: str,
              in_path: str, out_path: str, tmpdir: str, description: str = "CertDax Agent") -> None:
    """
    Sign a Windows PE binary using osslsigncode.

    The full certificate chain (leaf + CA) is written into a single PEM file passed
    via -certs. This is more reliable than -certs + -ac with some osslsigncode builds.
    Raises RuntimeError with the actual error output on failure.
    """
    import os
    import subprocess

    chain_file = os.path.join(tmpdir, "_sign_chain.pem")
    key_file   = os.path.join(tmpdir, "_sign_key.pem")

    # Chain: leaf cert first, then CA cert — this is the Authenticode-expected order
    with open(chain_file, "w") as f:
        f.write(cs_cert_pem)
        f.write(ca_cert_pem)
    with open(key_file, "w") as f:
        f.write(cs_key_pem)

    result = subprocess.run(
        [
            "osslsigncode", "sign",
            "-certs", chain_file,
            "-key",   key_file,
            "-h",     "sha256",
            "-n",     description,
            "-in",    in_path,
            "-out",   out_path,
        ],
        capture_output=True,
        timeout=60,
    )
    if result.returncode != 0:
        err = (result.stderr.decode() or result.stdout.decode()).strip()[:800]
        raise RuntimeError(f"osslsigncode failed (exit {result.returncode}): {err}")


@router.get("/{agent_id}/install/windows-binary")
def download_windows_agent_binary(
    agent_id: int,
    ca_id: int,
    request: Request,
    db: Session = Depends(get_db),
    token: Optional[str] = Query(default=None),
    arch: str = Query(default="amd64", description="Windows architecture: amd64, arm64, 386"),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_optional_bearer),
):
    """
    Download a Windows .exe agent binary signed with a code-signing certificate
    issued by the specified self-signed CA.
    """
    import os
    import tempfile
    import subprocess
    from fastapi.responses import FileResponse, Response

    raw = token or (credentials.credentials if credentials else None)
    if not raw:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = resolve_user_from_raw_token(raw, db)
    if user:
        target = db.query(DeploymentTarget).filter(
            DeploymentTarget.id == agent_id,
            DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents")),
        ).first()
    else:
        install_aid = _verify_install_token(raw)
        if install_aid != agent_id:
            raise HTTPException(status_code=401, detail="Invalid token")
        target = db.query(DeploymentTarget).filter(
            DeploymentTarget.id == agent_id,
        ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Validate and locate the pre-built Windows binary for requested arch
    windows_binary = _resolve_windows_agent_binary_path(arch)
    if not os.path.isfile(windows_binary):
        raise HTTPException(
            status_code=404,
            detail=f"Windows agent binary for {arch} not found. Make sure the backend was built with Windows support.",
        )

    # Generate code-signing cert signed by the selected CA
    ca_cert_pem, ca_key_pem = _get_ca_cert_and_key(ca_id, db)
    cs_cert_pem, cs_key_pem = _generate_codesign_cert(ca_cert_pem, ca_key_pem, target.name)

    # Write temp files for signing
    with tempfile.TemporaryDirectory() as tmpdir:
        cs_cert_file = os.path.join(tmpdir, "codesign.crt")
        cs_key_file = os.path.join(tmpdir, "codesign.key")
        ca_cert_file = os.path.join(tmpdir, "ca.crt")
        signed_exe = os.path.join(tmpdir, "certdax-agent.exe")

        try:
            _osslsign(cs_cert_pem, ca_cert_pem, cs_key_pem,
                      windows_binary, signed_exe, tmpdir,
                      description=f"CertDax Agent - {target.name}")
        except (FileNotFoundError, RuntimeError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        with open(signed_exe, "rb") as f:
            exe_bytes = f.read()

    safe_name = target.name.replace(" ", "_").replace("/", "_")
    return Response(
        content=exe_bytes,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="certdax-agent-{safe_name}.exe"'},
    )


@router.get("/{agent_id}/install/ca-cert")
def download_agent_ca_cert(
    agent_id: int,
    ca_id: int,
    db: Session = Depends(get_db),
    token: Optional[str] = Query(default=None),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_optional_bearer),
):
    """Download the CA certificate that signed the Windows agent binary."""
    from fastapi.responses import Response

    raw = token or (credentials.credentials if credentials else None)
    if not raw:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = resolve_user_from_raw_token(raw, db)
    if user:
        target = db.query(DeploymentTarget).filter(
            DeploymentTarget.id == agent_id,
            DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents")),
        ).first()
    else:
        install_aid = _verify_install_token(raw)
        if install_aid != agent_id:
            raise HTTPException(status_code=401, detail="Invalid token")
        target = db.query(DeploymentTarget).filter(
            DeploymentTarget.id == agent_id,
        ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    ca_cert_pem, _ = _get_ca_cert_and_key(ca_id, db)
    safe_name = target.name.replace(" ", "_").replace("/", "_")
    return Response(
        content=ca_cert_pem.encode(),
        media_type="application/x-pem-file",
        headers={"Content-Disposition": f'attachment; filename="certdax-ca-{safe_name}.crt"'},
    )


@router.get("/{agent_id}/install/windows-script", response_class=PlainTextResponse)
def get_windows_install_script(
    agent_id: int,
    ca_id: int,
    request: Request,
    db: Session = Depends(get_db),
    token: Optional[str] = Query(default=None, description="Bearer token passed as query param (for iwr | iex installs)"),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_optional_bearer),
):
    raw = token or (credentials.credentials if credentials else None)
    if not raw:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = resolve_user_from_raw_token(raw, db)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    target = db.query(DeploymentTarget).filter(
        DeploymentTarget.id == agent_id,
        DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents")),
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Determine base API URL: AGENT_BACKEND_URL (mTLS port) takes priority, then
    # DB setting (frontend URL from Setup Wizard), then API_BASE_URL, then headers.
    from app.config import settings as _settings
    from app.models.app_settings import AppSettings
    _app = db.query(AppSettings).first()
    _db_base_url = (_app.api_base_url or "").strip().rstrip("/") if _app else ""
    if _settings.AGENT_BACKEND_URL:
        api_url = _settings.AGENT_BACKEND_URL.rstrip("/")
    elif _db_base_url:
        api_url = _db_base_url
    elif _settings.API_BASE_URL:
        api_url = _settings.API_BASE_URL.rstrip("/")
    else:
        forwarded_proto = request.headers.get("x-forwarded-proto", "https")
        forwarded_host = request.headers.get("x-forwarded-host") or request.headers.get("host")
        if forwarded_host:
            api_url = f"{forwarded_proto}://{forwarded_host}"
        else:
            api_url = str(request.base_url).rstrip("/")

    # Generate a one-shot install bearer token for the binary download.
    # The running agent uses mTLS, not this token.
    install_token = _make_install_token(target.id)
    install_token = _make_install_token(target.id)

    # Mint a fresh enrolment bundle (drops any old AppRole).
    bundle = agent_enrolment.enrol_agent(target)
    db.commit()

    auth_header = f'Authorization: Bearer {install_token}'
    # The CA cert + binary are downloaded BEFORE the trust import and
    # before the host has a client certificate, so never from the mTLS
    # api_url (see _resolve_bootstrap_url). All other URLs in the script
    # body — the agent runtime URL, future API calls — keep using the
    # canonical HTTPS api_url.
    bootstrap_url = _resolve_bootstrap_url(request, _db_base_url)
    binary_base_url = f"{bootstrap_url}/api/agents/{agent_id}/install/windows-binary?ca_id={ca_id}"
    ca_cert_url = f"{bootstrap_url}/api/agents/{agent_id}/install/ca-cert?ca_id={ca_id}"

    # Indent CA chain for here-string in YAML
    ca_chain_indented = "\n".join("  " + line for line in bundle.ca_chain_pem.splitlines())

    script = f"""#Requires -RunAsAdministrator
# CertDax Windows Agent Installer
# Generated for: {target.name}
# Run this script in an elevated PowerShell session.

$ErrorActionPreference = "Stop"

# Runtime admin check (the #Requires directive above is ignored when this
# script is piped to iex via Invoke-WebRequest, so we re-check here).
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {{
    Write-Host "ERROR: This installer must be run from an elevated (Administrator) PowerShell session." -ForegroundColor Red
    Write-Host "       Right-click PowerShell and choose 'Run as Administrator', then re-run the install command." -ForegroundColor Red
    throw "CertDax installer requires Administrator privileges."
}}

$AgentName  = "{target.name}"
$ApiUrl     = "{api_url}"
$InstallToken = "{install_token}"
$VaultAddr  = "{bundle.vault_addr}"
$AgentId    = {bundle.agent_id}
$CommonName = "{bundle.common_name}"
$RoleId     = "{bundle.role_id}"
$WrapToken  = "{bundle.wrap_token}"
$InstallDir = "C:\\ProgramData\\CertDax"
$BinaryPath = "$InstallDir\\certdax-agent.exe"
$ConfigPath = "$InstallDir\\config.yaml"
$StateDir   = "$InstallDir\\state"
$ServiceName = "CertDaxAgent"

function Wait-ServiceStopped([string]$Name, [int]$TimeoutSec = 30) {{
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {{
        $svc = Get-Service -Name $Name -ErrorAction SilentlyContinue
        if (-not $svc -or $svc.Status -eq 'Stopped') {{ return $true }}
        Start-Sleep -Milliseconds 500
    }}
    return $false
}}

function Wait-ServiceDeleted([string]$Name, [int]$TimeoutSec = 30) {{
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {{
        $svc = Get-Service -Name $Name -ErrorAction SilentlyContinue
        if (-not $svc) {{ return $true }}
        Start-Sleep -Milliseconds 500
    }}
    return $false
}}

Write-Host "CertDax Agent Installer" -ForegroundColor Cyan
Write-Host "=========================" -ForegroundColor Cyan
Write-Host "Agent: $AgentName"
Write-Host ""

# Detect architecture
$ProcessorArch = $env:PROCESSOR_ARCHITECTURE
# PROCESSOR_ARCHITEW6432 is set when running 32-bit PowerShell on a 64-bit OS
if ($env:PROCESSOR_ARCHITEW6432) {{ $ProcessorArch = $env:PROCESSOR_ARCHITEW6432 }}
$Arch = switch ($ProcessorArch) {{
    'AMD64' {{ 'amd64' }}
    'ARM64' {{ 'arm64' }}
    'x86'   {{ '386' }}
    default {{ throw "Unsupported processor architecture: $ProcessorArch" }}
}}
Write-Host "Detected architecture: $ProcessorArch ($Arch)" -ForegroundColor DarkGray
Write-Host ""

$BinaryUrl  = "{binary_base_url}&arch=$Arch"
$CaCertUrl  = "{ca_cert_url}"
$headers    = @{{ Authorization = "Bearer $InstallToken" }}

# Step 1 – Install CA certificate into Trusted Root + Trusted Publishers
# Adding to TrustedPublisher suppresses the SmartScreen reputation warning for this CA.
# We use certutil.exe instead of Import-Certificate because the PKI PowerShell module
# fails on hardened hosts (Defender Tamper Protection, ASR rules, GPO restrictions on
# the cert store) where certutil's lower-level CryptoAPI calls still succeed.
Write-Host "[1/4] Installing CA certificate into Trusted Root + Trusted Publishers..." -ForegroundColor Yellow
$caCertPath = "$env:TEMP\\certdax-ca.crt"
Invoke-WebRequest -Uri $CaCertUrl -Headers $headers -OutFile $caCertPath

function Add-CertToStore {{
    param([string]$Path, [string]$Store)
    # Try certutil first (most reliable on hardened Windows hosts).
    $proc = Start-Process -FilePath "certutil.exe" -ArgumentList @("-addstore", "-f", $Store, "`"$Path`"") -NoNewWindow -Wait -PassThru
    if ($proc.ExitCode -eq 0) {{ return }}
    Write-Host "   certutil failed (exit $($proc.ExitCode)) for store '$Store'; falling back to Import-Certificate..." -ForegroundColor DarkYellow
    try {{
        Import-Certificate -FilePath $Path -CertStoreLocation "Cert:\\LocalMachine\\$Store" -ErrorAction Stop | Out-Null
    }} catch {{
        throw "Failed to add CA certificate to LocalMachine\\$Store. Both certutil and Import-Certificate failed. " +
              "This is usually caused by Defender Tamper Protection, an ASR rule, or a Group Policy restriction on the certificate store. " +
              "Original error: $($_.Exception.Message)"
    }}
}}

Add-CertToStore -Path $caCertPath -Store "Root"
Add-CertToStore -Path $caCertPath -Store "TrustedPublisher"
Remove-Item $caCertPath -Force
Write-Host "   CA certificate installed." -ForegroundColor Green

# Step 2 – Stop existing service and download the signed agent binary
Write-Host "[2/4] Downloading signed agent binary..." -ForegroundColor Yellow
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
$existingService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($existingService) {{
    Write-Host "   Existing service found — stopping before upgrade..." -ForegroundColor Yellow
    Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
    if (-not (Wait-ServiceStopped -Name $ServiceName -TimeoutSec 30)) {{
        Write-Host "   WARN: Service did not fully stop within timeout; continuing upgrade." -ForegroundColor DarkYellow
    }}
}}
Invoke-WebRequest -Uri $BinaryUrl -Headers $headers -OutFile $BinaryPath
Write-Host "   Binary downloaded to $BinaryPath" -ForegroundColor Green

# Step 3 – Write configuration file
Write-Host "[3/4] Writing configuration..." -ForegroundColor Yellow
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
# Fresh enrolment bundle implies fresh Vault/AppRole identity.
# Remove stale state from previous installs so the agent does not
# reuse an old cached vault_token/cert pair bound to an outdated role.
Remove-Item -Path "$StateDir\\vault_token" -Force -ErrorAction SilentlyContinue
Remove-Item -Path "$StateDir\\cert.pem" -Force -ErrorAction SilentlyContinue
Remove-Item -Path "$StateDir\\cert.key" -Force -ErrorAction SilentlyContinue
Remove-Item -Path "$StateDir\\cert.serial" -Force -ErrorAction SilentlyContinue
Remove-Item -Path "$StateDir\\ca.pem" -Force -ErrorAction SilentlyContinue
@"
backend_url: "$ApiUrl"
agent_id: $AgentId
common_name: "$CommonName"
vault_addr: "$VaultAddr"
role_id: "$RoleId"
wrap_token: "$WrapToken"
state_dir: '$StateDir'
poll_interval: 30
ca_chain_pem: |
{ca_chain_indented}
"@ | Set-Content -Path $ConfigPath -Encoding UTF8
Write-Host "   Config written to $ConfigPath" -ForegroundColor Green

# Step 4 – Install (or re-register) as Windows service
$existingService = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($existingService) {{
    Write-Host "[4/4] Re-registering Windows service (upgrade)..." -ForegroundColor Yellow
    Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
    sc.exe delete $ServiceName | Out-Null
    if (-not (Wait-ServiceDeleted -Name $ServiceName -TimeoutSec 30)) {{
        throw "Service '$ServiceName' could not be deleted in time (likely marked-for-delete or still locked)."
    }}
}} else {{
    Write-Host "[4/4] Installing Windows service..." -ForegroundColor Yellow
}}
New-Service -Name $ServiceName `
            -BinaryPathName "`"$BinaryPath`" --config `"$ConfigPath`"" `
            -DisplayName "CertDax Deploy Agent" `
            -Description "CertDax certificate deployment agent for {target.name}" `
            -StartupType Automatic | Out-Null
# Configure recovery: restart after 30 s on 1st, 2nd, and subsequent failures.
# Reset the failure count after 1 day of clean uptime.
sc.exe failure $ServiceName reset= 86400 actions= restart/30000/restart/30000/restart/30000 | Out-Null
for ($attempt = 1; $attempt -le 3; $attempt++) {{
    try {{
        Start-Service -Name $ServiceName -ErrorAction Stop
        break
    }} catch {{
        if ($attempt -eq 3) {{
            & sc.exe query $ServiceName | Out-Host
            if (Test-Path "$InstallDir\\logs\\certdax-agent.log") {{
                Write-Host "---- Last agent log lines ----" -ForegroundColor DarkYellow
                Get-Content -Path "$InstallDir\\logs\\certdax-agent.log" -Tail 40 -ErrorAction SilentlyContinue | Out-Host
                Write-Host "------------------------------" -ForegroundColor DarkYellow
            }}
            throw
        }}
        Start-Sleep -Seconds 2
    }}
}}
Write-Host "   Service '$ServiceName' installed and started." -ForegroundColor Green

# Write uninstall helper script
$UninstallPath = "$InstallDir\\uninstall.ps1"
@'
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {{
    Start-Process powershell -Verb RunAs -ArgumentList "-ExecutionPolicy Bypass -File `"$($MyInvocation.MyCommand.Path)`""
    exit
}}
$ServiceName = "CertDaxAgent"
$InstallDir  = "C:\\ProgramData\\CertDax"

Write-Host "Stopping CertDax Agent service..." -ForegroundColor Yellow
Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
sc.exe delete $ServiceName | Out-Null
Start-Sleep -Seconds 2

Write-Host "Removing files..." -ForegroundColor Yellow
Remove-Item -Path "$InstallDir\\certdax-agent.exe" -Force -ErrorAction SilentlyContinue
Remove-Item -Path "$InstallDir\\config.yaml"        -Force -ErrorAction SilentlyContinue
Remove-Item -Path "$InstallDir\\logs"               -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -Path $MyInvocation.MyCommand.Path     -Force -ErrorAction SilentlyContinue
Remove-Item -Path $InstallDir                      -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "CertDax Agent removed." -ForegroundColor Cyan
'@ | Set-Content -Path $UninstallPath -Encoding UTF8

Write-Host ""
Write-Host "Done! CertDax agent is running as a Windows service." -ForegroundColor Cyan
Write-Host ""
Write-Host "Useful commands:" -ForegroundColor DarkCyan
Write-Host "  Check status : Get-Service -Name $ServiceName"
Write-Host "  View logs    : Get-Content -Path `"$InstallDir\\logs\\certdax-agent.log`" -Tail 50"
Write-Host "  Live logs    : Get-Content -Path `"$InstallDir\\logs\\certdax-agent.log`" -Wait -Tail 20"
Write-Host "  Uninstall    : powershell -ExecutionPolicy Bypass -File `"$UninstallPath`""
"""

    return PlainTextResponse(content=script, media_type="text/plain")


# ── NSIS Windows Installer ────────────────────────────────────────────────────

_NSIS_TEMPLATE = r"""; CertDax Agent Windows Installer
; Agent: {agent_name_display}

!include "MUI2.nsh"

Name "CertDax Agent"
BrandingText "CertDax Certificate Management"
OutFile "{out_file}"
InstallDir "$PROGRAMFILES64\CertDax"
InstallDirRegKey HKLM "Software\CertDax\Agent" "InstallDir"
RequestExecutionLevel admin
Unicode True

VIProductVersion "1.0.0.0"
VIAddVersionKey "ProductName" "CertDax Agent"
VIAddVersionKey "CompanyName" "CertDax"
VIAddVersionKey "FileDescription" "CertDax Certificate Deployment Agent"
VIAddVersionKey "FileVersion" "1.0.0"
VIAddVersionKey "LegalCopyright" "CertDax"

!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Welcome to CertDax Agent Setup"
!define MUI_WELCOMEPAGE_TEXT "This wizard will install the CertDax Agent on your computer.$\r$\n$\r$\nThe agent automatically manages certificate deployments and installs certificates into the correct Windows certificate stores.$\r$\n$\r$\nClick Next to continue."
!define MUI_FINISHPAGE_TITLE "CertDax Agent Installed"
!define MUI_FINISHPAGE_TEXT "The CertDax Agent has been successfully installed and started as a Windows service.$\r$\n$\r$\nAgent: {agent_name_display}$\r$\nService: CertDaxAgent$\r$\n$\r$\nThe service is now running and will automatically connect to CertDax to manage certificate deployments."

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

Section "CertDax Agent" SecMain
    SectionIn RO

    ; ---- Install agent binary ----
    SetOutPath "$INSTDIR"
    File "certdax-agent.exe"

    ; ---- Install CA certificate into Trusted Root + Trusted Publishers ----
    ; Adding to TrustedPublisher suppresses the SmartScreen reputation warning
    ; for all executables signed by this CA on this machine.
    SetOutPath "$TEMP"
    File "ca.crt"
    DetailPrint "Installing CA certificate into Trusted Root Certification Authorities..."
    ExecWait 'certutil.exe -addstore -f "Root" "$TEMP\ca.crt"' $0
    DetailPrint "Installing CA certificate into Trusted Publishers..."
    ExecWait 'certutil.exe -addstore -f "TrustedPublisher" "$TEMP\ca.crt"' $0
    Delete "$TEMP\ca.crt"

    ; ---- Write agent configuration ----
    CreateDirectory "C:\ProgramData\CertDax"
    SetOutPath "C:\ProgramData\CertDax"
    File "config.yaml"

    ; ---- Install Windows service via PowerShell script ----
    SetOutPath "$TEMP"
    File "install-service.ps1"
    DetailPrint "Installing CertDax Agent service..."
    ExecWait 'powershell.exe -ExecutionPolicy Bypass -File "$TEMP\install-service.ps1" -InstallDir "$INSTDIR"' $0
    Delete "$TEMP\install-service.ps1"

    ; ---- Write uninstaller ----
    SetOutPath "$INSTDIR"
    WriteUninstaller "$INSTDIR\uninstall.exe"

    ; ---- Register in Add/Remove Programs ----
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\CertDaxAgent" "DisplayName" "CertDax Agent"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\CertDaxAgent" "UninstallString" '"$INSTDIR\uninstall.exe"'
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\CertDaxAgent" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\CertDaxAgent" "InstallLocation" "$INSTDIR"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\CertDaxAgent" "Publisher" "CertDax"
    WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\CertDaxAgent" "DisplayVersion" "1.0.0"
    WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\CertDaxAgent" "NoModify" 1
    WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\CertDaxAgent" "NoRepair" 1
    WriteRegStr HKLM "Software\CertDax\Agent" "InstallDir" "$INSTDIR"
SectionEnd

Section "Uninstall"
    ; Stop and remove service
    DetailPrint "Stopping CertDax Agent service..."
    ExecWait 'sc.exe stop CertDaxAgent' $0
    ExecWait 'sc.exe delete CertDaxAgent' $0
    Sleep 2000

    ; Remove binary + uninstaller
    Delete "$INSTDIR\certdax-agent.exe"
    Delete "$INSTDIR\uninstall.exe"
    RMDir "$INSTDIR"

    ; Remove config, logs and data directory
    Delete "$PROFILE\..\ProgramData\CertDax\config.yaml"
    Delete "$PROFILE\..\ProgramData\CertDax\uninstall.ps1"
    Delete "$PROFILE\..\ProgramData\CertDax\logs\certdax-agent.log"
    Delete "$PROFILE\..\ProgramData\CertDax\logs\certdax-agent.log.1"
    RMDir "$PROFILE\..\ProgramData\CertDax\logs"
    RMDir "$PROFILE\..\ProgramData\CertDax"

    ; Remove registry entries
    DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\CertDaxAgent"
    DeleteRegKey HKLM "Software\CertDax"

    DetailPrint "CertDax Agent removed."
SectionEnd
"""


@router.get("/{agent_id}/install/windows-installer")
def download_windows_installer(
    agent_id: int,
    ca_id: int,
    request: Request,
    db: Session = Depends(get_db),
    arch: str = Query(default="amd64", description="Windows architecture: amd64, arm64, 386"),
    user: User = Depends(get_current_user),
):
    """
    Build and download a Windows NSIS installer for the CertDax agent.
    The installer embeds the signed binary, CA cert, config, and service script.
    It presents a wizard UI (Welcome → Directory → Install → Finish) and registers
    the agent as a Windows service on completion.
    """
    import os
    import re
    import tempfile
    import subprocess
    from fastapi.responses import Response

    target = db.query(DeploymentTarget).filter(
        DeploymentTarget.id == agent_id,
        DeploymentTarget.group_id.in_(visible_group_ids(db, user, "agents")),
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    # Validate arch and locate the pre-built Windows binary
    windows_binary = _resolve_windows_agent_binary_path(arch)
    if not os.path.isfile(windows_binary):
        raise HTTPException(
            status_code=404,
            detail=f"Windows agent binary for {arch} not found. Make sure the backend was built with Windows support.",
        )

    # Code-sign the binary using the chosen CA
    ca_cert_pem, ca_key_pem = _get_ca_cert_and_key(ca_id, db)
    cs_cert_pem, cs_key_pem = _generate_codesign_cert(ca_cert_pem, ca_key_pem, target.name)

    # Determine API URL (same resolution as the install scripts: agent mTLS endpoint first)
    api_url = _resolve_agent_api_url(request, db)

    # Mint a fresh enrolment bundle for this installer (drops any old AppRole).
    bundle = agent_enrolment.enrol_agent(target)
    db.commit()

    with tempfile.TemporaryDirectory() as tmpdir:
        agent_exe    = os.path.join(tmpdir, "certdax-agent.exe")
        ca_crt       = os.path.join(tmpdir, "ca.crt")
        config_yaml  = os.path.join(tmpdir, "config.yaml")
        svc_ps1      = os.path.join(tmpdir, "install-service.ps1")
        nsi_script   = os.path.join(tmpdir, "installer.nsi")
        installer_exe = os.path.join(tmpdir, "certdax-agent-installer.exe")

        # --- Sign the agent binary ---
        try:
            _osslsign(cs_cert_pem, ca_cert_pem, cs_key_pem,
                      windows_binary, agent_exe, tmpdir,
                      description=f"CertDax Agent - {target.name}")
        except (FileNotFoundError, RuntimeError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        # --- Write CA cert (bundled into installer) ---
        with open(ca_crt, "w") as f:
            f.write(ca_cert_pem)

        # --- Write config.yaml (bundled into installer) ---
        ca_chain_yaml = "\n".join("  " + line for line in bundle.ca_chain_pem.splitlines())
        with open(config_yaml, "w") as f:
            f.write(f'backend_url: "{api_url}"\n')
            f.write(f'agent_id: {bundle.agent_id}\n')
            f.write(f'common_name: "{bundle.common_name}"\n')
            f.write(f'vault_addr: "{bundle.vault_addr}"\n')
            f.write(f'role_id: "{bundle.role_id}"\n')
            f.write(f'wrap_token: "{bundle.wrap_token}"\n')
            f.write('state_dir: "C:\\\\ProgramData\\\\CertDax\\\\state"\n')
            f.write("poll_interval: 30\n")
            f.write("ca_chain_pem: |\n")
            f.write(ca_chain_yaml + "\n")

        # --- Write service installer PS1 (bundled into installer) ---
        # PowerShell variables ($InstallDir etc.) are safe inside Python f-strings
        safe_desc = target.name.replace("'", "").replace('"', "")[:80]
        with open(svc_ps1, "w") as f:
            f.write(f"""\
param([string]$InstallDir)
$ConfigPath  = 'C:\\ProgramData\\CertDax\\config.yaml'
$ServiceName = 'CertDaxAgent'
$BinaryPath  = "$InstallDir\\certdax-agent.exe"

$existing = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($existing) {{
    Stop-Service -Name $ServiceName -Force -ErrorAction SilentlyContinue
    sc.exe delete $ServiceName | Out-Null
    Start-Sleep -Seconds 2
}}

# Fresh enrolment bundle implies fresh Vault/AppRole identity. Remove stale
# state from previous installs (now that the old service is stopped) so the
# agent does not reuse an old cert/vault_token bound to an outdated identity.
$StateDir = 'C:\\ProgramData\\CertDax\\state'
foreach ($stateFile in 'vault_token', 'cert.pem', 'cert.key', 'cert.serial', 'ca.pem') {{
    Remove-Item -Path (Join-Path $StateDir $stateFile) -Force -ErrorAction SilentlyContinue
}}

$binPathArg = "`"$BinaryPath`" --config `"$ConfigPath`""
New-Service -Name $ServiceName `
            -BinaryPathName $binPathArg `
            -DisplayName 'CertDax Deploy Agent' `
            -Description 'CertDax certificate deployment agent for {safe_desc}' `
            -StartupType Automatic
Start-Service -Name $ServiceName
Write-Host "Service $ServiceName installed and started." -ForegroundColor Green
""")

        # --- Write NSIS script ---
        safe_display = re.sub(r"[^\w\s\-]", "", target.name)[:64].strip() or "CertDax Agent"
        nsis_content = _NSIS_TEMPLATE.format(
            out_file=installer_exe,
            agent_name_display=safe_display,
        )
        with open(nsi_script, "w") as f:
            f.write(nsis_content)

        # --- Run makensis ---
        try:
            result = subprocess.run(
                ["makensis", nsi_script],
                capture_output=True,
                cwd=tmpdir,
                timeout=180,
            )
            if result.returncode != 0:
                err = (result.stderr.decode() or result.stdout.decode())[:600]
                raise HTTPException(
                    status_code=503,
                    detail=f"NSIS installer build failed: {err}",
                )
        except FileNotFoundError:
            raise HTTPException(
                status_code=503,
                detail="NSIS (makensis) is not installed on the server. Rebuild the Docker image.",
            )

        # --- Sign the NSIS installer itself so Windows shows the publisher name ---
        signed_installer = os.path.join(tmpdir, "certdax-agent-installer-signed.exe")
        try:
            _osslsign(cs_cert_pem, ca_cert_pem, cs_key_pem,
                      installer_exe, signed_installer, tmpdir,
                      description=f"CertDax Agent - {target.name} Setup")
        except (FileNotFoundError, RuntimeError) as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        with open(signed_installer, "rb") as f:
            installer_bytes = f.read()

    safe_filename = re.sub(r"[^\w\-]", "_", target.name)
    return Response(
        content=installer_bytes,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": (
                f'attachment; filename="certdax-agent-{safe_filename}-setup.exe"'
            )
        },
    )
