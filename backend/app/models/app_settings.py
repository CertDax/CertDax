from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AppSettings(Base):
    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    default_cas_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    timezone: Mapped[str] = mapped_column(String(100), default="UTC")
    api_base_url: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    require_totp: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Internal ACME server (RFC 8555). Disabled by default; flipping
    # the toggle activates the pre-provisioned pki_acme mount in
    # OpenBao. The domain is the public hostname clients will use
    # (e.g. ``acme.certdax.com``); TLS termination for that hostname
    # is the operator's responsibility.
    internal_acme_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    internal_acme_domain: Mapped[str | None] = mapped_column(
        String(255), nullable=True, default=None
    )
    internal_acme_description: Mapped[str | None] = mapped_column(
        String(500), nullable=True, default=None
    )
    # Optional ``ip:port`` of a custom DNS resolver OpenBao should use
    # for ``dns-01`` validation lookups. Empty/NULL = use the
    # validator container's system resolver. Useful for split-horizon
    # setups, internal DNS, or pointing at a self-hosted ``acme-dns``
    # instance — see ``docs/internal-acme.md``.
    internal_acme_dns_resolver: Mapped[str | None] = mapped_column(
        String(255), nullable=True, default=None
    )
    # Master switch for the bundled certdax-acme-server DNS resolver.
    # When False, ``/api/internal-dns/resolve`` returns no answers and
    # no forwarders, so the resolver replies NXDOMAIN (or REFUSED for
    # everything outside its allow-list). The container keeps running
    # — the toggle just gates record dispatch, mirroring how
    # ``internal_acme_enabled`` gates OpenBao's ACME engine. Default
    # True so existing deployments keep their authoritative answering
    # behaviour after the migration runs.
    internal_dns_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    # certdax-acme-server forwarders. When set, queries for names that
    # don't match an authoritative zone or _acme-challenge.* record
    # are forwarded to one of these upstreams (round-robin / failover).
    # Format: "ip" or "ip:port". Empty/NULL = NXDOMAIN for unknown
    # names (autoritative-only mode). Capped to two slots in the API
    # layer to keep the resolver simple.
    dns_forwarder_1: Mapped[str | None] = mapped_column(
        String(64), nullable=True, default=None
    )
    dns_forwarder_2: Mapped[str | None] = mapped_column(
        String(64), nullable=True, default=None
    )
    # Certificate renewal threshold in days. Certificates expiring within
    # this many days are marked as "expiring soon" and included in renewal
    # checks. Defaults to 30 days if not configured.
    renewal_threshold_days: Mapped[int] = mapped_column(
        Integer, default=30, nullable=False
    )
    # Backup retention: how many of the most recent snapshot tarballs to
    # keep (docker-compose self-update / `make snapshot`). The pre-upgrade
    # snapshot and manual snapshots prune older archives down to this many.
    # Defaults to 7. 0 disables count-based pruning (falls back to the
    # script's day-based retention).
    backup_retention_keep: Mapped[int] = mapped_column(
        Integer, default=7, nullable=False
    )
    # Extra CA certificate(s), PEM, that agents must trust on top of the
    # internal CertDax chain: for a dashboard or Vault URL whose certificate
    # comes from a private CA. Added to the enrolment bundle's CA chain
    # (agent config ``ca_chain_pem``) and to the installer's download bundle.
    # NULL = none. Public certificates only; see app.services.agent_trust.
    agent_extra_ca_pem: Mapped[str | None] = mapped_column(
        Text, nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
