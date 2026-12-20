# Internal ACME Server

CertDax can run its own ACME server (RFC 8555) backed by a dedicated
PKI hierarchy in OpenBao. Any standard ACME client (`lego`, `acme.sh`,
Traefik, cert-manager, …) can issue certificates against it using
External Account Binding (EAB) credentials managed from the CertDax
dashboard.

The internal ACME root and intermediate are completely separate from
the mTLS chain CertDax uses for agents and operators — no trust
overlap.

## What ships out of the box

Since **v2.13** every CertDax Compose / Helm install ships with three
moving parts wired together:

| Component | Image / path | Role |
|---|---|---|
| Backend | `certdax-backend` | Drives the ACME flow in OpenBao, stores EAB credentials, emits activity events. |
| ACME issuer | OpenBao `pki_acme` mount | Actual RFC 8555 endpoint. Reachable behind the dashboard's frontend on the dedicated ACME listener. |
| `certdax-acme-server` | Go service in this repo | Built-in DNS resolver + acme-dns-protocol HTTP API for `dns-01` challenges. Optional in Compose (`ACME_DNS_SERVER=1`), always deployed by Helm. |

In Docker Compose the self-hosted DNS server (ACME-DNS) is optional and
off for new installs. Without it this internal ACME server still issues
certificates over `tls-alpn-01`; its `dns-01` needs the server.
Certificates through a DNS provider (Cloudflare, TransIP, …) are not
affected. Turn it on with `ACME_DNS_SERVER=1` in
`.env` (host port `ACME_RESOLVER_DNS_PORT`, 5353 by default) and run
`docker compose up -d`.

You no longer need to deploy `joohoi/acme-dns` separately. The
built-in resolver is functionally compatible with it.

## Enabling

1. Sign in as an admin and open **Settings → Internal ACME Server**.
2. **ACME domain** is auto-prefilled with the dashboard host
   (`window.location.host`). Only override it if the ACME endpoint
   lives on a different hostname than the dashboard.
3. Flip the toggle. CertDax writes `config/acme` + `config/cluster`
   to OpenBao on save.
4. Open **EAB credentials** and click **Create**. A fresh `kid` +
   HMAC key pair is generated. The HMAC key is shown **once** —
   copy it immediately. If lost, you can re-reveal it later with
   admin password re-auth (audit-logged).
5. Watch **ACME Activity** below — the live SSE feed should switch
   to `Connected` within a second of enabling the server.

## Reverse proxy / TLS

CertDax does not terminate TLS for the ACME hostname. Run a reverse
proxy in front of CertDax that:

* answers on the hostname configured above
* presents a publicly trusted TLS certificate
* proxies the ACME paths to the dedicated ACME listener of the
  CertDax frontend container (container port `81`, default host
  port `${FRONTEND_ACME_PORT:-10430}`)

That listener is physically isolated from the dashboard listener
(`:80`, host `8081`) and the mTLS listener (`:8443`, host `10443`).
It only forwards the ACME protocol allow-list — no `/api/`, no
install bootstrap, no dashboard.

Example nginx in front:

```nginx
server {
    listen 443 ssl;
    server_name acme.example.com;

    ssl_certificate     /etc/ssl/acme.example.com.crt;
    ssl_certificate_key /etc/ssl/acme.example.com.key;

    location / {
        proxy_pass http://certdax-frontend:81;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto https;
    }
}
```

## Issuing certificates

The directory URL shown in **Settings → Internal ACME Server** is
the only client-facing endpoint. EAB is mandatory — `kid` and
`hmac_key` come from the dashboard.

### tls-alpn-01 (simplest)

```bash
lego \
  --server "$CERTDAX_ACME_DIR" \
  --eab --kid "$KID" --hmac "$HMAC" \
  --email ops@example.com \
  --tls -d example.com run
```

Requires the client to bind `:443` on the target hostname during
issuance. Works without any DNS setup.

> Note: `certbot` does not implement `tls-alpn-01`. Use `lego`,
> `acme.sh --alpn`, or override `CERTDAX_ACME_ALLOWED_CHALLENGES` on
> the backend to enable `http-01` / `dns-01`.

### dns-01 via the built-in resolver (recommended for wildcards)

The shipped `certdax-acme-server` exposes the acme-dns wire
protocol. Wire it up as a regular DNS provider in CertDax:

1. **Providers → Add DNS provider → Type: ACME-DNS**.
2. Defaults are correct for the Compose setup:
   * **API base URL**: `http://certdax-acme-server:8053`
   * **Username**: the EAB `kid`
   * **Password**: the EAB HMAC key
   * **Subdomain UUID**: leave empty (the built-in resolver keys by
     FQDN, no CNAME indirection needed)
3. Use this provider for any deployment that needs `dns-01`.

For external clients running outside the Compose network, you can
also use the same provider type as a generic acme-dns client by
pointing **API base URL** at any `joohoi/acme-dns` instance and
filling in the **Subdomain UUID** they hand out.

### Direct lego invocation against the built-in resolver

```bash
ACME_DNS_API_BASE=http://certdax-acme-server:8053 \
ACME_DNS_STORAGE_PATH=/etc/lego/acme-dns.json \
lego --server "$CERTDAX_ACME_DIR" \
     --eab --kid "$KID" --hmac "$HMAC" \
     --email ops@example.com \
     --dns acme-dns -d example.com run
```

## Public Let's Encrypt via dns-01 (joohoi-mode, RFC 0003)

The bundled resolver also speaks the **joohoi/acme-dns** protocol for
operators who want certificates from a *public* CA (e.g. Let's
Encrypt) without exposing CertDax to the internet. Each FQDN gets a
permanent CNAME pointing into the auth-zone, and that's it — no
periodic dashboard touches once the CNAME is in place.

### Platform-owner setup (one-time)

1. Pick an auth-zone you own — typically a sub of your CertDax host,
   e.g. `auth.certdax.example.com`.
2. At your public DNS provider, delegate the zone to the resolver:
   - `auth.certdax.example.com.   NS   ns.auth.certdax.example.com.`
   - `ns.auth.certdax.example.com. A   <resolver-public-ip>`
3. Set the env var on **both** the backend and `certdax-acme-server`
   so they agree on the zone:
   - Compose: `CERTDAX_ACMEDNS_AUTH_ZONE=auth.certdax.example.com`
   - Helm: `acmeServer.acmednsAuthZone: auth.certdax.example.com`
4. Expose the resolver's UDP/TCP :53 to the public internet (direct
   NAT, an L4 load balancer, or a sidecar — your choice). With Docker
   Compose: `ACME_DNS_SERVER=1`, and either `ACME_RESOLVER_DNS_PORT=53`
   or a stream proxy that forwards public port 53 to the default 5353.

### Operator workflow (per FQDN)

1. **Providers → Add DNS provider → acme-dns** and click **Register**
   while the API base is still pointing at your CertDax dashboard
   host. The dashboard mints a UUID-mode account and shows
   `username`, `password`, `subdomain`, and the CNAME target
   (`<uuid>.<auth-zone>`).
2. Add **one** CNAME at the operator's authoritative DNS:
   `_acme-challenge.<fqdn>   CNAME   <uuid>.auth.certdax.example.com.`
3. Issue with lego / cert-manager / Traefik using the credentials
   from step 1. Future renewals reuse the same CNAME — no further
   DNS changes required.

EAB-mode (the internal CA path described above) and joohoi-mode
coexist on the same `/update` endpoint; the resolver dispatches based
on whether `X-Api-User` is a UUID.

## Architecture

```
                 ┌─────────────────────────────┐
   client ──▶    │ frontend :443 (operator TLS)│
                 │   /acme/* → :81             │
                 └─────────────┬───────────────┘
                               │ proxy_pass
                  ┌────────────▼────────────┐
                  │ openbao pki_acme        │
                  │ (RFC 8555 + EAB)        │
                  └────────────┬────────────┘
                               │ DNS lookup
                  ┌────────────▼────────────┐
                  │ certdax-acme-server     │
                  │  :53 (DNS) :8053 (HTTP) │
                  └────────────┬────────────┘
                               │ HTTP (EAB-auth)
                  ┌────────────▼────────────┐
                  │ backend                 │
                  │ /api/internal-acme/*    │
                  │  + activity SSE         │
                  └─────────────────────────┘
```

* `pki_acme` is OpenBao's RFC 8555 implementation. CertDax owns
  the mount, root, and intermediate.
* `certdax-acme-server` answers `_acme-challenge.*` TXT queries
  (asked by OpenBao itself during dns-01 verification) and exposes
  the acme-dns `/update` write API for clients.
* The backend persists TXT records, EAB credentials, and emits
  every ACME-relevant event onto an in-process pub/sub fed to the
  dashboard via SSE.

### Soft-degrade

`certdax-acme-server` will boot even when `CERTDAX_ACME_SERVER_TOKEN`
is unset — it returns NXDOMAIN for every challenge instead of
forwarding to the backend. This keeps the container healthy on
brand-new installs that have not yet generated EAB credentials.
Once a token is configured, normal forwarding resumes without a
restart.

## Activity feed

The dashboard subscribes to `GET /api/internal-acme/events` (SSE).
Events include:

* `eab.create` / `eab.revoke` / `eab.reveal`
* `acme.order.new` / `acme.order.valid` / `acme.order.invalid`
* `dns01.txt.set` / `dns01.txt.cleared`
* `tls01.attempt`

Connection state is shown next to the activity panel. If it stays
on `Disconnected`, check that your reverse proxy in front of the
**dashboard** listener does not buffer — see the
`/api/internal-acme/events` location block in the bundled nginx
config for the required directives (`proxy_buffering off`,
`proxy_http_version 1.1`, long read timeout).

## EAB management

* **Create**: produces a one-shot HMAC display + downloadable
  bundle. Audit log: `eab.create`.
* **Reveal**: requires admin password re-auth. The decrypted HMAC
  is shown in the modal only — never returned by any list call.
  Audit log: `eab.reveal`.
* **Revoke**: marks the credential rejected by the ACME endpoint.
  Existing certificates remain valid until expiry. Audit log:
  `eab.revoke`.

## Container / image footprint

| Image | Multi-arch | Vuln-scanned weekly |
|---|---|---|
| `certdax-backend` | amd64 + arm64 | Trivy + safety |
| `certdax-frontend` | amd64 + arm64 | Trivy |
| `certdax-acme-server` | amd64 + arm64 | Trivy + govulncheck |

The weekly `update-go-dependencies` GitLab schedule auto-bumps the
Go toolchain, runs `govulncheck` per module, and rewrites each
Dockerfile's `golang:X.Y-alpine` pin to match `go.mod`.

## Troubleshooting

* **Activity panel stuck on Disconnected** — almost always an
  upstream proxy buffering the SSE response. Confirm
  `proxy_buffering off` for `/api/internal-acme/events`.
* **`backend probe failed`** in `certdax-acme-server` logs at
  startup — harmless; the resolver retries 5× with backoff
  (0/2/5/10/20s) before warning. Persistent warning means the
  backend is unreachable on `:8000`.
* **`unauthorized` from the ACME directory** — the client is
  posting EAB with a revoked or unknown `kid`. Generate a new
  pair from the dashboard.
* **`dns-01` keeps failing with `no TXT record`** — the resolver
  returns NXDOMAIN when no challenge is in flight. Check that
  the DNS provider you selected on the Provider screen actually
  pushed the TXT (Activity feed will show `dns01.txt.set`), and
  that whatever resolver the public ACME server uses can reach
  `certdax-acme-server:53` (or your published copy of it).

## Migrating from the legacy external acme-dns

If you previously deployed `joohoi/acme-dns` alongside CertDax and
configured it via the now-removed *Custom DNS resolver* field:

1. Upgrade to v2.13.x.
2. Recreate your DNS provider entries on the **Providers** page
   using the new **ACME-DNS** type, pointed at your existing
   joohoi/acme-dns host (and supply each FQDN's subdomain UUID).
3. Once verified, you can delete the external acme-dns deployment
   entirely or keep it for legacy clients — both work in parallel.
