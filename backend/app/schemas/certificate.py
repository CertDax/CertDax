from datetime import datetime, timezone
from pydantic import BaseModel, field_validator


class OidEntry(BaseModel):
    oid: str
    value: str


class CertificateRequest(BaseModel):
    domains: list[str]
    ca_id: int
    dns_provider_id: int | None = None
    challenge_type: str = "dns-01"
    auto_renew: bool = True
    # Keep the private key on renewal (e.g. for a DANE TLSA 3 1 1 record)
    reuse_key: bool = False
    renewal_threshold_days: int | None = None
    custom_oids: list[OidEntry] | None = None
    target_id: int | None = None
    deploy_format: str = "crt"
    country: str | None = None
    state: str | None = None
    locality: str | None = None
    organization: str | None = None
    organizational_unit: str | None = None
    # ECDSA (P-256) by default — smaller certs, faster handshakes,
    # supported by Let's Encrypt and every other modern ACME CA. Set to
    # "rsa" or "rsa-2048" / "rsa-4096" if a downstream client cannot
    # do ECDSA (almost never the case in 2026).
    key_algorithm: str = "ecdsa"


class CertificateResponse(BaseModel):
    id: int
    common_name: str
    san_domains: str | None = None
    ca_id: int
    ca_name: str | None = None
    dns_provider_id: int | None = None
    challenge_type: str
    status: str
    issued_at: datetime | None = None
    expires_at: datetime | None = None
    auto_renew: bool
    reuse_key: bool = False
    renewal_threshold_days: int | None = None
    custom_oids: str | None = None
    country: str | None = None
    state: str | None = None
    locality: str | None = None
    organization: str | None = None
    organizational_unit: str | None = None
    key_algorithm: str | None = None
    error_message: str | None = None
    created_by_username: str | None = None
    modified_by_username: str | None = None
    # CertDax domain-ownership pre-check. When ``status`` is
    # ``awaiting_dns_ownership`` this carries the list of TXT records
    # the operator still has to publish; the frontend renders an
    # orange banner above the regular "in progress" panel.
    pending_ownership_tokens: list[dict] | None = None
    awaiting_dns_started_at: datetime | None = None
    ari_renewal_window_start: datetime | None = None
    ari_renewal_window_end: datetime | None = None
    ari_checked_at: datetime | None = None
    ari_last_error: str | None = None
    ari_required: bool = False
    created_at: datetime
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}

    @field_validator(
        "issued_at",
        "expires_at",
        "created_at",
        "updated_at",
        "awaiting_dns_started_at",
        "ari_renewal_window_start",
        "ari_renewal_window_end",
        "ari_checked_at",
        mode="before",
    )
    @classmethod
    def ensure_utc(cls, v: datetime | None) -> datetime | None:
        if v is not None and isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v

    @field_validator("pending_ownership_tokens", mode="before")
    @classmethod
    def parse_pending_tokens(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, str):
            import json as _json
            try:
                return _json.loads(v)
            except Exception:
                return None
        return v


class CertificateNoteCreate(BaseModel):
    body: str


class CertificateNoteResponse(BaseModel):
    id: int
    body: str
    author: str | None = None
    author_user_id: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}

    @field_validator("created_at", mode="before")
    @classmethod
    def ensure_utc(cls, v: datetime | None) -> datetime | None:
        if v is not None and isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v


class CertificateDetailResponse(CertificateResponse):
    certificate_pem: str | None = None
    chain_pem: str | None = None


class CertificateStatsResponse(BaseModel):
    total: int
    active: int
    expiring_soon: int
    expired: int
    pending: int
    error: int


class DryRunStep(BaseModel):
    step: int
    title: str
    description: str
    status: str  # "ok", "warning", "error"


class DryRunResponse(BaseModel):
    success: bool
    steps: list[DryRunStep]
