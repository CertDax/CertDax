# Deploy CertDax with Docker Compose — instructions for AI agents

You are helping a user install, upgrade or recover CertDax on a single Linux
host with Docker Compose. Follow these steps in order. Verify each step
before you continue, and stop and report when a check fails.

Human documentation: <https://certdax.com/docs.html#quick-start>

## Rules

1. **Ask before destructive actions.** Never run any of these without the
   user's explicit approval for that specific command:
   `docker compose down -v`, `make clean`, `docker volume rm`,
   `./bootstrap.sh --force`, `make restore ... FORCE=1`,
   `make recovery-restore ... FORCE=1`, deleting `/opt/certdax` or `.env`.
   The `openbao-*` volumes hold the encryption keys for every stored private
   key. Losing them makes all stored certificates unrecoverable.
2. **Never print secrets.** Do not `cat`, echo, paste or commit `.env`,
   recovery files, `vault-bootstrap/`, unseal keys, root tokens, API keys or
   passwords. To check that a value is set, test for it without showing it
   (for example `grep -c '^SECRET_KEY=.\+' .env`).
3. **Some steps belong to the user.** Creating the first admin account and
   storing the recovery file off-host are done by the user. Tell them exactly
   what to do and wait.
4. Use `sudo` only where the steps say so. Do not change firewall, DNS or
   reverse-proxy configuration outside the CertDax directory unless the user
   asks you to.

## 1. Gather the inputs

Ask the user for anything you cannot determine yourself:

| Input | Default | Used for |
|-------|---------|----------|
| Install directory | `/opt/certdax` | Repository checkout, `.env`, snapshots |
| Public hostname of the dashboard | — | `FRONTEND_HOSTNAME`, agent mTLS certificate |
| How the dashboard is reached: behind the user's TLS reverse proxy (nginx, Apache, HAProxy, Traefik; recommended) or directly (LAN/test only) | reverse proxy | `BEHIND_REVERSE_PROXY`, `MTLS_ONLY_LISTENER` |
| Stream proxy (TLS pass-through) in front of the agent port? | no | `STREAM_PROXY_ENABLED` |
| CertDax version to run | `latest` | `CERTDAX_VERSION` (for example `v7.5.0`) |
| One-click updates from the web UI? | no | `updater` compose profile |
| Self-hosted DNS server (ACME-DNS)? Not needed for `dns-01` through a DNS provider such as Cloudflare. Only for Internal DNS zones, ACME-DNS (joohoi) CNAMEs, or `dns-01` with the Internal ACME Server | no | `ACME_DNS_SERVER` |
| If yes: host port for it, 5353 or 53 | 5353 | `ACME_RESOLVER_DNS_PORT` |

## 2. Check the host

```bash
docker version --format '{{.Server.Version}}'   # Docker Engine must run
docker compose version                           # Compose v2 is required
git --version
command -v make || echo "make missing (optional)"
```

Check that the host ports are free:

| Port | Purpose | Override in `.env` |
|------|---------|--------------------|
| 8081/tcp | Dashboard over HTTP (the reverse proxy forwards here) | `FRONTEND_HTTP_PORT` |
| 10443/tcp | mTLS endpoint for agents and Kubernetes operators | `FRONTEND_HTTPS_PORT` |
| 5353/tcp+udp | ACME-DNS server (`certdax-acme-server`), only if the user wants it | `ACME_RESOLVER_DNS_PORT` |

```bash
sudo ss -ltnup | grep -E ':(8081|10443|5353)\b' || echo "ports free"
```

Check port 53 instead of 5353 if the user wants the ACME-DNS server on 53.
Port 53 is often taken by `systemd-resolved`. If it is, keep 5353 and tell
the user. Do not disable `systemd-resolved` yourself.

## 3. Get the code

```bash
sudo git clone https://forgejo.certdax.com/certdax/certdax.git /opt/certdax
sudo chown -R "$USER":"$USER" /opt/certdax
cd /opt/certdax
```

If the directory already exists, do not clone over it. Ask the user whether
this is an upgrade (go to section 8) or a fresh install.

## 4. Create `.env`

```bash
NON_INTERACTIVE=1 ./bootstrap.sh
```

`bootstrap.sh` generates random `SECRET_KEY` and `DB_PASSWORD` values and
writes `.env`. It never overwrites an existing `.env`. Its questions only
appear on an interactive terminal, so as an agent you set the remaining
values yourself by editing `.env`:

- Always: `FRONTEND_HOSTNAME=<public hostname>` and
  `FRONTEND_ALT_NAMES=<public hostname>,frontend,localhost`.
- **Behind a TLS reverse proxy** (recommended):
  `BEHIND_REVERSE_PROXY=true`,
  `AGENT_BACKEND_URL=https://<public hostname>:10443` and
  `INSTALL_BOOTSTRAP_URL=https://<public hostname>`. Keep
  `MTLS_ONLY_LISTENER=true`. The reverse proxy forwards the dashboard to
  `http://127.0.0.1:8081` and must set `X-Forwarded-Proto: https`. Port
  10443 is **not** put behind the proxy: agents need end-to-end mTLS with
  CertDax's internal CA. Open 10443 on the firewall, or use a stream (TLS
  pass-through) proxy.
- **Direct access without a reverse proxy** (LAN or test only):
  `MTLS_ONLY_LISTENER=false`,
  `AGENT_BACKEND_URL=https://<public hostname>:10443` and
  `INSTALL_BOOTSTRAP_URL=http://<public hostname>:8081`. The dashboard is
  then served on `https://<public hostname>:10443` with a certificate from
  CertDax's internal CA, so browsers show a warning. With the defaults
  (`BEHIND_REVERSE_PROXY=false` and `MTLS_ONLY_LISTENER=true`) the
  dashboard is not reachable at all: port 8081 redirects to 10443, and
  10443 only accepts client certificates. Tell the user not to expose this
  setup to the internet.
- With a stream proxy: `STREAM_PROXY_ENABLED=true` and
  `STREAM_PROXY_TRUSTED_IPS=<proxy IP or CIDR>`. If the stream proxy runs
  on another machine, also set `STREAM_PROXY_BIND=0.0.0.0` and firewall
  port 10444. `AGENT_BACKEND_URL` is then the address the stream proxy
  listens on. See <https://certdax.com/docs.html#proxy-nginx> and
  <https://certdax.com/docs.html#nginx-stream>.
- To pin a release: `CERTDAX_VERSION=v7.5.0` (any published tag).
- ACME-DNS server: `ACME_DNS_SERVER=1` to run it (`0`, the default, leaves
  it out and opens no DNS port), and `ACME_RESOLVER_DNS_PORT=5353` or `53`.
  On 5353 it can only be reached from the internet through a stream proxy
  that forwards public port 53 to it; tell the user so.

A form that asks the same questions and generates the install script is at
<https://certdax.com/install-generator.html>.

For one-click updates from the web UI, set these three lines in `.env`.
Generate the token on the host and write it straight into the file, without
showing it:

```bash
sed -i 's|^# *COMPOSE_PROFILES=updater|COMPOSE_PROFILES=updater|' .env
grep -q '^COMPOSE_PROFILES=updater' .env || echo 'COMPOSE_PROFILES=updater' >> .env
sed -i '/^# *UPDATER_URL=/d; /^UPDATER_URL=/d; /^# *UPDATER_TOKEN=/d; /^UPDATER_TOKEN=/d' .env
echo 'UPDATER_URL=http://certdax-updater:9000' >> .env
echo "UPDATER_TOKEN=$(openssl rand -hex 32)" >> .env
```

The `certdax-updater` helper image is built locally on the first
`docker compose up -d`.

## 5. Verify the images and start the stack

```bash
make verify TAG=latest      # cosign signature check; use the CERTDAX_VERSION tag if you pinned one
docker compose pull
docker compose up -d
```

Without `make`: `./verify-images.sh <tag>`, then the two compose commands.
If `make verify` fails, stop. Do not start unverified images.

## 6. Check the installation

```bash
docker compose ps
docker compose logs --tail=50 openbao-init openbao-bootstrap backend
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8081/       # reverse-proxy mode
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1:10443/    # direct mode
```

Expected:

- `db`, `openbao`, `openbao-init`, `backend` and `frontend` are running
  (healthy where a health check exists), plus `certdax-acme-server` when
  `ACME_DNS_SERVER=1`.
  `openbao-init` keeps running on purpose: it unseals OpenBao again after
  every restart.
- `openbao-migrate` and `openbao-bootstrap` exited with code 0. These are
  one-shot jobs.
- The dashboard returns HTTP 200: on port 8081 in reverse-proxy mode, on
  port 10443 in direct mode. (In direct mode port 8081 answers with a 301
  redirect to 10443.)

If the backend restarts in a loop, read `docker compose logs backend`. The
usual cause is that OpenBao is sealed or not yet bootstrapped. Check the
`openbao-init` logs first.

## 7. Hand over to the user

Tell the user to do these two things now:

1. **Export the recovery file and move it off-host.** OpenBao's unseal
   shares and root token live in the `openbao-keys` volume. If the disk is
   lost without this file, every stored private key is gone:

   ```bash
   cd /opt/certdax
   make recovery-export FILE=~/certdax-recovery.json
   # or straight into GPG, so the plaintext never hits disk:
   ./openbao/recovery.sh export - | gpg -e -r you@example.com > certdax-recovery.json.gpg
   ```

   You may run the export when the user asks you to, but never display the
   file. Tell the user to move it to a password manager or offline storage,
   and to remove the plaintext copy from the host afterwards.

2. **Open the dashboard and create the first admin account.** The Setup
   Wizard first asks for the one-time setup token: `CERTDAX_SETUP_TOKEN` in
   `/opt/certdax/.env`, also printed by the installer and in
   `docker compose logs backend | grep 'Setup token'`. Give it to the user;
   do not create the admin account yourself. The wizard then asks for the
   public URLs and the ACME contact e-mail.

## 8. Upgrade

```bash
cd /opt/certdax
git pull --ff-only          # scripts, compose file and docs
make upgrade                # snapshot -> verify signatures -> pull -> up -d
```

`make upgrade` writes a full snapshot to `backups/<timestamp>.tar` first.
After the upgrade, repeat the checks from step 6.

**Rollback.** This is destructive and needs the user's approval. It stops
the stack and overwrites the volumes with the snapshot:

```bash
make restore FILE=backups/<timestamp>.tar FORCE=1
```

## 9. Restore on a new host after losing the disk

This needs the user's recovery file, and for the data a snapshot tarball:

```bash
git clone https://forgejo.certdax.com/certdax/certdax.git /opt/certdax && cd /opt/certdax
make recovery-restore FILE=~/certdax-recovery.json     # or FILE=- with gpg -d
docker compose up -d
```

Restore a snapshot with `make restore FILE=<tarball> FORCE=1`, after the
user confirms.

## Useful commands

```bash
make ps                                   # service status
make logs                                 # follow all logs
make restart                              # restart the stack
make down                                 # stop; keeps the volumes (never `make clean`)
docker compose exec openbao bao status    # Sealed must be false
```
