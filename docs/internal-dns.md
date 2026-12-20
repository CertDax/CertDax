# Internal DNS (operator-managed zones + forwarders)

> **Status:** v2.14.0 — first cut. Authoritative A/AAAA/CNAME/TXT zones plus
> a 2-slot forwarder fallback, both managed from the dashboard.

## Why

CertDax bundles `certdax-acme-server`, a small Go service that answers
the `_acme-challenge.*` TXT records used by the internal ACME flow
(see [internal-acme.md](internal-acme.md)). Operators repeatedly asked
for the obvious next step: have the same resolver answer "regular"
records too — A/AAAA for the `*.home` LAN, CNAMEs for service
aliases, etc. — so they can point their LAN at one DNS server and
have ACME validation, service discovery, and recursion all just
work.

This page documents the resulting feature: a dashboard-managed
authoritative DNS layer, plus an optional pair of upstream forwarders
for everything not in those zones.

> **Docker Compose:** the resolver is optional. Set `ACME_DNS_SERVER=1`
> in `.env` and run `docker compose up -d`. LAN clients always ask on
> port 53, so set `ACME_RESOLVER_DNS_PORT=53` or forward port 53 to the
> default 5353 with a stream proxy. Without the resolver the DNS page
> says it is not installed.

## Architecture

```
                ┌─────────────────────────────────────────┐
                │          CertDax dashboard              │
                │  /dns                                   │
                │   • CRUD over zones / records           │
                │   • Configure 2 forwarder slots         │
                └────────────────┬────────────────────────┘
                                 │ /api/internal-dns/...
                                 ▼
                ┌─────────────────────────────────────────┐
                │              backend (FastAPI)          │
                │  dns_zones, dns_records (DB)            │
                │  app_settings.dns_forwarder_1 / _2      │
                └────────────────┬────────────────────────┘
                                 │ GET /api/internal-dns/resolve
                                 │ (Bearer = CERTDAX_ACME_SERVER_TOKEN)
                                 ▼
LAN clients ─UDP/TCP 53─▶ certdax-acme-server ─▶ forwarder 1 (2 s)
                          │                       │ on failure
                          │ 30 s in-process       ▼
                          │ cache                 forwarder 2 (2 s)
                          ▼
                          authoritative answer
```

The resolver process holds **no state** of its own. Every lookup goes
through the backend; a small in-memory cache (30 seconds for zone
records, 5 seconds for ACME TXT) keeps the chatter down.

## What gets answered authoritatively

For a query `name` / `qtype`:

1. The backend walks the dotted name from longest to shortest suffix
   looking for a matching zone (e.g. for `web.app.example.home` it
   tries `app.example.home`, then `example.home`, then `home`).
2. If a zone matches, every record under it whose relative label
   equals the looked-up label is considered.
3. **CNAME wins:** if a CNAME exists at the label, it's returned for
   every qtype and other types are forbidden by the API at insert
   time (RFC 1034 §3.6.2).
4. Otherwise records of the matching type are returned.

If nothing matches:

- **No forwarders configured** → NXDOMAIN.
- **Forwarders configured** → the query is forwarded to the first
  slot with a 2-second budget, falling through to the second slot
  on timeout/error. The relayed answer is returned to the client
  with `AA=0`, `RA=1`. Only clients allowed to recurse get this;
  others get REFUSED (see below).

`ANY` queries are always answered with NOTIMP.

## Record types

v1 ships A / AAAA / CNAME / TXT. Constraints:

| Type  | Validation                                                     |
| ----- | -------------------------------------------------------------- |
| A     | Must parse as IPv4.                                            |
| AAAA  | Must parse as IPv6.                                            |
| CNAME | Must look like a hostname; exclusive at its label.             |
| TXT   | ≤ 512 bytes (single string).                                   |

TTL is bounded to 30..3600 seconds at the API layer. Default 300.

`_acme-challenge.*` TXT records continue to be sourced from the
internal-ACME flow (`acme_dns_record` table) — the new
`dns_records` table doesn't shadow them.

## Forwarders

Two slots, each `ip` or `ip:port`. Examples:

- `1.1.1.1`
- `9.9.9.9:53`
- `192.168.1.1`

Saving an empty list returns the resolver to **authoritative-only
mode**: anything outside the configured zones answers NXDOMAIN.
This is the safe default; turn forwarders on once you've verified
authoritative answers behave correctly.

There are deliberately **only two slots** so the resolver code stays
trivial. If you need more elaborate routing (split-horizon, conditional
forwarding per zone), put a real recursive resolver in front of CertDax.

### Who may use the forwarders

Forwarding is limited to the clients in `CERTDAX_DNS_RECURSION_ALLOW`
(Helm: `acmeServer.recursionAllow`), so the server is no open resolver
when port 53 is reachable from the internet. Your zones and the
ACME-DNS auth-zone are answered for everyone; any other name from a
client outside the list gets REFUSED.

| Value                    | Who may recurse                                     |
| ------------------------ | --------------------------------------------------- |
| empty (default)          | Private ranges: 127/8, 10/8, 172.16/12, 192.168/16, 100.64/10, ::1, fc00::/7 |
| `none`                   | Nobody: the server is authoritative only            |
| `10.8.0.0/16,192.0.2.10` | The listed IPs and CIDRs                            |

The check uses the source address of the query. Two setups hide the
real client:

- **A stream proxy** (e.g. nginx forwarding public port 53 to 5353):
  every query comes from the proxy. If the proxy has a private
  address, the whole internet passes the default list. List only
  your LAN clients and leave the proxy's address out, or set `none`.
- **Rootless Docker/Podman or Kubernetes with
  `externalTrafficPolicy: Cluster`**: the client IP is replaced by
  an internal address. Use rootful Docker, `externalTrafficPolicy:
  Local`, or set an explicit list.

## API surface

All admin endpoints require an admin session. The lookup endpoint
used by the resolver authenticates with the shared
`CERTDAX_ACME_SERVER_TOKEN` bearer.

### Admin

| Method | Path                                  | Purpose                       |
| ------ | ------------------------------------- | ----------------------------- |
| GET    | `/api/internal-dns/zones`             | List zones + record counts.   |
| POST   | `/api/internal-dns/zones`             | Create a zone.                |
| PATCH  | `/api/internal-dns/zones/{id}`        | Update zone description.      |
| DELETE | `/api/internal-dns/zones/{id}`        | Delete zone (cascades).       |
| GET    | `/api/internal-dns/zones/{id}/records`| List records.                 |
| POST   | `/api/internal-dns/zones/{id}/records`| Create record.                |
| PATCH  | `/api/internal-dns/records/{id}`      | Update value / TTL.           |
| DELETE | `/api/internal-dns/records/{id}`      | Delete record.                |
| GET    | `/api/internal-dns/forwarders`        | Read forwarder list.          |
| PUT    | `/api/internal-dns/forwarders`        | Replace forwarder list.       |

### Server-to-server

| Method | Path                                          | Purpose                        |
| ------ | --------------------------------------------- | ------------------------------ |
| GET    | `/api/internal-dns/resolve?name=&type=`       | Resolver lookup + forwarders.  |

The `/resolve` response shape:

```json
{
  "name": "web.example.home",
  "type": "A",
  "answers": [
    { "name": "web.example.home", "type": "A", "value": "10.0.0.5", "ttl": 300 }
  ],
  "forwarders": ["1.1.1.1", "9.9.9.9"]
}
```

## Audit

Every mutation writes an entry to `audit_log`:

- `dns.zone.create`, `dns.zone.update`, `dns.zone.delete`
- `dns.record.create`, `dns.record.update`, `dns.record.delete`
- `dns.forwarders.update`

## Deployment notes

No new environment variables. The resolver uses the existing
`CERTDAX_BACKEND_URL` and `CERTDAX_ACME_SERVER_TOKEN` to call the
new `/resolve` endpoint, so a `docker compose up -d` is enough to
pick up v2.14 once the images are pulled.
