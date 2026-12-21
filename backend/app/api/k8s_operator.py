"""Kubernetes operator-facing API endpoints.

The operator sends heartbeats here so the dashboard can show live status.
Authentication, in order of preference:
  1. mTLS client certificate issued by ``pki_internal/issue/operator``
     (RFC 0001 §6.3). The CN is ``<operator_id>.operators.certdax.internal``
     and is forwarded by nginx in ``X-SSL-Client-S-DN``.
  2. Legacy ``Authorization: Bearer k8s_…`` token, kept as a transition
     fallback so existing helm installs do not break on upgrade.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import operator_id_from_mtls
from app.database import get_db
from app.models.k8s_operator import K8sOperator
from app.models.k8s_deployment import K8sDeployment
from app.utils.crypto import hash_token
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

router = APIRouter()
# Bearer is now optional — mTLS is the primary path. ``auto_error=False``
# lets a request without an Authorization header fall through to the
# mTLS check below.
security = HTTPBearer(auto_error=False)


class K8sHeartbeat(BaseModel):
    namespace: str | None = None
    deployment_name: str | None = None
    cluster_name: str | None = None
    operator_version: str | None = None
    kubernetes_version: str | None = None
    pod_name: str | None = None
    pod_ip: str | None = None
    node_name: str | None = None
    cluster_external_ip: str | None = None
    cpu_usage: str | None = None
    memory_usage: str | None = None
    memory_limit: str | None = None
    managed_certificates: int = 0
    ready_certificates: int = 0
    pending_certificates: int = 0
    failed_certificates: int = 0
    last_error: str | None = None
    recent_logs: list[str] | None = None
    certificates: list[dict] | None = None
    available_namespaces: list[str] | None = None


def get_k8s_operator(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
) -> K8sOperator:
    # Prefer mTLS identity (RFC 0001 §6.3): the frontend nginx verifies
    # the client cert against the internal CA and forwards the CN in
    # ``X-SSL-Client-S-DN``. We re-derive the operator id from the CN
    # rather than trusting any client-supplied header verbatim.
    op_id = operator_id_from_mtls(request)
    if op_id is not None:
        operator = (
            db.query(K8sOperator)
            .filter(K8sOperator.id == op_id)
            .first()
        )
        if operator is not None:
            return operator
        raise HTTPException(status_code=401, detail="Unknown operator certificate")

    # Legacy bearer-token fallback. Removed once all installs have
    # rolled to a Vault-issued cert.
    if credentials is None:
        raise HTTPException(status_code=401, detail="Operator authentication required")
    token_hash = hash_token(credentials.credentials)
    operator = (
        db.query(K8sOperator)
        .filter(K8sOperator.operator_token_hash == token_hash)
        .first()
    )
    if operator is None:
        raise HTTPException(status_code=401, detail="Invalid operator token")
    return operator


@router.post("/heartbeat", summary="K8s operator heartbeat")
def heartbeat(
    data: K8sHeartbeat,
    request: Request,
    db: Session = Depends(get_db),
    operator: K8sOperator = Depends(get_k8s_operator),
):
    operator.namespace = data.namespace
    operator.deployment_name = data.deployment_name
    operator.cluster_name = data.cluster_name
    operator.operator_version = data.operator_version
    operator.kubernetes_version = data.kubernetes_version
    operator.pod_name = data.pod_name
    operator.pod_ip = data.pod_ip
    operator.node_name = data.node_name
    if data.cluster_external_ip:
        operator.cluster_external_ip = data.cluster_external_ip
    if data.cpu_usage:
        operator.cpu_usage = data.cpu_usage
    operator.memory_usage = data.memory_usage
    operator.memory_limit = data.memory_limit
    operator.managed_certificates = data.managed_certificates
    operator.ready_certificates = data.ready_certificates
    operator.pending_certificates = data.pending_certificates
    operator.failed_certificates = data.failed_certificates
    operator.last_error = data.last_error
    if data.recent_logs is not None:
        import json
        operator.recent_logs = json.dumps(data.recent_logs[-200:])
    import json as _json
    certs = data.certificates if data.certificates is not None else []

    # --- Detect ready/failed transitions to send deployment notifications ---
    # Compares previous per-cert state (stored in managed_certs_json) with the
    # current heartbeat payload. We only fire an email when a cert flips state,
    # never on the first observation, to avoid spam on operator restart/resync.
    try:
        prev_raw = operator.managed_certs_json
        prev_map: dict[tuple, dict] = {}
        if prev_raw:
            prev_list = _json.loads(prev_raw)
            if isinstance(prev_list, list):
                for c in prev_list:
                    if not isinstance(c, dict):
                        continue
                    key = (c.get("certificate_id"), c.get("type"), c.get("namespace"))
                    prev_map[key] = c

        transitions: list[tuple[str, dict]] = []  # ("succeeded"|"failed", cert_dict)
        for c in certs:
            if not isinstance(c, dict):
                continue
            key = (c.get("certificate_id"), c.get("type"), c.get("namespace"))
            prev = prev_map.get(key)
            new_ready = bool(c.get("ready"))
            new_msg = (c.get("message") or "").strip()

            if prev is None:
                # First time we ever see this cert on this operator. If the
                # operator delivered it as already-ready in the same heartbeat
                # the CR appeared (fast provisioning path), still emit the
                # success email — otherwise this transition is invisible.
                # We stay silent on first observation when it is not yet ready;
                # the success email will fire once we observe not-ready→ready.
                if new_ready:
                    transitions.append(("succeeded", c))
                continue
            prev_ready = bool(prev.get("ready"))
            prev_msg = (prev.get("message") or "").strip()

            if not prev_ready and new_ready:
                transitions.append(("succeeded", c))
            elif prev_ready and not new_ready:
                transitions.append(("failed", c))
            elif (
                not prev_ready
                and not new_ready
                and new_msg
                and new_msg != prev_msg
            ):
                # Same not-ready state, but a new error message surfaced.
                transitions.append(("failed", c))

        if transitions:
            from app.services import email_service
            from app.models.certificate import Certificate
            from app.models.selfsigned import SelfSignedCertificate
            from app.utils.time import format_now

            now_str = format_now()
            for kind, c in transitions:
                cert_id = c.get("certificate_id")
                cert_type = c.get("type") or "selfsigned"
                common_name = c.get("common_name") or ""
                cert_obj = None
                if cert_id:
                    if cert_type == "acme":
                        cert_obj = (
                            db.query(Certificate).filter(Certificate.id == cert_id).first()
                        )
                    else:
                        cert_obj = (
                            db.query(SelfSignedCertificate)
                            .filter(SelfSignedCertificate.id == cert_id)
                            .first()
                        )
                if not common_name and cert_obj is not None:
                    common_name = cert_obj.common_name or "unknown"
                group_id = (
                    getattr(cert_obj, "group_id", None)
                    if cert_obj is not None
                    else operator.group_id
                )
                target_label = f"{operator.name} ({c.get('namespace') or 'default'})"
                if kind == "succeeded":
                    email_service.notify_deployment_succeeded(
                        group_id=group_id,
                        common_name=common_name or "unknown",
                        target_name=target_label,
                        target_type="K8s Operator",
                        deployed_at=now_str,
                    )
                else:
                    email_service.notify_deployment_failed(
                        group_id=group_id,
                        common_name=common_name or "unknown",
                        target_name=target_label,
                        target_type="K8s Operator",
                        error_message=(c.get("message") or "(no message reported)"),
                        failed_at=now_str,
                    )
    except Exception:
        # Notifications must never break the heartbeat path.
        import logging

        logging.getLogger(__name__).exception(
            "Failed to send k8s operator deployment notification"
        )

    operator.managed_certs_json = _json.dumps(certs)

    if data.available_namespaces is not None:
        operator.available_namespaces_json = _json.dumps(data.available_namespaces)

    # Auto-clear completed CR deletions: if a pending deletion's cert ID
    # is no longer reported in managed certs, it was processed.
    if operator.pending_cr_deletions:
        import json as _json2
        pending = _json2.loads(operator.pending_cr_deletions)
        if pending and data.certificates is not None:
            reported_ids = {(c.get("certificate_id"), c.get("type")) for c in data.certificates}
            remaining = [p for p in pending if (p["certificate_id"], p["certificate_type"]) in reported_ids]
            operator.pending_cr_deletions = _json2.dumps(remaining) if remaining else None
    operator.status = "online"
    operator.last_seen = datetime.now(timezone.utc)
    db.commit()

    # Return desired certificate deployments so the operator can reconcile CRs
    deployments = (
        db.query(K8sDeployment)
        .filter(K8sDeployment.operator_id == operator.id)
        .all()
    )
    desired = [
        {
            "id": d.id,
            "certificate_id": d.certificate_id,
            "type": d.certificate_type,
            "secret_name": d.secret_name,
            "namespace": d.namespace,
            "sync_interval": d.sync_interval,
            "include_ca": d.include_ca,
        }
        for d in deployments
    ]

    # Include pending CR deletions (remap to match Go struct: certificate_id + type)
    # Filter out any pending deletions that conflict with active deployments
    # to prevent create/delete loops.
    import json as _json3
    raw_pending = _json3.loads(operator.pending_cr_deletions) if operator.pending_cr_deletions else []
    desired_keys = {(d.certificate_id, d.certificate_type) for d in deployments}
    filtered_pending = [p for p in raw_pending if (p["certificate_id"], p["certificate_type"]) not in desired_keys]
    if len(filtered_pending) != len(raw_pending):
        operator.pending_cr_deletions = _json3.dumps(filtered_pending) if filtered_pending else None
        db.commit()
    delete_certs = [
        {"certificate_id": p["certificate_id"], "type": p["certificate_type"]}
        for p in filtered_pending
    ]
    return {"status": "ok", "desired_certificates": desired, "delete_certificates": delete_certs, "pending_uninstall": bool(operator.pending_uninstall)}


def get_k8s_operator_mtls(
    request: Request,
    db: Session = Depends(get_db),
) -> K8sOperator:
    """Resolve the operator from its verified mTLS client cert only.

    No bearer fallback: minting new Vault credentials must require proof
    that the caller already holds a valid operator certificate.
    """
    op_id = operator_id_from_mtls(request)
    if op_id is None:
        raise HTTPException(status_code=401, detail="mTLS client certificate required")
    operator = db.query(K8sOperator).filter(K8sOperator.id == op_id).first()
    if operator is None:
        raise HTTPException(status_code=401, detail="Unknown operator certificate")
    return operator


@router.post("/recover-token", summary="K8s operator Vault token recovery (mTLS only)")
def operator_recover_token(
    db: Session = Depends(get_db),
    operator: K8sOperator = Depends(get_k8s_operator_mtls),
):
    """Mint a fresh AppRole + wrapped secret_id for an operator whose Vault
    token has been revoked or can no longer be renewed.

    Mirrors ``/api/agent/recover-token``: only reachable with a still-valid
    operator client cert (at most 24h, signed by the internal CA). Once that
    cert has expired too, re-enrolment from the dashboard is the only way
    back.
    """
    from app.services.operator_enrolment import enrol_operator

    bundle = enrol_operator(operator)
    db.commit()
    return {
        "role_id": bundle.role_id,
        "wrap_token": bundle.wrap_token,
        "wrap_ttl_seconds": bundle.wrap_ttl_seconds,
    }


@router.post("/uninstalled", summary="K8s operator self-uninstall acknowledgement")
def operator_uninstalled(
    db: Session = Depends(get_db),
    operator: K8sOperator = Depends(get_k8s_operator),
):
    """Operator confirms it has deleted its own in-cluster resources.

    The server removes the operator DB record after this call. The operator pod
    should exit (and will be terminated by the API server when its Deployment
    is removed).
    """
    from app.models.api_key import ApiKey
    if operator.api_key_id:
        linked_key = db.query(ApiKey).filter(ApiKey.id == operator.api_key_id).first()
        if linked_key:
            db.delete(linked_key)
    db.delete(operator)
    db.commit()
    return {"status": "deleted"}
