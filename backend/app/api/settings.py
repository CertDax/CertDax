from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.config import settings as app_config
from app.database import get_db
from app.models.app_settings import AppSettings
from app.models.email_template import EmailTemplate
from app.models.oidc_settings import OidcSettings
from app.models.smtp_settings import SmtpSettings
from app.models.user import User
from app.schemas.smtp import SmtpSettingsRequest, SmtpSettingsResponse, SmtpTestRequest
from app.services import agent_trust, audit_service, secret_store

router = APIRouter()


def _to_response(s: SmtpSettings) -> SmtpSettingsResponse:
    return SmtpSettingsResponse(
        id=s.id,
        host=s.host,
        port=s.port,
        username=s.username,
        has_password=bool(s.password_encrypted),
        use_tls=s.use_tls,
        from_email=s.from_email,
        from_name=s.from_name,
        enabled=s.enabled,
    )


@router.get("", response_model=SmtpSettingsResponse | None)
def get_smtp_settings(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = db.query(SmtpSettings).first()
    if not s:
        return None
    return _to_response(s)


@router.put("", response_model=SmtpSettingsResponse)
def save_smtp_settings(
    req: SmtpSettingsRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = db.query(SmtpSettings).first()
    is_new = s is None
    if not s:
        s = SmtpSettings()
        db.add(s)

    s.host = req.host
    s.port = req.port
    s.username = req.username
    s.use_tls = req.use_tls
    s.from_email = req.from_email
    s.from_name = req.from_name
    s.enabled = req.enabled

    if req.password is not None:
        # SMTP password lives in Vault KV; the DB column stores the
        # path as a presence marker only.
        s.password_encrypted = secret_store.store_smtp_password(req.password)

    # Auto-enable when all required fields are filled for the first time
    if is_new and not req.enabled and req.host and req.from_email and (req.password is not None):
        s.enabled = True

    db.commit()
    db.refresh(s)
    audit_service.log_action(
        action="settings.smtp.update",
        user=admin,
        resource_type="smtp_settings",
        resource_id=s.id,
        details={"host": s.host, "enabled": s.enabled, "password_changed": req.password is not None},
        request=request,
        db=db,
    )
    return _to_response(s)


@router.post("/test")
def test_smtp(
    req: SmtpTestRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = db.query(SmtpSettings).first()
    if not s:
        raise HTTPException(status_code=400, detail="SMTP is not configured yet")

    from app.services.email_service import send_email

    try:
        password = secret_store.read_smtp_password() if s.password_encrypted else None
        send_email(
            host=s.host,
            port=s.port,
            username=s.username,
            password=password,
            use_tls=s.use_tls,
            from_email=s.from_email,
            from_name=s.from_name or "CertDax",
            to_emails=[req.recipient],
            subject="CertDax - SMTP Test",
            body_html="<h2>SMTP Configuration Successful!</h2><p>If you receive this email, the SMTP configuration is working correctly.</p>",
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"SMTP test failed: {str(e)}")

    return {"detail": "Test email sent successfully" if s.enabled else "Test email sent successfully, but SMTP notifications are currently disabled. Enable the toggle to start sending notifications."}


# ---------- OIDC Settings ----------


class OidcSettingsRequest(BaseModel):
    enabled: bool = False
    provider_name: str = "oidc"
    display_name: str = "SSO"
    client_id: str = ""
    client_secret: str | None = None
    issuer_url: str = ""
    scopes: str = "openid profile email"
    auto_create_users: bool = True
    default_group_id: int | None = None
    admin_group: str | None = None
    group_claim: str = "groups"


class OidcSettingsResponse(BaseModel):
    id: int
    enabled: bool
    provider_name: str
    display_name: str
    client_id: str
    has_client_secret: bool
    issuer_url: str
    scopes: str
    auto_create_users: bool
    default_group_id: int | None
    admin_group: str | None
    group_claim: str


def _oidc_to_response(s: OidcSettings) -> OidcSettingsResponse:
    return OidcSettingsResponse(
        id=s.id,
        enabled=s.enabled,
        provider_name=s.provider_name,
        display_name=s.display_name,
        client_id=s.client_id,
        has_client_secret=bool(s.client_secret_encrypted),
        issuer_url=s.issuer_url,
        scopes=s.scopes,
        auto_create_users=s.auto_create_users,
        default_group_id=s.default_group_id,
        admin_group=s.admin_group,
        group_claim=s.group_claim,
    )


@router.get("/oidc", response_model=OidcSettingsResponse | None)
def get_oidc_settings(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = db.query(OidcSettings).first()
    if not s:
        return None
    return _oidc_to_response(s)


@router.put("/oidc", response_model=OidcSettingsResponse)
def save_oidc_settings(
    req: OidcSettingsRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = db.query(OidcSettings).first()
    if not s:
        s = OidcSettings()
        db.add(s)

    s.enabled = req.enabled
    s.provider_name = req.provider_name
    s.display_name = req.display_name
    s.client_id = req.client_id
    s.issuer_url = req.issuer_url
    s.scopes = req.scopes
    s.auto_create_users = req.auto_create_users
    s.default_group_id = req.default_group_id
    s.admin_group = req.admin_group
    s.group_claim = req.group_claim

    if req.client_secret is not None:
        s.client_secret_encrypted = secret_store.store_oidc_client_secret(req.client_secret)

    db.commit()
    db.refresh(s)
    audit_service.log_action(
        action="settings.oidc.update",
        user=admin,
        resource_type="oidc_settings",
        resource_id=s.id,
        details={"enabled": s.enabled, "issuer_url": s.issuer_url, "client_secret_changed": req.client_secret is not None},
        request=request,
        db=db,
    )
    return _oidc_to_response(s)


@router.post("/oidc/test")
def test_oidc(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Test OIDC configuration by fetching the discovery document."""
    s = db.query(OidcSettings).first()
    if not s:
        raise HTTPException(status_code=400, detail="OIDC is not configured yet")

    import httpx
    try:
        well_known = s.issuer_url.rstrip("/") + "/.well-known/openid-configuration"
        resp = httpx.get(well_known, timeout=10, follow_redirects=True)
        resp.raise_for_status()
        discovery = resp.json()
        return {
            "detail": "OIDC discovery successful",
            "issuer": discovery.get("issuer"),
            "authorization_endpoint": discovery.get("authorization_endpoint"),
            "token_endpoint": discovery.get("token_endpoint"),
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"OIDC test failed: {str(e)}")


# ---------- App Settings ----------


class AppSettingsRequest(BaseModel):
    default_cas_enabled: bool = True
    timezone: str = "UTC"
    api_base_url: str = ""
    require_totp: bool = True
    renewal_threshold_days: int = 30
    # None = leave unchanged (older clients don't send it); "" = clear.
    agent_extra_ca_pem: str | None = None


class AppSettingsResponse(BaseModel):
    default_cas_enabled: bool
    timezone: str
    api_base_url: str
    require_totp: bool
    renewal_threshold_days: int
    agent_extra_ca_pem: str = ""


@router.get("/app/defaults")
def get_app_defaults(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Public (any authenticated user) subset of app settings needed by
    non-admin forms — currently the certificate renewal threshold and
    app timezone so user-facing timestamps can match admin settings."""
    s = db.query(AppSettings).first()
    return {
        "renewal_threshold_days": (s.renewal_threshold_days if s else None) or 30,
        "timezone": (s.timezone if s else None) or "UTC",
    }


@router.get("/app", response_model=AppSettingsResponse)
def get_app_settings(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = db.query(AppSettings).first()
    if not s:
        return AppSettingsResponse(default_cas_enabled=True, timezone="UTC", api_base_url="", require_totp=True, renewal_threshold_days=30)
    return AppSettingsResponse(
        default_cas_enabled=s.default_cas_enabled,
        timezone=s.timezone or "UTC",
        api_base_url=s.api_base_url or "",
        require_totp=bool(s.require_totp),
        renewal_threshold_days=s.renewal_threshold_days or 30,
        agent_extra_ca_pem=s.agent_extra_ca_pem or "",
    )


@router.put("/app", response_model=AppSettingsResponse)
def save_app_settings(
    req: AppSettingsRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = db.query(AppSettings).first()
    if not s:
        s = AppSettings()
        db.add(s)

    s.default_cas_enabled = req.default_cas_enabled
    s.api_base_url = req.api_base_url.strip().rstrip("/") if req.api_base_url else None
    s.require_totp = req.require_totp

    if req.agent_extra_ca_pem is not None:
        try:
            s.agent_extra_ca_pem = agent_trust.normalize_extra_ca_pem(req.agent_extra_ca_pem)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Fallback CA for agents: {exc}")

    # Validate renewal_threshold_days (1-365 days)
    if not (1 <= req.renewal_threshold_days <= 365):
        raise HTTPException(status_code=400, detail="renewal_threshold_days must be between 1 and 365 days")
    s.renewal_threshold_days = req.renewal_threshold_days

    # Validate timezone
    from zoneinfo import ZoneInfo
    try:
        ZoneInfo(req.timezone)
    except Exception:
        raise HTTPException(status_code=400, detail=f"Invalid timezone: {req.timezone}")
    s.timezone = req.timezone

    # If disabling default CAs, deactivate them; if enabling, reactivate
    from app.models.certificate import CertificateAuthority
    from app.services.seed import DEFAULT_CAS

    default_urls = [ca["directory_url"] for ca in DEFAULT_CAS]
    default_cas = db.query(CertificateAuthority).filter(
        CertificateAuthority.directory_url.in_(default_urls)
    ).all()

    for ca in default_cas:
        ca.is_active = req.default_cas_enabled

    db.commit()
    db.refresh(s)
    audit_service.log_action(
        action="settings.app.update",
        user=admin,
        resource_type="app_settings",
        resource_id=s.id,
        details={
            "default_cas_enabled": s.default_cas_enabled,
            "timezone": s.timezone,
            "require_totp": bool(s.require_totp),
            "renewal_threshold_days": s.renewal_threshold_days,
            "agent_extra_ca_count": agent_trust.count_certificates(s.agent_extra_ca_pem),
        },
        request=request,
        db=db,
    )
    return AppSettingsResponse(
        default_cas_enabled=s.default_cas_enabled,
        timezone=s.timezone or "UTC",
        api_base_url=s.api_base_url or "",
        require_totp=bool(s.require_totp),
        renewal_threshold_days=s.renewal_threshold_days or 30,
        agent_extra_ca_pem=s.agent_extra_ca_pem or "",
    )


@router.get("/app/agent-trust")
def get_agent_trust(
    refresh: bool = False,
    admin: User = Depends(require_admin),
):
    """Which CA agent hosts need for the dashboard URL, as CertDax detects it."""
    url = agent_trust.configured_dashboard_url()
    result = agent_trust.detect(url, force=refresh)
    s_pem = agent_trust.extra_ca_pem()
    result["manual_count"] = agent_trust.count_certificates(s_pem)
    return result


@router.get("/timezones")
def list_timezones(admin: User = Depends(require_admin)):
    from zoneinfo import available_timezones
    return sorted(available_timezones())


# ---------- Email Templates ----------

# Available variables per template (shown in UI for reference)
_TEMPLATE_VARIABLES: dict[str, list[str]] = {
    "password_reset": ["username", "reset_url"],
    "certificate_requested": ["common_name", "common_name_link", "requested_by", "requested_at"],
    "certificate_issued": ["common_name", "common_name_link", "expires_at", "issued_by", "issued_at"],
    "certificate_renewed": ["common_name", "common_name_link", "expires_at", "renewed_by", "renewed_at", "validity_days"],
    "certificate_revoked": ["common_name", "common_name_link"],
    "certificate_error": ["common_name", "common_name_link", "error_message"],
    "certificate_expired": ["common_name", "common_name_link"],
    "certificate_deleted": ["common_name", "common_name_link", "deleted_by", "deleted_at"],
    "selfsigned_created": ["common_name", "common_name_link", "created_by", "created_at"],
    "selfsigned_renewed": ["common_name", "common_name_link", "renewed_by", "renewed_at", "validity_days"],
    "selfsigned_expired": ["common_name", "common_name_link"],
    "selfsigned_deleted": ["common_name", "common_name_link", "deleted_by", "deleted_at"],
    "operator_outdated": ["operator_name", "operator_version", "current_version"],
    "new_version_available": ["current_version", "latest_version", "release_url"],
    "deployment_succeeded": ["common_name", "common_name_link", "target_name", "target_type", "deployed_at"],
    "deployment_failed": ["common_name", "common_name_link", "target_name", "target_type", "error_message", "failed_at"],
}


def _default_templates() -> dict[str, dict]:
    """Return all built-in default templates keyed by template_key."""
    return {
        "password_reset": {
            "subject": "CertDax — Reset Password",
            "body_html": (
                '<p>Hello {{username}},</p>'
                '<p>A request has been received to reset the password for your CertDax account.</p>'
                '<p style="text-align: center; margin: 30px 0;">'
                '  <a href="{{reset_url}}" style="background-color: #10b981; color: white; padding: 12px 32px; '
                'text-decoration: none; border-radius: 8px; font-weight: 600; display: inline-block;">'
                '    Reset Password'
                '  </a>'
                '</p>'
                '<p style="font-size: 14px; color: #64748b;">This link is valid for 1 hour. '
                'If you did not make this request, you can ignore this email.</p>'
            ),
        },
        "certificate_requested": {
            "subject": "Certificate requested: {{common_name}}",
            "body_html": (
                '<p>A new SSL certificate has been requested:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Requested by</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{requested_by}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Requested at</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{requested_at}}</td></tr>'
                '</table>'
            ),
        },
        "certificate_issued": {
            "subject": "Certificate issued: {{common_name}}",
            "body_html": (
                '<p>An SSL certificate has been successfully issued:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Expires at</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{expires_at}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Issued by</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{issued_by}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Issued at</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{issued_at}}</td></tr>'
                '</table>'
            ),
        },
        "certificate_renewed": {
            "subject": "Certificate renewed: {{common_name}}",
            "body_html": (
                '<p>An SSL certificate has been renewed:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Validity</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{validity_days}} days</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">New expiry date</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{expires_at}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Renewed by</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{renewed_by}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Renewed at</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{renewed_at}}</td></tr>'
                '</table>'
            ),
        },
        "certificate_revoked": {
            "subject": "Certificate revoked: {{common_name}}",
            "body_html": (
                '<p style="color: #dc2626;">An SSL certificate has been revoked:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '</table>'
            ),
        },
        "certificate_error": {
            "subject": "Certificate error: {{common_name}}",
            "body_html": (
                '<p style="color: #dc2626;">An error occurred with a certificate:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Error message</td>'
                '  <td style="padding: 8px 0; color: #dc2626;">{{error_message}}</td></tr>'
                '</table>'
            ),
        },
        "certificate_expired": {
            "subject": "Certificate expired: {{common_name}}",
            "body_html": (
                '<p style="color: #f59e0b;">An SSL certificate has expired:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '</table>'
                '<p style="font-size: 14px;">Please renew this certificate as soon as possible.</p>'
            ),
        },
        "certificate_deleted": {
            "subject": "Certificate deleted: {{common_name}}",
            "body_html": (
                '<p style="color: #dc2626;">An SSL certificate has been deleted:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Deleted by</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{deleted_by}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Deleted at</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{deleted_at}}</td></tr>'
                '</table>'
            ),
        },
        "selfsigned_created": {
            "subject": "Self-signed certificate created: {{common_name}}",
            "body_html": (
                '<p>A new self-signed certificate has been created:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Created by</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{created_by}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Created at</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{created_at}}</td></tr>'
                '</table>'
            ),
        },
        "selfsigned_renewed": {
            "subject": "Self-signed certificate renewed: {{common_name}}",
            "body_html": (
                '<p>A self-signed certificate has been renewed:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Validity</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{validity_days}} days</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Renewed by</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{renewed_by}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Renewed at</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{renewed_at}}</td></tr>'
                '</table>'
            ),
        },
        "selfsigned_expired": {
            "subject": "Self-signed certificate expired: {{common_name}}",
            "body_html": (
                '<p style="color: #dc2626;">A self-signed certificate has expired:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '</table>'
            ),
        },
        "selfsigned_deleted": {
            "subject": "Self-signed certificate deleted: {{common_name}}",
            "body_html": (
                '<p style="color: #dc2626;">A self-signed certificate has been deleted:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Deleted by</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{deleted_by}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Deleted at</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{deleted_at}}</td></tr>'
                '</table>'
            ),
        },
        "operator_outdated": {
            "subject": "Kubernetes Operator '{{operator_name}}' should be updated",
            "body_html": (
                '<p>Your Kubernetes Operator <strong>{{operator_name}}</strong> is running a version '
                'that is at least one major version behind the current CertDax release.</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Operator version</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{operator_version}}</td></tr>'
                '  <tr style="background: #f8fafc;"><td style="padding: 8px 0; color: #64748b;">Current CertDax version</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{current_version}}</td></tr>'
                '</table>'
                '<p>Your environment remains operational, but updating soon is recommended to maintain compatibility and receive security fixes.</p>'
            ),
        },
        "new_version_available": {
            "subject": "CertDax {{latest_version}} is available (update recommended)",
            "body_html": (
                '<p>A new version of <strong>CertDax</strong> is available.</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Current version</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{current_version}}</td></tr>'
                '  <tr style="background: #f8fafc;"><td style="padding: 8px 0; color: #64748b;">New version</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{latest_version}}</td></tr>'
                '</table>'
                '<p><a href="{{release_url}}">View release</a></p>'
                '<p>Your environment remains operational. Updating soon is recommended to receive the latest features and security fixes.</p>'
            ),
        },
        "deployment_succeeded": {
            "subject": "Certificate deployed: {{common_name}} \u2192 {{target_name}}",
            "body_html": (
                '<p>A certificate has been successfully deployed to a target:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Target</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{target_name}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Target type</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{target_type}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Deployed at</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{deployed_at}}</td></tr>'
                '</table>'
            ),
        },
        "deployment_failed": {
            "subject": "Deployment failed: {{common_name}} \u2192 {{target_name}}",
            "body_html": (
                '<p style="color: #dc2626;">A certificate deployment to a target has failed:</p>'
                '<table style="width: 100%; border-collapse: collapse;">'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Domain</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{common_name_link}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Target</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{target_name}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Target type</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{target_type}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Error message</td>'
                '  <td style="padding: 8px 0; color: #dc2626;">{{error_message}}</td></tr>'
                '  <tr><td style="padding: 8px 0; color: #64748b;">Failed at</td>'
                '  <td style="padding: 8px 0; font-weight: 600;">{{failed_at}}</td></tr>'
                '</table>'
                '<p style="font-size: 14px;">Please check the target logs and re-attempt the deployment.</p>'
            ),
        },
    }


class EmailTemplateItem(BaseModel):
    key: str
    subject: str
    body_html: str
    is_custom: bool
    variables: list[str]
    recipients_mode: str = "group"
    recipient_user_ids: list[int] = []


class EmailTemplateUpdate(BaseModel):
    subject: str
    body_html: str
    recipients_mode: str = "group"
    recipient_user_ids: list[int] = []


_VALID_RECIPIENT_MODES = {"admins", "group", "everyone", "personal"}


def _parse_recipient_user_ids(raw: str | None) -> list[int]:
    if not raw:
        return []
    try:
        import json as _json

        data = _json.loads(raw)
        if isinstance(data, list):
            return [int(x) for x in data if isinstance(x, int) or (isinstance(x, str) and x.isdigit())]
    except (ValueError, TypeError):
        pass
    return []


@router.get("/email-templates", response_model=list[EmailTemplateItem])
def list_email_templates(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    defaults = _default_templates()
    overrides = {
        t.template_key: t
        for t in db.query(EmailTemplate).all()
    }
    result = []
    for key, default in defaults.items():
        override = overrides.get(key)
        result.append(EmailTemplateItem(
            key=key,
            subject=override.subject if override else default["subject"],
            body_html=override.body_html if override else default["body_html"],
            is_custom=override is not None,
            variables=_TEMPLATE_VARIABLES.get(key, []),
            recipients_mode=(override.recipients_mode if override else "group") or "group",
            recipient_user_ids=_parse_recipient_user_ids(override.recipient_user_ids if override else None),
        ))
    return result


# ---------- Internal ACME Server ----------


class InternalAcmeSettingsResponse(BaseModel):
    enabled: bool
    domain: str
    description: str
    directory_url: str
    # acme-dns-protocol API endpoint, derived from ``domain``. lego
    # uses this as ``ACME_DNS_API_BASE`` when ``--dns acme-dns`` is
    # selected. Empty string when no domain is configured.
    acme_dns_api_base: str
    runtime_enabled: bool
    dns_resolver: str = ""
    # Whether the bundled ACME-DNS server (certdax-acme-server) runs.
    # Without it dns-01 through the built-in resolver is unavailable.
    acme_server_installed: bool = True


class InternalAcmeSettingsRequest(BaseModel):
    enabled: bool
    domain: str = ""
    description: str = ""
    dns_resolver: str = ""


def _acme_directory_url(domain: str) -> str:
    if not domain:
        return ""
    from app.config import settings as _s
    host = domain.strip().rstrip("/")
    if "://" in host:
        return f"{host.rstrip('/')}/v1/{_s.VAULT_PKI_ACME_MOUNT}/acme/directory"
    return f"https://{host}/v1/{_s.VAULT_PKI_ACME_MOUNT}/acme/directory"


def _acme_dns_api_base(domain: str) -> str:
    """Return the public acme-dns API base for ``domain``.

    The frontend nginx serves /acme-dns/{register,update} on the
    same hostname as the ACME directory (v2.18.0+), so we just
    append the path to whatever the operator configured.
    """
    if not domain:
        return ""
    host = domain.strip().rstrip("/")
    if "://" in host:
        return f"{host.rstrip('/')}/acme-dns"
    return f"https://{host}/acme-dns"


@router.get("/internal-acme", response_model=InternalAcmeSettingsResponse)
def get_internal_acme_settings(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    from app.services import internal_acme_service

    s = db.query(AppSettings).first()
    enabled = bool(s.internal_acme_enabled) if s else False
    domain = (s.internal_acme_domain if s else "") or ""
    description = (s.internal_acme_description if s else "") or ""

    runtime_enabled = False
    try:
        runtime = internal_acme_service.get_acme_runtime_status()
        runtime_enabled = bool(runtime.get("enabled"))
    except Exception:
        # Vault not reachable; leave runtime_enabled False so the UI
        # surfaces the discrepancy instead of crashing.
        pass

    return InternalAcmeSettingsResponse(
        enabled=enabled,
        domain=domain,
        description=description,
        directory_url=_acme_directory_url(domain),
        acme_dns_api_base=_acme_dns_api_base(domain),
        runtime_enabled=runtime_enabled,
        dns_resolver=(s.internal_acme_dns_resolver if s else "") or "",
        acme_server_installed=app_config.CERTDAX_ACME_SERVER_ENABLED,
    )


@router.put("/internal-acme", response_model=InternalAcmeSettingsResponse)
def save_internal_acme_settings(
    req: InternalAcmeSettingsRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    from app.services import internal_acme_service

    domain = req.domain.strip()
    if req.enabled and not domain:
        raise HTTPException(
            status_code=400,
            detail="A public ACME domain is required to enable the internal ACME server.",
        )

    s = db.query(AppSettings).first()
    if not s:
        s = AppSettings()
        db.add(s)

    s.internal_acme_enabled = req.enabled
    s.internal_acme_domain = domain or None
    s.internal_acme_description = req.description.strip() or None
    dns_resolver = req.dns_resolver.strip()
    s.internal_acme_dns_resolver = dns_resolver or None

    try:
        internal_acme_service.configure_acme(
            enabled=req.enabled,
            public_domain=domain if req.enabled else None,
            dns_resolver=dns_resolver if req.enabled else None,
        )
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail=f"Failed to apply ACME configuration to OpenBao: {exc}",
        )

    db.commit()
    db.refresh(s)
    audit_service.log_action(
        action="settings.internal_acme.update",
        user=admin,
        resource_type="app_settings",
        resource_id=s.id,
        details={"enabled": s.internal_acme_enabled, "domain": s.internal_acme_domain},
        request=request,
        db=db,
    )

    runtime_enabled = False
    try:
        runtime_enabled = bool(
            internal_acme_service.get_acme_runtime_status().get("enabled")
        )
    except Exception:
        pass

    return InternalAcmeSettingsResponse(
        enabled=bool(s.internal_acme_enabled),
        domain=s.internal_acme_domain or "",
        description=s.internal_acme_description or "",
        directory_url=_acme_directory_url(s.internal_acme_domain or ""),
        acme_dns_api_base=_acme_dns_api_base(s.internal_acme_domain or ""),
        runtime_enabled=runtime_enabled,
        dns_resolver=s.internal_acme_dns_resolver or "",
        acme_server_installed=app_config.CERTDAX_ACME_SERVER_ENABLED,
    )



@router.get("/email-templates/{key}", response_model=EmailTemplateItem)
def get_email_template(
    key: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    defaults = _default_templates()
    if key not in defaults:
        raise HTTPException(status_code=404, detail="Template not found")

    override = db.query(EmailTemplate).filter(EmailTemplate.template_key == key).first()
    default = defaults[key]
    return EmailTemplateItem(
        key=key,
        subject=override.subject if override else default["subject"],
        body_html=override.body_html if override else default["body_html"],
        is_custom=override is not None,
        variables=_TEMPLATE_VARIABLES.get(key, []),
        recipients_mode=(override.recipients_mode if override else "group") or "group",
        recipient_user_ids=_parse_recipient_user_ids(override.recipient_user_ids if override else None),
    )


@router.put("/email-templates/{key}", response_model=EmailTemplateItem)
def save_email_template(
    key: str,
    req: EmailTemplateUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    defaults = _default_templates()
    if key not in defaults:
        raise HTTPException(status_code=404, detail="Template not found")

    override = db.query(EmailTemplate).filter(EmailTemplate.template_key == key).first()
    if not override:
        override = EmailTemplate(template_key=key)
        db.add(override)

    if req.recipients_mode not in _VALID_RECIPIENT_MODES:
        raise HTTPException(status_code=400, detail="Invalid recipients_mode")

    override.subject = req.subject
    override.body_html = req.body_html
    override.recipients_mode = req.recipients_mode
    if req.recipients_mode == "personal":
        import json as _json

        override.recipient_user_ids = _json.dumps(list(req.recipient_user_ids or []))
    else:
        override.recipient_user_ids = None
    db.commit()
    db.refresh(override)

    return EmailTemplateItem(
        key=key,
        subject=override.subject,
        body_html=override.body_html,
        is_custom=True,
        variables=_TEMPLATE_VARIABLES.get(key, []),
        recipients_mode=override.recipients_mode or "group",
        recipient_user_ids=_parse_recipient_user_ids(override.recipient_user_ids),
    )


@router.delete("/email-templates/{key}")
def reset_email_template(
    key: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    defaults = _default_templates()
    if key not in defaults:
        raise HTTPException(status_code=404, detail="Template not found")

    override = db.query(EmailTemplate).filter(EmailTemplate.template_key == key).first()
    if override:
        db.delete(override)
        db.commit()

    return {"detail": "Template reset to default"}

# placeholder - actual code added by editor
