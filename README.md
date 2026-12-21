# CertDax — SSL Certificate Management Dashboard

[![Release](https://forgejo.certdax.com/CertDax/CertDax/actions/workflows/release.yml/badge.svg)](https://forgejo.certdax.com/CertDax/CertDax/actions?workflow=release.yml)
[![CVE status](https://cve.certdax.com/cve-badge.svg)](https://cve.certdax.com/)

A complete SSL certificate management platform with web dashboard, ACME integration, CA signing, deploy agents, and automated renewal.

![CertDax Dashboard](docs/dashboard.png)

## Where the code and images come from

- **Source code:** CertDax is developed on a private, self-hosted Forgejo instance. The [GitHub repository](https://github.com/CertDax/CertDax) is a read-only mirror of it: every branch and tag pushed to Forgejo is mirrored automatically, so the code and the version tags on GitHub are identical to the source.
- **Container images:** Forgejo CI builds each release, signs it with [cosign](https://github.com/sigstore/cosign) and publishes it to `ghcr.certdax.com/certdax/certdax/` (`backend`, `frontend`, `operator`, `acme-server`). Check the signatures against [certdax.com/cosign.pub](https://certdax.com/cosign.pub) before running them:
  ```bash
  curl -fsSL https://certdax.com/verify.sh | bash -s -- latest   # or a tag such as v7.5.0
  ```
  From a clone, `./verify-images.sh <tag>` runs the same check.
- **Helm charts:** `https://charts.certdax.com` (see [Kubernetes / Helm](#kubernetes--helm)).
- **Issues:** report bugs and feature requests in [GitHub Issues](https://github.com/CertDax/CertDax/issues). Security problems: see [SECURITY.md](SECURITY.md).
- **Pull requests:** because the mirror overwrites this repository, pull requests cannot be merged on GitHub directly. Please open an issue first to discuss a change.

## Table of Contents

- [Where the code and images come from](#where-the-code-and-images-come-from)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [Quick Start](#quick-start)
  - [Docker Compose](#docker-compose)
  - [Kubernetes / Helm](#kubernetes--helm)
- [Development Setup](#development-setup)
- [First Use](#first-use)
- [Environment Variables](#environment-variables)
- [Secret Management (OpenBao)](#secret-management-openbao)
- [Linux Deploy Agent](#linux-deploy-agent)
  - [Quick Install](#quick-install)
  - [Manual Installation](#manual-installation)
  - [Usage Without Config File](#usage-without-config-file)
  - [Building From Source](#building-from-source)
- [Windows Deploy Agent](#windows-deploy-agent)
  - [Prerequisites](#prerequisites)
  - [Quick Install — PowerShell One-Liner (Recommended)](#quick-install--powershell-one-liner-recommended)
  - [Manual Installation](#manual-installation-1)
  - [Managing the Service](#managing-the-service)
  - [Alternative Install Methods](#alternative-install-methods)
  - [SmartScreen & Code Signing](#smartscreen--code-signing)
  - [Certificate Deployment Path](#certificate-deployment-path)
- [Ansible / Unattended Bootstrap](#ansible--unattended-bootstrap)
- [Kubernetes Operator](#kubernetes-operator)
  - [Installation](#installation)
  - [Deploy an Existing Certificate](#deploy-an-existing-certificate)
  - [Request a Self-Signed Certificate via YAML](#request-a-self-signed-certificate-via-yaml)
  - [Request a CA-Signed Certificate via YAML](#request-a-ca-signed-certificate-via-yaml)
  - [Request an ACME Certificate via YAML](#request-an-acme-certificate-via-yaml)
  - [Request a Self-Signed CA Certificate via YAML](#request-a-self-signed-ca-certificate-via-yaml)
  - [Request Block Fields](#request-block-fields)
- [DNS Provider Configuration](#dns-provider-configuration)
  - [Cloudflare](#cloudflare)
  - [TransIP](#transip)
  - [Hetzner](#hetzner)
  - [IONOS](#ionos)
  - [DigitalOcean](#digitalocean)
  - [Vultr](#vultr)
  - [OVH](#ovh)
  - [AWS Route 53](#aws-route-53)
  - [Google Cloud DNS](#google-cloud-dns)
  - [Manual](#manual)
- [Reverse Proxy](#reverse-proxy)
  - [Nginx](#nginx)
  - [Apache2](#apache2)
  - [HAProxy](#haproxy)
- [API Endpoints](#api-endpoints)
  - [Self-Signed Certificate API Examples](#self-signed-certificate-api-examples)
- [Scaling (Docker Swarm / Kubernetes)](#scaling-docker-swarm--kubernetes)
  - [Requirements for multi-node](#requirements-for-multi-node)
  - [Docker Swarm example](#docker-swarm-example)
  - [Kubernetes](#kubernetes)
  - [Testing Autoscaling (Podman + Kind)](#testing-autoscaling-podman--kind)
- [Security](#security)
- [Changelog](CHANGELOG.md)

## Features

- **Dashboard** — Overview of all certificates with status, expiry timeline, and statistics
- **ACME Protocol** — Request certificates from Let's Encrypt and other ACME-compatible CAs (DNS-01 and HTTP-01 challenges); choose between ECDSA (P-256/P-384, default) and RSA (2048/4096) per certificate
- **Self-Signed & CA Signing** — Generate self-signed certificates, create internal CAs, and sign certificates with your own CA (ECDSA P-256 by default; P-384 and RSA available)
- **Auto-Renewal** — Automatic certificate renewal with configurable per-certificate thresholds
- **Deploy Agents** — Lightweight Go agents for automated certificate deployment to servers (amd64, arm64, arm, 386); agents self-update automatically when a new version is available, recover their mTLS identity if the on-disk token is lost, and write a persistent on-disk log with weekly rotation
- **Kubernetes Operator** — Helm-based operator that syncs certificates to TLS secrets, supports Traefik IngressRoute & Nginx Ingress, and can request new certificates directly from YAML CRDs
- **Agent Groups** — Group agents and share certificates across multiple servers
- **Internal DNS Server** — Built-in authoritative DNS server for ACME `dns-01` validation against domains you don't want to delegate to a public DNS provider, with a master enable/disable toggle in *Settings* (see [docs/internal-dns.md](docs/internal-dns.md))
- **Internal ACME Server** — Optional CertDax-hosted ACME endpoint that lets clients (cert-manager, certbot, Caddy, ...) request certificates from your internal CAs over standard ACME, including External Account Binding (EAB). See [docs/rfcs/0002-certdax-acme-server.md](docs/rfcs/0002-certdax-acme-server.md).
- **Auto-Grouping** — Certificates and self-signed certificates auto-group by registered domain in the dashboard for cleaner overviews of large fleets
- **Audit Log** — Password-gated audit log of every privileged action (logins, certificate issue/renew/delete, agent enrol/revoke, settings changes) with a 5-minute idle relock
- **DNS Providers** — Cloudflare, TransIP, Hetzner, IONOS, DigitalOcean, Vultr, OVH, AWS Route 53, Google Cloud DNS, and manual validation
- **Multi-Tenant** — Group-based resource isolation with inter-group sharing
- **SSO / OIDC** — Single sign-on via Authentik, Keycloak, Entra ID, or any OpenID Connect provider with auto-provisioning and admin group mapping
- **Email Notifications** — Customizable HTML email templates for certificate events (expiry, renewal, creation, deletion); admins are automatically notified when a new CertDax version is available; group members are reminded when their Kubernetes Operator is a major version behind
- **API** — Full REST API with API key authentication for scripts, CI/CD, and automation
- **Password Reset** — Secure token-based password recovery via email
- **Security** — All customer private keys, ACME credentials, EAB secrets, OIDC/SMTP/DNS credentials, and install tokens are stored in OpenBao (HashiCorp Vault-compatible). Agents and the Kubernetes operator authenticate via Vault AppRole + response-wrapped one-shot enrolment, then identify themselves to the backend with mTLS client certificates issued from an internal PKI. JWT user authentication, hashed agent tokens, CORS configuration, Swagger disabled in production. See [Secret Management (OpenBao)](#secret-management-openbao).

## Tech Stack

| Layer | Technology |
|-------|------------|
| **Frontend** | React, TypeScript, Tailwind CSS, Recharts |
| **Backend** | Python, FastAPI, SQLAlchemy, cryptography |
| **Database** | PostgreSQL (production) / SQLite (development) |
| **Agent** | Go (statically linked, zero dependencies) |
| **K8s Operator** | Go, controller-runtime, Helm |
| **Infrastructure** | Docker, Docker Compose, Kubernetes, Helm, Nginx, OpenBao |

## Quick Start

### Docker Compose

```bash
# Clone into /opt/certdax so the openbao backup/restore docs and the
# suggested cron paths line up out of the box.
sudo git clone <repo> /opt/certdax
sudo chown -R "$USER":"$USER" /opt/certdax
cd /opt/certdax

# One command — generates .env with random secrets and starts the stack.
make up                  # Linux / macOS
# or:
setup.cmd                # Windows (no `make` required)

# Open your browser and create the first admin account. The setup wizard asks
# for the one-time setup token that bootstrap printed (also in .env as
# CERTDAX_SETUP_TOKEN).
```

If you prefer running the steps yourself:

```bash
./bootstrap.sh           # creates .env from .env.example with random
                         # SECRET_KEY and DB_PASSWORD; the OpenBao
                         # master key + root token are generated by
                         # openbao-init on first boot.
docker compose pull
docker compose up -d
```

#### Save your recovery file (do this once, right after first install)

OpenBao auto-unseals from the `openbao-keys` Docker volume. If you ever
lose this host's disk, the per-volume backups are useless without the
unseal shares. Export them once and move the file off-host:

```bash
make recovery-export FILE=~/certdax-recovery.json
# or, encrypted with GPG so the plaintext never hits disk:
./openbao/recovery.sh export - | gpg -e -r you@example.com \
    > certdax-recovery.json.gpg
```

Store the result in your password manager / GPG vault / hardware token.
To restore on a fresh host later:

```bash
git clone <repo> /opt/certdax && cd /opt/certdax
make recovery-restore FILE=~/certdax-recovery.json
docker compose up -d
# openbao-init reads the shares from the file and unseals automatically
```

See [openbao/README-PROD.md](openbao/README-PROD.md) for backup cron,
offsite replication, and optional manual-share hardening.

#### Upgrading

```bash
docker compose pull && docker compose up -d
```

Or verify image signatures first, then upgrade:

```bash
make upgrade
```

`make upgrade` takes a full snapshot of all state **before** touching
anything, so a failed upgrade can be rolled back:

```bash
make snapshot                               # full hot backup -> backups/<stamp>.tar
make restore FILE=backups/<stamp>.tar FORCE=1   # DESTRUCTIVE rollback
```

**One-click updates from the web UI (opt-in).** The easiest way to turn this
on is `./bootstrap.sh`: when it detects Docker Compose it offers to enable
one-click self-update and generates the shared token for you (writing
`COMPOSE_PROFILES=updater` / `UPDATER_URL` / `UPDATER_TOKEN` into `.env`). To
enable it by hand instead, start the stack with the `updater` profile and set
`UPDATER_URL` / `UPDATER_TOKEN` (see `.env.example`). Either way admins can then
apply the latest signed release from the dashboard — the "update
available" badge opens a modal with the release notes and an **Update now**
button. The update is delegated to an isolated `certdax-updater` helper that
takes a full snapshot (rollback with `make restore`), cosign-verifies, pulls
and recreates the CertDax app containers:

```bash
docker compose --profile updater up -d
```

> Tip: add `COMPOSE_PROFILES=updater` to your `.env` so a plain
> `docker compose up -d` keeps the helper running. Otherwise compose stops
> `certdax-updater` whenever you run a compose command without
> `--profile updater`. The helper image is built locally (not pulled).

Kubernetes deployments intentionally keep the manual upgrade path, and
leave backups to the cluster (see [Backups and upgrades (Helm)](#backups-and-upgrades-helm)).

When the `updater` profile is enabled, **Settings → Backups & Restore** lets
admins view snapshots, create one on demand, set the retention policy (keep
last N), and copy the exact `make restore` command for any snapshot.

#### ACME-DNS server (optional)

`certdax-acme-server` is a self-hosted DNS server: it lets CertDax answer DNS
queries itself. Certificates through a DNS provider (Cloudflare, TransIP,
Route 53, …) use `dns-01` without it. You only need it for:

- **Internal DNS**: your own zones and records for the LAN;
- **ACME-DNS (joohoi)**: public Let's Encrypt via one CNAME per name;
- `dns-01` with the **Internal ACME Server** (wildcards, or hosts without
  port 443); that CA issues over `tls-alpn-01` without it.

New installs leave it out, so no DNS port is opened on the host. Turn it on
in `.env` and restart the stack:

```bash
ACME_DNS_SERVER=1            # 0 = not installed
ACME_RESOLVER_DNS_PORT=5353  # host port, UDP + TCP
```

The default port 5353 never clashes with a DNS service on the host
(`systemd-resolved`, `dnsmasq`). Public ACME-DNS and LAN clients of Internal
DNS always ask on port 53: set `ACME_RESOLVER_DNS_PORT=53`, or keep 5353 and
forward port 53 to it with a stream proxy:

```nginx
stream {
    server { listen 53 udp; proxy_pass 127.0.0.1:5353; }
    server { listen 53;     proxy_pass 127.0.0.1:5353; }
}
```

`./bootstrap.sh` and the [install generator](https://certdax.com/install-generator.html)
ask about it. Installs whose `.env` predates this setting keep running the
server on port 53, as before.

Internal DNS forwarders are only used for clients in
`CERTDAX_DNS_RECURSION_ALLOW` (default: private ranges); everyone else gets
REFUSED for names CertDax does not host, and `ANY` is never answered. Behind
a stream proxy every query comes from the proxy, so a proxy on a private
address lets the whole internet use your forwarders: list only your LAN
clients or set `none`. See [Internal DNS](docs/internal-dns.md#who-may-use-the-forwarders).

### Kubernetes / Helm

Deploy CertDax to any Kubernetes cluster with a single Helm command. The chart includes the backend, frontend, and a PostgreSQL database. An Ingress resource is created automatically so your existing reverse proxy (Nginx, HAProxy, Apache, Traefik, etc.) can reach CertDax immediately.

```bash
# 1. Add the Helm repo
helm repo add certdax https://charts.certdax.com
helm repo update

# 2. Install CertDax — the chart auto-generates SECRET_KEY and the
#    Postgres password on first install and preserves them across
#    upgrades (see helm/certdax/templates/secret.yaml). You only
#    have to pass your hostname.
helm install certdax certdax/certdax \
  --namespace certdax --create-namespace \
  --set ingress.host=certdax.example.com \
  --set ingress.className=nginx

# 3. Open your browser and create the first admin account. The setup wizard
#    asks for a one-time setup token; the backend prints it in its log:
kubectl logs deploy/certdax-backend -n certdax | grep 'Setup token'
```

For TLS, add `--set ingress.tls.enabled=true --set ingress.tls.secretName=certdax-tls` (e.g. via cert-manager or the CertDax operator).

Use an external database instead of the built-in PostgreSQL:

```bash
helm install certdax certdax/certdax \
  --namespace certdax --create-namespace \
  --set postgresql.enabled=false \
  --set certdax.externalDatabaseUrl="postgresql://user:pass@db-host:5432/certdax" \
  --set ingress.host=certdax.example.com
```

To override the auto-generated `SECRET_KEY` (e.g. when running multiple
backend replicas across clusters that need to share JWTs), pass
`--set certdax.secretKey=...` or point at a pre-existing Secret with
`--set certdax.existingSecret=my-secret`.

#### Backups and upgrades (Helm)

CertDax does **not** create or restore backups itself when it is deployed
with the Helm chart: there is no counterpart of `make snapshot` /
`make restore` or of the compose updater's pre-upgrade snapshot. Backups
are the job of the cluster. Use your cluster's backup tooling (Velero,
CSI volume snapshots, your storage platform, ...) and make sure it
covers, for the release namespace:

- the PostgreSQL PVC (or your external database),
- the OpenBao data PVC,
- the `<release>-openbao-keys` Secret, kept offline and **apart** from
  the volume backups (see below). Volume backups without it cannot be
  unsealed; stored next to them, anyone with the backups can unseal.

Take a backup before every `helm upgrade`. `helm rollback` only reverts
the manifests (image versions, settings), never the data in the PVCs.

#### Save your recovery file (Helm)

The init Job writes the OpenBao Shamir shares + initial root token to
a Kubernetes Secret named `<release>-openbao-keys` in the release
namespace. This is the chart's equivalent of the compose
`openbao-keys` volume — and it's just as critical: PVC backups of
`openbao-data` are useless without it. Export it once after a
successful install and move it off-cluster:

```bash
# Plain YAML (mode-restricted file system recommended):
kubectl get secret certdax-openbao-keys -n certdax -o yaml \
    > certdax-recovery.yaml

# Or encrypted, never on disk in plaintext:
kubectl get secret certdax-openbao-keys -n certdax -o yaml \
    | gpg -e -r you@example.com > certdax-recovery.yaml.gpg
```

To restore on a fresh cluster: first restore the `openbao-data` PVC
from your backup tooling (Velero, restic, CSI clone, ...), then
re-apply the Secret **before** running `helm install`:

```bash
kubectl create namespace certdax
kubectl apply -f certdax-recovery.yaml -n certdax
helm install certdax certdax/certdax -n certdax ...
```

The init Job detects the already-initialised cluster, skips
re-initialising, and the auto-unseal sidecar replays the shares from
the restored Secret on every pod start. **Restoring only the Secret
without the PVC is not safe** — OpenBao re-initialises against an
empty data dir and the init Job overwrites your restored Secret with
brand new keys.

#### Behind a public reverse proxy (Let's Encrypt + agent mTLS)

When CertDax sits behind your own nginx/HAProxy/Apache that already
terminates a Let's Encrypt cert for the dashboard, agents still need
to reach the **mTLS endpoint** with CertDax's *internal* CA — a
public-CA proxy can never terminate mTLS for them. Use the example
values file shipped with the chart:

```bash
helm install certdax certdax/certdax \
  -n certdax --create-namespace \
  -f helm/certdax/examples/values-reverse-proxy.yaml \
  --set ingress.host=certdax.example.com \
  --set certdax.secretKey="$(openssl rand -hex 32)" \
  --set postgresql.auth.password="$(openssl rand -hex 16)"
```

That file exposes three NodePorts (dashboard HTTP `30080`, mTLS
`30443`, mTLS+PROXY-protocol `30444`), and sets the env vars the
agent install one-liner needs (`AGENT_BACKEND_URL`,
`INSTALL_BOOTSTRAP_URL`, `BEHIND_REVERSE_PROXY`). Edit the file to
point at your real public FQDN and reverse-proxy CIDR, then drop the
sample nginx server / stream blocks at the bottom into your proxy.

#### High-availability install

For production, switch from "single-replica everything" to a
3-node OpenBao raft cluster + multi-replica backend/frontend with
PodDisruptionBudgets, anti-affinity and the auto-unseal sidecar:

```bash
helm install certdax certdax/certdax \
  -n certdax --create-namespace \
  -f helm/certdax/examples/values-ha.yaml \
  --set ingress.host=certdax.example.com \
  --set certdax.secretKey="$(openssl rand -hex 32)" \
  --set postgresql.auth.password="$(openssl rand -hex 16)"
```

The HA values file enables: `openbao.replicaCount=3` with
`storage.type=raft`, `openbao.autoUnseal.enabled=true` (sidecar
that replays unseal keys after pod restarts), backend/frontend
replicas + HPA, hard pod-anti-affinity on raft pods, and zone
topology spread. Requires at least 3 worker nodes.

#### Internal ACME DNS resolver (Helm)

The chart ships an optional `certdax-acme-server` pod — a small Go
service that acts as an authoritative DNS resolver and acme-dns-compatible
HTTP API for ACME `dns-01` challenges. Enable it with:

```bash
helm upgrade certdax certdax/certdax \
  -n certdax \
  --set acmeServer.enabled=true \
  --set acmeServer.resolverDomain=acme.certdax.internal \
  --set acmeServer.resolverIP=10.0.0.50
```

For production, enable mTLS so the acme-server authenticates to the backend
with a Vault-issued client certificate instead of only a shared bearer token.

The `role_id` and `wrap_token` are generated by the CertDax backend in the
same way as for agents and the Kubernetes operator. Open the **Settings →
ACME Server** page in the CertDax dashboard and click **Generate enrolment
credentials**. You will see two values:

- **`role_id`** — a stable identifier for the acme-server's Vault AppRole.
  It is not secret on its own but must be paired with a `secret_id` to log
  in.
- **`wrap_token`** — a *one-time-use*, 10-minute Vault cubbyhole token that
  wraps the `secret_id`. The raw `secret_id` never leaves Vault; the
  acme-server unwraps it on first boot and the token is then permanently
  consumed. If the wrap-token expires before the pod starts, click
  **Regenerate** for a fresh pair.

Copy both values from the dashboard and paste them into the `helm upgrade`
command:

```bash
helm upgrade certdax certdax/certdax \
  -n certdax \
  --set acmeServer.enabled=true \
  --set acmeServer.resolverDomain=acme.certdax.internal \
  --set acmeServer.resolverIP=10.0.0.50 \
  --set acmeServer.vault.addr=https://certdax-openbao:8200 \
  --set acmeServer.vault.roleId=<role_id from dashboard> \
  --set acmeServer.vault.wrapToken=<wrap_token from dashboard> \
  --set acmeServer.vault.caChainPEM="$(kubectl get secret certdax-openbao-keys -n certdax \
      -o jsonpath='{.data.ca-chain}' | base64 -d)"
```

The `caChainPEM` is the internal CA that signed the backend's TLS certificate.
The command above reads it from the bootstrap Secret that Helm created on first
install. You only need to pass it on the very first enrolment; subsequent
reboots reload the CA from the pod's state PVC.

The resolver enrols against OpenBao on startup, caches the cert+key in a
PVC (`/var/lib/certdax-acme-server`), and renews automatically at 50% cert
lifetime. The bearer token (`acmeServer.serverToken`) can be omitted once
mTLS is working but is kept as a fallback during the transition.

For joohoi-mode (UUID-based acme-dns accounts, RFC 0003), also set:

```bash
  --set acmeServer.acmednsAuthZone=auth.certdax.example.com
```

Operators then point `_acme-challenge.<fqdn> CNAME <uuid>.auth.certdax.example.com`
in their public DNS and CertDax handles the rest without delegating to an
external acme-dns instance.

**Key Helm values for the ACME resolver:**

| Value | Default | Description |
|---|---|---|
| `acmeServer.enabled` | `false` | Deploy the acme-server pod |
| `acmeServer.resolverDomain` | `acme.certdax.internal` | Authoritative zone for `_acme-challenge.*` |
| `acmeServer.resolverIP` | `""` | Reachable IP(s) of the pod (comma-separated v4+v6) |
| `acmeServer.acmednsAuthZone` | `""` | Public auth zone for joohoi-mode (RFC 0003) |
| `acmeServer.serverToken` | `""` | Shared bearer token (auto-generated if empty) |
| `acmeServer.vault.addr` | `""` | OpenBao URL — enables mTLS when set |
| `acmeServer.vault.roleId` | `""` | AppRole role\_id |
| `acmeServer.vault.wrapToken` | `""` | One-time wrap token (clears after first use) |
| `acmeServer.vault.pkiMount` | `pki_internal` | PKI secrets engine mount |
| `acmeServer.vault.pkiRole` | `acme-server` | PKI role name |
| `acmeServer.vault.pkiCertCN` | `acme-server.certdax.internal` | Certificate CN |
| `acmeServer.vault.certTTL` | `24h` | Certificate lifetime |
| `acmeServer.persistence.size` | `10Mi` | PVC size for the mTLS state dir |

### Requesting certificates via the Internal ACME Server

Once the acme-server is running you can obtain certificates from the **internal
OpenBao ACME CA** (`pki_acme`) using any standard ACME client and `dns-01`
validation — no external DNS provider, no per-domain CNAME records.

> **Docker Compose:** `dns-01` needs the optional
> [ACME-DNS server](#acme-dns-server-optional) (`ACME_DNS_SERVER=1`).

#### 1. Enable the resolver and create an EAB credential

Go to **Settings → Internal ACME Server** in the CertDax dashboard, toggle
**Enable resolver**, and then create an EAB credential. You'll receive a
**KID** and an **HMAC** — copy both (the HMAC can be revealed again by admins).

Delegate `_acme-challenge.<yourdomain>` queries to the acme-server IP in your
internal nameserver (BIND forward zone, Unbound local-zone, CoreDNS forward, …).

#### 2. Request a certificate

**lego** requires a storage file that maps each domain to its acme-dns credentials
(lego reads this instead of calling `/register`, which CertDax does not expose):

```json
// /etc/lego/acme-dns.json
{
  "myapp.internal": {
    "username": "<KID>",
    "password": "<HMAC>",
    "fulldomain": "_acme-challenge.myapp.internal",
    "subdomain": "_acme-challenge.myapp.internal",
    "allowfrom": []
  },
  "*.myapp.internal": {
    "username": "<KID>",
    "password": "<HMAC>",
    "fulldomain": "_acme-challenge.myapp.internal",
    "subdomain": "_acme-challenge.myapp.internal",
    "allowfrom": []
  }
}
```

```bash
ACME_DNS_API_BASE=https://<certdax-host>/acme-dns \
ACME_DNS_STORAGE_PATH=/etc/lego/acme-dns.json \
lego \
  --server https://<certdax-host>/v1/pki_acme/acme/directory \
  --eab --kid <KID> --hmac <HMAC> \
  --email ops@example.com \
  --dns acme-dns \
  --dns.propagation-disable-ans \
  -d myapp.internal -d "*.myapp.internal" \
  run
```

**cert-manager** — create a `ClusterIssuer` with `acmeDNS` solver pointing at
`https://<certdax-host>/acme-dns` and the ACME server URL above (see
[docs.certdax.com → Internal ACME Server](https://docs.certdax.com/#internal-acme)
for the full YAML).

> **Directory URL:** `https://<certdax-host>/v1/pki_acme/acme/directory`
> (nginx proxies `/v1/pki_acme/` to OpenBao; direct access: `https://<certdax-host>:8200/v1/pki_acme/acme/directory`)

> **Wildcards** require `dns-01` — the internal ACME server is the recommended
> path for any `*.internal` wildcard because no external DNS delegation is needed.

---

### Let's Encrypt via CertDax acme-dns (public certificates)

certdax-acme-server also works as the `dns-01` backend for **public** ACME CAs such
as Let's Encrypt — no separate joohoi/acme-dns instance needed.

#### 1. Public DNS setup (once per deployment)

Add two records in your public DNS (replace `auth.certdax.example.com` with your
chosen sub-zone):

| Name | Type | Value |
|------|------|-------|
| `ns.auth.certdax.example.com.` | A | Public IP of the CertDax host |
| `auth.certdax.example.com.` | NS | `ns.auth.certdax.example.com.` |

Then set `CERTDAX_ACMEDNS_AUTH_ZONE=auth.certdax.example.com` in `.env` (Docker
Compose) or `acmeServer.acmednsAuthZone=auth.certdax.example.com` (Helm).

With Docker Compose the [ACME-DNS server](#acme-dns-server-optional) must run
(`ACME_DNS_SERVER=1`) and be reachable from the internet on port 53: set
`ACME_RESOLVER_DNS_PORT=53`, or forward public port 53 to its port 5353 with a
stream proxy.

> **Behind NAT or Kubernetes?** Run an nginx `stream {}` proxy on your public IP
> to forward UDP/TCP port 53 to the internal certdax-acme-server host:
> ```nginx
> upstream certdax_dns { server 10.8.3.100:53; }
> server {
>     listen 0.0.0.0:53; listen 0.0.0.0:53 udp;
>     listen [::]:53;    listen [::]:53 udp;
>     proxy_pass certdax_dns;
> }
> ```

#### 2. Create an acme-dns account

Go to **Settings → DNS Providers → ACME-DNS (built-in / joohoi)** and click
**Register account**. Copy the `username`, `password`, `fulldomain`, and `subdomain`
(UUID) — the password is shown only once.

#### 3. Add a CNAME per domain (once, permanent)

```dns
_acme-challenge.myapp.example.com. CNAME <uuid>.auth.certdax.example.com.
```

#### 4. Run lego

```json
// /etc/lego/acme-dns.json
{
  "myapp.example.com": {
    "username": "<username>",
    "password": "<password>",
    "fulldomain": "<uuid>.auth.certdax.example.com",
    "subdomain": "<uuid>",
    "allowfrom": []
  }
}
```

```bash
ACME_DNS_API_BASE=https://<certdax-host>/acme-dns \
ACME_DNS_STORAGE_PATH=/etc/lego/acme-dns.json \
lego \
  --server https://acme-v02.api.letsencrypt.org/directory \
  --email ops@example.com \
  --dns acme-dns \
  -d myapp.example.com \
  run
```

No `--eab` flags — Let's Encrypt does not use External Account Binding.
See [docs.certdax.com → Let's Encrypt via CertDax acme-dns](https://docs.certdax.com/#public-acme)
for the full setup guide including cert-manager and nginx stream proxy config.

## Development Setup

**Backend:**
```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip3 install -r requirements.txt

# Create a .env for development
cat > .env << EOF
SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(64))")
CORS_ORIGINS=http://localhost:5173
FRONTEND_URL=http://localhost:5173
DEBUG=true
EOF

uvicorn app.main:app --reload --port 8000
```

**Frontend:**
```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 in your browser.

## First Use

1. Open the application and create the first admin account. The setup wizard first asks for the **one-time setup token**, so that nobody else can claim a fresh install. Find it in the output of `bootstrap.sh`/`install.sh`, as `CERTDAX_SETUP_TOKEN` in `.env`, or in the backend log: `docker compose logs backend | grep 'Setup token'` (Kubernetes: `kubectl logs deploy/<release>-backend | grep 'Setup token'`). After the first admin exists the token has no use anymore.
2. Go to **Settings** → configure SMTP for email notifications (optional)
3. Go to **Settings** → configure OIDC/SSO for single sign-on (optional)
4. Go to **Providers** and add a DNS provider (e.g. Cloudflare) and/or Certificate Authority
5. Go to **Certificates** → **New certificate** and request your first ACME certificate
6. Go to **Self-Signed** to generate internal certificates or create a CA
7. (Optional) Set up **Agents** and install the deploy agent on your servers — see [Linux](#linux-deploy-agent) or [Windows](#windows-deploy-agent)
8. (Optional) Go to **API** to create API keys for scripting and automation

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `SECRET_KEY` | Yes | — | JWT signing key. Must be identical across all replicas |
| `ENCRYPTION_KEY` | Recommended | Auto-generated | Encryption key for private keys and secrets. **Must be identical** across replicas |
| `DB_PASSWORD` | Docker only | — | PostgreSQL password (Docker Compose sets up the database automatically) |
| `DATABASE_URL` | No | `sqlite:///./data/certdax.db` | Database connection string. Use PostgreSQL for production |
| `ACME_CONTACT_EMAIL` | No | `admin@example.com` | Contact email for ACME certificate requests |
| `JWT_EXPIRY_MINUTES` | No | `60` | JWT token lifetime in minutes |
| `RENEWAL_CHECK_HOURS` | No | `12` | How often to check for certificates needing renewal |
| `RENEWAL_THRESHOLD_DAYS` | No | `30` | Default days before expiry to trigger auto-renewal |
| `CORS_ORIGINS` | Yes | — | Comma-separated list of allowed frontend origins |
| `API_BASE_URL` | No | Auto-detected | Public backend URL (used in agent install scripts) |
| `FRONTEND_URL` | Yes | — | Public frontend URL (used in password reset emails) |
| `AGENT_BINARIES_DIR` | No | `agent-dist` | Directory containing agent binaries |
| `DEBUG` | No | `false` | Enable Swagger/OpenAPI docs at `/docs` and `/redoc` |
| `VAULT_ADDR` | No | `http://openbao:8200` | URL the **backend** uses to reach OpenBao on the internal Docker / Kubernetes network |
| `VAULT_AGENT_ADDR` | No | *(derived)* | Externally-reachable Vault URL handed to remote agents and K8s operators. If left empty, CertDax derives `${public_url}/openbao` from the URL the dashboard is opened on, so agents reach Vault through the same TLS port and hostname as the API |
| `VAULT_TRANSIT_MOUNT` | No | `transit` | OpenBao Transit mount path (used for `customer-certs` and `install-tokens` keys) |

## Secret Management (OpenBao)

CertDax stores **no plaintext secrets in its database**. Every customer private key, ACME account key, EAB credential, DNS / SMTP / OIDC credential, and short-lived install token is held in [OpenBao](https://openbao.org) (an open-source, Vault-compatible secret store). OpenBao ships as a regular service in `docker-compose.yml` and as a sub-chart in the Helm release — there is no separate install step.

### What lives where

| Engine | Mount | Purpose |
|--------|-------|---------|
| **PKI** | `pki_internal/` | Internal Root CA + roles (`agent`, `operator`, `frontend`) used to issue mTLS client certificates and the public TLS cert nginx serves. |
| **Transit** | `transit/customer-certs` | AES-256-GCM key that wraps every certificate's private key. The DB column `private_key_pem_encrypted` only ever holds `vault:v1:<ciphertext>`. |
| **Transit** | `transit/install-tokens` | Ed25519 signing key for short-lived install bearer tokens — the backend never holds the private key, it asks OpenBao to sign each token. |
| **KV v2** | `secret/` | Encrypted-at-rest storage for OIDC, SMTP, DNS-provider, and ACME EAB credentials. |
| **AppRole** | `auth/approle/` | Per-agent and per-operator roles with response-wrapped, single-use `secret_id`s. |

### How agents authenticate

```
        ┌─────────────┐  1. Wrap-token + role_id (one-shot, 10 min)
UI ─────►   Backend   ├──────────────────────────────────────────────┐
        └──────┬──────┘                                              │
               │ 4. mTLS heartbeats                                   ▼
               │                                          ┌──────────────────┐
               │                                          │  Agent / K8s op   │
               │                                          │  on customer host │
               │                                          └──────────┬────────┘
               │                                                     │
               │                                  2. unwrap + login  │
               │                                  3. issue mTLS cert │
               │                                                     ▼
               │                                          ┌──────────────────┐
               └──────────────────────── transit / pki ──►│     OpenBao      │
                                                          └──────────────────┘
```

1. The dashboard creates a new agent / K8s operator. The backend mints a per-target Vault policy + AppRole and asks Vault to **response-wrap** a one-shot `secret_id` (TTL 10 min, single use). The raw `secret_id` never touches the backend.
2. The agent / operator unwraps the wrap-token, performs `auth/approle/login`, and uses the resulting Vault token to request its own mTLS client certificate from `pki_internal/issue/agent` (or `…/operator`).
3. From that point on, the agent / operator authenticates to the backend **only** with its mTLS certificate. No long-lived bearer tokens. The CN encodes the agent / operator id (`<id>.agents.certdax.internal` or `<id>.operators.certdax.internal`), which the backend matches against the database row.
4. Heartbeats and certificate-fetch calls go over the same mTLS tunnel through nginx, which validates the client cert against the internal CA before forwarding to the backend.

If the wrap-token expires before the agent unwraps it, hit **Re-enroll** in the dashboard for a fresh one-shot bundle. The old AppRole is dropped and the previous mTLS certificate is revoked.

### Certificate rotation

Once enrolled, the agent and the Kubernetes operator both **rotate their own mTLS client certificate automatically** at 50% of its lifetime (typically every ~36h for a 72h cert) by re-issuing from `pki_internal/issue/{agent,operator}` with the AppRole token. The current cert + key live in the on-host **state directory** (`/var/lib/certdax/` on Linux, `C:\ProgramData\CertDax\state` on Windows), **not** in `config.yaml`.

The `ca_chain_pem` block embedded in `config.yaml` is the long-lived internal Root CA (10-year lifetime) used as the trust anchor for verifying the backend. It is static and only changes if you re-enroll the agent against a CertDax instance with a different internal CA.

### One inbound endpoint

For remote agents and K8s operators in disconnected clusters, OpenBao is exposed at `https://<your-host>/openbao/` — reverse-proxied by the same nginx instance that serves the API. There is exactly **one** mTLS port to whitelist on a firewall (`10443` by default). The backend itself talks to OpenBao directly over the internal Docker network and never via this proxy.

### Storage backend

| Mode | Backend | Persistence |
|------|---------|-------------|
| `docker compose` (default) | OpenBao **dev mode** (in-memory) | State is lost on `docker compose down -v`. Designed for evaluation and CI. |
| Helm / production | OpenBao **Raft HA** with 3 replicas | Encrypted-at-rest, auto-unsealed via Kubernetes Auth. See `helm/certdax/values.yaml`. |

> ⚠️ Running the dev-mode container in production is unsupported. Use the Helm chart (or your own production OpenBao cluster pointed to via `VAULT_ADDR`) for any non-evaluation deployment.

### Operator notes

- `bao status` and `bao audit list` work inside the OpenBao container (`docker compose exec openbao …`).
- The backend's full Vault ACL is generated by `backend/app/bootstrap/vault.py` on every start; no manual policy management.
- A periodic transit `rewrap` job upgrades older ciphertexts to the latest key version after a rotation — no downtime, no DB migration.

## Linux Deploy Agent

The deploy agent is a statically compiled Go binary that runs on any Linux distribution without dependencies. Available for **amd64**, **arm64**, **arm** and **386** architectures. A [Windows agent](#windows-deploy-agent) is also available (see below).

### Quick Install

```bash
# On the target server (as root)
cd agent/
sudo ./install.sh
```

This automatically detects the architecture, copies the binary to `/usr/local/bin/certdax-agent`, creates the config directory and installs the systemd service.

### Manual Installation

```bash
# Choose the correct binary for your architecture
# Options: certdax-agent-linux-amd64, -arm64, -arm, -386
sudo install -m 755 dist/certdax-agent-linux-amd64 /usr/local/bin/certdax-agent

# Create config directory and configure
sudo mkdir -p /etc/certdax
sudo cp config.example.yaml /etc/certdax/config.yaml
sudo chmod 600 /etc/certdax/config.yaml
sudo nano /etc/certdax/config.yaml

# Install systemd service
sudo cp certdax-agent.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now certdax-agent
```

### Agent CLI Commands

The `certdax-agent` binary supports a few CLI commands that work the same on Linux and Windows:

```bash
certdax-agent --version          # Print version and exit
certdax-agent --logs             # Stream live logs (journalctl on Linux, log file on Windows)
sudo certdax-agent --uninstall   # Stop the service and remove binary, config and certs
```

On Windows, run `--logs` and `--uninstall` from an **elevated PowerShell** (Run as Administrator). On Linux, both require `sudo` (or root) for `--uninstall`; `--logs` works for any user that can read the journal.

In addition to the system journal / Event Log, the agent always writes a **persistent on-disk log** at `/var/log/certdax-agent.log` (Linux) or `C:\ProgramData\CertDax\logs\certdax-agent.log` (Windows). The log is rotated weekly (Sunday 02:00 local time), so `--logs` keeps working even after a service restart or a journald purge.

### Usage Without Config File

```bash
certdax-agent --api-url https://certdax.example.com --token YOUR_AGENT_TOKEN

# Or via environment variables
export CERTDAX_API_URL=https://certdax.example.com
export CERTDAX_AGENT_TOKEN=your-token
certdax-agent
```

### Building From Source

```bash
cd agent/

# Build for all platforms
make all

# Or build for current platform only
make build

# Binaries are in dist/
ls -la dist/
```

## Windows Deploy Agent

The Windows agent is the same statically compiled Go binary, packaged for Windows. Available for **x64 (amd64)**, **ARM64**, and **x86 (32-bit)** architectures.

### Prerequisites

- Windows 10 / Windows Server 2016 or later
- PowerShell 5.1 or later (pre-installed on all supported Windows versions)
- An elevated (Administrator) PowerShell session

> **Microsoft Defender Tamper Protection:** the installer is compatible with Tamper Protection enabled. Since v2.1.8 the script uses `certutil.exe -addstore` to import the internal CA into the Trusted Root + Trusted Publishers stores, which works through Tamper Protection. (The older `Import-Certificate` PowerShell cmdlet was blocked by Tamper Protection on hardened hosts and produced an opaque `Access is denied` error.)

### Quick Install — PowerShell One-Liner (Recommended)

The easiest way is to use the PowerShell one-liner from the CertDax UI:

1. Go to **Agents** in the CertDax dashboard
2. Click **Add agent** and select **Windows** as the OS type
3. Select a **Self-Signed CA** to code-sign the agent binary (this suppresses SmartScreen warnings)
4. Fill in the agent name and hostname, then click **Create**
5. Click the **Install** button on the newly created agent
6. Copy the PowerShell one-liner and run it in an **elevated PowerShell** session on the target machine

```powershell
# Example (actual command comes from the UI with a pre-embedded token):
iwr -useb "https://certdax.example.com/api/agents/1/install/windows-script?ca_id=1&token=..." | iex
```

The script will:
- Automatically detect the CPU architecture (amd64 / ARM64 / x86)
- Download and verify the signed agent binary
- Install it to `C:\ProgramData\CertDax\certdax-agent.exe`
- Create the configuration file at `C:\ProgramData\CertDax\config.yaml`
- Register and start a **Windows Service** (`CertDaxAgent`) set to start automatically

> **Note:** The NSIS setup wizard (`.exe`) installs the binary to `C:\Program Files\CertDax\` instead.

### Manual Installation

If you prefer to install without running a remote script:

**1. Download the binary**

Download `certdax-agent-windows-amd64.exe` (or `arm64` / `386`) from the CertDax UI:

- Go to **Agents** → your agent → **Install** → *Advanced / scripted install options* → **certdax-agent.exe (signed)**

**2. Place the binary**

```powershell
# Run as Administrator
New-Item -ItemType Directory -Force "C:\ProgramData\CertDax"
Move-Item certdax-agent-windows-amd64.exe "C:\ProgramData\CertDax\certdax-agent.exe"
```

**3. Create the configuration file**

```powershell
New-Item -ItemType Directory -Force "C:\ProgramData\CertDax"

@"
api_url: "https://certdax.example.com"
agent_token: "your-agent-token-here"
poll_interval: 30
"@ | Set-Content "C:\ProgramData\CertDax\config.yaml"
```

The agent token is shown when you create the agent in the UI. You can also retrieve it from **Agents** → your agent → **Token**.

**4. Install as a Windows Service**

```powershell
# Create the service
New-Service -Name "CertDaxAgent" `
            -DisplayName "CertDax Deploy Agent" `
            -Description "Deploys certificates from CertDax to this machine" `
            -BinaryPathName '"C:\ProgramData\CertDax\certdax-agent.exe" --config "C:\ProgramData\CertDax\config.yaml"' `
            -StartupType Automatic

# Start the service
Start-Service CertDaxAgent

# Verify it is running
Get-Service CertDaxAgent
```

### Managing the Service

```powershell
# View service status
Get-Service CertDaxAgent

# Stop / Start / Restart
Stop-Service CertDaxAgent
Start-Service CertDaxAgent
Restart-Service CertDaxAgent

# View recent log output (Windows Event Log)
Get-EventLog -LogName Application -Source CertDaxAgent -Newest 20

# Uninstall
Stop-Service CertDaxAgent
Remove-Service CertDaxAgent           # PowerShell 6+ / Windows Server 2019+
# Or on older systems:
sc.exe delete CertDaxAgent
```

### Alternative Install Methods

| Method | When to use |
|--------|-------------|
| **PowerShell one-liner** | Interactive install on a single machine — recommended |
| **Windows Installer (.exe)** | UI-driven wizard; SmartScreen may warn, right-click → Properties → Unblock if needed |
| **PowerShell script (.ps1)** | Scripted/RMM deployments (e.g. Intune, PDQ, Ansible) |
| **Manual binary** | Air-gapped or policy-restricted environments |

All options are available in the **Install** modal of each agent in the CertDax dashboard.

### SmartScreen & Code Signing

Binaries downloaded through the browser may be blocked by Windows SmartScreen. The recommended workaround is to use the **PowerShell one-liner**, which downloads the binary directly from PowerShell and bypasses the browser mark-of-the-web. Alternatively:

- Install the **signing CA** as a Trusted Root on the target machine before downloading the binary — SmartScreen will then trust it automatically
- Right-click the downloaded `.exe` → **Properties** → **Unblock** → **OK**

### Certificate Deployment Path

By default the agent deploys certificates to:

```
C:\ProgramData\CertDax\certs\
```

You can change this in the **Deploy path** field when creating the agent in the UI, or directly in `config.yaml`.

## Ansible / Unattended Bootstrap

For fleet-wide rollouts, CertDax ships two **API-key-driven bootstrap installers** that auto-detect the host's identity and create the agent server-side without manual UI interaction. The backend serves them publicly at:

| URL | OS |
|-----|----|
| `GET {CERTDAX_URL}/api/agents/install/ansible.sh`  | Linux  |
| `GET {CERTDAX_URL}/api/agents/install/ansible.ps1` | Windows |
| `GET {CERTDAX_URL}/api/agents/install/ansible-uninstall.sh`  | Linux (cleanup) |
| `GET {CERTDAX_URL}/api/agents/install/ansible-uninstall.ps1` | Windows (cleanup) |

What the scripts do:

1. **Detect identity** — read the system FQDN, derive the agent name from the first label (e.g. `dietpi.local` → name `dietpi`, `WIN-FOO.corp.local` → `WIN-FOO`).
2. **Create the agent** via `POST /api/agents` using your API key (CertDax → API Keys).
3. **Download + execute** the existing per-agent install script (same flow as clicking *Install* in the dashboard).

### Linux example

```yaml
- hosts: linux_servers
  become: true
  tasks:
    - name: Install CertDax agent
      ansible.builtin.shell: |
        curl -fsSL -H "Authorization: Bearer {{ certdax_api_key }}" \
             "{{ certdax_url }}/api/agents/install/ansible.sh" \
          | env CERTDAX_URL="{{ certdax_url }}" \
                CERTDAX_API_KEY="{{ certdax_api_key }}" sh
      args:
        creates: /usr/local/bin/certdax-agent
```

### Windows example

```yaml
- hosts: windows_servers
  tasks:
    - name: Install CertDax agent
      ansible.windows.win_powershell:
        script: |
          $env:CERTDAX_URL     = '{{ certdax_url }}'
          $env:CERTDAX_API_KEY = '{{ certdax_api_key }}'
          $env:CERTDAX_CA_ID   = '{{ certdax_code_signing_ca_id }}'
          [Net.ServicePointManager]::SecurityProtocol = `
            [Net.SecurityProtocolType]::Tls12 -bor [Net.SecurityProtocolType]::Tls13
          iwr "$env:CERTDAX_URL/api/agents/install/ansible.ps1" -UseBasicParsing `
              -Headers @{ Authorization = "Bearer $env:CERTDAX_API_KEY" } `
            | Select-Object -ExpandProperty Content | Invoke-Expression
```

`CERTDAX_CA_ID` is the ID of a self-signed CA used to **code-sign the agent .exe** (find it in *CertDax → Self-Signed Certificates*). Keeping it out of the script and only in your Ansible vault means a leaked script body alone is useless to an attacker — they still don't know which CA your fleet trusts.

### Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `CERTDAX_URL` | *required* | Backend base URL |
| `CERTDAX_API_KEY` | *required* | API key with agent-create permission |
| `CERTDAX_CA_ID` | *required (Windows only)* | Code-signing CA for the agent .exe |
| `CERTDAX_NAME` | first label of hostname | Override the auto-detected agent name |
| `CERTDAX_HOSTNAME` | system FQDN | Override the hostname stored on the agent |
| `CERTDAX_DEPLOY_PATH` | `/etc/ssl/certs` (Linux) / `C:\ProgramData\CertDax\certs` (Windows) | Where the agent writes deployed certs |
| `CERTDAX_GROUPS` | *unset* | Comma-separated agent-group names. Groups are auto-created. Pairs nicely with Ansible's `group_names` magic variable to mirror your inventory layout into CertDax (e.g. `webservers,prod`). |

Source for both scripts lives in [`agent/ansible/`](agent/ansible/) — for air-gapped environments you can vendor them via `ansible.builtin.script` / `ansible.windows.win_copy` instead of fetching them at runtime.

### Uninstalling

Two matching uninstaller scripts (`uninstall.sh` / `uninstall.ps1`) stop and remove the service, delete the binary, config and state directories, and — if `CERTDAX_URL` + `CERTDAX_API_KEY` are provided — also delete the matching agent record from the CertDax dashboard so you don't have to clean up by hand. The agent is matched by **name** first, falling back to **hostname** (both default to the host's auto-detected values, the same logic the installer uses).

```yaml
# Linux
- hosts: linux_servers
  become: true
  tasks:
    - name: Uninstall CertDax agent
      ansible.builtin.shell: |
        curl -fsSL -H "Authorization: Bearer {{ certdax_api_key }}" \
             "{{ certdax_url }}/api/agents/install/ansible-uninstall.sh" \
          | env CERTDAX_URL="{{ certdax_url }}" \
                CERTDAX_API_KEY="{{ certdax_api_key }}" sh

# Windows
- hosts: windows_servers
  tasks:
    - name: Uninstall CertDax agent
      ansible.windows.win_powershell:
        script: |
          $env:CERTDAX_URL     = '{{ certdax_url }}'
          $env:CERTDAX_API_KEY = '{{ certdax_api_key }}'
          [Net.ServicePointManager]::SecurityProtocol = `
            [Net.SecurityProtocolType]::Tls12 -bor [Net.SecurityProtocolType]::Tls13
          iwr "$env:CERTDAX_URL/api/agents/install/ansible-uninstall.ps1" -UseBasicParsing `
              -Headers @{ Authorization = "Bearer $env:CERTDAX_API_KEY" } `
            | Select-Object -ExpandProperty Content | Invoke-Expression
```

Add `--keep-remote` / `-KeepRemote` to skip the API delete (local cleanup only) or `--keep-local` / `-KeepLocal` to only remove the record from CertDax without touching the host.

## Kubernetes Operator

The CertDax Kubernetes Operator runs in your cluster and synchronises certificates from CertDax into standard `kubernetes.io/tls` secrets. It supports Traefik IngressRoute, Nginx Ingress, and any controller that reads TLS secrets.

### Installation

Open the **K8s Operators** page in the dashboard, click **Add operator**, and copy the generated `helm install` snippet. The snippet bundles the one-shot Vault `wrap_token`, `role_id`, internal CA chain and `vault_addr` — the operator unwraps it on startup, performs an AppRole login, and issues itself an mTLS client certificate from the internal PKI. From that point on the operator authenticates to the backend exclusively over mTLS; there is no long-lived API key. The wrap-token is single-use and expires in 10 minutes — hit *Re-enroll* in the UI for a fresh bundle if it expires.

The snippet looks like this (values populated by the dashboard):

```bash
helm repo add certdax https://charts.certdax.com
helm repo update
helm install certdax-operator certdax/certdax-operator \
  --namespace certdax-system --create-namespace \
  --set certdax.apiUrl=https://certdax.example.com/api \
  --set vault.enabled=true \
  --set vault.addr=https://certdax.example.com/openbao \
  --set vault.roleId=<role-id> \
  --set vault.wrapToken=<one-shot-wrap-token> \
  --set vault.commonName=<operator-cn> \
  --set-file certdax.caBundle=ca.pem
```

> Air-gapped or disconnected clusters only need outbound HTTPS to the single CertDax `10443` endpoint — `/api` and `/openbao/` share the same TLS terminator.

### Deploy an Existing Certificate

Reference a certificate that already exists in CertDax by its ID:

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: webapp-cert
spec:
  certificateId: 42
  type: acme
  secretName: webapp-tls
```

### Request a Self-Signed Certificate via YAML

Omit `certificateId` (or set it to `0`) and add a `request` block. The operator creates the certificate in CertDax and syncs the TLS secret automatically.

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: my-selfsigned
spec:
  type: selfsigned
  secretName: my-selfsigned-tls
  request:
    commonName: myapp.internal
    sanDomains: "myapp.internal,*.myapp.internal"
    validityDays: 365
    autoRenew: true
```

### Request a CA-Signed Certificate via YAML

Sign the certificate with an existing CA managed in CertDax:

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: ca-signed-cert
spec:
  type: selfsigned
  secretName: ca-signed-tls
  includeCA: true
  request:
    commonName: api.internal.example.com
    sanDomains: "api.internal.example.com,grpc.internal.example.com"
    caId: 3          # CA certificate ID from CertDax
    validityDays: 90
    autoRenew: true
```

### Request an ACME Certificate via YAML

Request a publicly trusted certificate via Let's Encrypt or another ACME CA:

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: public-cert
spec:
  type: acme
  secretName: public-tls
  request:
    commonName: www.example.com
    sanDomains: "www.example.com,example.com"
    providerId: 1       # ACME provider ID from CertDax
    dnsProviderId: 1    # DNS provider ID for dns-01 challenge
    autoRenew: true
```

> **Note:** ACME certificates require DNS validation. The operator retries automatically until the certificate is issued.

### Request a Self-Signed CA Certificate via YAML

Create a brand new Certificate Authority from YAML with `isCA: true`. You can then reference this CA's ID in other certificate requests using `caId`.

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: internal-ca
spec:
  type: selfsigned
  secretName: internal-ca-tls
  includeCA: true
  request:
    commonName: My Internal CA
    isCA: true
    validityDays: 3650
    autoRenew: false
```

> **Note (v2.3.0+):** When the referenced certificate is a CA, the operator materialises an `Opaque` secret containing only `ca.crt` (no `tls.key`). The CA private key never leaves CertDax. Mount the secret with a `subPath: ca.crt` to use it as a trust anchor inside pods.

> **Tip:** After creation, check `kubectl describe cdxcert internal-ca` to find the assigned `certificateId` in the status. Use that ID as `caId` in other certificate requests.

### Request Block Fields

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `commonName` | string | *required* | Primary domain / CN |
| `sanDomains` | string | `""` | Comma-separated SANs |
| `providerId` | int | — | ACME provider ID (required for `type: acme`) |
| `dnsProviderId` | int | — | DNS provider ID for dns-01 challenge (required for `type: acme`) |
| `caId` | int | — | CA certificate ID (for CA-signed self-signed) |
| `isCA` | bool | `false` | Create a CA certificate instead of a regular certificate |
| `autoRenew` | bool | `true` | Enable automatic renewal |
| `validityDays` | int | `365` | Validity period (self-signed only) |

See the [full documentation](https://certdax.com/docs.html#k8s-overview) for Traefik/Nginx quick starts, TLSStore, dashboard integration, and troubleshooting.

## DNS Provider Configuration

### Cloudflare
```json
{
  "api_token": "your-cloudflare-api-token"
}
```
Create an API token in Cloudflare with `Zone:DNS:Edit` permissions.

### TransIP
```json
{
  "login": "your-transip-login",
  "private_key": "-----BEGIN RSA PRIVATE KEY-----\n...\n-----END RSA PRIVATE KEY-----"
}
```
Generate a key pair in the TransIP control panel.

### Hetzner
```json
{
  "api_token": "your-hetzner-cloud-api-token"
}
```
Create an API token with **Read & Write** permission in the Hetzner Console: select the project that holds the DNS zone, then go to Security → API Tokens. Tokens from the old DNS Console (dns.hetzner.com) no longer work, because Hetzner shut down that API in May 2026.

An existing Hetzner provider keeps failing until its token is replaced. The dashboard has no edit form for DNS provider credentials, so update the token through the API: `PUT /api/providers/dns/{id}` with `{"credentials": {"api_token": "<cloud-api-token>"}}`.

### IONOS
```json
{
  "api_key": "your-ionos-api-key"
}
```
Create an API key in the IONOS developer portal (https://developer.hosting.ionos.com/keys). Use the full key in `prefix.secret` form.

### DigitalOcean
```json
{
  "api_token": "your-digitalocean-api-token"
}
```
Create a personal access token in the DigitalOcean control panel with read/write scope.

### Vultr
```json
{
  "api_key": "your-vultr-api-key"
}
```
Create an API key in the Vultr customer portal.

### OVH
```json
{
  "endpoint": "ovh-eu",
  "application_key": "your-app-key",
  "application_secret": "your-app-secret",
  "consumer_key": "your-consumer-key"
}
```
Generate credentials at https://api.ovh.com/createToken/.

### AWS Route 53
```json
{
  "access_key_id": "AKIAIOSFODNN7EXAMPLE",
  "secret_access_key": "your-secret-access-key",
  "region": "us-east-1"
}
```
Create an IAM user with `route53:ChangeResourceRecordSets` and `route53:ListHostedZones` permissions.

### Google Cloud DNS
```json
{
  "project_id": "your-gcp-project-id",
  "service_account_json": "{...}"
}
```
Create a service account with the `DNS Administrator` role and export the JSON key.

### Manual
```json
{}
```
With manual validation, DNS records are shown in the server logs.

## Reverse Proxy

By default CertDax listens on port **8081** (HTTP). Place a reverse proxy in front for SSL termination. The examples below assume CertDax runs on `127.0.0.1:8081`.

### Nginx

```nginx
server {
    listen 443 ssl http2;
    server_name certdax.example.com;

    ssl_certificate     /etc/ssl/certs/certdax.pem;
    ssl_certificate_key /etc/ssl/private/certdax.key;

    location / {
        proxy_pass http://127.0.0.1:8081;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 300s;
        client_max_body_size 10m;
    }
}

server {
    listen 80;
    server_name certdax.example.com;
    return 301 https://$host$request_uri;
}
```

### Apache2

Enable the required modules first:

```bash
sudo a2enmod proxy proxy_http ssl rewrite headers
sudo systemctl restart apache2
```

```apache
<VirtualHost *:443>
    ServerName certdax.example.com

    SSLEngine On
    SSLCertificateFile    /etc/ssl/certs/certdax.pem
    SSLCertificateKeyFile /etc/ssl/private/certdax.key

    ProxyPreserveHost On
    ProxyPass / http://127.0.0.1:8081/
    ProxyPassReverse / http://127.0.0.1:8081/

    RequestHeader set X-Forwarded-Proto "https"
    RequestHeader set X-Forwarded-Port "443"
</VirtualHost>

<VirtualHost *:80>
    ServerName certdax.example.com
    RewriteEngine On
    RewriteRule ^(.*)$ https://%{HTTP_HOST}$1 [R=301,L]
</VirtualHost>
```

### HAProxy

```haproxy
frontend https_in
    bind *:443 ssl crt /etc/haproxy/certs/certdax.pem
    bind *:80
    http-request redirect scheme https unless { ssl_fc }

    default_backend certdax

backend certdax
    option httpchk GET /health
    http-request set-header X-Forwarded-Proto https if { ssl_fc }
    server certdax 127.0.0.1:8081 check
```

> **Note:** Set `CORS_ORIGINS` and `FRONTEND_URL` in your `.env` to the public URL (e.g. `https://certdax.example.com`).

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/auth/register` | POST | Create first admin account (needs the one-time `setup_token`) |
| `/api/auth/login` | POST | Login |
| `/api/certificates` | GET | List ACME certificates |
| `/api/certificates/request` | POST | Request new ACME certificate |
| `/api/certificates/{id}/renew` | POST | Renew ACME certificate |
| `/api/providers/cas` | GET | List Certificate Authorities |
| `/api/providers/dns` | GET/POST | Manage DNS providers |
| `/api/self-signed` | GET | List self-signed certificates (filter: `?is_ca=true`, `?search=`) |
| `/api/self-signed` | POST | Create self-signed or CA-signed certificate |
| `/api/self-signed/{id}` | GET | Get certificate details (incl. PEM) |
| `/api/self-signed/{id}` | DELETE | Delete certificate (`?force=true` to force) |
| `/api/self-signed/{id}/renew` | POST | Renew certificate (`?validity_days=365`) |
| `/api/self-signed/{id}/parsed` | GET | Parsed X.509 certificate details |
| `/api/self-signed/{id}/download/zip` | GET | Download cert + key as ZIP |
| `/api/self-signed/{id}/download/pem/{type}` | GET | Download PEM (type: `certificate`, `privatekey`, `combined`, `chain`, `ca`) |
| `/api/self-signed/{id}/download/pfx` | GET | Download as PFX/PKCS#12 |
| `/api/agents` | GET/POST | Manage deploy agents |
| `/api/agent-groups` | GET/POST | Manage agent groups |
| `/api/agent/poll` | GET | Agent: fetch pending deployments |
| `/api/agent/heartbeat` | POST | Agent: heartbeat |

### Self-Signed Certificate API Examples

**Create a self-signed certificate:**

```bash
curl -X POST https://certdax.example.com/api/self-signed \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "common_name": "myserver.local",
    "san_domains": ["*.myserver.local"],
    "organization": "MyCompany",
    "country": "NL",
    "key_type": "ec",
    "key_size": 256,
    "validity_days": 365
  }'
```

**Create a CA certificate:**

```bash
curl -X POST https://certdax.example.com/api/self-signed \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "common_name": "My Internal CA",
    "organization": "MyCompany",
    "country": "NL",
    "key_type": "ec",
    "key_size": 256,
    "validity_days": 3650,
    "is_ca": true
  }'
```

**Sign a certificate with an existing CA:**

```bash
curl -X POST https://certdax.example.com/api/self-signed \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "common_name": "app.internal",
    "san_domains": ["app.internal", "api.internal"],
    "organization": "MyCompany",
    "key_type": "ec",
    "key_size": 256,
    "validity_days": 365,
    "ca_id": 1
  }'
```

> **Note:** Set `ca_id` to the ID of a certificate created with `is_ca: true`. The certificate will be signed by that CA instead of being self-signed. The CA chain is automatically included in ZIP and PFX downloads.

## Scaling (Docker Swarm / Kubernetes)

CertDax supports horizontal scaling with multiple backend replicas. The following mechanisms ensure cluster safety:

- **Distributed locking** — Scheduled tasks (renewal checks, expiry checks) use database-backed locks so only one instance executes them at a time
- **Atomic status transitions** — Certificate processing uses atomic database updates to prevent race conditions between replicas
- **Stateless API** — JWT authentication is stateless; any replica can serve any request
- **PostgreSQL required** — SQLite only supports single-node; use PostgreSQL for multi-node

### Requirements for multi-node

| Setting | Why |
|---------|-----|
| `ENCRYPTION_KEY` | **Must be identical** across all replicas. Without it, each node generates its own key and encrypted data becomes unreadable across nodes |
| `SECRET_KEY` | Must be identical across all replicas for JWT validation |
| `DATABASE_URL` | Must point to a shared PostgreSQL instance |
| Agent binaries | Built into the Docker image (`backend/agent-dist/`). Copy them from `agent/dist/` before building |

### Docker Swarm example

```bash
# Build and push images
docker compose build
docker tag certdax-backend registry.example.com/certdax-backend:latest
docker tag certdax-frontend registry.example.com/certdax-frontend:latest
docker push registry.example.com/certdax-backend:latest
docker push registry.example.com/certdax-frontend:latest

# Deploy as a stack (scales backend replicas)
docker stack deploy -c docker-compose.yml certdax
docker service scale certdax_backend=3
```

### Kubernetes

The recommended way to deploy CertDax on Kubernetes is with the **Helm chart** — see [Quick Start (Kubernetes / Helm)](#quick-start-kubernetes--helm). The chart handles secrets, PostgreSQL, Ingress, and multi-replica backends automatically.

Alternatively, use the Docker images with a standard deployment. Key points:
- Store `SECRET_KEY`, `ENCRYPTION_KEY`, `DB_PASSWORD` in a K8s Secret
- Use a `Deployment` with multiple replicas for the backend
- Point `DATABASE_URL` to a managed PostgreSQL (e.g. CloudSQL, RDS, or an in-cluster instance)
- Copy agent binaries into `backend/agent-dist/` before building the image

### Testing Autoscaling (Podman + Kind)

The Helm chart includes optional `HorizontalPodAutoscaler` resources for the backend and frontend. Enable them with `backend.autoscaling.enabled=true` and/or `frontend.autoscaling.enabled=true`. You can test autoscaling locally using **Podman** as the container runtime for a **Kind** cluster.

**Prerequisites:** `podman`, `kind`, `kubectl`, `helm`

#### 1. Create a Kind cluster on Podman

```bash
KIND_EXPERIMENTAL_PROVIDER=podman kind create cluster --name certdax-test
```

#### 2. Install metrics-server (required for HPA)

```bash
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml

# Patch for Kind (no real TLS certs)
kubectl patch deployment metrics-server -n kube-system \
  --type=json \
  -p='[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
```

#### 3. Install CertDax with autoscaling enabled

```bash
helm repo add certdax https://charts.certdax.com
helm repo update

helm install certdax certdax/certdax \
  --namespace certdax --create-namespace \
  --set certdax.secretKey="$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')" \
  --set certdax.encryptionKey="$(python3 -c 'import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')" \
  --set postgresql.auth.password="testpassword123" \
  --set backend.autoscaling.enabled=true \
  --set backend.autoscaling.targetCPUUtilizationPercentage=50 \
  --set frontend.autoscaling.enabled=true \
  --set ingress.enabled=false
```

#### 4. Verify HPA is running

```bash
kubectl get hpa -n certdax
# Wait ~60s for metrics-server to start reporting, then watch:
kubectl get hpa -n certdax -w
```

#### 5. Generate load to trigger scaling

```bash
# In another terminal, generate traffic against the backend
kubectl run -n certdax load-gen --rm -i --tty \
  --image=busybox -- /bin/sh -c \
  "while true; do wget -q -O- http://certdax-backend:8000/health; done"
```

Watch the HPA scale up with `kubectl get hpa -n certdax -w`. You should see `TARGETS` rise and `REPLICAS` increase.

#### 6. Cleanup

```bash
KIND_EXPERIMENTAL_PROVIDER=podman kind delete cluster --name certdax-test
```

## Security

| Mechanism | Details |
|-----------|---------|
| **Customer private keys** | Wrapped with OpenBao Transit (`customer-certs`, AES-256-GCM). DB only stores `vault:v1:<ciphertext>`. |
| **Provider / OIDC / SMTP credentials** | Stored in OpenBao KV v2 — never in `.env` or the database. |
| **Install tokens** | Short-lived JWTs signed by an Ed25519 key kept inside OpenBao Transit (`install-tokens`); the backend cannot mint tokens without Vault. |
| **Agent / operator identity** | mTLS client certs issued by the internal PKI (`pki_internal/issue/{agent,operator}`). No long-lived bearer tokens. |
| **Agent enrolment** | Vault AppRole + response-wrapped, single-use `secret_id` (TTL 10 min). Raw secret_id never leaves Vault. |
| **Public TLS** | Frontend cert auto-issued by OpenBao on container start; rotated automatically. |
| **One inbound port** | `10443` only — API, dashboard, and `/openbao/` reverse-proxy share the same TLS terminator. |
| **Password hashing** | bcrypt |
| **API keys** | SHA-256 hashed, 25 keys per user limit |
| **Authentication** | JWT tokens (configurable expiry) + API key fallback + OIDC SSO |
| **CORS** | Configurable per environment |
| **OpenAPI/Swagger** | Disabled in production |
| **Container** | Non-root user for backend |
| **Cluster safety** | Database-backed distributed locking for scheduled tasks |

### Exposing port 10443 to the internet

CertDax is built around a **single inbound TLS port** (`10443` by default). To many operators that initially looks alarming — *"you want me to put my certificate manager on the public internet?"* — so this section explains exactly what is and isn't reachable on that port, and why the design is safe.

#### What runs on `:10443`

One nginx terminator with `ssl_verify_client optional` and the following routes:

| Path | mTLS required? | What it serves |
|------|----------------|----------------|
| `/api/agent/*` | **Yes** — `401` without a valid client cert | Agent runtime API (heartbeats, certificate pickup) |
| `/api/k8s-operator/*` | **Yes** | Kubernetes operator runtime API |
| `/api/*` (rest) | No | Dashboard / browser API — protected by JWT or API-key auth |
| `/openbao/*` | No (at TLS layer) | OpenBao reverse-proxy — auth enforced by Vault tokens |
| `/health`, `/version` | No | Liveness / version banner |
| `/`, `/assets/*` | No | Single-page dashboard frontend |

#### What an attacker *can* see without credentials

- **TLS handshake metadata** — server certificate, cipher suites, ALPN. Identical to any other HTTPS endpoint.
- **`/health` and `/version`** — liveness and version string. Useful for fingerprinting (so is every other patched-or-not service on the internet).
- **The dashboard SPA at `/`** — HTML/JS bundle. The only meaningful disclosure is *"this is a CertDax instance"*. No secrets, no user data.
- **`/api/*` (browser-side)** — reachable, but every endpoint requires a valid session JWT or API key. Without credentials you get `401`/`403`.
- **`/openbao/*`** — reachable, but OpenBao itself enforces auth. Externally issued tokens carry policies scoped to *their own* agent or operator paths only; `transit/*` (where customer keys are encrypted) is not in any externally issued policy. No token, no data.
- **`/api/agent/*` and `/api/k8s-operator/*`** — immediate `401` without a client certificate signed by the internal CA.

#### What an attacker *cannot* do

- **Reach agent endpoints** without a certificate signed by your internal CA. That CA lives inside OpenBao and is not issued via `:10443` — only through the bootstrap flow, which itself requires a JWT-authenticated dashboard session to mint a one-shot wrap token.
- **Pull customer secrets out of OpenBao**, even with a valid agent client cert. The cert grants access to `kv/agents/<id>/*` (that agent's own credentials) and `pki/issue/<role>` (cert issuance). It does *not* grant access to `transit/*` or to any other agent's data.
- **Use the dashboard** without a valid login (local password + bcrypt, or OIDC).

#### Residual risks & recommended hardening

1. **Information disclosure via the SPA and version banner.** Anyone can tell you're running CertDax. Mitigate by hiding the `Server` header and putting `/version` behind auth if you want a low-profile deployment.
2. **Confidentiality of the intermediate CA.** The whole model relies on that CA's private key staying in OpenBao. Keep encrypted backups, enable Vault audit logging, and restrict who can unseal Vault.
3. **TLS-stack CVEs in nginx / OpenBao.** Patch discipline. Port `10443` is just another HTTPS target for scanners.
4. **DDoS / connection exhaustion.** The default nginx config has no rate limit. For public-internet deployments, sit behind Cloudflare (or a Cloudflare Tunnel so the backend stays on a private IP) or add `limit_req_zone` rules.
5. **Reduce the "loud" attack surface.** `ssl_verify_client optional` currently accepts any inbound connection up to the application-level `401` check. You can move `/api/agent/` and `/api/k8s-operator/` into a dedicated `server` block on a separate SNI with `ssl_verify_client on`; the result is identical, but unauthenticated clients are dropped at handshake time.
6. **Enforce TLS 1.2+.** Verify your `ssl_protocols` directive doesn't allow legacy versions.
7. **Audit log shipping.** Forward OpenBao's audit log to a central sink and alert on any `403`/`404` against `/openbao/*` paths that are not in any policy — that's the canary for someone probing the Vault proxy.

**Bottom line:** exposing `:10443` is acceptable by design — it is the single inbound endpoint the architecture was built around. Sensitive paths are cryptographically gated (mTLS for agents/operators, Vault tokens for OpenBao, JWT/API key for the dashboard). What you publicly disclose is functionally limited to *"a CertDax instance is running here, version X.Y.Z"*.

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for a full history of changes.
