"""K8s operator enrolment flow against OpenBao / Vault.

Implements RFC 0001 §6.3 in its AppRole shape (the operator pod runs
in a remote / disconnected cluster and cannot do Kubernetes auth
against our Vault — see scope decision in feature/openbao). The shape
mirrors :mod:`app.services.agent_enrolment` exactly, only the PKI role
``operator`` and CN domain ``operators.certdax.internal`` differ.

A bundle is returned to the dashboard (or surfaced via Helm values)
exactly once: ``role_id`` + ``wrap_token``. The operator pod unwraps
the wrap_token at startup, performs ``auth/approle/login``, and then
issues itself an mTLS client cert from
``pki_internal/issue/operator``.
"""

from __future__ import annotations

import logging
import uuid

from app.config import settings
from app.models.k8s_operator import K8sOperator
from app.schemas.deployment import AgentEnrolmentBundle
from app.services.vault import vault
from app.services.vault_addr import resolve_vault_addr

logger = logging.getLogger(__name__)


WRAP_TTL = "10m"
WRAP_TTL_SECONDS = 600

# Periodic token, same as agents: every renew-self resets the TTL to
# this period and there is no max-TTL ceiling, so a running operator
# keeps its token indefinitely. Only an outage longer than the period
# needs the mTLS recover-token path.
TOKEN_PERIOD = settings.VAULT_AGENT_TOKEN_PERIOD

INTERNAL_DOMAIN = "operators.certdax.internal"


def _resolve_vault_addr(backend_url: str) -> str:
    """Pick the Vault URL we ship to remote clients.

    See :func:`app.services.vault_addr.resolve_vault_addr`.
    """
    return resolve_vault_addr(backend_url)


def common_name_for(operator_id: int) -> str:
    return f"{operator_id}.{INTERNAL_DOMAIN}"


def policy_name_for(operator_id: int) -> str:
    return f"operator-{operator_id}"


def role_name_for(operator_id: int) -> str:
    return f"operator-{operator_id}-{uuid.uuid4().hex[:8]}"


def _policy_hcl(operator_id: int) -> str:
    cn = common_name_for(operator_id)
    pki = settings.VAULT_PKI_MOUNT
    return f"""
path "{pki}/issue/operator" {{
  capabilities = ["update"]
  allowed_parameters = {{
    "common_name" = ["{cn}"]
    "ttl"         = ["24h", "12h", "6h", "1h"]
    "format"      = ["pem", "der"]
    "private_key_format" = ["der", "pkcs8"]
  }}
}}

path "auth/token/renew-self" {{ capabilities = ["update"] }}
path "auth/token/lookup-self" {{ capabilities = ["read"] }}
""".strip()


def _ensure_backend_url() -> str:
    url = (settings.AGENT_BACKEND_URL or "").strip()
    if not url:
        url = (settings.API_BASE_URL or "").strip()
    if not url:
        try:
            from app.database import SessionLocal
            from app.models.app_settings import AppSettings
            with SessionLocal() as db:
                row = db.query(AppSettings).first()
                if row and row.api_base_url:
                    url = row.api_base_url.strip()
        except Exception:
            pass
    if not url:
        raise RuntimeError(
            "Public URL is not configured. Set it via the Setup Wizard "
            "or the AGENT_BACKEND_URL / API_BASE_URL environment variable."
        )
    return url.rstrip("/")


def enrol_operator(operator: K8sOperator) -> AgentEnrolmentBundle:
    """Provision Vault primitives for ``operator`` and return a bundle.

    Idempotent: replaces any previous AppRole for this operator. The
    schema reuses ``AgentEnrolmentBundle`` (the field set is identical
    — only the wire-level "agent_id" name differs in spirit).
    """
    backend_url = _ensure_backend_url()

    if operator.id is None:
        raise RuntimeError(
            "enrol_operator called with an unsaved K8sOperator; flush first."
        )

    if operator.vault_role_name:
        vault.approle_delete(operator.vault_role_name)

    policy_name = policy_name_for(operator.id)
    role_name = role_name_for(operator.id)

    vault.policy_put(policy_name, _policy_hcl(operator.id))
    role_id = vault.approle_create(
        role_name,
        token_policies=[policy_name],
        token_ttl=TOKEN_PERIOD,
        token_max_ttl="0",
        token_period=TOKEN_PERIOD,
        token_explicit_max_ttl="0",
        secret_id_ttl=WRAP_TTL,
        secret_id_num_uses=1,
    )
    wrap_token = vault.approle_generate_wrapped_secret_id(
        role_name, wrap_ttl=WRAP_TTL
    )

    operator.vault_role_name = role_name

    return AgentEnrolmentBundle(
        vault_addr=_resolve_vault_addr(backend_url),
        role_id=role_id,
        wrap_token=wrap_token,
        wrap_ttl_seconds=WRAP_TTL_SECONDS,
        ca_chain_pem=vault.pki_ca_chain_pem(),
        backend_url=backend_url,
        agent_id=operator.id,
        common_name=common_name_for(operator.id),
    )


def revoke_operator(operator: K8sOperator) -> None:
    if operator.vault_role_name:
        try:
            vault.approle_delete(operator.vault_role_name)
        except Exception:
            logger.exception(
                "Vault approle_delete failed for %s", operator.vault_role_name
            )
        operator.vault_role_name = None

    if operator.id is not None:
        policy_name = policy_name_for(operator.id)
        try:
            vault.policy_delete(policy_name)
        except Exception:
            logger.exception("Vault policy_delete failed for %s", policy_name)
