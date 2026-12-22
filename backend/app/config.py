from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "CertDax"
    DEBUG: bool = False

    # Log level for the application's own loggers (the ``app.*``
    # hierarchy). Without an explicit handler these messages never
    # reach stdout — only uvicorn's access log and WARNING+ via the
    # stdlib "last resort" handler show up — so scheduler / background
    # activity (e.g. "Scheduler started", tail-poll progress) is
    # invisible in `docker compose logs`. One of DEBUG/INFO/WARNING/
    # ERROR/CRITICAL (case-insensitive).
    LOG_LEVEL: str = "INFO"

    # Database
    DATABASE_URL: str = "sqlite:///./data/certdax.db"

    # Security — SECRET_KEY must be set via .env or environment variable
    SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    # Session lifetime for the dashboard JWT. Defaults to 60 minutes
    # so an unattended browser session is force-logged-out after at
    # most one hour. Operators can lengthen this via the env var if
    # they have a different policy.
    JWT_EXPIRY_MINUTES: int = 60

    # TOTP verification tolerance in 30-second steps.
    # 1 means current step plus +/-1 adjacent step (~90s total window),
    # 2 means +/-2 steps (~150s total). A slightly wider window helps
    # with occasional device/server clock drift at code-boundary moments.
    TOTP_VALID_WINDOW: int = 2

    # WebAuthn / passkeys (optional second factor that can replace the
    # TOTP code at login). By default the Relying Party ID and origin are
    # derived from the browser's Origin header, which works for both the
    # dev and production shapes. Set these explicitly only if the backend
    # cannot see the real frontend Origin (e.g. behind a proxy that
    # strips it). RP_ID must be the registrable domain (no scheme/port),
    # e.g. "certdax.example.com"; RP_ORIGIN the full origin, e.g.
    # "https://certdax.example.com".
    WEBAUTHN_RP_ID: str = ""
    WEBAUTHN_RP_ORIGIN: str = ""
    WEBAUTHN_RP_NAME: str = "CertDax"

    # ACME
    ACME_CONTACT_EMAIL: str = ""

    # Scheduler
    RENEWAL_CHECK_HOURS: int = 12
    RENEWAL_THRESHOLD_DAYS: int = 30
    # Fast ARI state sync cadence (minutes). Keeps DB ARI windows fresh
    # for emergency CA-side guidance changes without waiting for the
    # slower renewal-check interval.
    ARI_SYNC_MINUTES: int = 2
    # Failed ACME requests/renewals of auto-renew certificates are retried
    # after this many hours (each failure is notified, so keep it moderate;
    # Let's Encrypt allows 5 failed validations per hostname per hour).
    ACME_ERROR_RETRY_HOURS: int = 12
    # An ACME issuance still "processing" after this many minutes was
    # interrupted (backend restart mid-issuance) and is released again.
    ACME_STALE_PROCESSING_MINUTES: int = 30

    # Agent log history retention in PostgreSQL. The heartbeat path
    # prunes rows older than this window.
    AGENT_LOG_RETENTION_HOURS: int = 168
    # Default lookback window for /api/agents/{id}/logs/history.
    AGENT_LOG_HISTORY_DEFAULT_HOURS: int = 168
    # Hard upper bound accepted by the history endpoint.
    AGENT_LOG_HISTORY_MAX_HOURS: int = 336

    # OpenBao audit-log tail-poller (file audit device).
    # Path inside the backend container (mount the openbao-audit
    # volume read-only). Polled every N seconds; events older than
    # OPENBAO_AUDIT_RETENTION_DAYS are pruned by the daily cleanup job.
    OPENBAO_AUDIT_LOG_PATH: str = "/openbao/audit/audit.log"
    OPENBAO_AUDIT_POLL_SECONDS: int = 15
    OPENBAO_AUDIT_RETENTION_DAYS: int = 30

    # CORS (comma-separated origins, set to your domain in production)
    CORS_ORIGINS: str = ""

    # Agent binaries directory
    AGENT_BINARIES_DIR: str = "agent-dist"

    # Public API base URL (used in agent install scripts)
    # If empty, auto-detected from request headers
    API_BASE_URL: str = ""

    # The URL agents use to reach the backend over mTLS. Set this
    # explicitly — agents may take a different network path than UI
    # users (different DNS, internal load balancer, etc.). Embedded in
    # every enrolment bundle so the operator does not have to guess.
    AGENT_BACKEND_URL: str = ""

    # Where the dashboard tells operators to fetch the install script.
    # In production this is the same as AGENT_BACKEND_URL (HTTPS). For
    # dev / self-hosted shapes where the frontend serves a self-signed
    # cert, set this to the plain-HTTP listener (e.g. ``http://host:8080``)
    # so the very first ``iwr | iex`` doesn't need a trust bypass.
    INSTALL_BOOTSTRAP_URL: str = ""

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Frontend URL (used for password reset links)
    FRONTEND_URL: str = ""

    # OpenBao / Vault
    # The address of the OpenBao server. CertDax cannot start without
    # being able to reach it; there is no local-crypto fallback.
    VAULT_ADDR: str = "http://openbao:8200"
    # The address agents should use to reach Vault. Defaults to
    # VAULT_ADDR when unset, but in docker-compose / split-network
    # deployments this should be the externally-reachable URL.
    VAULT_AGENT_ADDR: str = ""
    # KV v2 mount used for app secrets and bootstrap state.
    VAULT_KV_MOUNT: str = "secret"
    # Transit mount used to encrypt customer private keys.
    VAULT_TRANSIT_MOUNT: str = "transit"
    # Internal PKI mount used to issue mTLS certs to agents/operators/backend.
    VAULT_PKI_MOUNT: str = "pki_internal"
    # Standalone ACME PKI hierarchy (root + intermediate). Pre-created
    # by the bootstrap; activated at runtime via the Settings UI.
    VAULT_PKI_ACME_ROOT_MOUNT: str = "pki_acme_root"
    VAULT_PKI_ACME_MOUNT: str = "pki_acme"
    # Period for per-agent AppRole periodic tokens. Production default is
    # 2h (tighter security window). For staging/lab environments with
    # frequent long outages, set VAULT_AGENT_TOKEN_PERIOD=4h.
    VAULT_AGENT_TOKEN_PERIOD: str = "2h"
    # Auth method used by the backend to log in to Vault.
    # "approle" for docker-compose / VM installs, "kubernetes" inside K8s,
    # "token" for development/testing with a static token.
    VAULT_AUTH_METHOD: str = "token"
    VAULT_TOKEN: str = ""
    VAULT_ROLE_ID: str = ""
    # Path to a file containing the AppRole secret_id (preferred over env
    # variable so the value never appears in `docker inspect` output).
    VAULT_SECRET_ID_FILE: str = ""
    VAULT_K8S_ROLE: str = "certdax-backend"
    VAULT_K8S_JWT_PATH: str = "/var/run/secrets/kubernetes.io/serviceaccount/token"
    # Directory written by ``python -m app.bootstrap.vault`` containing
    # ``role_id`` and ``secret_id`` files. Mounted shared between the
    # bootstrap init container and the backend container.
    VAULT_BOOTSTRAP_DIR: str = "/vault-bootstrap"

    # Shared rw mount with the frontend (ro there). The backend writes
    # ``enabled`` here when the Internal ACME Server toggle is on; the
    # frontend's dedicated ACME listener returns 404 when the file is
    # missing, so the toggle controls reachability physically.
    ACME_RUNTIME_DIR: str = "/var/lib/certdax/acme"

    # ACME challenge types we permit on the internal ACME server.
    # Default to ``tls-alpn-01`` only — that is the recommended flow
    # for internal ACME (no port 80, no DNS infrastructure required;
    # the validator reaches the client on its existing 443 listener
    # using ALPN ``acme-tls/1``). Operators that need wildcards or
    # cannot expose 443 can override this to e.g. ``"dns-01"`` or
    # ``"tls-alpn-01,dns-01"``. ``http-01`` is intentionally off by
    # default because it requires opening port 80.
    CERTDAX_ACME_ALLOWED_CHALLENGES: str = "tls-alpn-01"

    # Shared secret used by ``certdax-acme-server`` to read TXT
    # records from the backend (RFC 0002). The resolver presents this
    # token in an ``Authorization: Bearer …`` header on
    # ``GET /api/internal-acme/txt/{fqdn}``. Empty value means the
    # resolver lookup endpoint is disabled — the ACME server companion
    # cannot run without it. Generate with ``openssl rand -hex 32``
    # and configure on **both** sides identically.
    CERTDAX_ACME_SERVER_TOKEN: str = ""

    # One-time token that protects the creation of the first admin
    # account (setup wizard / POST /api/auth/register). Empty: a token is
    # derived from SECRET_KEY and logged at startup while no user exists.
    # bootstrap.sh generates one in .env. See app.services.setup_token.
    CERTDAX_SETUP_TOKEN: str = ""

    # Override for the resolver OpenBao uses when validating dns-01
    # challenges. Empty value (default) auto-resolves to
    # ``certdax-acme-server:53`` — the bundled resolver's Compose
    # service name — so the standard deployment works without
    # operator configuration. The Helm chart sets this explicitly to
    # the rendered ``<release>-acme-server`` Service. Set this to
    # e.g. ``10.8.3.100:53`` only when OpenBao runs outside the
    # cluster network and can't reach the Service by name.
    CERTDAX_ACME_DNS_RESOLVER: str = ""

    # Whether the bundled ACME-DNS server (certdax-acme-server) runs in
    # this deployment. Docker Compose sets it from ACME_DNS_SERVER in
    # .env; it is optional there. When False, OpenBao is not pointed at
    # the missing resolver (tls-alpn-01 keeps working) and the dashboard
    # explains that dns-01, ACME-DNS and Internal DNS need it. True by
    # default so Helm and older Compose files behave as before.
    CERTDAX_ACME_SERVER_ENABLED: bool = True

    # Public auth-zone for joohoi-mode (RFC 0003). When empty (default)
    # the joohoi flow stays disabled and the API refuses to mint
    # acme-dns accounts. Set this to the publicly NS-delegated zone
    # the bundled certdax-acme-server is authoritative for, e.g.
    # ``auth.certdax.example.com``. Operators then add a single
    # ``_acme-challenge.<fqdn> CNAME <uuid>.auth.certdax.example.com``
    # per FQDN.
    CERTDAX_ACMEDNS_AUTH_ZONE: str = ""

    # Update check — checks the Forgejo releases API for newer versions
    UPDATE_CHECK_URL: str = "https://forgejo.certdax.com/api/v1/repos/certdax/certdax/releases?limit=1"

    # One-click self-update (docker-compose only; opt-in). When both are set,
    # the backend exposes an admin-only update action that delegates the
    # verify→pull→recreate to the isolated certdax-updater helper. Kept empty
    # by default so the feature stays off unless the operator enables the
    # compose `updater` profile. Never enabled for Kubernetes deployments.
    UPDATER_URL: str = ""
    UPDATER_TOKEN: str = ""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
