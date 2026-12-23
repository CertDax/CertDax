"""Kubernetes operator API endpoints.

These endpoints allow the CertDax Kubernetes operator to fetch certificate
material (PEM + private key) so it can create TLS secrets in the cluster.
Authentication is via the standard API key / JWT mechanism.
"""

import datetime as _dt
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, visible_group_ids
from app.database import get_db
from app.models.certificate import Certificate
from app.models.selfsigned import SelfSignedCertificate
from app.models.user import User
from app.services import secret_store

router = APIRouter()


@router.get("/certificate/selfsigned/{cert_id}", summary="Fetch self-signed certificate for K8s")
def get_selfsigned_certificate(
    cert_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return the PEM-encoded certificate, private key and metadata so the
    Kubernetes operator can create a TLS secret."""
    cert = (
        db.query(SelfSignedCertificate)
        .filter(
            SelfSignedCertificate.id == cert_id,
            SelfSignedCertificate.group_id.in_(
                visible_group_ids(db, user, "self_signed")
            ),
        )
        .first()
    )
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")
    if not cert.certificate_pem or not cert.private_key_pem_encrypted:
        raise HTTPException(status_code=400, detail="Certificate has no key material")

    # Defense in depth: never send a CA's private key over the wire.
    # The operator distributes CA certs as trust anchors only (Opaque
    # secret with ca.crt), which mirrors the agent ca-cert deploy format.
    if cert.is_ca:
        key_pem = ""
    else:
        key_pem = secret_store.decrypt_private_key(cert.private_key_pem_encrypted)

    # Build CA chain if CA-signed
    chain_pem = None
    if cert.signed_by_ca_id:
        ca = (
            db.query(SelfSignedCertificate)
            .filter(SelfSignedCertificate.id == cert.signed_by_ca_id)
            .first()
        )
        if ca and ca.certificate_pem:
            chain_pem = ca.certificate_pem

    return {
        "id": cert.id,
        "common_name": cert.common_name,
        "certificate_pem": cert.certificate_pem,
        "private_key_pem": key_pem,
        "chain_pem": chain_pem,
        "is_ca": cert.is_ca,
        "issued_at": cert.issued_at.isoformat() if cert.issued_at else None,
        "expires_at": cert.expires_at.isoformat() if cert.expires_at else None,
    }


@router.get("/certificate/acme/{cert_id}", summary="Fetch ACME certificate for K8s")
def get_acme_certificate(
    cert_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return the PEM-encoded ACME certificate, private key and chain so the
    Kubernetes operator can create a TLS secret."""
    cert = (
        db.query(Certificate)
        .filter(
            Certificate.id == cert_id,
            Certificate.group_id.in_(
                visible_group_ids(db, user, "certificates")
            ),
        )
        .first()
    )
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")
    has_material = bool(cert.certificate_pem and cert.private_key_pem_encrypted)
    if cert.status not in _ACME_SERVABLE_STATUSES or (
        cert.status not in ("valid", "issued") and not has_material
    ):
        if cert.status == "error":
            # Failed and never issued: give the operator the reason instead of
            # "not yet issued", so it shows in the CertDaxCertificate status.
            raise HTTPException(
                status_code=409,
                detail=cert.error_message or "Certificate request failed",
            )
        raise HTTPException(status_code=400, detail="Certificate is not yet issued")
    if not has_material:
        raise HTTPException(status_code=400, detail="Certificate has no key material")

    key_pem = secret_store.decrypt_private_key(cert.private_key_pem_encrypted)

    # While a renewal runs or after it failed, the last issued certificate is
    # still served (the Secret keeps working); status says what is going on.
    return {
        "id": cert.id,
        "common_name": cert.common_name,
        "certificate_pem": cert.certificate_pem,
        "private_key_pem": key_pem,
        "chain_pem": cert.chain_pem,
        "issued_at": cert.issued_at.isoformat() if cert.issued_at else None,
        "expires_at": cert.expires_at.isoformat() if cert.expires_at else None,
        "status": cert.status,
        "error_message": cert.error_message if cert.status == "error" else None,
    }


# States in which the last issued ACME certificate is handed to the operator.
# Not revoked or expired: those must not be served again.
_ACME_SERVABLE_STATUSES = (
    "valid", "issued", "pending", "renewing", "processing",
    "awaiting_dns_ownership", "error",
)


# --- Renew / delete on behalf of the operator (CertDax 7.12+) ---
#
# The operator renews when a CertDaxCertificate gets a new
# certdax.com/renew-requested annotation, and deletes the certificates it
# requested with deletePolicy Delete. Both run the dashboard's own handlers,
# so the same visibility, in-progress and 7-day rules apply.

_K8S_TYPES = ("acme", "selfsigned")


def _selfsigned_for_operator(db: Session, user: User, cert_id: int) -> SelfSignedCertificate:
    cert = db.query(SelfSignedCertificate).filter(
        SelfSignedCertificate.id == cert_id,
        SelfSignedCertificate.group_id.in_(visible_group_ids(db, user, "self_signed")),
    ).first()
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")
    return cert


@router.post("/certificate/{cert_type}/{cert_id}/renew", summary="Renew a certificate for the K8s operator")
def renew_for_operator(
    cert_type: str,
    cert_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if cert_type not in _K8S_TYPES:
        raise HTTPException(status_code=404, detail="Unknown certificate type")
    if cert_type == "acme":
        from app.api.certificates import renew_certificate
        renew_certificate(cert_id, db=db, user=user)
        return {"id": cert_id, "status": "renewing"}
    cert = _selfsigned_for_operator(db, user, cert_id)
    if cert.is_ca:
        raise HTTPException(status_code=409, detail="CA certificates are not renewed by the operator")
    from app.api.selfsigned import renew_self_signed
    renew_self_signed(cert_id, validity_days=None, include_code_signing=False, db=db, user=user)
    return {"id": cert_id, "status": "valid"}


@router.delete("/certificate/{cert_type}/{cert_id}", summary="Delete a certificate the K8s operator requested")
def delete_for_operator(
    cert_type: str,
    cert_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Never forced: a certificate still assigned to agents stays (409).
    CA certificates are never deleted this way."""
    if cert_type not in _K8S_TYPES:
        raise HTTPException(status_code=404, detail="Unknown certificate type")
    if cert_type == "acme":
        from app.api.certificates import delete_certificate
        return delete_certificate(cert_id, force=False, db=db, user=user)
    cert = _selfsigned_for_operator(db, user, cert_id)
    if cert.is_ca:
        raise HTTPException(status_code=409, detail="CA certificates are never deleted by the operator")
    from app.api.selfsigned import delete_self_signed
    return delete_self_signed(cert_id, force=False, db=db, user=user)


# --- Certificate request endpoint (operator creates certs via YAML) ---


_KEY_SIZES = {"rsa": (2048, 3072, 4096), "ec": (256, 384)}
_DEFAULT_KEY_SIZE = {"rsa": 4096, "ec": 256}


def _san_set(common_name: str, sans) -> set[str]:
    """SANs of a request or record, without the common name, case-insensitive."""
    cn = (common_name or "").strip().lower()
    return {s.strip().lower() for s in (sans or []) if s and s.strip() and s.strip().lower() != cn}


def _utc(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=_dt.timezone.utc)


def _still_fresh(record, now=None) -> bool:
    """At least half of the certificate's lifetime is left.

    Reusing an older one would hand back a certificate that is about to
    expire, e.g. when someone asks for a new one because it nearly has.
    """
    now = now or _dt.datetime.now(_dt.timezone.utc)
    issued, expires = _utc(record.issued_at), _utc(record.expires_at)
    if expires is None or expires <= now:
        return False
    if issued is None:
        return True
    return expires - now >= (expires - issued) / 2


def _same_selfsigned_request(record, common_name: str, san_list, key_type: str, key_size: int,
                             validity_days: int, now=None) -> bool:
    """True if an existing self-signed record was issued for this exact request
    and is still fresh enough to hand out again."""
    try:
        stored = json.loads(record.san_domains) if record.san_domains else []
    except (TypeError, ValueError):
        return False
    return (
        _san_set(common_name, stored) == _san_set(common_name, san_list)
        and (record.key_type or "rsa") == key_type
        and int(record.key_size or 0) == int(key_size)
        and int(record.validity_days or 0) == int(validity_days)
        and _still_fresh(record, now)
    )


def _key_params(key_type: str | None, key_size: int | None) -> tuple[str, int]:
    """Validate the requested key; fill in the default size per type."""
    kt = (key_type or "rsa").strip().lower()
    if kt not in _KEY_SIZES:
        raise HTTPException(status_code=400, detail="key_type must be 'rsa' or 'ec'")
    size = key_size or _DEFAULT_KEY_SIZE[kt]
    if size not in _KEY_SIZES[kt]:
        allowed = ", ".join(str(s) for s in _KEY_SIZES[kt])
        raise HTTPException(status_code=400, detail=f"key_size for {kt} must be one of {allowed}")
    return kt, size


# ACME certificates the operator may get back instead of a new order
_ACME_REUSABLE_STATUSES = ("valid", "issued", "pending", "processing", "renewing", "awaiting_dns_ownership", "error")


def _acme_key_algorithm(body: "K8sCertificateRequestBody") -> str:
    """keyType/keySize of the CR as a CertDax ACME key algorithm. Without an
    explicit keyType: ECDSA P-256 (the ACME default), not the self-signed rsa."""
    if "key_type" not in body.model_fields_set:
        return "ecdsa"
    kt = (body.key_type or "").strip().lower()
    if kt in ("ec", "ecdsa"):
        if body.key_size in (None, 256):
            return "ecdsa"
        if body.key_size == 384:
            return "ec-p384"
        raise HTTPException(status_code=400, detail="key_size for ec must be 256 or 384")
    if kt == "rsa":
        if body.key_size in (None, 2048):
            return "rsa-2048"
        if body.key_size == 4096:
            return "rsa-4096"
        raise HTTPException(status_code=400, detail="key_size for an ACME rsa key must be 2048 or 4096")
    raise HTTPException(status_code=400, detail="key_type must be rsa or ec")


def _norm_key_algorithm(value: str | None) -> str:
    from app.utils.crypto import generate_certificate_key_spec
    return repr(generate_certificate_key_spec(value))


def _same_acme_request(record, domains: list[str], dns_provider_id: int | None, key_algorithm: str) -> bool:
    """Same names (order and case ignored), DNS provider and key algorithm."""
    have = [record.common_name]
    if record.san_domains:
        try:
            have += json.loads(record.san_domains)
        except (TypeError, ValueError):
            return False
    if {d.lower() for d in have} != {d.lower() for d in domains}:
        return False
    if (record.dns_provider_id or None) != (dns_provider_id or None):
        return False
    return _norm_key_algorithm(record.key_algorithm) == _norm_key_algorithm(key_algorithm)


class K8sCertificateRequestBody(BaseModel):
    common_name: str
    san_domains: str | None = None
    type: str = "selfsigned"  # "selfsigned" or "acme"
    provider_id: int | None = None
    dns_provider_id: int | None = None
    ca_id: int | None = None
    is_ca: bool = False
    auto_renew: bool = True
    # ACME: keep the private key on renewal (DANE TLSA 3 1 1 and the like)
    reuse_key: bool = False
    validity_days: int = 365
    # Private key for self-signed certs: rsa (2048/3072/4096) or ec (256/384).
    key_type: str = "rsa"
    key_size: int | None = None
    country: str | None = None
    state: str | None = None
    locality: str | None = None
    organization: str | None = None
    organizational_unit: str | None = None


@router.post("/certificates/request", summary="Request a new certificate from the K8s operator")
def request_certificate_from_operator(
    body: K8sCertificateRequestBody,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Called by the K8s operator when a CertDaxCertificate CR has a request
    block but no certificateId yet.  Creates the cert in CertDax and returns
    the new certificate ID."""

    if body.type == "acme":
        # --- ACME certificate request ---
        if not body.provider_id:
            raise HTTPException(status_code=400, detail="providerId is required for ACME certificates")
        if user.group_id is None:
            raise HTTPException(
                status_code=403,
                detail="The operator's API user is not in a group; add it to a group in CertDax",
            )

        from sqlalchemy import or_
        from app.models.certificate import CertificateAuthority
        from app.models.provider import DnsProvider
        from app.services.certificate_service import trigger_certificate_request

        # Same visibility as a request from the dashboard: a global CA or one
        # of the caller's (shared) groups, and only CAs that are switched on.
        ca = db.query(CertificateAuthority).filter(
            CertificateAuthority.id == body.provider_id,
            or_(
                CertificateAuthority.group_id.in_(visible_group_ids(db, user, "providers")),
                CertificateAuthority.group_id.is_(None),
            ),
        ).first()
        if not ca:
            raise HTTPException(status_code=404, detail="ACME provider (CA) not found")
        if not ca.is_active:
            raise HTTPException(status_code=400, detail=f"ACME provider (CA) '{ca.name}' is disabled")
        if not body.dns_provider_id:
            raise HTTPException(status_code=400, detail="dnsProviderId is required for ACME certificates")
        dns_provider = db.query(DnsProvider).filter(
            DnsProvider.id == body.dns_provider_id,
            DnsProvider.group_id.in_(visible_group_ids(db, user, "providers")),
        ).first()
        if not dns_provider:
            raise HTTPException(status_code=404, detail="DNS provider not found")

        key_algorithm = _acme_key_algorithm(body)

        domains = [body.common_name]
        if body.san_domains:
            domains += [d.strip() for d in body.san_domains.split(",") if d.strip() and d.strip() != body.common_name]

        # Duplicate prevention: hand back the existing ACME certificate for the
        # same request (names, CA, DNS provider, key algorithm) in the same
        # group, so a re-created CertDaxCertificate does not order a new one
        # (rate limits) and an agent assignment keeps pointing at it. The
        # reuseKey setting follows the latest request.
        candidates = db.query(Certificate).filter(
            Certificate.common_name == body.common_name,
            Certificate.ca_id == body.provider_id,
            Certificate.group_id == user.group_id,
            Certificate.status.in_(list(_ACME_REUSABLE_STATUSES)),
        ).all()
        existing = next(
            (c for c in candidates if _same_acme_request(c, domains, body.dns_provider_id, key_algorithm)),
            None,
        )
        if existing:
            if existing.reuse_key != body.reuse_key and not (body.reuse_key and existing.status == "revoked"):
                existing.reuse_key = body.reuse_key
                db.commit()
            if existing.status == "error":
                # Re-applying the CertDaxCertificate retries the failed request
                # (instead of ordering a second certificate next to it).
                existing.status = "renewing"
                db.commit()
                trigger_certificate_request(existing.id)
            return {"id": existing.id, "type": "acme", "status": existing.status}

        san_json = json.dumps(domains) if len(domains) > 1 else None

        new_cert = Certificate(
            common_name=body.common_name,
            san_domains=san_json,
            ca_id=body.provider_id,
            dns_provider_id=body.dns_provider_id,
            challenge_type="dns-01",
            auto_renew=body.auto_renew,
            reuse_key=body.reuse_key,
            key_algorithm=key_algorithm,
            country=body.country,
            state=body.state,
            locality=body.locality,
            organization=body.organization,
            organizational_unit=body.organizational_unit,
            status="pending",
            group_id=user.group_id,
            created_by_user_id=user.id,
        )
        db.add(new_cert)
        db.commit()
        db.refresh(new_cert)

        trigger_certificate_request(new_cert.id)

        from app.services.email_service import notify_certificate_requested
        from app.services.notification_service import create_notification
        from app.utils.time import format_now
        notify_certificate_requested(
            group_id=user.group_id,
            common_name=new_cert.common_name,
            requested_by=user.display_name or user.username,
            requested_at=format_now(),
        )
        create_notification(
            group_id=user.group_id,
            type="cert_requested",
            resource_type="certificate",
            resource_id=new_cert.id,
            title=f"Certificate requested: {new_cert.common_name}",
            message=f"Certificate {new_cert.common_name} was requested by {user.display_name or user.username}.",
            actor=user.display_name or user.username,
            db=db,
        )

        return {"id": new_cert.id, "type": "acme", "status": "pending"}

    else:
        # --- Self-signed / CA-signed certificate request ---
        from app.api.selfsigned import _generate_self_signed, _generate_ca_signed
        from app.schemas.selfsigned import SelfSignedRequest
        from datetime import datetime, timezone, timedelta

        san_list = None
        if body.san_domains:
            san_list = [d.strip() for d in body.san_domains.split(",") if d.strip()]

        key_type, key_size = _key_params(body.key_type, body.key_size)

        # Duplicate prevention: reuse a certificate only if it is the same
        # request (common name, CA, SANs and key). A changed SAN (e.g. a new
        # IP address) or key gets a new certificate instead of the old one.
        candidates = db.query(SelfSignedCertificate).filter(
            SelfSignedCertificate.common_name == body.common_name,
            SelfSignedCertificate.is_ca == body.is_ca,
            SelfSignedCertificate.signed_by_ca_id == body.ca_id,
            SelfSignedCertificate.group_id.in_(visible_group_ids(db, user, "self_signed")),
        ).all()
        existing = next(
            (c for c in candidates
             if _same_selfsigned_request(c, body.common_name, san_list, key_type, key_size, body.validity_days)),
            None,
        )
        if existing:
            return {"id": existing.id, "type": "selfsigned", "status": "issued"}
        req = SelfSignedRequest(
            common_name=body.common_name,
            san_domains=san_list,
            key_type=key_type,
            key_size=key_size,
            validity_days=body.validity_days,
            auto_renew=body.auto_renew,
            ca_id=body.ca_id,
            is_ca=body.is_ca,
            country=body.country,
            state=body.state,
            locality=body.locality,
            organization=body.organization,
            organizational_unit=body.organizational_unit,
        )

        ca_record = None
        if body.ca_id:
            ca_record = db.query(SelfSignedCertificate).filter(
                SelfSignedCertificate.id == body.ca_id,
                SelfSignedCertificate.is_ca == True,  # noqa: E712
                SelfSignedCertificate.group_id.in_(visible_group_ids(db, user, "self_signed")),
            ).first()
            if not ca_record:
                raise HTTPException(status_code=404, detail="CA certificate not found")
            ca_key_pem = secret_store.decrypt_private_key(ca_record.private_key_pem_encrypted)
            cert_pem, key_pem = _generate_ca_signed(req, ca_record.certificate_pem, ca_key_pem)
        else:
            cert_pem, key_pem = _generate_self_signed(req)

        now = datetime.now(timezone.utc)
        expires = now + timedelta(days=body.validity_days)

        san_json = json.dumps(san_list) if san_list else None

        new_cert = SelfSignedCertificate(
            common_name=body.common_name,
            san_domains=san_json,
            key_type=key_type,
            key_size=key_size,
            validity_days=body.validity_days,
            is_ca=body.is_ca,
            signed_by_ca_id=body.ca_id,
            auto_renew=body.auto_renew,
            certificate_pem=cert_pem,
            private_key_pem_encrypted=secret_store.encrypt_private_key(key_pem),
            issued_at=now,
            expires_at=expires,
            group_id=user.group_id,
            created_by_user_id=user.id,
        )
        db.add(new_cert)
        db.commit()
        db.refresh(new_cert)

        from app.services.email_service import notify_selfsigned_created
        from app.services.notification_service import create_notification
        from app.utils.time import format_now
        notify_selfsigned_created(
            group_id=user.group_id,
            common_name=new_cert.common_name,
            created_by=user.display_name or user.username,
            created_at=format_now(),
        )
        create_notification(
            group_id=user.group_id,
            type="selfsigned_created",
            resource_type="self_signed",
            resource_id=new_cert.id,
            title=f"Self-signed certificate created: {new_cert.common_name}",
            message=f"Self-signed certificate {new_cert.common_name} was created by {user.display_name or user.username}.",
            actor=user.display_name or user.username,
            db=db,
        )

        return {"id": new_cert.id, "type": "selfsigned", "status": "issued"}
