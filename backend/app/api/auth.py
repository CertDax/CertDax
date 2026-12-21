import logging
from datetime import datetime, timedelta, timezone

import bcrypt as _bcrypt
import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request
from jose import jwt, JWTError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.app_settings import AppSettings
from app.models.user import User
from app.models.group import Group
from app.models.webauthn_credential import WebauthnCredential
from app.schemas.auth import (
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.api.deps import (
    AUDIT_UNLOCK_PURPOSE,
    AUDIT_UNLOCK_TTL_SECONDS,
    get_current_user,
    get_user_for_totp_pending,
    get_user_for_totp_required,
    require_audit_unlock,
)
from app.services import audit_service, secret_store, setup_token

router = APIRouter()

logger = logging.getLogger(__name__)


TOTP_ISSUER = "CertDax"
TOTP_PENDING_TTL_MINUTES = 10


def create_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.JWT_EXPIRY_MINUTES
    )
    return jwt.encode(
        {"sub": str(user_id), "exp": expire},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def _create_totp_pending_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=TOTP_PENDING_TTL_MINUTES)
    return jwt.encode(
        {"sub": str(user_id), "exp": expire, "purpose": "totp_pending"},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def _create_totp_required_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=TOTP_PENDING_TTL_MINUTES)
    return jwt.encode(
        {"sub": str(user_id), "exp": expire, "purpose": "totp_required"},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def _is_totp_required(db: Session) -> bool:
    s = db.query(AppSettings).first()
    if s is None:
        return True  # default-on
    return bool(s.require_totp)


def _build_login_response(user: User, db: Session) -> TokenResponse:
    """Decide what kind of token to issue based on TOTP state & policy."""
    if user.totp_enabled and user.totp_secret_encrypted:
        has_passkey = (
            db.query(WebauthnCredential)
            .filter(WebauthnCredential.user_id == user.id)
            .first()
            is not None
        )
        return TokenResponse(
            access_token=_create_totp_required_token(user.id),
            totp_required=True,
            passkey_available=has_passkey,
        )
    if _is_totp_required(db):
        return TokenResponse(
            access_token=_create_totp_pending_token(user.id),
            totp_setup_required=True,
        )
    return TokenResponse(access_token=create_token(user.id))


@router.get("/needs-setup")
def needs_setup(db: Session = Depends(get_db)):
    has_users = db.query(User).first() is not None
    return {"needs_setup": not has_users}


@router.post("/register", response_model=TokenResponse)
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    """Create the first admin account of a new installation.

    Only works while CertDax has no users, and only with the one-time
    setup token (``setup_token``). After that it returns 400.
    """
    user_count = db.query(User).count()
    if user_count > 0:
        raise HTTPException(
            status_code=400,
            detail="Registration closed. Please ask an admin to create your account.",
        )
    setup_token.require_valid(req.setup_token)

    if db.query(User).filter(User.username == req.username).first():
        raise HTTPException(status_code=400, detail="Username already taken")

    pw_hash = _bcrypt.hashpw(req.password.encode(), _bcrypt.gensalt()).decode()
    default_group = db.query(Group).first()
    user = User(
        username=req.username,
        email=req.email,
        password_hash=pw_hash,
        is_admin=True,
        group_id=default_group.id if default_group else None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    return _build_login_response(user, db)


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.username).first()
    if not user:
        user = db.query(User).filter(User.username == req.username).first()
    if not user or not _bcrypt.checkpw(req.password.encode(), user.password_hash.encode()):
        audit_service.log_action(
            action="auth.login",
            username=req.username,
            success=False,
            request=request,
            resource_type="auth_method",
            resource_name="Local",
            details={"method": "local"},
            db=db,
        )
        raise HTTPException(status_code=401, detail="Invalid credentials")

    audit_service.log_action(
        action="auth.login",
        user=user,
        success=True,
        request=request,
        resource_type="auth_method",
        resource_name="Local",
        details={"method": "local"},
        db=db,
    )
    return _build_login_response(user, db)


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    password: str


def _create_reset_token(user_id: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(hours=1)
    return jwt.encode(
        {"sub": str(user_id), "exp": expire, "purpose": "password_reset"},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


@router.post("/forgot-password")
def forgot_password(req: ForgotPasswordRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email).first()
    # Always return success to prevent email enumeration
    if not user:
        return {"detail": "If the email address is registered, you will receive a reset link."}

    reset_token = _create_reset_token(user.id)
    user.password_reset_token = reset_token
    db.commit()

    # Build the link from server-side configuration only: the public URL from
    # the Setup Wizard (app_settings.api_base_url), falling back to the
    # FRONTEND_URL env var. Never derive it from request headers (Origin/
    # Referer/Host are attacker-controlled and would leak the reset token).
    frontend_url = ""
    app_cfg = db.query(AppSettings).first()
    if app_cfg and app_cfg.api_base_url:
        frontend_url = app_cfg.api_base_url.rstrip("/")
    if not frontend_url:
        frontend_url = settings.FRONTEND_URL.rstrip("/")

    reset_url = f"{frontend_url}/reset-password?token={reset_token}"

    from app.services.email_service import send_password_reset_email
    send_password_reset_email(
        to_email=user.email,
        username=user.display_name or user.username,
        reset_url=reset_url,
    )

    return {"detail": "If the email address is registered, you will receive a reset link."}


class VerifyResetTokenRequest(BaseModel):
    token: str


@router.post("/verify-reset-token")
def verify_reset_token(req: VerifyResetTokenRequest, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(
            req.token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        if payload.get("purpose") != "password_reset":
            raise HTTPException(status_code=400, detail="Invalid reset link")
        user_id = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=400, detail="Invalid reset link")
    except JWTError:
        raise HTTPException(status_code=400, detail="Reset link has expired or is invalid")

    user = db.query(User).filter(User.id == int(user_id)).first()
    if not user:
        raise HTTPException(status_code=400, detail="User not found")

    if user.password_reset_token != req.token:
        raise HTTPException(status_code=400, detail="This reset link has already been used")

    return {"valid": True}


@router.post("/reset-password")
def reset_password(req: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(
            req.token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        if payload.get("purpose") != "password_reset":
            raise HTTPException(status_code=400, detail="Invalid reset link")
        user_id = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=400, detail="Invalid reset link")
    except JWTError:
        raise HTTPException(status_code=400, detail="Reset link has expired or is invalid")

    user = db.query(User).filter(User.id == int(user_id)).first()
    if not user:
        raise HTTPException(status_code=400, detail="User not found")

    if user.password_reset_token != req.token:
        raise HTTPException(status_code=400, detail="Reset link has already been used")

    user.password_hash = _bcrypt.hashpw(req.password.encode(), _bcrypt.gensalt()).decode()
    user.password_reset_token = None
    db.commit()
    audit_service.log_action(
        action="auth.password_reset",
        user=user,
        request=request,
        db=db,
    )
    return {"detail": "Password changed successfully"}


@router.get("/me", response_model=UserResponse)
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group_name = None
    if user.group_id:
        group = db.query(Group).filter(Group.id == user.group_id).first()
        if group:
            group_name = group.name
    return UserResponse(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        email=user.email,
        is_admin=user.is_admin,
        group_id=user.group_id,
        group_name=group_name,
        profile_image=user.profile_image,
        bio=user.bio,
        totp_enabled=bool(user.totp_enabled),
        notify_email=bool(user.notify_email),
        notify_browser=bool(user.notify_browser),
        oidc_managed=user.oidc_sub is not None,
    )


@router.put("/me", response_model=UserResponse)
def update_profile(
    req: ProfileUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    password_changed = req.password is not None
    email_changed = req.email is not None and req.email != user.email
    if req.display_name is not None:
        user.display_name = req.display_name
    elif "display_name" in req.model_fields_set:
        user.display_name = None
    if req.email is not None:
        user.email = req.email
    if req.password is not None:
        user.password_hash = _bcrypt.hashpw(req.password.encode(), _bcrypt.gensalt()).decode()
    if req.profile_image is not None:
        # Limit to 2MB base64
        if len(req.profile_image) > 2_000_000:
            raise HTTPException(status_code=400, detail="Profielfoto is te groot (max 2MB)")
        user.profile_image = req.profile_image
    elif "profile_image" in req.model_fields_set:
        user.profile_image = None
    if req.bio is not None:
        if len(req.bio) > 1000:
            raise HTTPException(status_code=400, detail="Bio is te lang (max 1000 tekens)")
        user.bio = req.bio
    elif "bio" in req.model_fields_set:
        user.bio = None
    if req.notify_email is not None:
        user.notify_email = req.notify_email
    if req.notify_browser is not None:
        user.notify_browser = req.notify_browser

    db.commit()
    db.refresh(user)

    if password_changed:
        audit_service.log_action(
            action="auth.password_change",
            user=user,
            request=request,
            db=db,
        )
    if email_changed:
        audit_service.log_action(
            action="user.email_change",
            user=user,
            resource_type="user",
            resource_id=user.id,
            resource_name=user.username,
            request=request,
            db=db,
        )

    group_name = None
    if user.group_id:
        group = db.query(Group).filter(Group.id == user.group_id).first()
        if group:
            group_name = group.name
    return UserResponse(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        email=user.email,
        is_admin=user.is_admin,
        group_id=user.group_id,
        group_name=group_name,
        profile_image=user.profile_image,
        bio=user.bio,
        totp_enabled=bool(user.totp_enabled),
        notify_email=bool(user.notify_email),
        notify_browser=bool(user.notify_browser),
    )


# ---------- TOTP / 2FA ----------


class TOTPSetupResponse(BaseModel):
    secret: str  # base32, shown for manual entry
    otpauth_uri: str
    qr_code_png_base64: str  # data URI, ready for <img src="">


class TOTPCodeRequest(BaseModel):
    code: str


def _generate_totp_qr(otpauth_uri: str) -> str:
    """Render the otpauth URI as a base64 PNG data URI."""
    import base64
    import io

    import qrcode

    img = qrcode.make(otpauth_uri)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _build_otpauth_uri(secret: str, account_label: str) -> str:
    return pyotp.totp.TOTP(secret).provisioning_uri(
        name=account_label, issuer_name=TOTP_ISSUER
    )


def _verify_totp_code(secret: str, code: str) -> bool:
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return False
    # Clamp to a small safe range so misconfigured env values cannot
    # accidentally make verification too permissive.
    window = max(0, min(int(settings.TOTP_VALID_WINDOW), 3))
    totp = pyotp.TOTP(secret)
    if totp.verify(code, valid_window=window):
        return True
    # The code was rejected. The most common cause of "works initially,
    # fails after a while" is clock skew between this server and the
    # authenticator device (TOTP is purely a function of the shared
    # secret and the current time). Probe a wider band of 30s steps so
    # the logs distinguish a drifting clock from a genuinely wrong code
    # or a secret mismatch. This does NOT widen the accepted window.
    _log_totp_skew(totp, code)
    return False


def _log_totp_skew(totp: "pyotp.TOTP", code: str) -> None:
    """Log how far off (in 30s steps) a rejected code is, for diagnostics."""
    now = datetime.now(timezone.utc)
    probe_steps = 20  # +/- 10 minutes
    for offset in range(-probe_steps, probe_steps + 1):
        at = now + timedelta(seconds=offset * 30)
        if totp.at(at) == code:
            logger.warning(
                "TOTP code rejected but matches at %+d step(s) (~%+ds): "
                "server/device CLOCK SKEW. Configured window=+/-%s step(s) "
                "(+/-%ss). Fix host time sync (NTP/chrony) or raise "
                "TOTP_VALID_WINDOW.",
                offset,
                offset * 30,
                max(0, min(int(settings.TOTP_VALID_WINDOW), 3)),
                max(0, min(int(settings.TOTP_VALID_WINDOW), 3)) * 30,
            )
            return
    logger.warning(
        "TOTP code rejected and does not match within +/-%d step(s): likely "
        "a wrong code or a secret mismatch, not clock skew.",
        probe_steps,
    )


@router.post("/totp/setup", response_model=TOTPSetupResponse)
def totp_setup(
    user: User = Depends(get_user_for_totp_pending),
    db: Session = Depends(get_db),
):
    """Generate a fresh TOTP secret for the (pending) user.

    The secret is stored encrypted but the user is *not* marked as
    ``totp_enabled`` until they confirm a valid code via ``/totp/enable``.
    Calling this endpoint repeatedly overwrites any previous unconfirmed secret.
    """
    secret = pyotp.random_base32()
    user.totp_secret_encrypted = secret_store.store_totp_secret(user.id, secret)
    user.totp_enabled = False
    db.commit()

    label = user.email or user.username
    uri = _build_otpauth_uri(secret, label)
    return TOTPSetupResponse(
        secret=secret,
        otpauth_uri=uri,
        qr_code_png_base64=_generate_totp_qr(uri),
    )


@router.post("/totp/enable", response_model=TokenResponse)
def totp_enable(
    req: TOTPCodeRequest,
    user: User = Depends(get_user_for_totp_pending),
    db: Session = Depends(get_db),
):
    """Confirm the freshly-generated secret and complete the login flow."""
    if not user.totp_secret_encrypted:
        raise HTTPException(status_code=400, detail="No TOTP setup in progress")

    secret = secret_store.read_totp_secret(user.id)
    if not secret or not _verify_totp_code(secret, req.code):
        raise HTTPException(status_code=401, detail="Invalid verification code")

    user.totp_enabled = True
    db.commit()
    return TokenResponse(access_token=create_token(user.id))


@router.post("/totp/verify", response_model=TokenResponse)
def totp_verify(
    req: TOTPCodeRequest,
    user: User = Depends(get_user_for_totp_required),
    db: Session = Depends(get_db),
):
    """Verify a TOTP code during login and exchange the pending token."""
    if not user.totp_enabled or not user.totp_secret_encrypted:
        raise HTTPException(status_code=400, detail="TOTP is not configured for this account")

    secret = secret_store.read_totp_secret(user.id)
    if not secret or not _verify_totp_code(secret, req.code):
        raise HTTPException(status_code=401, detail="Invalid verification code")

    return TokenResponse(access_token=create_token(user.id))


@router.get("/totp/status")
def totp_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # External IdP accounts authenticate (and do MFA) at the identity provider,
    # so CertDax never requires or offers its own second factor for them.
    oidc_managed = user.oidc_sub is not None
    return {
        "enabled": bool(user.totp_enabled),
        "required_by_policy": _is_totp_required(db) and not oidc_managed,
        "oidc_managed": oidc_managed,
    }


@router.post("/totp/enroll", response_model=TOTPSetupResponse)
def totp_enroll(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Self-service: start TOTP enrolment for an already-authenticated user.

    Generates a fresh secret. The user must confirm it via /totp/enroll/confirm
    before ``totp_enabled`` flips to True. Calling this while TOTP is already
    enabled is rejected; admins must reset the user first.
    """
    if user.oidc_sub is not None:
        raise HTTPException(
            status_code=400,
            detail="Two-factor authentication is managed by your identity provider.",
        )
    if user.totp_enabled:
        raise HTTPException(
            status_code=400,
            detail="TOTP is already enabled. Ask an administrator to reset it first.",
        )
    secret = pyotp.random_base32()
    user.totp_secret_encrypted = secret_store.store_totp_secret(user.id, secret)
    user.totp_enabled = False
    db.commit()

    label = user.email or user.username
    uri = _build_otpauth_uri(secret, label)
    return TOTPSetupResponse(
        secret=secret,
        otpauth_uri=uri,
        qr_code_png_base64=_generate_totp_qr(uri),
    )


@router.post("/totp/enroll/confirm", status_code=204)
def totp_enroll_confirm(
    req: TOTPCodeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Confirm a freshly-generated secret from /totp/enroll."""
    if user.oidc_sub is not None:
        raise HTTPException(
            status_code=400,
            detail="Two-factor authentication is managed by your identity provider.",
        )
    if user.totp_enabled:
        raise HTTPException(status_code=400, detail="TOTP is already enabled")
    if not user.totp_secret_encrypted:
        raise HTTPException(status_code=400, detail="No TOTP setup in progress")

    secret = secret_store.read_totp_secret(user.id)
    if not secret or not _verify_totp_code(secret, req.code):
        raise HTTPException(status_code=401, detail="Invalid verification code")

    user.totp_enabled = True
    db.commit()


@router.post("/totp/disable", status_code=204)
def totp_disable(
    req: TOTPCodeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Self-service disable. Blocked when the policy requires TOTP."""
    if _is_totp_required(db):
        raise HTTPException(
            status_code=403,
            detail="TOTP is required by the system policy and cannot be disabled.",
        )
    if not user.totp_enabled or not user.totp_secret_encrypted:
        raise HTTPException(status_code=400, detail="TOTP is not enabled")

    secret = secret_store.read_totp_secret(user.id)
    if not secret or not _verify_totp_code(secret, req.code):
        raise HTTPException(status_code=401, detail="Invalid verification code")

    user.totp_enabled = False
    user.totp_secret_encrypted = None
    secret_store.delete_totp_secret(user.id)
    db.commit()


# ---------------------------------------------------------------------------
# Audit unlock (sudo-mode for the Audit Log page).
# ---------------------------------------------------------------------------

class AuditUnlockRequest(BaseModel):
    password: str


class AuditUnlockResponse(BaseModel):
    token: str
    expires_in: int


def _create_audit_unlock_token(user_id: int) -> tuple[str, int]:
    expire = datetime.now(timezone.utc) + timedelta(seconds=AUDIT_UNLOCK_TTL_SECONDS)
    token = jwt.encode(
        {"sub": str(user_id), "exp": expire, "purpose": AUDIT_UNLOCK_PURPOSE},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    return token, AUDIT_UNLOCK_TTL_SECONDS


@router.post("/audit-unlock", response_model=AuditUnlockResponse)
def audit_unlock(
    req: AuditUnlockRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Re-authenticate an admin with their password and mint a 5-minute
    audit-unlock token. The token must be sent as the X-Audit-Unlock
    header on every audit/openbao-events call. The token cannot be
    refreshed without the password — the frontend re-prompts when it
    expires."""
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    if not user.password_hash or not _bcrypt.checkpw(
        req.password.encode(), user.password_hash.encode()
    ):
        audit_service.log_action(
            action="auth.audit_unlock",
            user=user,
            success=False,
            request=request,
            details={"reason": "invalid_password"},
            db=db,
        )
        raise HTTPException(status_code=401, detail="Invalid password")
    audit_service.log_action(
        action="auth.audit_unlock",
        user=user,
        success=True,
        request=request,
        db=db,
    )
    token, ttl = _create_audit_unlock_token(user.id)
    return AuditUnlockResponse(token=token, expires_in=ttl)


@router.post("/audit-unlock/refresh", response_model=AuditUnlockResponse)
def audit_unlock_refresh(user: User = Depends(require_audit_unlock)):
    """Extend an existing audit-unlock session while the user is still
    actively interacting with the page. The frontend calls this on a
    short interval; once mouse/scroll activity stops the calls stop and
    the token simply expires server-side. Caller must present a valid,
    unexpired X-Audit-Unlock header."""
    token, ttl = _create_audit_unlock_token(user.id)
    return AuditUnlockResponse(token=token, expires_in=ttl)



