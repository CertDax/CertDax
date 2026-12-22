import logging
import random
from datetime import datetime, timedelta, timezone

import httpx
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal
from app.models.app_settings import AppSettings
from app.models.certificate import Certificate, CertificateAuthority
from app.models.deployment import DeploymentTarget
from app.models.selfsigned import SelfSignedCertificate
from app.services.acme_service import fetch_ari_suggested_window_sync
from app.services.vault import vault, VaultUnavailable
from app.utils.distributed_lock import try_acquire_lock, release_lock

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None

# Tracks the last version we already notified admins about, to avoid
# sending the same email on every scheduler tick.
_notified_version: str | None = None

# Maps operator_id → operator major version that was already notified about.
# Prevents sending a repeat email on every daily tick for the same outdated operator.
_notified_operator_versions: dict[int, int] = {}


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _ca_supports_ari(directory_url: str) -> bool:
    """Best-effort probe whether a CA advertises ACME ARI."""
    try:
        resp = httpx.get(directory_url, timeout=5.0)
        if resp.status_code != 200:
            return False
        data = resp.json()
        return bool(data.get("renewalInfo"))
    except Exception:
        return False


def check_renewals():
    if not try_acquire_lock("scheduler:check_renewals", ttl_seconds=600):
        logger.debug("check_renewals: skipped, another instance holds the lock")
        return
    try:
        _do_check_renewals()
    finally:
        release_lock("scheduler:check_renewals")


def check_ari_state_sync():
    if not try_acquire_lock("scheduler:check_ari_state_sync", ttl_seconds=300):
        logger.debug("check_ari_state_sync: skipped, another instance holds the lock")
        return
    try:
        _do_check_ari_state_sync()
    finally:
        release_lock("scheduler:check_ari_state_sync")


def _sync_ari_state(
    db,
    certs: list[Certificate],
    now: datetime,
) -> dict[int, tuple[datetime, datetime] | None]:
    """Refresh CA ARI support and cert ARI windows into persistent DB columns."""
    cas = db.query(CertificateAuthority).all()
    ca_by_id = {ca.id: ca for ca in cas}
    for ca in cas:
        ca.ari_supported = _ca_supports_ari(ca.directory_url)
        ca.ari_checked_at = now

    windows: dict[int, tuple[datetime, datetime] | None] = {}
    for cert in certs:
        ari_window = None
        scheduled_at = None
        ari_error = None
        ca = ca_by_id.get(cert.ca_id)

        if cert.certificate_pem and ca:
            try:
                ari_window = fetch_ari_suggested_window_sync(
                    ca.directory_url,
                    cert.certificate_pem,
                )
                if ari_window is not None:
                    start_at, end_at = ari_window
                    # Keep a stable planned instant within the active ARI window.
                    # Recompute only when there is no schedule yet or the old
                    # one is outside the current CA-provided window.
                    scheduled_candidate = _ensure_utc(cert.ari_scheduled_renewal_at)
                    if (
                        scheduled_candidate is not None
                        and start_at <= scheduled_candidate <= end_at
                    ):
                        scheduled_at = scheduled_candidate
                    else:
                        window_seconds = int((end_at - start_at).total_seconds())
                        if window_seconds <= 0:
                            scheduled_at = start_at
                        else:
                            offset_seconds = random.SystemRandom().randint(0, window_seconds)
                            scheduled_at = start_at + timedelta(seconds=offset_seconds)
                else:
                    ari_error = "CA did not return an ARI suggestedWindow for this certificate yet."
            except Exception as exc:
                ari_error = f"ARI lookup failed ({exc.__class__.__name__}): {exc}"
                logger.debug(
                    "ARI lookup failed for cert %s; keeping fallback logic",
                    cert.id,
                    exc_info=True,
                )
        if cert.certificate_pem and ca and not ca.ari_supported and ari_window is None and ari_error is None:
            ari_error = "CA does not currently advertise ARI support."

        start_at = ari_window[0] if ari_window else None
        end_at = ari_window[1] if ari_window else None
        # Keep user-facing modified timestamps stable: ARI metadata refresh
        # must not mark certificates as manually/system-modified.
        db.execute(
            text(
                """
                UPDATE certificates
                SET ari_checked_at = :checked_at,
                    ari_renewal_window_start = :start_at,
                    ari_renewal_window_end = :end_at,
                    ari_scheduled_renewal_at = :scheduled_at,
                    ari_last_error = :ari_last_error,
                    updated_at = :prev_updated_at
                WHERE id = :cert_id
                """
            ),
            {
                "checked_at": now,
                "start_at": start_at,
                "end_at": end_at,
                "scheduled_at": scheduled_at,
                "ari_last_error": ari_error,
                "prev_updated_at": cert.updated_at,
                "cert_id": cert.id,
            },
        )

        windows[cert.id] = ari_window

    db.commit()
    return windows


def _do_check_ari_state_sync():
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        certs = (
            db.query(Certificate)
            .filter(
                Certificate.auto_renew.is_(True),
                Certificate.status == "valid",
                Certificate.expires_at.isnot(None),
            )
            .all()
        )
        _sync_ari_state(db, certs, now)
    except Exception:
        logger.exception("ARI state sync failed")
    finally:
        db.close()


def _do_check_renewals():
    db = SessionLocal()
    try:
        _app_settings = db.query(AppSettings).first()
        global_threshold = (
            _app_settings.renewal_threshold_days if _app_settings else None
        ) or settings.RENEWAL_THRESHOLD_DAYS
        now = datetime.now(timezone.utc)

        # Fetch all auto-renew certs that are valid and have an expiry date
        certs = (
            db.query(Certificate)
            .filter(
                Certificate.auto_renew.is_(True),
                Certificate.status == "valid",
                Certificate.expires_at.isnot(None),
            )
            .all()
        )

        ari_windows = _sync_ari_state(db, certs, now)

        for cert in certs:
            # Prefer CA-provided ARI suggested window when available.
            # Fallback to local threshold logic for non-ARI CAs.
            db.refresh(cert)
            ari_window = ari_windows.get(cert.id)

            if ari_window is not None:
                ari_start, ari_end = ari_window
                scheduled_at = _ensure_utc(cert.ari_scheduled_renewal_at) or ari_start
                if now < scheduled_at:
                    continue
                logger.info(
                    "Certificate %s (%s) reached ARI schedule %s within window %s-%s, triggering renewal",
                    cert.id,
                    cert.common_name,
                    scheduled_at,
                    ari_start,
                    ari_end,
                )
                from app.services.certificate_service import trigger_certificate_request

                cert.status = "renewing"
                db.commit()
                trigger_certificate_request(cert.id)
                continue

            threshold_days = cert.renewal_threshold_days if cert.renewal_threshold_days is not None else global_threshold
            threshold_dt = now + timedelta(days=threshold_days)
            if cert.expires_at <= threshold_dt:
                logger.info(
                    f"Certificate {cert.id} ({cert.common_name}) expiring at "
                    f"{cert.expires_at}, threshold {threshold_days}d, triggering renewal"
                )
                from app.services.certificate_service import trigger_certificate_request

                cert.status = "renewing"
                db.commit()
                trigger_certificate_request(cert.id)

    except Exception:
        logger.exception("Renewal check failed")
    finally:
        db.close()


def check_expired():
    if not try_acquire_lock("scheduler:check_expired", ttl_seconds=300):
        logger.debug("check_expired: skipped, another instance holds the lock")
        return
    try:
        _do_check_expired()
    finally:
        release_lock("scheduler:check_expired")


def _do_check_expired():
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)

        # ACME certificates
        expired = (
            db.query(Certificate)
            .filter(
                Certificate.status == "valid",
                Certificate.expires_at <= now,
            )
            .all()
        )
        for cert in expired:
            cert.status = "expired"
            logger.warning(f"Certificate {cert.id} ({cert.common_name}) has expired")

            from app.services.email_service import notify_certificate_expired
            notify_certificate_expired(
                group_id=cert.group_id,
                common_name=cert.common_name,
                resource_id=cert.id,
            )

            from app.services.notification_service import create_notification
            create_notification(
                group_id=cert.group_id,
                type="cert_expired",
                resource_type="certificate",
                resource_id=cert.id,
                title=f"Certificate expired: {cert.common_name}",
                message=f"Certificate {cert.common_name} has expired.",
                actor="System",
                db=db,
            )

        # Self-signed certificates
        expired_ss = (
            db.query(SelfSignedCertificate)
            .filter(
                SelfSignedCertificate.expires_at <= now,
                SelfSignedCertificate.expires_at.isnot(None),
            )
            .all()
        )
        for cert in expired_ss:
            logger.warning(f"Self-signed certificate {cert.id} ({cert.common_name}) has expired")

            from app.services.email_service import notify_selfsigned_expired
            notify_selfsigned_expired(
                group_id=cert.group_id,
                common_name=cert.common_name,
                resource_id=cert.id,
            )

            from app.services.notification_service import create_notification
            create_notification(
                group_id=cert.group_id,
                type="cert_expired",
                resource_type="selfsigned",
                resource_id=cert.id,
                title=f"Self-signed expired: {cert.common_name}",
                message=f"Self-signed certificate {cert.common_name} has expired.",
                actor="System",
                db=db,
            )

        db.commit()
    except Exception:
        logger.exception("Expired check failed")
    finally:
        db.close()


def check_selfsigned_renewals():
    if not try_acquire_lock("scheduler:check_selfsigned_renewals", ttl_seconds=600):
        logger.debug("check_selfsigned_renewals: skipped, another instance holds the lock")
        return
    try:
        _do_check_selfsigned_renewals()
    finally:
        release_lock("scheduler:check_selfsigned_renewals")


def _do_check_selfsigned_renewals():
    db = SessionLocal()
    try:
        _app_settings = db.query(AppSettings).first()
        global_threshold = (
            _app_settings.renewal_threshold_days if _app_settings else None
        ) or settings.RENEWAL_THRESHOLD_DAYS
        now = datetime.now(timezone.utc)

        certs = (
            db.query(SelfSignedCertificate)
            .filter(
                SelfSignedCertificate.auto_renew.is_(True),
                SelfSignedCertificate.expires_at.isnot(None),
            )
            .all()
        )

        for cert in certs:
            # An imported CA keeps its key: renewing it here would break trust everywhere
            if cert.is_ca and getattr(cert, "imported", False):
                continue
            threshold_days = cert.renewal_threshold_days if cert.renewal_threshold_days is not None else global_threshold
            threshold_dt = now + timedelta(days=threshold_days)
            if cert.expires_at <= threshold_dt:
                logger.info(
                    f"Self-signed certificate {cert.id} ({cert.common_name}) expiring at "
                    f"{cert.expires_at}, threshold {threshold_days}d, triggering renewal"
                )
                _auto_renew_selfsigned(db, cert)

    except Exception:
        logger.exception("Self-signed renewal check failed")
    finally:
        db.close()


def _auto_renew_selfsigned(db, cert):
    """Automatically renew a self-signed certificate."""
    import json
    from app.schemas.certificate import OidEntry
    from app.schemas.selfsigned import SelfSignedRequest
    from app.services import secret_store

    try:
        san_list = json.loads(cert.san_domains) if cert.san_domains else None
        oid_list = [OidEntry(**o) for o in json.loads(cert.custom_oids)] if cert.custom_oids else None

        # Import locally to avoid circular imports
        from app.api.selfsigned import _generate_self_signed, _generate_ca_signed, _create_pending_deployments_self_signed

        req = SelfSignedRequest(
            common_name=cert.common_name,
            san_domains=san_list,
            organization=cert.organization,
            organizational_unit=cert.organizational_unit,
            country=cert.country,
            state=cert.state,
            locality=cert.locality,
            key_type=cert.key_type,
            key_size=cert.key_size,
            validity_days=cert.validity_days,
            is_ca=cert.is_ca,
            custom_oids=oid_list,
        )

        # If originally signed by a CA, re-sign with the same CA
        if cert.signed_by_ca_id:
            ca_record = db.query(SelfSignedCertificate).filter(
                SelfSignedCertificate.id == cert.signed_by_ca_id,
                SelfSignedCertificate.is_ca == True,  # noqa: E712
            ).first()
            if ca_record and ca_record.certificate_pem and ca_record.private_key_pem_encrypted:
                ca_key_pem = secret_store.decrypt_private_key(ca_record.private_key_pem_encrypted)
                cert_pem, key_pem = _generate_ca_signed(req, ca_record.certificate_pem, ca_key_pem)
            else:
                logger.warning("CA %d no longer available for cert %d, skipping", cert.signed_by_ca_id, cert.id)
                return
        else:
            cert_pem, key_pem = _generate_self_signed(req)

        now = datetime.now(timezone.utc)
        cert.certificate_pem = cert_pem
        cert.private_key_pem_encrypted = secret_store.encrypt_private_key(key_pem)
        cert.issued_at = now
        cert.expires_at = now + timedelta(days=cert.validity_days)
        cert.updated_at = now
        cert.last_renewal_attempt = now
        db.commit()
        db.refresh(cert)

        _create_pending_deployments_self_signed(db, cert.id)

        from app.services.email_service import notify_selfsigned_renewed
        from app.utils.time import format_now
        notify_selfsigned_renewed(
            group_id=cert.group_id,
            common_name=cert.common_name,
            renewed_by="System (auto-renewal)",
            renewed_at=format_now(),
            validity_days=cert.validity_days,
            resource_id=cert.id,
        )

        from app.services.notification_service import create_notification
        create_notification(
            group_id=cert.group_id,
            type="cert_renewed",
            resource_type="selfsigned",
            resource_id=cert.id,
            title=f"Self-signed renewed: {cert.common_name}",
            message=f"Self-signed certificate {cert.common_name} was automatically renewed.",
            actor="System (auto-renewal)",
            db=db,
        )

        logger.info(f"Self-signed certificate {cert.id} ({cert.common_name}) renewed successfully")
    except Exception:
        logger.exception(f"Failed to auto-renew self-signed certificate {cert.id} ({cert.common_name})")


def check_version_and_notify():
    """Check for a new CertDax release and email admins if one is found."""
    global _notified_version
    if not settings.UPDATE_CHECK_URL:
        return
    if not try_acquire_lock("scheduler:check_version", ttl_seconds=3600):
        return
    try:
        from app.main import app as _app
        current = _app.version

        with httpx.Client(timeout=10.0) as client:
            resp = client.get(settings.UPDATE_CHECK_URL)
            resp.raise_for_status()
            data = resp.json()

        if not data:
            return

        latest_tag = data[0].get("tag_name", current)
        release_url = data[0].get("html_url", "")
        latest = latest_tag.lstrip("v")

        def _parse(v: str):
            return tuple(int(x) for x in v.lstrip("v").split(".") if x.isdigit())

        if _parse(latest) <= _parse(current):
            return

        # Only notify once per discovered version
        if _notified_version == latest:
            return
        _notified_version = latest

        logger.info(f"New CertDax version available: {latest} (current: {current})")

        from app.services.email_service import notify_new_version_available
        notify_new_version_available(
            current_version=current,
            latest_version=latest,
            release_url=release_url,
        )
    except Exception:
        logger.exception("Version check failed")
    finally:
        release_lock("scheduler:check_version")


def check_operator_versions():
    """Check all registered K8s operators and remind group members if they are a major version behind."""
    if not try_acquire_lock("scheduler:check_operator_versions", ttl_seconds=3600):
        logger.debug("check_operator_versions: skipped, another instance holds the lock")
        return
    try:
        _do_check_operator_versions()
    finally:
        release_lock("scheduler:check_operator_versions")


def _do_check_operator_versions():
    global _notified_operator_versions
    from app.main import app as _app
    from app.models.k8s_operator import K8sOperator

    def _major(v: str) -> int | None:
        try:
            return int(v.lstrip("v").split(".")[0])
        except (ValueError, IndexError):
            return None

    current_major = _major(_app.version)
    if current_major is None:
        return

    db = SessionLocal()
    try:
        operators = db.query(K8sOperator).filter(K8sOperator.operator_version.isnot(None)).all()
        for op in operators:
            op_major = _major(op.operator_version or "")
            if op_major is None:
                continue

            if current_major <= op_major:
                # Operator is up to date — clear any stored reminder state
                _notified_operator_versions.pop(op.id, None)
                continue

            # Operator is at least one major version behind
            if _notified_operator_versions.get(op.id) == op_major:
                continue  # Already sent a reminder for this operator version

            _notified_operator_versions[op.id] = op_major
            logger.info(
                f"Operator '{op.name}' (id={op.id}) is on major v{op_major}, "
                f"current CertDax is v{current_major} — sending reminder to group {op.group_id}"
            )

            from app.services.email_service import notify_operator_outdated
            notify_operator_outdated(
                group_id=op.group_id,
                operator_name=op.name,
                operator_version=op.operator_version,
                current_version=_app.version,
            )
    except Exception:
        logger.exception("Operator version check failed")
    finally:
        db.close()


def recover_acme_certificates():
    if not try_acquire_lock("scheduler:recover_acme_certificates", ttl_seconds=300):
        return
    try:
        _do_recover_acme_certificates()
    except Exception:
        logger.exception("recover_acme_certificates failed")
    finally:
        release_lock("scheduler:recover_acme_certificates")


def _do_recover_acme_certificates(now: datetime | None = None, _trigger=None) -> dict:
    """Unstick ACME certificates.

    - "processing" for longer than ACME_STALE_PROCESSING_MINUTES: the issuance
      was interrupted (e.g. backend restart; it runs in a thread). Marked as
      error so it can be renewed again, and retried right away when auto-renew
      is on.
    - "pending"/"renewing" that never started (restart between queueing and
      the worker thread) are started again.
    - "error" with auto-renew: retried every ACME_ERROR_RETRY_HOURS, so a
      temporary DNS/CA failure does not leave the certificate to expire.
    Returns the ids per action (for tests and logging).
    """
    if _trigger is None:
        from app.services.certificate_service import trigger_certificate_request as _trigger
    now = now or datetime.now(timezone.utc)
    stale_cutoff = now - timedelta(minutes=settings.ACME_STALE_PROCESSING_MINUTES)
    retry_cutoff = now - timedelta(hours=settings.ACME_ERROR_RETRY_HOURS)
    done = {"interrupted": [], "restarted": [], "retried": []}
    db = SessionLocal()
    try:
        for cert in (
            db.query(Certificate)
            .filter(Certificate.status.in_(["processing", "pending", "renewing"]))
            .all()
        ):
            changed = _ensure_utc(cert.updated_at) or _ensure_utc(cert.created_at)
            if changed is None or changed > stale_cutoff:
                continue
            if cert.status == "processing":
                cert.status = "error"
                cert.error_message = (
                    "Issuance was interrupted (CertDax restarted while requesting); "
                    "it will be requested again"
                    if cert.auto_renew else
                    "Issuance was interrupted (CertDax restarted while requesting); press Renew to try again"
                )
                # Retry at once rather than after the error back-off.
                cert.last_renewal_attempt = None
                db.commit()
                done["interrupted"].append(cert.id)
                logger.warning("Certificate %s (%s): issuance interrupted, released", cert.id, cert.common_name)
            else:
                # Touch it so a slow start is not restarted twice in a row.
                cert.updated_at = now
                db.commit()
                done["restarted"].append(cert.id)
                logger.warning("Certificate %s (%s): %s but never started, starting again", cert.id, cert.common_name, cert.status)
                _trigger(cert.id)

        for cert in (
            db.query(Certificate)
            .filter(Certificate.status == "error", Certificate.auto_renew.is_(True))
            .all()
        ):
            last = _ensure_utc(cert.last_renewal_attempt)
            if last is not None and last > retry_cutoff:
                continue
            cert.status = "renewing"
            db.commit()
            done["retried"].append(cert.id)
            logger.info("Certificate %s (%s): retrying failed ACME request", cert.id, cert.common_name)
            _trigger(cert.id)
    finally:
        db.close()
    return done


def cleanup_stuck_uninstalls():
    """Remove agent records that are stuck on pending_uninstall.

    The graceful delete flow only sets pending_uninstall=True; the actual DB
    record is removed when the agent calls POST /api/agent/uninstalled. If
    the agent never acks (transient network failure during ack, agent host
    powered off mid-uninstall, very old agent build, etc.), the record would
    otherwise stay forever. This sweep deletes such records once they are
    clearly offline.
    """
    if not try_acquire_lock("scheduler:cleanup_stuck_uninstalls", ttl_seconds=300):
        return
    try:
        db = SessionLocal()
        try:
            # 5 minutes of being offline while pending_uninstall is set is
            # plenty: a healthy agent acks within seconds, and offline
            # threshold is 2 minutes.
            cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
            stuck = (
                db.query(DeploymentTarget)
                .filter(DeploymentTarget.pending_uninstall.is_(True))
                .all()
            )
            removed = 0
            for target in stuck:
                last = target.last_seen
                if last is None:
                    # Never reported in; safe to drop.
                    db.delete(target)
                    removed += 1
                    continue
                if last.tzinfo is None:
                    last = last.replace(tzinfo=timezone.utc)
                if last < cutoff:
                    logger.info(
                        "Cleaning up stuck pending_uninstall agent id=%s name=%s last_seen=%s",
                        target.id, target.name, last.isoformat(),
                    )
                    db.delete(target)
                    removed += 1
            if removed:
                db.commit()
                logger.info("cleanup_stuck_uninstalls: removed %d stale agent record(s)", removed)
        finally:
            db.close()
    except Exception:
        logger.exception("cleanup_stuck_uninstalls failed")
    finally:
        release_lock("scheduler:cleanup_stuck_uninstalls")


def generate_monthly_report_job():
    """Generate the previous month's report on the 1st of every month and
    email it (with PDF attachment) to all admin users."""
    if not try_acquire_lock("scheduler:monthly_report", ttl_seconds=900):
        logger.debug("monthly_report: skipped, another instance holds the lock")
        return
    try:
        from app.services import email_service, report_service

        year, month = report_service.previous_month()
        db = SessionLocal()
        try:
            rec = report_service.generate_and_store(
                db,
                year=year,
                month=month,
                generated_by_user_id=None,
                overwrite=True,
            )
            email_service.send_monthly_report_email(
                pdf_bytes=rec.pdf_blob,
                year=year,
                month=month,
                summary=rec.summary,
            )
            logger.info("Monthly report generated and emailed for %d-%02d", year, month)
        finally:
            db.close()
    except Exception:
        logger.exception("generate_monthly_report_job failed")
    finally:
        release_lock("scheduler:monthly_report")


def _renew_vault_token() -> None:
    """Keep the backend's Vault token fresh. Runs every minute."""
    try:
        vault.maybe_renew()
    except VaultUnavailable:
        logger.warning("Vault unavailable during renewal tick")
    except Exception:
        logger.exception("Unexpected error during Vault token renewal")


def _refresh_acme_dns_resolver() -> None:
    """Periodic safety-net for the ACME ``dns_resolver`` IP.

    The user-triggered ``create_eab()`` path already calls
    :func:`internal_acme_service.ensure_dns_resolver_fresh` so any
    operator about to run lego gets a current IP without waiting on
    a tick. This job covers the residual case where neither a pod
    restart nor an EAB mint happens for a long time but the
    resolver Service was recreated underneath us.
    """
    try:
        from app.services import internal_acme_service
        internal_acme_service.ensure_dns_resolver_fresh()
    except Exception:
        logger.exception("ACME dns_resolver refresh tick failed")


def check_domain_ownership_pending() -> None:
    """Poll public DNS for every certificate stuck on
    ``awaiting_dns_ownership``. Resumes the ACME flow as soon as the
    operator's TXT records show up; fails the cert after the
    ownership-service timeout (default 1 hour).
    """
    if not try_acquire_lock(
        "scheduler:check_domain_ownership", ttl_seconds=120
    ):
        logger.debug(
            "check_domain_ownership: another instance holds the lock"
        )
        return
    try:
        _do_check_domain_ownership()
    finally:
        release_lock("scheduler:check_domain_ownership")


def _do_check_domain_ownership() -> None:
    import asyncio
    import json as _json

    from app.services import domain_ownership
    from app.services.certificate_service import process_certificate_request

    db = SessionLocal()
    try:
        rows = (
            db.query(Certificate)
            .filter(Certificate.status == "awaiting_dns_ownership")
            .all()
        )
        if not rows:
            return
        for cert in rows:
            if domain_ownership.has_timed_out(cert.awaiting_dns_started_at):
                cert.status = "failed"
                cert.error_message = (
                    "Timed out waiting for CertDax domain-ownership TXT "
                    f"record (>{domain_ownership.TIMEOUT_MINUTES}m)"
                )
                db.commit()
                logger.warning(
                    "Certificate %s failed: ownership TXT not found within %dm",
                    cert.id,
                    domain_ownership.TIMEOUT_MINUTES,
                )
                continue

            domains = [cert.common_name]
            if cert.san_domains:
                try:
                    for d in _json.loads(cert.san_domains):
                        if d != cert.common_name:
                            domains.append(d)
                except Exception:
                    pass

            pending = domain_ownership.verify_pending(
                db, domains, cert.group_id
            )
            if pending:
                cert.pending_ownership_tokens = _json.dumps(pending)
                db.commit()
                continue

            # All FQDNs verified — clear staging and kick ACME.
            cert.pending_ownership_tokens = None
            cert.awaiting_dns_started_at = None
            cert.status = "pending"
            cert.error_message = None
            db.commit()
            logger.info(
                "Certificate %s ownership verified — resuming ACME flow",
                cert.id,
            )
            try:
                asyncio.run(process_certificate_request(cert.id))
            except Exception:
                logger.exception(
                    "Resuming certificate %s after ownership verification failed",
                    cert.id,
                )
    finally:
        db.close()


def start_scheduler():
    global _scheduler
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        check_renewals,
        "interval",
        hours=settings.RENEWAL_CHECK_HOURS,
        next_run_time=datetime.now(timezone.utc) + timedelta(seconds=15),
        id="check_renewals",
    )
    _scheduler.add_job(
        check_ari_state_sync,
        "interval",
        minutes=settings.ARI_SYNC_MINUTES,
        next_run_time=datetime.now(timezone.utc) + timedelta(seconds=30),
        id="check_ari_state_sync",
    )
    _scheduler.add_job(
        check_selfsigned_renewals,
        "interval",
        hours=settings.RENEWAL_CHECK_HOURS,
        id="check_selfsigned_renewals",
    )
    _scheduler.add_job(
        check_expired,
        "interval",
        hours=1,
        id="check_expired",
    )
    _scheduler.add_job(
        check_version_and_notify,
        "interval",
        hours=24,
        id="check_version",
    )
    _scheduler.add_job(
        check_operator_versions,
        "interval",
        hours=24,
        id="check_operator_versions",
    )
    _scheduler.add_job(
        recover_acme_certificates,
        "interval",
        minutes=15,
        next_run_time=datetime.now(timezone.utc) + timedelta(minutes=2),
        id="recover_acme_certificates",
    )
    _scheduler.add_job(
        cleanup_stuck_uninstalls,
        "interval",
        minutes=2,
        id="cleanup_stuck_uninstalls",
    )
    _scheduler.add_job(
        generate_monthly_report_job,
        "cron",
        day=1,
        hour=2,
        minute=0,
        id="generate_monthly_report",
    )
    _scheduler.add_job(
        _renew_vault_token,
        "interval",
        minutes=1,
        id="renew_vault_token",
    )
    from app.services.openbao_audit import tick as openbao_audit_tick, cleanup_old_events
    _scheduler.add_job(
        openbao_audit_tick,
        "interval",
        seconds=settings.OPENBAO_AUDIT_POLL_SECONDS,
        id="openbao_audit_tail",
        next_run_time=datetime.now(timezone.utc) + timedelta(seconds=15),
    )
    _scheduler.add_job(
        cleanup_old_events,
        "cron",
        hour=3,
        minute=15,
        id="openbao_audit_cleanup",
    )
    _scheduler.add_job(
        _refresh_acme_dns_resolver,
        "interval",
        minutes=10,
        id="refresh_acme_dns_resolver",
        next_run_time=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    _scheduler.add_job(
        check_domain_ownership_pending,
        "interval",
        seconds=30,
        id="check_domain_ownership_pending",
        next_run_time=datetime.now(timezone.utc) + timedelta(seconds=15),
    )
    _scheduler.start()
    logger.info("Scheduler started")


def stop_scheduler():
    global _scheduler
    if _scheduler:
        _scheduler.shutdown()
        logger.info("Scheduler stopped")
