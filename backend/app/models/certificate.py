from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.certificate_note import CertificateNote
    from app.models.deployment import CertificateDeployment
    from app.models.provider import DnsProvider


class CertificateAuthority(Base):
    __tablename__ = "certificate_authorities"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    directory_url: Mapped[str] = mapped_column(String(500), unique=True)
    is_staging: Mapped[bool] = mapped_column(Boolean, default=False)
    account_key_pem: Mapped[str | None] = mapped_column(Text, nullable=True)
    account_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    eab_kid: Mapped[str | None] = mapped_column(String(500), nullable=True)
    eab_hmac_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    ari_supported: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    ari_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    group_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("groups.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )

    certificates: Mapped[list[Certificate]] = relationship(back_populates="ca")


class Certificate(Base):
    __tablename__ = "certificates"

    id: Mapped[int] = mapped_column(primary_key=True)
    common_name: Mapped[str] = mapped_column(String(255), index=True)
    san_domains: Mapped[str | None] = mapped_column(Text, nullable=True)
    ca_id: Mapped[int] = mapped_column(Integer, ForeignKey("certificate_authorities.id"))
    dns_provider_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("dns_providers.id"), nullable=True
    )
    challenge_type: Mapped[str] = mapped_column(String(20), default="dns-01")
    # Widened to 32 chars in v2.25.x to fit ``awaiting_dns_ownership``
    # (22). Older databases are migrated in ``database._migrate_db``.
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    # Public-key algorithm of the leaf cert. Default ECDSA (P-256) since
    # it produces smaller certs and faster TLS handshakes; ``rsa`` /
    # ``rsa-2048`` / ``rsa-4096`` / ``ec-p384`` are also accepted by
    # ``utils.crypto.generate_certificate_key``. The ACME CA must support
    # the algorithm — every modern public CA (Let's Encrypt, ZeroSSL,
    # Buypass, Sectigo, etc.) supports both ECDSA P-256 and RSA.
    key_algorithm: Mapped[str] = mapped_column(String(20), default="ecdsa")
    certificate_pem: Mapped[str | None] = mapped_column(Text, nullable=True)
    private_key_pem_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    chain_pem: Mapped[str | None] = mapped_column(Text, nullable=True)
    csr_pem: Mapped[str | None] = mapped_column(Text, nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    auto_renew: Mapped[bool] = mapped_column(Boolean, default=True)
    # Keep the private key on renewal (one key for the life of the
    # certificate). Needed when the key is pinned elsewhere, e.g. a DANE
    # TLSA record "3 1 1" for a mail server. Off by default: a fresh key per
    # issuance is the safer choice. Revoking the certificate turns it off.
    reuse_key: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    renewal_threshold_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_renewal_attempt: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ari_renewal_window_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ari_renewal_window_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ari_scheduled_renewal_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ari_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ari_last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    custom_oids: Mapped[str | None] = mapped_column(Text, nullable=True)
    country: Mapped[str | None] = mapped_column(String(10), nullable=True)
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    locality: Mapped[str | None] = mapped_column(String(100), nullable=True)
    organization: Mapped[str | None] = mapped_column(String(200), nullable=True)
    organizational_unit: Mapped[str | None] = mapped_column(String(200), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    # JSON-encoded list of {fqdn, name, value} objects describing the
    # CertDax domain-ownership TXT records the operator still needs to
    # publish before the ACME aanvraag kan doorgaan. Populated when a
    # cert request lands on a domain that has no verified
    # DomainOwnershipToken yet; cleared once all tokens validate.
    pending_ownership_tokens: Mapped[str | None] = mapped_column(Text, nullable=True)
    # When the cert first entered ``awaiting_dns_ownership``. Used by
    # the polling sweeper to fail orders that have been waiting too
    # long (default 1 hour, see ``DOMAIN_OWNERSHIP_TIMEOUT_MINUTES``).
    awaiting_dns_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    group_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("groups.id"), nullable=True
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    modified_by_user_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    ca: Mapped[CertificateAuthority] = relationship(back_populates="certificates")
    dns_provider: Mapped[DnsProvider | None] = relationship("DnsProvider")
    deployments: Mapped[list[CertificateDeployment]] = relationship(
        "CertificateDeployment", back_populates="certificate"
    )
    notes: Mapped[list[CertificateNote]] = relationship(
        "CertificateNote",
        back_populates="certificate",
        cascade="all, delete-orphan",
        order_by="CertificateNote.created_at.desc()",
    )
