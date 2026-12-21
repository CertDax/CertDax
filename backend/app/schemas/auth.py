from pydantic import BaseModel, EmailStr


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    email: str
    password: str
    # One-time setup token; required because this creates the first admin.
    setup_token: str | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    # When set, the access_token is a short-lived `totp_pending` token and
    # the client must complete the TOTP step before getting a full session.
    totp_required: bool = False
    # When True, the user has no TOTP enrolled yet but the system requires
    # it; the client must run the TOTP setup wizard and call /auth/totp/enable.
    totp_setup_required: bool = False
    # When True, the user has at least one passkey registered and may
    # complete the second step with a passkey instead of a TOTP code.
    passkey_available: bool = False


class UserResponse(BaseModel):
    id: int
    username: str
    display_name: str | None = None
    email: str
    is_admin: bool
    group_id: int | None = None
    group_name: str | None = None
    profile_image: str | None = None
    bio: str | None = None
    totp_enabled: bool = False
    notify_email: bool = True
    notify_browser: bool = True
    # True when the account is provisioned/managed by an external identity
    # provider (OIDC). Such accounts use the IdP's own MFA, so CertDax does not
    # offer TOTP or passkeys for them.
    oidc_managed: bool = False

    model_config = {"from_attributes": True}


class ProfileUpdateRequest(BaseModel):
    display_name: str | None = None
    email: str | None = None
    password: str | None = None
    profile_image: str | None = None
    bio: str | None = None
    notify_email: bool | None = None
    notify_browser: bool | None = None


class CreateUserRequest(BaseModel):
    username: str
    email: str
    password: str
    is_admin: bool = False
    group_id: int | None = None


class UpdateUserRequest(BaseModel):
    username: str | None = None
    email: str | None = None
    password: str | None = None
    is_admin: bool | None = None
    group_id: int | None = None


class GroupResponse(BaseModel):
    id: int
    name: str
    created_at: str | None = None

    model_config = {"from_attributes": True}


class CreateGroupRequest(BaseModel):
    name: str
