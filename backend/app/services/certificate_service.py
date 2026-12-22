import asyncio
import json
import logging
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.ca_group_account import CaGroupAccount
from app.models.certificate import Certificate, CertificateAuthority
from app.models.deployment import AgentCertificate, CertificateDeployment
from app.models.provider import DnsProvider
from app.models.user import User
from app.services.acme_service import AcmeClient
from app.services.acme_service import build_ari_cert_id
from app.services.acme_service import fetch_ari_suggested_window_sync
from app.services.dns_providers import get_dns_provider
from app.services import secret_store
from app.utils.crypto import (
    generate_ec_key,
    key_matches_algorithm,
    load_private_key,
    parse_certificate_subject_fields,
    parse_certificate_dates,
    serialize_private_key,
)

logger = logging.getLogger(__name__)


def reusable_private_key(cert: Certificate):
    """The stored private key of ``cert`` when it should be reused for the next
    issuance, else None (then the ACME client makes a new one).

    Only with reuse_key on, a stored key, not revoked, and a key that still
    matches the requested algorithm (a changed algorithm means a new key).
    """
    if not getattr(cert, "reuse_key", False) or not cert.private_key_pem_encrypted:
        return None
    if cert.status == "revoked":
        return None
    try:
        key = load_private_key(secret_store.decrypt_private_key(cert.private_key_pem_encrypted))
    except Exception:
        logger.warning("Certificate %s: stored key unreadable, issuing with a new key", cert.id, exc_info=True)
        return None
    if not key_matches_algorithm(key, cert.key_algorithm):
        logger.info("Certificate %s: key algorithm changed to %s, issuing with a new key", cert.id, cert.key_algorithm)
        return None
    return key


def _claim_group_account(db: Session, ca_id: int, group_id: int) -> CaGroupAccount:
    """The ACME account row of a group for a global CA, created when missing.

    Two first requests for the same CA and group (e.g. several
    CertDaxCertificates applied at once) both find no row; the unique
    constraint lets one insert win, and the other uses that row (and its key)
    instead of failing.
    """
    try:
        with db.begin_nested():
            acct = CaGroupAccount(ca_id=ca_id, group_id=group_id)
            db.add(acct)
            db.flush()
        return acct
    except IntegrityError:
        logger.info("ACME account for CA %s / group %s was created concurrently; using it", ca_id, group_id)
        return (
            db.query(CaGroupAccount)
            .filter(CaGroupAccount.ca_id == ca_id, CaGroupAccount.group_id == group_id)
            .populate_existing()
            .one()
        )


async def process_certificate_request(cert_id: int):
    db = SessionLocal()
    try:
        # Atomic status transition: only proceed if status is still
        # pending / renewing / awaiting_dns_ownership. The
        # awaiting-ownership state is included so the scheduler tick
        # can re-enter this same function once the operator's
        # _certdax-verify TXT shows up in public DNS.
        rows = (
            db.query(Certificate)
            .filter(
                Certificate.id == cert_id,
                Certificate.status.in_(
                    ["pending", "renewing", "awaiting_dns_ownership"]
                ),
            )
            .update({"status": "processing"}, synchronize_session="fetch")
        )
        db.commit()
        if rows == 0:
            logger.info(f"Certificate {cert_id} already being processed by another instance")
            return

        cert = db.query(Certificate).filter(Certificate.id == cert_id).first()
        if not cert:
            logger.error(f"Certificate {cert_id} not found")
            return

        ca = (
            db.query(CertificateAuthority)
            .filter(CertificateAuthority.id == cert.ca_id)
            .first()
        )
        if not ca:
            raise RuntimeError("Certificate Authority not found")

        # For global CAs, load per-group account override
        override = None
        if ca.group_id is None and cert.group_id:
            override = db.query(CaGroupAccount).filter(
                CaGroupAccount.ca_id == ca.id,
                CaGroupAccount.group_id == cert.group_id,
            ).first()

        # Resolve plaintext account key from Vault.
        if ca.group_id is None:
            acct_key_pem = (
                secret_store.read_acme_group_account_key(override.id)
                if override and override.account_key_pem
                else None
            )
            acct_url = override.account_url if override else None
            acct_email = override.contact_email if override else None
        else:
            acct_key_pem = (
                secret_store.read_acme_ca_account_key(ca.id)
                if ca.account_key_pem
                else None
            )
            acct_url = ca.account_url
            acct_email = ca.contact_email

        if not acct_key_pem and ca.group_id is None and not override:
            override = _claim_group_account(db, ca.id, cert.group_id)
            if override.account_key_pem:
                # A concurrent first request created the account: share it.
                acct_key_pem = secret_store.read_acme_group_account_key(override.id)
                acct_url = override.account_url
                acct_email = override.contact_email

        if acct_key_pem:
            account_key = load_private_key(acct_key_pem)
        else:
            account_key = generate_ec_key()
            # Save the new key
            if ca.group_id is None:
                if not override:
                    override = _claim_group_account(db, ca.id, cert.group_id)
                override.account_key_pem = secret_store.store_acme_group_account_key(
                    override.id, serialize_private_key(account_key)
                )
            else:
                ca.account_key_pem = secret_store.store_acme_ca_account_key(
                    ca.id, serialize_private_key(account_key)
                )
            db.commit()

        # ----- CertDax domain-ownership pre-check ---------------------
        # Validate that the requesting group still owns each FQDN
        # before we burn an ACME order. Skipped for API-credentialed
        # DNS providers (Cloudflare/Route53/etc.) and the bundled
        # certdax-acme-server — see domain_ownership.needs_ownership_check.
        from app.services import domain_ownership

        prov_type: str | None = None
        prov_api_base: str | None = None
        if cert.dns_provider_id:
            _prov = (
                db.query(DnsProvider)
                .filter(DnsProvider.id == cert.dns_provider_id)
                .first()
            )
            if _prov:
                prov_type = _prov.provider_type
                if _prov.credentials_encrypted:
                    _raw = secret_store.read_provider_credentials(_prov.id)
                    if _raw:
                        try:
                            prov_api_base = json.loads(_raw).get("api_base")
                        except Exception:
                            prov_api_base = None
        else:
            prov_type = "manual"

        if cert.challenge_type == "dns-01" and domain_ownership.needs_ownership_check(
            prov_type, prov_api_base
        ):
            _domains_for_check = [cert.common_name]
            if cert.san_domains:
                for d in json.loads(cert.san_domains):
                    if d != cert.common_name:
                        _domains_for_check.append(d)
            pending = domain_ownership.collect_pending(
                db, _domains_for_check, cert.group_id
            )
            if pending:
                # First entry into awaiting state — stamp the deadline.
                if not cert.awaiting_dns_started_at:
                    cert.awaiting_dns_started_at = datetime.now(timezone.utc)
                cert.pending_ownership_tokens = json.dumps(pending)
                cert.status = "awaiting_dns_ownership"
                cert.error_message = (
                    "Awaiting CertDax domain-ownership TXT record(s)"
                )
                db.commit()
                logger.info(
                    "Certificate %s waiting for ownership TXT on %d domain(s)",
                    cert_id,
                    len(pending),
                )
                return
            # All verified — clear the staging columns.
            cert.pending_ownership_tokens = None
            cert.awaiting_dns_started_at = None
            db.commit()

        acme = AcmeClient(ca.directory_url)
        acme.account_key = account_key

        try:
            if acct_url:
                acme.account_url = acct_url
                await acme.find_account()
            else:
                contact_email = acct_email or settings.ACME_CONTACT_EMAIL
                if not contact_email:
                    raise ValueError(
                        "No contact email address configured. "
                        "Set ACME_CONTACT_EMAIL in your .env or configure it on the Certificate Authority."
                    )
                account_url = await acme.register_account(
                    contact_email,
                    eab_kid=secret_store.unwrap_with_transit(ca.eab_kid) if ca.eab_kid else None,
                    eab_hmac_key=secret_store.unwrap_with_transit(ca.eab_hmac_key) if ca.eab_hmac_key else None,
                )
                if ca.group_id is None:
                    if not override:
                        override = _claim_group_account(db, ca.id, cert.group_id)
                    override.account_url = account_url
                else:
                    ca.account_url = account_url
                db.commit()

            dns_provider_instance = None
            if cert.dns_provider_id:
                dns_prov = (
                    db.query(DnsProvider)
                    .filter(DnsProvider.id == cert.dns_provider_id)
                    .first()
                )
                if dns_prov and dns_prov.credentials_encrypted:
                    raw = secret_store.read_provider_credentials(dns_prov.id)
                    if raw:
                        creds = json.loads(raw)
                        dns_provider_instance = get_dns_provider(
                            dns_prov.provider_type, creds
                        )

            domains = [cert.common_name]
            if cert.san_domains:
                san_list = json.loads(cert.san_domains)
                for d in san_list:
                    if d != cert.common_name:
                        domains.append(d)

            custom_oids = None
            if cert.custom_oids:
                custom_oids = json.loads(cert.custom_oids)

            # RFC ARI: when renewing an existing cert, include `replaces`
            # with the certID derived from the currently active leaf.
            replaces_cert_id = None
            if cert.certificate_pem:
                replaces_cert_id = build_ari_cert_id(cert.certificate_pem)

            key_pem, cert_pem, chain_pem = await acme.request_certificate(
                domains=domains,
                challenge_type=cert.challenge_type,
                dns_provider=dns_provider_instance,
                custom_oids=custom_oids,
                country=cert.country,
                state=cert.state,
                locality=cert.locality,
                organization=cert.organization,
                organizational_unit=cert.organizational_unit,
                key_algorithm=cert.key_algorithm,
                replaces=replaces_cert_id,
                private_key=reusable_private_key(cert),
            )

            issued_at, expires_at = parse_certificate_dates(cert_pem)

            # A renewal is any successful issuance against a cert that had a
            # previous issuance. This covers both manual renewals (via the API,
            # which sets modified_by_user_id) and scheduler-driven auto-renewals
            # (which do not).
            _was_renewal = cert.issued_at is not None

            cert.certificate_pem = cert_pem
            cert.private_key_pem_encrypted = secret_store.encrypt_private_key(key_pem)
            cert.chain_pem = chain_pem
            cert.issued_at = issued_at
            cert.expires_at = expires_at
            parsed_subject = parse_certificate_subject_fields(cert_pem)
            if parsed_subject is not None:
                cert.country = parsed_subject.get("country")
                cert.state = parsed_subject.get("state")
                cert.locality = parsed_subject.get("locality")
                cert.organization = parsed_subject.get("organization")
                cert.organizational_unit = parsed_subject.get("organizational_unit")
            else:
                cert.country = None
                cert.state = None
                cert.locality = None
                cert.organization = None
                cert.organizational_unit = None
            cert.status = "valid"
            cert.error_message = None
            if _was_renewal:
                cert.last_renewal_attempt = datetime.now(timezone.utc)

            # Populate ARI metadata immediately after issuance so API/UI can
            # show the window without waiting for the background sync tick.
            cert.ari_checked_at = datetime.now(timezone.utc)
            cert.ari_renewal_window_start = None
            cert.ari_renewal_window_end = None
            cert.ari_scheduled_renewal_at = None
            cert.ari_last_error = None
            if cert.auto_renew and cert.certificate_pem:
                try:
                    ari_window = fetch_ari_suggested_window_sync(
                        ca.directory_url,
                        cert.certificate_pem,
                    )
                    if ari_window is not None:
                        start_at, end_at = ari_window
                        cert.ari_renewal_window_start = start_at
                        cert.ari_renewal_window_end = end_at
                        window_seconds = int((end_at - start_at).total_seconds())
                        if window_seconds <= 0:
                            cert.ari_scheduled_renewal_at = start_at
                        else:
                            offset_seconds = random.SystemRandom().randint(0, window_seconds)
                            cert.ari_scheduled_renewal_at = start_at + timedelta(seconds=offset_seconds)
                    else:
                        cert.ari_last_error = "CA did not return an ARI suggestedWindow for this certificate yet."
                except Exception as exc:
                    cert.ari_last_error = f"Immediate ARI lookup failed ({exc.__class__.__name__}): {exc}"
                    logger.debug(
                        "Immediate ARI lookup failed for cert %s; scheduler will retry",
                        cert.id,
                        exc_info=True,
                    )
            db.commit()

            # Auto-deploy to all assigned agents
            _create_pending_deployments_acme(db, cert_id)

            # Determine who triggered this
            _user_id = cert.modified_by_user_id or cert.created_by_user_id
            _user = db.query(User).filter(User.id == _user_id).first() if _user_id else None
            _username = (_user.display_name or _user.username) if _user else ""
            from app.utils.time import format_now
            _now = format_now()
            _is_renewal = cert.modified_by_user_id is not None

            # In-app notification
            from app.services.notification_service import create_notification
            if _is_renewal:
                create_notification(
                    group_id=cert.group_id,
                    type="cert_renewed",
                    resource_type="certificate",
                    resource_id=cert.id,
                    title=f"Certificate renewed: {cert.common_name}",
                    message=f"Certificate {cert.common_name} was renewed by {_username or 'System (auto-renewal)'}.",
                    actor=_username or "System (auto-renewal)",
                    db=db,
                )
            else:
                create_notification(
                    group_id=cert.group_id,
                    type="cert_issued",
                    resource_type="certificate",
                    resource_id=cert.id,
                    title=f"Certificate issued: {cert.common_name}",
                    message=f"Certificate {cert.common_name} was issued by {_username or 'System'}.",
                    actor=_username or "System",
                    db=db,
                )

            # Email notification
            if _is_renewal:
                from app.services.email_service import notify_certificate_renewed
                _validity_days = (expires_at - issued_at).days if issued_at and expires_at else ""
                notify_certificate_renewed(
                    group_id=cert.group_id,
                    common_name=cert.common_name,
                    expires_at=expires_at.strftime("%Y-%m-%d") if expires_at else "Unknown",
                    renewed_by=_username,
                    renewed_at=_now,
                    validity_days=_validity_days,
                    resource_id=cert.id,
                )
            else:
                from app.services.email_service import notify_certificate_issued
                notify_certificate_issued(
                    group_id=cert.group_id,
                    common_name=cert.common_name,
                    expires_at=expires_at.strftime("%Y-%m-%d") if expires_at else "Unknown",
                    issued_by=_username,
                    issued_at=_now,
                    resource_id=cert.id,
                )

            logger.info(f"Certificate {cert_id} issued successfully for {domains}")

        finally:
            await acme.close()

    except Exception as e:
        logger.exception(f"Certificate request failed for cert {cert_id}")
        try:
            cert = db.query(Certificate).filter(Certificate.id == cert_id).first()
            if cert:
                cert.status = "error"
                cert.error_message = str(e)[:1000]
                cert.last_renewal_attempt = datetime.now(timezone.utc)
                db.commit()

                from app.services.email_service import notify_certificate_error
                notify_certificate_error(
                    group_id=cert.group_id,
                    common_name=cert.common_name,
                    error_message=str(e)[:200],
                )

                from app.services.notification_service import create_notification
                create_notification(
                    group_id=cert.group_id,
                    type="cert_error",
                    resource_type="certificate",
                    resource_id=cert.id,
                    title=f"Certificate error: {cert.common_name}",
                    message=f"Certificate request for {cert.common_name} failed: {str(e)[:200]}",
                    actor="System",
                    db=db,
                )
        except Exception:
            pass
    finally:
        db.close()


def trigger_certificate_request(cert_id: int):
    loop = asyncio.new_event_loop()

    def run():
        loop.run_until_complete(process_certificate_request(cert_id))
        loop.close()

    import threading

    thread = threading.Thread(target=run, daemon=True)
    thread.start()


def _create_pending_deployments_acme(db: Session, cert_id: int):
    """Replace old deployments and create new pending ones for all agents assigned to this ACME cert."""
    # Remove old deployments for this cert so renewals replace them
    db.query(CertificateDeployment).filter(
        CertificateDeployment.certificate_id == cert_id,
    ).delete()

    assignments = (
        db.query(AgentCertificate)
        .filter(
            AgentCertificate.certificate_id == cert_id,
            AgentCertificate.auto_deploy == True,  # noqa: E712
        )
        .all()
    )
    for ac in assignments:
        dep = CertificateDeployment(
            certificate_id=cert_id,
            target_id=ac.target_id,
            status="pending",
            deploy_format=ac.deploy_format,
        )
        db.add(dep)
    db.commit()


async def process_certificate_revoke(cert_id: int):
    db = SessionLocal()
    try:
        # Atomic status transition: only proceed if status is still 'revoking'
        rows = (
            db.query(Certificate)
            .filter(
                Certificate.id == cert_id,
                Certificate.status == "revoking",
            )
            .update({"status": "revoking"}, synchronize_session="fetch")
        )
        db.commit()
        if rows == 0:
            logger.info(f"Certificate {cert_id} revoke already handled by another instance")
            return

        cert = db.query(Certificate).filter(Certificate.id == cert_id).first()
        if not cert or not cert.certificate_pem:
            logger.error(f"Certificate {cert_id} not found or not issued")
            return

        ca = (
            db.query(CertificateAuthority)
            .filter(CertificateAuthority.id == cert.ca_id)
            .first()
        )
        if not ca:
            raise RuntimeError("Certificate Authority not found")

        if not ca.account_key_pem:
            raise RuntimeError("No ACME account key – cannot revoke")

        acct_pem = secret_store.read_acme_ca_account_key(ca.id)
        if not acct_pem:
            raise RuntimeError("No ACME account key in Vault – cannot revoke")
        account_key = load_private_key(acct_pem)

        acme = AcmeClient(ca.directory_url)
        acme.account_key = account_key

        try:
            if ca.account_url:
                acme.account_url = ca.account_url
                await acme.find_account()
            else:
                raise RuntimeError("No ACME account registered – cannot revoke")

            await acme.revoke_certificate(cert.certificate_pem)

            cert.status = "revoked"
            # A revoked certificate's key must never come back
            cert.reuse_key = False
            cert.error_message = None
            db.commit()

            from app.services.email_service import notify_certificate_revoked
            from app.services.notification_service import create_notification
            notify_certificate_revoked(
                group_id=cert.group_id,
                common_name=cert.common_name,
            )
            create_notification(
                group_id=cert.group_id,
                type="cert_revoked",
                resource_type="certificate",
                resource_id=cert.id,
                title=f"Certificate revoked: {cert.common_name}",
                message=f"Certificate {cert.common_name} has been revoked.",
                actor="system",
                db=db,
            )

            logger.info(f"Certificate {cert_id} revoked successfully")

        finally:
            await acme.close()

    except Exception as e:
        logger.exception(f"Certificate revoke failed for cert {cert_id}")
        try:
            cert = db.query(Certificate).filter(Certificate.id == cert_id).first()
            if cert:
                cert.status = "error"
                cert.error_message = f"Revoke failed: {str(e)[:500]}"
                db.commit()
        except Exception:
            pass
    finally:
        db.close()


def trigger_certificate_revoke(cert_id: int):
    loop = asyncio.new_event_loop()

    def run():
        loop.run_until_complete(process_certificate_revoke(cert_id))
        loop.close()

    import threading

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
