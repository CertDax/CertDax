import logging

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings

logger = logging.getLogger(__name__)

# psycopg2 was replaced by psycopg (v3); map legacy/ambiguous PostgreSQL URLs
# onto the psycopg driver so existing DATABASE_URL values keep working.
_db_url = make_url(settings.DATABASE_URL)
if _db_url.drivername in ("postgresql", "postgresql+psycopg2"):
    _db_url = _db_url.set(drivername="postgresql+psycopg")

_is_sqlite = _db_url.get_backend_name() == "sqlite"

connect_args = {}
if _is_sqlite:
    connect_args["check_same_thread"] = False

engine = create_engine(_db_url, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _migrate_db():
    """Add missing columns/tables to an existing database."""
    inspector = inspect(engine)
    existing_tables = inspector.get_table_names()

    # --- Groups & multi-user migration ---
    if "groups" not in existing_tables:
        if _is_sqlite:
            pk_def = "id INTEGER PRIMARY KEY"
        else:
            pk_def = "id SERIAL PRIMARY KEY"
        with engine.begin() as conn:
            conn.execute(text(f"""
                CREATE TABLE groups (
                    {pk_def},
                    name VARCHAR(100) NOT NULL,
                    created_at TIMESTAMP NOT NULL
                )
            """))
            conn.execute(text(
                "INSERT INTO groups (id, name, created_at) VALUES (1, 'Default', CURRENT_TIMESTAMP)"
            ))

    if "users" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("users")}
        if "group_id" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN group_id INTEGER REFERENCES groups(id)"))
                conn.execute(text("UPDATE users SET group_id = 1 WHERE group_id IS NULL"))

    # Add group_id to resource tables
    for table_name in [
        "certificates", "certificate_authorities", "dns_providers",
        "deployment_targets", "self_signed_certificates",
    ]:
        if table_name in existing_tables:
            existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
            if "group_id" not in existing_cols:
                with engine.begin() as conn:
                    conn.execute(text(
                        f"ALTER TABLE {table_name} ADD COLUMN group_id INTEGER REFERENCES groups(id)"
                    ))
                    conn.execute(text(f"UPDATE {table_name} SET group_id = 1 WHERE group_id IS NULL"))

    if "certificate_authorities" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("certificate_authorities")}
        if "ari_supported" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE certificate_authorities ADD COLUMN ari_supported BOOLEAN"
                ))
        if "ari_checked_at" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE certificate_authorities ADD COLUMN ari_checked_at TIMESTAMP"
                ))

    # --- Existing migrations ---

    # --- Profile image & audit trail migration ---
    if "users" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("users")}
        if "profile_image" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN profile_image TEXT"))
        if "display_name" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN display_name VARCHAR(100)"))
        if "password_reset_token" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN password_reset_token VARCHAR(500)"))
        if "bio" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN bio TEXT"))

    for table_name in ["certificates", "self_signed_certificates"]:
        if table_name in existing_tables:
            existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
            if "created_by_user_id" not in existing_cols:
                with engine.begin() as conn:
                    conn.execute(text(
                        f"ALTER TABLE {table_name} ADD COLUMN created_by_user_id INTEGER REFERENCES users(id)"
                    ))
            if "modified_by_user_id" not in existing_cols:
                with engine.begin() as conn:
                    conn.execute(text(
                        f"ALTER TABLE {table_name} ADD COLUMN modified_by_user_id INTEGER REFERENCES users(id)"
                    ))

    if "deployment_targets" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("deployment_targets")}
        migrations = [
            ("agent_os", "VARCHAR(50)"),
            ("agent_arch", "VARCHAR(50)"),
            ("agent_version", "VARCHAR(50)"),
            ("agent_ip", "VARCHAR(45)"),
            ("pre_deploy_script", "TEXT"),
            ("post_deploy_script", "TEXT"),
            ("post_remove_script", "TEXT"),
            ("os_type", "VARCHAR(10) DEFAULT 'linux'"),
            ("recent_logs", "TEXT"),
            ("protected", "BOOLEAN NOT NULL DEFAULT FALSE"),
            ("pending_uninstall", "BOOLEAN NOT NULL DEFAULT FALSE"),
            ("pending_uninstall_delete_files", "BOOLEAN NOT NULL DEFAULT FALSE"),
            # OpenBao migration: per-agent Vault AppRole + last-issued PKI cert serial.
            ("vault_role_name", "VARCHAR(100)"),
            ("cert_serial", "VARCHAR(80)"),
            # Two-stage AppRole rotation: the previous role is kept
            # for a short grace period after a re-enrol so the agent
            # can switch tokens without racing the delete.
            ("previous_vault_role_name", "VARCHAR(100)"),
            ("previous_role_replaced_at", "TIMESTAMP"),
        ]
        with engine.begin() as conn:
            for col_name, col_type in migrations:
                if col_name not in existing_cols:
                    conn.execute(
                        text(f"ALTER TABLE deployment_targets ADD COLUMN {col_name} {col_type}")
                    )
            # OpenBao migration: legacy bearer token column is no longer used.
            # SQLite supports DROP COLUMN since 3.35; Postgres has had it forever.
            if "agent_token_hash" in existing_cols:
                try:
                    conn.execute(
                        text("ALTER TABLE deployment_targets DROP COLUMN agent_token_hash")
                    )
                except Exception:
                    # Older SQLite (<3.35) cannot drop columns; leave the
                    # orphan column in place — the ORM no longer maps it.
                    pass

    if "certificates" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("certificates")}
        if "custom_oids" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE certificates ADD COLUMN custom_oids TEXT"))
        # CertDax domain-ownership pre-check (v2.25.0+): permanent TXT
        # validation before the ACME order is submitted. Both columns
        # are nullable and ignored for existing pre-validated rows.
        if "pending_ownership_tokens" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE certificates ADD COLUMN pending_ownership_tokens TEXT"
                ))
        if "awaiting_dns_started_at" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE certificates ADD COLUMN awaiting_dns_started_at TIMESTAMP"
                ))
        if "ari_renewal_window_start" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE certificates ADD COLUMN ari_renewal_window_start TIMESTAMP"
                ))
        if "ari_renewal_window_end" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE certificates ADD COLUMN ari_renewal_window_end TIMESTAMP"
                ))
        if "ari_scheduled_renewal_at" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE certificates ADD COLUMN ari_scheduled_renewal_at TIMESTAMP"
                ))
        if "ari_checked_at" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE certificates ADD COLUMN ari_checked_at TIMESTAMP"
                ))
        if "ari_last_error" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE certificates ADD COLUMN ari_last_error TEXT"
                ))
        # Widen ``status`` from VARCHAR(20) to VARCHAR(32) so the
        # v2.25 ``awaiting_dns_ownership`` value (22 chars) fits.
        # SQLite ignores VARCHAR length, so we only run the ALTER on
        # other backends.
        if not _is_sqlite:
            status_col = next(
                (c for c in inspector.get_columns("certificates") if c["name"] == "status"),
                None,
            )
            if status_col is not None:
                col_type = str(status_col.get("type", "")).upper()
                if "VARCHAR(20)" in col_type or "CHARACTER VARYING(20)" in col_type:
                    with engine.begin() as conn:
                        conn.execute(text(
                            "ALTER TABLE certificates ALTER COLUMN status TYPE VARCHAR(32)"
                        ))

    if "self_signed_certificates" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("self_signed_certificates")}
        if "custom_oids" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE self_signed_certificates ADD COLUMN custom_oids TEXT"))

    if "agent_certificates" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("agent_certificates")}
        if "deploy_format" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE agent_certificates ADD COLUMN deploy_format VARCHAR(10) DEFAULT 'crt'")
                )
        if "self_signed_certificate_id" not in existing_cols:
            if _is_sqlite:
                # SQLite: recreate table to make certificate_id nullable
                with engine.begin() as conn:
                    conn.execute(text("""
                        CREATE TABLE agent_certificates_new (
                            id INTEGER PRIMARY KEY,
                            target_id INTEGER NOT NULL REFERENCES deployment_targets(id) ON DELETE CASCADE,
                            certificate_id INTEGER REFERENCES certificates(id) ON DELETE CASCADE,
                            self_signed_certificate_id INTEGER REFERENCES self_signed_certificates(id) ON DELETE CASCADE,
                            auto_deploy BOOLEAN DEFAULT TRUE,
                            deploy_format VARCHAR(10) DEFAULT 'crt',
                            created_at TIMESTAMP
                        )
                    """))
                    conn.execute(text("""
                        INSERT INTO agent_certificates_new (id, target_id, certificate_id, auto_deploy, deploy_format, created_at)
                        SELECT id, target_id, certificate_id, auto_deploy, deploy_format, created_at
                        FROM agent_certificates
                    """))
                    conn.execute(text("DROP TABLE agent_certificates"))
                    conn.execute(text("ALTER TABLE agent_certificates_new RENAME TO agent_certificates"))
            else:
                # PostgreSQL: just add the column and alter nullable
                with engine.begin() as conn:
                    conn.execute(text(
                        "ALTER TABLE agent_certificates ADD COLUMN self_signed_certificate_id INTEGER REFERENCES self_signed_certificates(id) ON DELETE CASCADE"
                    ))
                    conn.execute(text(
                        "ALTER TABLE agent_certificates ALTER COLUMN certificate_id DROP NOT NULL"
                    ))
        if "pending_removal" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE agent_certificates ADD COLUMN pending_removal BOOLEAN DEFAULT FALSE NOT NULL"
                ))

    if "certificate_deployments" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("certificate_deployments")}
        if "deploy_format" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE certificate_deployments ADD COLUMN deploy_format VARCHAR(10) DEFAULT 'crt'")
                )
        if "common_name" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(
                    text("ALTER TABLE certificate_deployments ADD COLUMN common_name VARCHAR(255)")
                )
        if "self_signed_certificate_id" not in existing_cols:
            if _is_sqlite:
                # SQLite: recreate table to make certificate_id nullable
                with engine.begin() as conn:
                    conn.execute(text("""
                        CREATE TABLE certificate_deployments_new (
                            id INTEGER PRIMARY KEY,
                            certificate_id INTEGER REFERENCES certificates(id),
                            self_signed_certificate_id INTEGER REFERENCES self_signed_certificates(id),
                            target_id INTEGER NOT NULL REFERENCES deployment_targets(id),
                            common_name VARCHAR(255),
                            status VARCHAR(20) NOT NULL DEFAULT 'pending',
                            deploy_format VARCHAR(10) DEFAULT 'crt',
                            deployed_at TIMESTAMP,
                            error_message TEXT,
                            created_at TIMESTAMP NOT NULL
                        )
                    """))
                    conn.execute(text("""
                        INSERT INTO certificate_deployments_new (id, certificate_id, target_id, common_name, status, deploy_format, deployed_at, error_message, created_at)
                        SELECT id, certificate_id, target_id, common_name, status, deploy_format, deployed_at, error_message, created_at
                        FROM certificate_deployments
                    """))
                    conn.execute(text("DROP TABLE certificate_deployments"))
                    conn.execute(text("ALTER TABLE certificate_deployments_new RENAME TO certificate_deployments"))
            else:
                # PostgreSQL: just add the column and alter nullable
                with engine.begin() as conn:
                    conn.execute(text(
                        "ALTER TABLE certificate_deployments ADD COLUMN self_signed_certificate_id INTEGER REFERENCES self_signed_certificates(id)"
                    ))
                    conn.execute(text(
                        "ALTER TABLE certificate_deployments ALTER COLUMN certificate_id DROP NOT NULL"
                    ))

    if "certificate_authorities" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("certificate_authorities")}
        for col_name, col_type in [("eab_kid", "VARCHAR(500)"), ("eab_hmac_key", "TEXT")]:
            if col_name not in existing_cols:
                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE certificate_authorities ADD COLUMN {col_name} {col_type}"))

    # --- OIDC migration ---
    if "users" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("users")}
        if "oidc_sub" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN oidc_sub VARCHAR(255)"))
                conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_oidc_sub ON users(oidc_sub)"))

    # --- App settings timezone migration ---
    if "app_settings" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("app_settings")}
        if "timezone" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE app_settings ADD COLUMN timezone VARCHAR(100) DEFAULT 'UTC'"))
        if "api_base_url" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE app_settings ADD COLUMN api_base_url VARCHAR(500)"))
        if "require_totp" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE app_settings ADD COLUMN require_totp BOOLEAN NOT NULL DEFAULT TRUE"
                ))
        if "internal_acme_enabled" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE app_settings ADD COLUMN internal_acme_enabled BOOLEAN NOT NULL DEFAULT FALSE"
                ))
        if "internal_acme_domain" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE app_settings ADD COLUMN internal_acme_domain VARCHAR(255)"
                ))
        if "internal_acme_description" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE app_settings ADD COLUMN internal_acme_description VARCHAR(500)"
                ))
        if "internal_acme_dns_resolver" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE app_settings ADD COLUMN internal_acme_dns_resolver VARCHAR(255)"
                ))
        if "dns_forwarder_1" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE app_settings ADD COLUMN dns_forwarder_1 VARCHAR(64)"
                ))
        if "dns_forwarder_2" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE app_settings ADD COLUMN dns_forwarder_2 VARCHAR(64)"
                ))
        if "internal_dns_enabled" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE app_settings ADD COLUMN internal_dns_enabled BOOLEAN NOT NULL DEFAULT TRUE"
                ))
        if "renewal_threshold_days" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE app_settings ADD COLUMN renewal_threshold_days INTEGER NOT NULL DEFAULT 30"
                ))
        if "backup_retention_keep" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE app_settings ADD COLUMN backup_retention_keep INTEGER NOT NULL DEFAULT 7"
                ))
        if "agent_extra_ca_pem" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE app_settings ADD COLUMN agent_extra_ca_pem TEXT"))

    # --- TOTP / 2FA migration ---
    if "users" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("users")}
        if "totp_secret_encrypted" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN totp_secret_encrypted TEXT"))
        if "totp_enabled" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE users ADD COLUMN totp_enabled BOOLEAN NOT NULL DEFAULT FALSE"
                ))
        if "notify_email" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE users ADD COLUMN notify_email BOOLEAN NOT NULL DEFAULT TRUE"
                ))
        if "notify_browser" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE users ADD COLUMN notify_browser BOOLEAN NOT NULL DEFAULT TRUE"
                ))

        # Self-heal pre-OpenBao TOTP enrolments. Before OpenBao Phase 2
        # the TOTP secret was Fernet-encrypted and stored directly in
        # ``totp_secret_encrypted``. Phase 2 moved secrets into OpenBao
        # KV and now stores only the vault path ("app/totp/<id>") in this
        # column, but shipped no data migration -- and the old Fernet key
        # and decrypt() were removed, so the legacy ciphertext is
        # unrecoverable. A row still holding a legacy (non-path) value
        # can never be verified against KV, so the login flow routes the
        # user to the verify screen and rejects every code, locking them
        # out. Clear those rows so the affected users are sent through a
        # fresh TOTP enrolment on their next login. Idempotent: once the
        # legacy rows are cleared there is nothing left to match.
        if "totp_secret_encrypted" in existing_cols and "totp_enabled" in existing_cols:
            with engine.begin() as conn:
                result = conn.execute(
                    text(
                        "UPDATE users SET totp_enabled = FALSE, "
                        "totp_secret_encrypted = NULL "
                        "WHERE totp_secret_encrypted IS NOT NULL "
                        "AND totp_secret_encrypted NOT LIKE :path_prefix"
                    ),
                    {"path_prefix": "app/totp/%"},
                )
                if result.rowcount:
                    logger.warning(
                        "Cleared %d legacy (pre-OpenBao) TOTP enrolment(s); "
                        "affected users must re-enrol on next login.",
                        result.rowcount,
                    )

    # --- Auto-renewal & threshold migration ---
    if "certificates" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("certificates")}
        if "renewal_threshold_days" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE certificates ADD COLUMN renewal_threshold_days INTEGER"))
        if "reuse_key" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE certificates ADD COLUMN reuse_key BOOLEAN NOT NULL DEFAULT FALSE"
                ))

    if "self_signed_certificates" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("self_signed_certificates")}
        if "auto_renew" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE self_signed_certificates ADD COLUMN auto_renew BOOLEAN DEFAULT FALSE"))
        if "renewal_threshold_days" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE self_signed_certificates ADD COLUMN renewal_threshold_days INTEGER"))
        if "signed_by_ca_id" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE self_signed_certificates ADD COLUMN signed_by_ca_id INTEGER REFERENCES self_signed_certificates(id)"))
        if "last_renewal_attempt" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE self_signed_certificates ADD COLUMN last_renewal_attempt TIMESTAMP WITH TIME ZONE"))
        # CA import: imported CAs keep their key and are never renewed by CertDax
        if "imported" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE self_signed_certificates ADD COLUMN imported BOOLEAN DEFAULT FALSE"))

    # --- K8s operators migration ---
    if "k8s_operators" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("k8s_operators")}
        if "recent_logs" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN recent_logs TEXT"))
        if "managed_certs_json" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN managed_certs_json TEXT"))
        if "api_key_id" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN api_key_id INTEGER REFERENCES api_keys(id) ON DELETE SET NULL"))
        if "pending_cr_deletions" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN pending_cr_deletions TEXT"))
        if "pending_certificates" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN pending_certificates INTEGER DEFAULT 0"))
        if "available_namespaces_json" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN available_namespaces_json TEXT"))
        if "pod_ip" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN pod_ip VARCHAR(45)"))
        if "cluster_external_ip" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN cluster_external_ip VARCHAR(45)"))
        if "protected" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN protected BOOLEAN NOT NULL DEFAULT FALSE"))
        if "pending_uninstall" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN pending_uninstall BOOLEAN NOT NULL DEFAULT FALSE"))
        # OpenBao migration (RFC 0001 §6.3): per-operator Vault AppRole
        # + last-issued PKI cert serial.
        if "vault_role_name" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN vault_role_name VARCHAR(100)"))
        if "cert_serial" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE k8s_operators ADD COLUMN cert_serial VARCHAR(80)"))

    # --- K8s deployments table ---
    if "k8s_deployments" not in existing_tables:
        if _is_sqlite:
            pk_def = "id INTEGER PRIMARY KEY"
        else:
            pk_def = "id SERIAL PRIMARY KEY"
        with engine.begin() as conn:
            conn.execute(text(f"""
                CREATE TABLE k8s_deployments (
                    {pk_def},
                    operator_id INTEGER NOT NULL REFERENCES k8s_operators(id) ON DELETE CASCADE,
                    certificate_id INTEGER NOT NULL,
                    certificate_type VARCHAR(20) NOT NULL DEFAULT 'selfsigned',
                    secret_name VARCHAR(255) NOT NULL,
                    namespace VARCHAR(255) NOT NULL DEFAULT 'default',
                    sync_interval VARCHAR(20) NOT NULL DEFAULT '1h',
                    include_ca BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """))


    # --- Notifications table ---
    if "notifications" not in existing_tables:
        if _is_sqlite:
            pk_def = "id INTEGER PRIMARY KEY"
        else:
            pk_def = "id SERIAL PRIMARY KEY"
        with engine.begin() as conn:
            conn.execute(text(f"""
                CREATE TABLE notifications (
                    {pk_def},
                    group_id INTEGER REFERENCES groups(id),
                    type VARCHAR(50) NOT NULL,
                    resource_type VARCHAR(50) NOT NULL,
                    resource_id INTEGER,
                    title VARCHAR(255) NOT NULL,
                    message TEXT NOT NULL,
                    actor VARCHAR(100) NOT NULL DEFAULT 'system',
                    is_read BOOLEAN NOT NULL DEFAULT FALSE,
                    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """))

    # --- Subject fields on certificates ---
    if "certificates" in existing_tables:
        cert_columns = {c["name"] for c in inspector.get_columns("certificates")}
        with engine.begin() as conn:
            if "country" not in cert_columns:
                conn.execute(text("ALTER TABLE certificates ADD COLUMN country VARCHAR(10)"))
            if "state" not in cert_columns:
                conn.execute(text("ALTER TABLE certificates ADD COLUMN state VARCHAR(100)"))
            if "locality" not in cert_columns:
                conn.execute(text("ALTER TABLE certificates ADD COLUMN locality VARCHAR(100)"))
            if "organization" not in cert_columns:
                conn.execute(text("ALTER TABLE certificates ADD COLUMN organization VARCHAR(200)"))
            if "organizational_unit" not in cert_columns:
                conn.execute(text("ALTER TABLE certificates ADD COLUMN organizational_unit VARCHAR(200)"))
            if "key_algorithm" not in cert_columns:
                # Existing rows pre-date the column; they were issued
                # with RSA-4096 (the previous hardcoded default), so
                # backfill with 'rsa-4096' to keep renewals stable.
                # New rows default to 'ecdsa' via the SQLAlchemy model.
                conn.execute(text(
                    "ALTER TABLE certificates ADD COLUMN key_algorithm VARCHAR(20) NOT NULL DEFAULT 'rsa-4096'"
                ))

    # --- Email template recipient routing ---
    if "email_templates" in existing_tables:
        existing_cols = {c["name"] for c in inspector.get_columns("email_templates")}
        with engine.begin() as conn:
            if "recipients_mode" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE email_templates ADD COLUMN recipients_mode VARCHAR(20) NOT NULL DEFAULT 'group'"
                ))
            if "recipient_user_ids" not in existing_cols:
                conn.execute(text(
                    "ALTER TABLE email_templates ADD COLUMN recipient_user_ids TEXT"
                ))

            # Keep DB-stored template overrides aligned with the updated
            # subtle English tone, but only when an override still exactly
            # matches the previous built-in default text. This avoids
            # overwriting intentionally customized operator/admin content.
            template_copy_migrations = [
                {
                    "key": "operator_outdated",
                    "old_subject": "Kubernetes Operator '{{operator_name}}' requires an update",
                    "new_subject": "Kubernetes Operator '{{operator_name}}' should be updated",
                    "old_tail": "Please update your Kubernetes Operator to maintain compatibility with CertDax.",
                    "new_tail": "Your environment remains operational, but updating soon is recommended to maintain compatibility and receive security fixes.",
                },
                {
                    "key": "new_version_available",
                    "old_subject": "CertDax {{latest_version}} is available",
                    "new_subject": "CertDax {{latest_version}} is available (update recommended)",
                    "old_tail": "Update your CertDax installation to get the latest features and security fixes.",
                    "new_tail": "Your environment remains operational. Updating soon is recommended to receive the latest features and security fixes.",
                },
            ]

            for m in template_copy_migrations:
                row = conn.execute(
                    text(
                        "SELECT id, subject, body_html FROM email_templates WHERE template_key = :k LIMIT 1"
                    ),
                    {"k": m["key"]},
                ).first()
                if not row:
                    continue

                current_subject = row[1] or ""
                current_body = row[2] or ""
                if current_subject != m["old_subject"] or m["old_tail"] not in current_body:
                    continue

                updated_body = current_body.replace(m["old_tail"], m["new_tail"])
                conn.execute(
                    text(
                        "UPDATE email_templates SET subject = :s, body_html = :b WHERE id = :id"
                    ),
                    {"s": m["new_subject"], "b": updated_body, "id": row[0]},
                )

    # --- Audit log table ---
    if "audit_logs" not in existing_tables:
        if _is_sqlite:
            pk_def = "id INTEGER PRIMARY KEY"
        else:
            pk_def = "id SERIAL PRIMARY KEY"
        with engine.begin() as conn:
            conn.execute(text(f"""
                CREATE TABLE audit_logs (
                    {pk_def},
                    timestamp TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    user_id INTEGER REFERENCES users(id),
                    username VARCHAR(150),
                    group_id INTEGER REFERENCES groups(id),
                    action VARCHAR(100) NOT NULL,
                    resource_type VARCHAR(50),
                    resource_id INTEGER,
                    resource_name VARCHAR(255),
                    ip_address VARCHAR(64),
                    user_agent VARCHAR(255),
                    success BOOLEAN NOT NULL DEFAULT TRUE,
                    details TEXT
                )
            """))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_audit_logs_timestamp ON audit_logs(timestamp)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_audit_logs_action ON audit_logs(action)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_audit_logs_user_id ON audit_logs(user_id)"))

    # --- Monthly reports table ---
    if "monthly_reports" not in existing_tables:
        if _is_sqlite:
            pk_def = "id INTEGER PRIMARY KEY"
            blob_type = "BLOB"
        else:
            pk_def = "id SERIAL PRIMARY KEY"
            blob_type = "BYTEA"
        with engine.begin() as conn:
            conn.execute(text(f"""
                CREATE TABLE monthly_reports (
                    {pk_def},
                    year INTEGER NOT NULL,
                    month INTEGER NOT NULL,
                    generated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    generated_by_user_id INTEGER REFERENCES users(id),
                    file_size INTEGER NOT NULL DEFAULT 0,
                    pdf_blob {blob_type} NOT NULL,
                    summary VARCHAR(500),
                    CONSTRAINT uq_monthly_report_year_month UNIQUE (year, month)
                )
            """))

    # --- Agent logs history table ---
    if "agent_logs" not in existing_tables:
        if _is_sqlite:
            pk_def = "id INTEGER PRIMARY KEY"
        else:
            pk_def = "id SERIAL PRIMARY KEY"
        with engine.begin() as conn:
            conn.execute(text(f"""
                CREATE TABLE agent_logs (
                    {pk_def},
                    target_id INTEGER NOT NULL REFERENCES deployment_targets(id) ON DELETE CASCADE,
                    timestamp TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    line TEXT NOT NULL
                )
            """))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_agent_logs_target_id ON agent_logs(target_id)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_agent_logs_timestamp ON agent_logs(timestamp)"))

    # --- ACME EAB: encrypted HMAC for re-display (RFC 0002) ---
    if "acme_eab_credentials" in inspector.get_table_names():
        existing_cols = {c["name"] for c in inspector.get_columns("acme_eab_credentials")}
        if "hmac_ciphertext" not in existing_cols:
            with engine.begin() as conn:
                conn.execute(text(
                    "ALTER TABLE acme_eab_credentials ADD COLUMN hmac_ciphertext TEXT"
                ))


def init_db():
    import app.models  # noqa: F401

    # Serialize startup across multiple uvicorn workers using a Postgres
    # advisory lock. SQLite is single-process so no lock is needed.
    _LOCK_KEY = 7263049182056372001
    if _is_sqlite:
        Base.metadata.create_all(bind=engine)
        _migrate_db()
        _ensure_default_group()
        return

    # Hold a session-level advisory lock on a dedicated connection for
    # the entire init phase. Other workers will block on pg_advisory_lock
    # until we release.
    lock_conn = engine.connect()
    try:
        lock_conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": _LOCK_KEY})
        lock_conn.commit()
        try:
            Base.metadata.create_all(bind=engine)
            _migrate_db()
            _ensure_default_group()
        finally:
            lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
            lock_conn.commit()
    finally:
        lock_conn.close()


def _ensure_default_group():
    """Ensure a default group exists (needed for seed data and fresh installs)."""
    from app.models.group import Group

    with SessionLocal() as db:
        if not db.query(Group).first():
            from datetime import datetime, timezone
            db.add(Group(name="Default", created_at=datetime.now(timezone.utc)))
            db.commit()
