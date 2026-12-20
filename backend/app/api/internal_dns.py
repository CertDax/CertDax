"""Internal DNS zones / records management.

Two audiences (mirrors the internal-acme split):

* **dashboard** (admin) — full CRUD over zones and records, plus the
  forwarder settings on AppSettings.
* **certdax-acme-server** (server-to-server) — read-only lookup that
  returns matching records for a given query name + type, plus the
  configured forwarder list. Authenticated with the same shared
  ``CERTDAX_ACME_SERVER_TOKEN`` bearer used by the TXT lookup
  endpoint.

Records are simple, leaf-zone only (no NS / SOA delegation). Types
limited to A / AAAA / CNAME / TXT — no MX/SRV in v1; TTL capped to
1 hour at the API layer so a misconfiguration self-heals quickly.
"""

from __future__ import annotations

import hmac as _hmac
import ipaddress
import re
import time
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import acme_server_authenticated, require_admin
from app.config import settings as app_settings
from app.database import get_db
from app.models.app_settings import AppSettings
from app.models.dns_zone import DnsRecord, DnsZone
from app.models.user import User
from app.services import audit_service

router = APIRouter()


# ---------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------


RecordType = Literal["A", "AAAA", "CNAME", "TXT"]
TTL_DEFAULT = 300
TTL_MAX = 3600
HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)([a-z0-9-]{1,63})(\.[a-z0-9-]{1,63})*$"
)


def _clean_zone(name: str) -> str:
    n = (name or "").strip().lower().rstrip(".")
    if not n or not HOSTNAME_RE.match(n):
        raise HTTPException(status_code=400, detail="Invalid zone name.")
    return n


def _clean_label(name: str) -> str:
    n = (name or "").strip().lower().rstrip(".")
    if n in ("", "@"):
        return "@"
    # labels can be "foo" or "foo.bar" (sub-of-zone). Allow underscores
    # so SRV/_dmarc/_acme-challenge style labels still slot in even
    # though we don't ship SRV in v1 (operators may add them later).
    if not re.match(r"^(?!-)([_a-z0-9-]{1,63})(\.[_a-z0-9-]{1,63})*$", n):
        raise HTTPException(status_code=400, detail="Invalid record name.")
    return n


def _validate_value(rtype: str, value: str) -> str:
    v = (value or "").strip()
    if not v:
        raise HTTPException(status_code=400, detail="Empty record value.")
    if rtype == "A":
        try:
            ipaddress.IPv4Address(v)
        except ValueError as e:
            raise HTTPException(status_code=400, detail="Invalid IPv4 address.") from e
    elif rtype == "AAAA":
        try:
            ipaddress.IPv6Address(v)
        except ValueError as e:
            raise HTTPException(status_code=400, detail="Invalid IPv6 address.") from e
    elif rtype == "CNAME":
        # Accept "@" as shorthand for the zone apex (standard zone-file
        # convention). The caller is expected to expand it to the
        # actual zone name before storing — here we just permit the
        # token to make it past validation; expansion happens in
        # create_record / update_record.
        if v == "@":
            return v
        if not HOSTNAME_RE.match(v.rstrip(".")):
            raise HTTPException(status_code=400, detail="Invalid CNAME target.")
        v = v.rstrip(".")
    elif rtype == "TXT":
        if len(v) > 512:
            raise HTTPException(status_code=400, detail="TXT value too long (max 512).")
    else:
        raise HTTPException(status_code=400, detail="Unsupported record type.")
    return v


class ZoneCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=253)
    description: str | None = Field(default=None, max_length=500)


class ZoneUpdate(BaseModel):
    description: str | None = Field(default=None, max_length=500)


class ZoneOut(BaseModel):
    id: int
    name: str
    description: str | None
    record_count: int


class RecordCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=253)
    type: RecordType
    value: str = Field(..., min_length=1, max_length=512)
    ttl: int = Field(default=TTL_DEFAULT, ge=30, le=TTL_MAX)

    @field_validator("ttl")
    @classmethod
    def _ttl_sane(cls, v: int) -> int:
        if v <= 0:
            return TTL_DEFAULT
        return v


class RecordUpdate(BaseModel):
    value: str | None = Field(default=None, min_length=1, max_length=512)
    ttl: int | None = Field(default=None, ge=30, le=TTL_MAX)


class RecordOut(BaseModel):
    id: int
    zone_id: int
    name: str
    type: str
    value: str
    ttl: int


class ForwarderSettings(BaseModel):
    forwarders: list[str] = Field(
        default_factory=list,
        description="Up to two upstream resolvers, in 'ip' or 'ip:port' form.",
    )

    @field_validator("forwarders")
    @classmethod
    def _validate(cls, v: list[str]) -> list[str]:
        if len(v) > 2:
            raise ValueError("At most two forwarders are supported.")
        out = []
        for entry in v:
            entry = (entry or "").strip()
            if not entry:
                continue
            host, _, port = entry.partition(":")
            try:
                ipaddress.ip_address(host)
            except ValueError as e:
                raise ValueError(f"Invalid forwarder IP: {entry!r}") from e
            if port:
                try:
                    p = int(port)
                    if not (1 <= p <= 65535):
                        raise ValueError
                except ValueError as e:
                    raise ValueError(f"Invalid forwarder port: {entry!r}") from e
            out.append(entry)
        return out


# ---------------------------------------------------------------------
# Server-to-server auth (mirrors internal_acme_dns)
# ---------------------------------------------------------------------


# Resolver authentication.
#
# Phase 2: the acme-server presents an mTLS client cert (CN=acme-server.certdax.internal).
# Phase 1: shared bearer token (CERTDAX_ACME_SERVER_TOKEN) as fallback.
# Both methods are accepted simultaneously for a seamless migration path.


def _auth_server(authorization: str | None, request: Request) -> None:
    if acme_server_authenticated(request):
        return
    expected = (app_settings.CERTDAX_ACME_SERVER_TOKEN or "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Internal DNS lookup is not configured.",
        )
    presented = ""
    if authorization and authorization.lower().startswith("bearer "):
        presented = authorization.split(" ", 1)[1].strip()
    if not _hmac.compare_digest(expected.encode(), presented.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid resolver token.",
        )


# ---------------------------------------------------------------------
# Admin: zones
# ---------------------------------------------------------------------


def _settings(db: Session) -> AppSettings:
    s = db.query(AppSettings).first()
    if s is None:
        s = AppSettings()
        db.add(s)
        db.commit()
        db.refresh(s)
    return s


def _zone_to_out(z: DnsZone) -> ZoneOut:
    return ZoneOut(
        id=z.id,
        name=z.name,
        description=z.description,
        record_count=len(z.records),
    )


def _record_to_out(r: DnsRecord) -> RecordOut:
    return RecordOut(
        id=r.id,
        zone_id=r.zone_id,
        name=r.name,
        type=r.type,
        value=r.value,
        ttl=r.ttl,
    )


@router.get("/zones", response_model=list[ZoneOut])
def list_zones(
    admin: User = Depends(require_admin),  # noqa: ARG001
    db: Session = Depends(get_db),
):
    rows = db.query(DnsZone).order_by(DnsZone.name).all()
    return [_zone_to_out(z) for z in rows]


@router.post("/zones", response_model=ZoneOut, status_code=201)
def create_zone(
    body: ZoneCreate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    name = _clean_zone(body.name)
    if db.query(DnsZone).filter(DnsZone.name == name).first():
        raise HTTPException(status_code=409, detail="Zone already exists.")
    z = DnsZone(name=name, description=(body.description or None))
    db.add(z)
    db.commit()
    db.refresh(z)
    audit_service.log_action(
        action="dns.zone.create",
        user=admin,
        resource_type="dns_zone",
        resource_id=z.id,
        resource_name=z.name,
        request=request,
        db=db,
    )
    return _zone_to_out(z)


@router.patch("/zones/{zone_id}", response_model=ZoneOut)
def update_zone(
    zone_id: int,
    body: ZoneUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    z = db.get(DnsZone, zone_id)
    if z is None:
        raise HTTPException(status_code=404, detail="Zone not found.")
    if body.description is not None:
        z.description = body.description or None
    db.commit()
    db.refresh(z)
    audit_service.log_action(
        action="dns.zone.update",
        user=admin,
        resource_type="dns_zone",
        resource_id=z.id,
        resource_name=z.name,
        request=request,
        db=db,
    )
    return _zone_to_out(z)


@router.delete("/zones/{zone_id}", status_code=204)
def delete_zone(
    zone_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    z = db.get(DnsZone, zone_id)
    if z is None:
        raise HTTPException(status_code=404, detail="Zone not found.")
    name = z.name
    db.delete(z)
    db.commit()
    audit_service.log_action(
        action="dns.zone.delete",
        user=admin,
        resource_type="dns_zone",
        resource_id=zone_id,
        resource_name=name,
        request=request,
        db=db,
    )


# ---------------------------------------------------------------------
# Admin: records
# ---------------------------------------------------------------------


def _system_records(z: DnsZone) -> list[RecordOut]:
    """Virtual, read-only rows surfaced in the records list so operators
    can see what the resolver answers on top of their own records:

    * **SOA** — synthesized by certdax-acme-server with a live serial.
      The value here is purely informational; the resolver builds the
      real RR at query time.
    * **NS** — points at the bundled resolver. Same caveat as SOA.
    * **_acme-challenge TXT** — populated dynamically from the
      ``acme_dns_records`` table on each ACME push (lego/dns-01).
      Adding a static TXT at this name has no effect; the resolver
      short-circuits ``_acme-challenge.*`` to that table.

    Negative ids mark them as virtual; PATCH/DELETE on those ids
    naturally 404 because ``db.get(DnsRecord, -1)`` returns ``None``.
    """
    apex = z.name
    serial = int(time.time())
    return [
        RecordOut(
            id=-1,
            zone_id=z.id,
            name="@",
            type="SOA",
            value=(
                f"ns.{apex} hostmaster.{apex} {serial} 3600 600 86400 60"
            ),
            ttl=60,
        ),
        RecordOut(
            id=-2,
            zone_id=z.id,
            name="@",
            type="NS",
            value=f"ns.{apex}",
            ttl=60,
        ),
        RecordOut(
            id=-3,
            zone_id=z.id,
            name="_acme-challenge",
            type="TXT",
            value="(managed dynamically via ACME EAB pushes)",
            ttl=60,
        ),
    ]


@router.get("/zones/{zone_id}/records", response_model=list[RecordOut])
def list_records(
    zone_id: int,
    admin: User = Depends(require_admin),  # noqa: ARG001
    db: Session = Depends(get_db),
):
    z = db.get(DnsZone, zone_id)
    if z is None:
        raise HTTPException(status_code=404, detail="Zone not found.")
    user_rows = [
        _record_to_out(r)
        for r in sorted(z.records, key=lambda r: (r.name, r.type, r.value))
    ]
    return _system_records(z) + user_rows


@router.post("/zones/{zone_id}/records", response_model=RecordOut, status_code=201)
def create_record(
    zone_id: int,
    body: RecordCreate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    z = db.get(DnsZone, zone_id)
    if z is None:
        raise HTTPException(status_code=404, detail="Zone not found.")
    name = _clean_label(body.name)
    value = _validate_value(body.type, body.value)
    if body.type == "CNAME" and value == "@":
        value = z.name
    # CNAME and other types can't coexist on the same name (RFC 1034).
    same_name = [r for r in z.records if r.name == name]
    if any(r.type == "CNAME" for r in same_name) and body.type != "CNAME":
        raise HTTPException(
            status_code=409, detail="A CNAME already exists at this name."
        )
    if body.type == "CNAME" and same_name:
        raise HTTPException(
            status_code=409,
            detail="Other records exist at this name; CNAME is exclusive.",
        )
    rec = DnsRecord(
        zone_id=zone_id, name=name, type=body.type, value=value, ttl=body.ttl
    )
    db.add(rec)
    try:
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Identical record already exists."
        ) from e
    db.refresh(rec)
    audit_service.log_action(
        action="dns.record.create",
        user=admin,
        resource_type="dns_record",
        resource_id=rec.id,
        resource_name=f"{name}.{z.name} {body.type}",
        details={"value": value, "ttl": body.ttl},
        request=request,
        db=db,
    )
    return _record_to_out(rec)


@router.patch("/records/{record_id}", response_model=RecordOut)
def update_record(
    record_id: int,
    body: RecordUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rec = db.get(DnsRecord, record_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Record not found.")
    if body.value is not None:
        new_value = _validate_value(rec.type, body.value)
        if rec.type == "CNAME" and new_value == "@":
            new_value = rec.zone.name
        rec.value = new_value
    if body.ttl is not None:
        rec.ttl = body.ttl
    db.commit()
    db.refresh(rec)
    audit_service.log_action(
        action="dns.record.update",
        user=admin,
        resource_type="dns_record",
        resource_id=rec.id,
        resource_name=f"{rec.name} {rec.type}",
        details={"value": rec.value, "ttl": rec.ttl},
        request=request,
        db=db,
    )
    return _record_to_out(rec)


@router.delete("/records/{record_id}", status_code=204)
def delete_record(
    record_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rec = db.get(DnsRecord, record_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Record not found.")
    rid = rec.id
    label = f"{rec.name} {rec.type}"
    db.delete(rec)
    db.commit()
    audit_service.log_action(
        action="dns.record.delete",
        user=admin,
        resource_type="dns_record",
        resource_id=rid,
        resource_name=label,
        request=request,
        db=db,
    )


# ---------------------------------------------------------------------
# Admin: forwarders
# ---------------------------------------------------------------------


@router.get("/forwarders", response_model=ForwarderSettings)
def get_forwarders(
    admin: User = Depends(require_admin),  # noqa: ARG001
    db: Session = Depends(get_db),
):
    s = _settings(db)
    fws = [v for v in (s.dns_forwarder_1, s.dns_forwarder_2) if v]
    return ForwarderSettings(forwarders=fws)


@router.put("/forwarders", response_model=ForwarderSettings)
def set_forwarders(
    body: ForwarderSettings,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    s = _settings(db)
    fws = list(body.forwarders) + [None, None]
    s.dns_forwarder_1 = fws[0] or None
    s.dns_forwarder_2 = fws[1] or None
    db.commit()
    audit_service.log_action(
        action="dns.forwarders.update",
        user=admin,
        resource_type="dns_settings",
        details={
            "forwarders": [v for v in (s.dns_forwarder_1, s.dns_forwarder_2) if v]
        },
        request=request,
        db=db,
    )
    return ForwarderSettings(
        forwarders=[v for v in (s.dns_forwarder_1, s.dns_forwarder_2) if v]
    )


# ---------------------------------------------------------------------
# Admin: master on/off switch (mirrors internal_acme_enabled)
# ---------------------------------------------------------------------


class ServerStateRequest(BaseModel):
    enabled: bool


class ServerStateResponse(BaseModel):
    enabled: bool
    # Whether the ACME-DNS server (certdax-acme-server) runs at all.
    # False: zones can still be edited, but nothing answers them.
    installed: bool = True


@router.get("/server", response_model=ServerStateResponse)
def get_server_state(
    admin: User = Depends(require_admin),  # noqa: ARG001
    db: Session = Depends(get_db),
):
    """Read the master enable/disable flag for the bundled DNS resolver.

    See ``AppSettings.internal_dns_enabled`` for the rationale. Default
    is True so existing deployments behave the same after the column
    migration.
    """
    s = _settings(db)
    return ServerStateResponse(
        enabled=bool(getattr(s, "internal_dns_enabled", True)),
        installed=app_settings.CERTDAX_ACME_SERVER_ENABLED,
    )


@router.put("/server", response_model=ServerStateResponse)
def set_server_state(
    body: ServerStateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if body.enabled and not app_settings.CERTDAX_ACME_SERVER_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "The ACME-DNS server is not installed. Set ACME_DNS_SERVER=1 "
                "in .env and run 'docker compose up -d' first."
            ),
        )
    s = _settings(db)
    s.internal_dns_enabled = bool(body.enabled)
    db.commit()
    audit_service.log_action(
        action="dns.server.toggle",
        user=admin,
        resource_type="dns_settings",
        details={"enabled": bool(body.enabled)},
        request=request,
        db=db,
    )
    return ServerStateResponse(
        enabled=bool(s.internal_dns_enabled),
        installed=app_settings.CERTDAX_ACME_SERVER_ENABLED,
    )


# ---------------------------------------------------------------------
# Server-to-server resolver lookup
# ---------------------------------------------------------------------


class ResolvedAnswer(BaseModel):
    name: str
    type: str
    value: str
    ttl: int


class ResolveResponse(BaseModel):
    name: str
    type: str
    answers: list[ResolvedAnswer]
    forwarders: list[str]


def _split_qname_into_zone(db: Session, qname: str) -> tuple[DnsZone, str] | None:
    """Find the most-specific zone that owns ``qname`` and return the
    relative label. Walks the dotted-name parents.
    """
    n = qname.strip().rstrip(".").lower()
    if not n:
        return None
    parts = n.split(".")
    # Try the longest match first (e.g. for foo.bar.example.home, try
    # bar.example.home then example.home then home).
    for i in range(len(parts)):
        candidate = ".".join(parts[i:])
        z = db.query(DnsZone).filter(DnsZone.name == candidate).first()
        if z is None:
            continue
        rel = ".".join(parts[:i]) or "@"
        return z, rel
    return None


@router.get("/resolve", response_model=ResolveResponse)
def resolve(
    name: str,
    type: str,  # noqa: A002 — DNS rrtype name
    request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    _auth_server(authorization, request)
    rtype = (type or "").upper().strip()
    qname = (name or "").strip().rstrip(".").lower()
    answers: list[ResolvedAnswer] = []

    s = _settings(db)
    # Master switch — when the operator disables the internal DNS
    # server in Settings, the resolver should behave as if no zones
    # and no forwarders are configured. Returning early before
    # touching the zone/record tables means private records stay
    # silent even if a stale resolver is still running.
    if not bool(getattr(s, "internal_dns_enabled", True)):
        return ResolveResponse(name=qname, type=rtype, answers=[], forwarders=[])

    if rtype in {"A", "AAAA", "CNAME", "TXT"}:
        match = _split_qname_into_zone(db, qname)
        if match is not None:
            z, label = match
            for r in z.records:
                if r.name != label:
                    continue
                # CNAME wins for any type query at that name.
                if r.type == "CNAME" or r.type == rtype:
                    answers.append(
                        ResolvedAnswer(
                            name=qname, type=r.type, value=r.value, ttl=r.ttl
                        )
                    )
    elif rtype in {"SOA", "NS"}:
        # Synthesize a single answer carrying the apex of the
        # most-specific zone that owns ``qname``. The DNS resolver
        # (certdax-acme-server) turns this into a real SOA/NS RR with
        # itself as the authoritative nameserver. Used by lego's
        # propagation pre-check to find the zone for private TLDs.
        match = _split_qname_into_zone(db, qname)
        if match is not None:
            z, _label = match
            answers.append(
                ResolvedAnswer(name=qname, type=rtype, value=z.name, ttl=60)
            )

    fws = [v for v in (s.dns_forwarder_1, s.dns_forwarder_2) if v]
    return ResolveResponse(name=qname, type=rtype, answers=answers, forwarders=fws)
