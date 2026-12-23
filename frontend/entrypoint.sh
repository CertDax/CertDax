#!/bin/sh
# Frontend entrypoint: log in to OpenBao with the certdax-frontend
# AppRole, issue a server certificate from pki_internal/issue/frontend,
# write it to /etc/nginx/tls/, then start nginx and renew the cert
# periodically. The same internal CA is used for the agent mTLS
# verification (ssl_client_certificate).
set -eu

VAULT_ADDR="${VAULT_ADDR:-http://openbao:8200}"
FRONTEND_HOSTNAME="${FRONTEND_HOSTNAME:-localhost}"
FRONTEND_ALT_NAMES="${FRONTEND_ALT_NAMES:-frontend,frontend.certdax.internal,localhost}"
FRONTEND_IP_SANS="${FRONTEND_IP_SANS:-127.0.0.1}"
FRONTEND_TTL="${FRONTEND_TTL:-168h}"
RENEW_INTERVAL="${RENEW_INTERVAL:-86400}" # 24h

CRED_DIR="${CRED_DIR:-/vault-bootstrap/frontend}"
TLS_DIR="${TLS_DIR:-/etc/nginx/tls}"
BOOTSTRAP_OVER_HTTP="${BOOTSTRAP_OVER_HTTP:-false}"
# When set, the plain-HTTP listener serves the full dashboard (SPA +
# /api/ + /openbao/) instead of redirecting to https://$host:$PUBLIC_HTTPS_PORT.
# Use this when a TLS-terminating reverse proxy (nginx, Apache, HAProxy)
# is in front of CertDax with a public-CA cert (Let's Encrypt). Agent
# / operator mTLS endpoints stay on the mTLS listener — they cannot
# be terminated by a public-CA proxy because they require the internal
# CertDax CA for client cert verification.
BEHIND_REVERSE_PROXY="${BEHIND_REVERSE_PROXY:-false}"
# When true the frontend exposes a second HTTPS listener on 8444 that
# speaks the HAProxy PROXY protocol (v1/v2). Enable this when an
# upstream stream proxy (typically another nginx in `stream {}` mode
# doing TLS pass-through) sits in front of CertDax — e.g. a single
# internet-facing reverse proxy that fans out to multiple internal
# backends. The upstream prefixes each connection with the real
# client IP so it survives the pass-through; otherwise nginx only
# sees the proxy's own IP (over WireGuard / VPN that's the tunnel
# endpoint).
#
# Wire your upstream as:
#   stream {
#     server { listen 443; proxy_pass certdax:8444; proxy_protocol on; }
#   }
#
# Direct TLS clients keep using 8443 — set_real_ip_from below only
# applies to the 8444 listener.
STREAM_PROXY_ENABLED="${STREAM_PROXY_ENABLED:-false}"
# Comma- or whitespace-separated list of IPs / CIDRs that are allowed
# to send PROXY headers. Without this, set_real_ip_from has no entries
# and the rewrite is silently ignored. Leave at "0.0.0.0/0" only on a
# private network where 8444 is unreachable from untrusted hosts.
STREAM_PROXY_TRUSTED_IPS="${STREAM_PROXY_TRUSTED_IPS:-}"
# Externally-reachable port for the mTLS listener. The container itself
# always binds 8443 inside; this is the host-side port used in the
# HTTP→HTTPS redirect target so users land on the right URL.
PUBLIC_HTTPS_PORT="${PUBLIC_HTTPS_PORT:-10443}"

mkdir -p "$TLS_DIR"

# Detect the container DNS resolver (Docker uses 127.0.0.11, podman
# typically uses an aardvark-dns IP from /etc/resolv.conf). nginx needs
# this for runtime resolution of upstream hostnames so it doesn't pin
# a stale backend IP after container recreation.
RESOLVER_IP="$(awk '/^nameserver/ { print $2; exit }' /etc/resolv.conf 2>/dev/null || true)"
RESOLVER_IP="${RESOLVER_IP:-127.0.0.11}"
# Override the upstream URLs from the environment so the same image
# works in both compose (defaults below) and Helm (where Services have
# release-prefixed names like certdax-backend / certdax-openbao).
BACKEND_UPSTREAM="${BACKEND_UPSTREAM:-http://backend:8000}"
OPENBAO_UPSTREAM="${OPENBAO_UPSTREAM:-http://openbao:8200}"
# certdax-acme-server is the built-in DNS resolver companion that
# also exposes an acme-dns-protocol HTTP API on :8053. We proxy
# /acme-dns/{register,update} to it from the dashboard listeners,
# so lego can drive dns-01 on the ACME hostname itself instead of a
# separate exposed port. Override for Helm / sidecar deployments.
ACME_SERVER_UPSTREAM="${ACME_SERVER_UPSTREAM:-http://certdax-acme-server:8053}"
RESOLVER_SNIPPET=/etc/nginx/snippets/resolver.conf
mkdir -p /etc/nginx/snippets
cat > "$RESOLVER_SNIPPET" <<EOF
resolver $RESOLVER_IP valid=10s ipv6=off;
set \$backend_upstream "$BACKEND_UPSTREAM";
set \$openbao_upstream "$OPENBAO_UPSTREAM";
set \$acme_server_upstream "$ACME_SERVER_UPSTREAM";
EOF

# Render the mTLS listener mode. Two modes:
#
#   * default (MTLS_ONLY_LISTENER=true): `ssl_verify_client on` so the
#     TLS handshake itself fails for every client without a cert
#     signed by the internal CA. Combined with the dashboard-locations
#     replacement below, the listener exclusively serves the agent /
#     operator / health / openbao paths. This is the secure default —
#     port 8443 (host 10443) speaks directly to the backend and should
#     never be exposed to the public internet without mTLS enforcement.
#     The dashboard is expected to be reachable via a separate reverse
#     proxy on port 80 with BEHIND_REVERSE_PROXY=true.
#
#   * MTLS_ONLY_LISTENER=false: `ssl_verify_client optional` so browsers
#     without a client cert can still load the dashboard on the same
#     listener; SUCCESS is enforced inside /api/agent/ and
#     /api/k8s-operator/. Use this only for the docker-compose all-in-one
#     dev shape where the listener is bound to localhost or behind a
#     trusted network.
MTLS_ONLY_LISTENER="${MTLS_ONLY_LISTENER:-true}"
MTLS_MODE_SNIPPET=/etc/nginx/snippets/mtls-mode.conf
DASHBOARD_LOCATIONS_SNIPPET=/etc/nginx/snippets/dashboard-locations.conf
case "$(echo "$MTLS_ONLY_LISTENER" | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|on)
        cat > "$MTLS_MODE_SNIPPET" <<'EOF'
ssl_verify_client on;
ssl_verify_depth 3;
EOF
        cat > "$DASHBOARD_LOCATIONS_SNIPPET" <<'EOF'
# MTLS_ONLY_LISTENER=true — dashboard is served elsewhere.
# Drop every request not handled by an explicit location above
# (agent / operator / health / openbao) without a response so the
# port reveals nothing to public scanners.
location / {
    return 444;
}
EOF
        ;;
    *)
        cat > "$MTLS_MODE_SNIPPET" <<'EOF'
ssl_verify_client optional;
ssl_verify_depth 3;
EOF
        cat > "$DASHBOARD_LOCATIONS_SNIPPET" <<'EOF'
# Default mode — listener also serves the dashboard.
# Server-Sent Events stream for live ACME activity. Must come BEFORE
# the generic /api/ location. SSE breaks under nginx's default
# proxy_buffering=on (the response never reaches the browser until
# upstream closes, which it never does), so we explicitly disable
# buffering and bump read timeouts on this path only.
location = /api/internal-acme/events {
    proxy_pass $backend_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_buffering off;
    proxy_cache off;
    proxy_read_timeout 24h;
    proxy_send_timeout 24h;
    chunked_transfer_encoding on;
}

# Browser API. Strip any client-supplied mTLS headers — browsers
# reach this path without a client cert and a malicious client
# could otherwise spoof an agent identity here.
location /api/ {
    proxy_pass $backend_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_read_timeout 300s;
    client_max_body_size 10m;
}

# Internal ACME endpoints exposed on the dashboard hostname.
# The ACME domain auto-defaults to the dashboard host since v2.13.3,
# so external clients (lego, acme.sh, …) hit `/v1/pki_acme/…` here
# rather than on the dedicated :81 ACME listener. Management paths
# (config, roles, eab, certs, revoke) are NOT in this allow-list so
# they remain internal-only. Both blocks gate on the same toggle
# marker — return 404 when ACME is disabled.
location ~ ^/v1/pki_acme/(acme/|ca$|ca/pem$|ca_chain$|issuer/) {
    if (!-f /var/lib/certdax/acme/enabled) { return 404; }
    include /etc/nginx/snippets/resolver.conf;
    proxy_pass $openbao_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_read_timeout 60s;
    client_max_body_size 1m;
}
location ~ ^/v1/pki_acme_root/(ca$|ca/pem$|ca_chain$|issuer/) {
    if (!-f /var/lib/certdax/acme/enabled) { return 404; }
    include /etc/nginx/snippets/resolver.conf;
    proxy_pass $openbao_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_read_timeout 60s;
    client_max_body_size 1m;
}

# acme-dns-protocol API on the dashboard hostname (v2.18.0+).
# Two paths: /acme-dns/register and /acme-dns/update. lego talks
# acme-dns to here when --dns acme-dns is used, so the operator's
# external nginx can keep pointing at a single CertDax port instead
# of an extra dedicated mapping.
#
# Defense-in-depth gates (in order):
#   1. ACME runtime toggle marker — same as pki_acme above.
#   2. POST only — /register and /update are both POST; everything
#      else (GET, OPTIONS, …) gets 405 before reaching the resolver.
#
# We deliberately do NOT check X-Api-User/X-Api-Key headers here:
#   * /register creates the account, so no credentials exist yet.
#   * /update sends the headers naturally; the resolver upstream
#     enforces them and returns 401 if they're missing or wrong.
location ~ ^/acme-dns/(register|update)$ {
    if (!-f /var/lib/certdax/acme/enabled) { return 404; }
    if ($request_method != POST) { return 405; }

    include /etc/nginx/snippets/resolver.conf;
    rewrite ^/acme-dns/(.*)$ /$1 break;
    proxy_pass $acme_server_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_read_timeout 30s;
    client_max_body_size 64k;
}

# PWA web app manifest. nginx's bundled mime.types has no webmanifest
# entry, so without this it would be served as octet-stream. Set the
# spec content-type explicitly and serve no-cache so a redeploy's
# manifest (icons / colours / name) is picked up promptly. add_header in
# a location{} overrides ALL server-level headers, so repeat the
# security set to stay consistent with `location /`.
location = /manifest.webmanifest {
    default_type application/manifest+json;
    add_header Cache-Control "no-cache" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Strict-Transport-Security "max-age=63072000; includeSubDomains; preload" always;
    add_header Cross-Origin-Opener-Policy "same-origin" always;
    add_header Cross-Origin-Resource-Policy "same-origin" always;
    add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" always;
}

# ES module assets (.mjs — e.g. the pdf.js worker). nginx's bundled
# mime.types has no .mjs entry, so without this it is served as
# application/octet-stream and the browser rejects the module worker
# (strict MIME checking), which breaks in-browser PDF rendering. Serve
# it as JavaScript with the same immutable caching + security headers
# as the other hashed build assets. Regex locations win over the
# /assets/ prefix, so this also covers /assets/*.mjs.
location ~* \.mjs$ {
    default_type application/javascript;
    expires 1y;
    add_header Cache-Control "public, immutable" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Strict-Transport-Security "max-age=63072000; includeSubDomains; preload" always;
    add_header Cross-Origin-Opener-Policy "same-origin" always;
    add_header Cross-Origin-Resource-Policy "same-origin" always;
    add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" always;
}

# Cache static assets. NOTE: any add_header in a location{} block
# overrides ALL server-level add_header directives, so we must
# repeat the security headers here (and in `location /`) to keep
# them present on every response.
location /assets/ {
    expires 1y;
    add_header Cache-Control "public, immutable" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Strict-Transport-Security "max-age=63072000; includeSubDomains; preload" always;
    add_header Cross-Origin-Opener-Policy "same-origin" always;
    add_header Cross-Origin-Resource-Policy "same-origin" always;
    add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" always;
}

location / {
    try_files $uri $uri/ /index.html;
    add_header Cache-Control "no-cache, no-store, must-revalidate" always;
    add_header Pragma "no-cache" always;
    add_header Expires "0" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header X-XSS-Protection "1; mode=block" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Permissions-Policy "camera=(), microphone=(), geolocation=(), interest-cohort=()" always;
    add_header Strict-Transport-Security "max-age=63072000; includeSubDomains; preload" always;
    add_header Cross-Origin-Opener-Policy "same-origin" always;
    add_header Cross-Origin-Resource-Policy "same-origin" always;
    add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" always;
}
EOF
        ;;
esac

# Render the HTTP listener's optional install-bootstrap location.
# When BOOTSTRAP_OVER_HTTP=true the install script + CA cert + signed
# binary are reachable over plain HTTP (so a host that doesn't yet
# trust the internal CA can fetch them). All other paths still redirect
# to HTTPS. The default is false: production deployments use a public
# CA cert on the frontend, so HTTP is unnecessary.
HTTP_EXTRA=/etc/nginx/snippets/http-extra.conf
mkdir -p /etc/nginx/snippets
case "$(echo "$BOOTSTRAP_OVER_HTTP" | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|on)
        cat > "$HTTP_EXTRA" <<EOF
location ~ ^/api/agents/[0-9]+/install/ {
    include /etc/nginx/snippets/resolver.conf;
    proxy_pass \$backend_upstream;
    proxy_set_header Host \$host;
    proxy_set_header X-Real-IP \$remote_addr;
    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto http;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_read_timeout 300s;
    client_max_body_size 10m;
}
EOF
        ;;
    *)
        : > "$HTTP_EXTRA"
        ;;
esac

# Render the ACME-locations snippet for legacy compatibility. As of
# v2.18.0 the dedicated :81 ACME listener was removed and ACME paths
# are served on the same listeners as the dashboard / install
# bootstrap (see dashboard-locations.conf and http-mode.conf above).
# The snippet is rendered as an empty file so any third-party
# `include` left over in custom configs still resolves cleanly.
ACME_LOCATIONS=/etc/nginx/snippets/acme-locations.conf
: > "$ACME_LOCATIONS"

# Render the HTTP listener's main routing block. Two modes:
#
#   * default ("redirect"): every request that isn't the install
#     bootstrap surface redirects to https://$host:8443. Used for
#     dev / direct-host access where the only TLS endpoint is the
#     frontend's own internal-CA cert on port 8443.
#
#   * "proxied" (BEHIND_REVERSE_PROXY=true): the listener serves the
#     full dashboard. Use when an external reverse proxy (nginx,
#     Apache, HAProxy, Traefik) terminates Let's Encrypt TLS and
#     forwards plain HTTP to the container. The proxy MUST set
#     X-Forwarded-Proto=https so the backend builds correct URLs.
#     Agent / k8s-operator endpoints return 421 here — those paths
#     require mTLS and are only available on the 8443 listener with
#     the internal CertDax CA.
# Security headers for the reverse-proxy listener. Rendered as a separate
# snippet because an add_header inside a location{} drops ALL
# server-level add_header directives: every location in http-mode.conf
# that sets its own header includes this file again, so the anti-framing
# headers (X-Frame-Options DENY + CSP frame-ancestors 'none') are on
# every response and the dashboard can never be embedded in an iframe
# on another site (clickjacking / phishing). No HSTS here: TLS is
# terminated by the upstream proxy, which owns that header for its
# domain.
PROXY_SECURITY_HEADERS=/etc/nginx/snippets/proxy-security-headers.conf
cat > "$PROXY_SECURITY_HEADERS" <<'EOF'
add_header X-Content-Type-Options "nosniff" always;
add_header X-Frame-Options "DENY" always;
add_header X-XSS-Protection "1; mode=block" always;
add_header Referrer-Policy "strict-origin-when-cross-origin" always;
add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;
add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'" always;
EOF

HTTP_MODE=/etc/nginx/snippets/http-mode.conf
case "$(echo "$BEHIND_REVERSE_PROXY" | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|on)
        cat > "$HTTP_MODE" <<'EOF'
# Reverse-proxy mode: serve dashboard SPA + dashboard API + /openbao/
# over plain HTTP. The upstream proxy is responsible for TLS termination
# and for setting X-Forwarded-Proto=https.
include /etc/nginx/snippets/resolver.conf;

set $real_scheme https;

# Security headers (see PROXY_SECURITY_HEADERS above). Locations below
# that set their own add_header include the same file again.
include /etc/nginx/snippets/proxy-security-headers.conf;

gzip on;
gzip_types text/plain text/css application/json application/javascript text/xml application/xml text/javascript image/svg+xml;
gzip_min_length 256;

root /usr/share/nginx/html;
index index.html;

# Agent / operator endpoints require mTLS and are only available on
# the 8443 listener (internal CertDax CA). Tell well-behaved clients
# to retry on the correct host:port.
location /api/agent/ {
    return 421;
}
location /api/k8s-operator/ {
    return 421;
}

location /api/ {
    proxy_pass $backend_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_read_timeout 300s;
    client_max_body_size 10m;
}

# Internal ACME endpoints exposed on the dashboard hostname behind
# the reverse proxy. Mirrors the same allow-list that lives in
# dashboard-locations.conf for the 8443 listener: client-facing
# ACME paths only (acme/, ca, ca/pem, ca_chain, issuer/), gated on
# the runtime toggle marker so a disabled ACME server stays 404.
# Without this block, lego's GET /v1/pki_acme/acme/directory falls
# through to `location /` and gets the SPA index.html instead of
# the JSON directory.
location ~ ^/v1/pki_acme/(acme/|ca$|ca/pem$|ca_chain$|issuer/) {
    if (!-f /var/lib/certdax/acme/enabled) { return 404; }
    proxy_pass $openbao_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_read_timeout 60s;
    client_max_body_size 1m;
}
location ~ ^/v1/pki_acme_root/(ca$|ca/pem$|ca_chain$|issuer/) {
    if (!-f /var/lib/certdax/acme/enabled) { return 404; }
    proxy_pass $openbao_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_read_timeout 60s;
    client_max_body_size 1m;
}

# acme-dns-protocol API on the dashboard hostname (v2.18.0+).
# See dashboard-locations.conf above for the full rationale; the
# defense-in-depth gates (toggle marker, POST-only) are duplicated
# here so the proxied :80 listener has the same surface as the
# direct :8443 listener.
location ~ ^/acme-dns/(register|update)$ {
    if (!-f /var/lib/certdax/acme/enabled) { return 404; }
    if ($request_method != POST) { return 405; }

    rewrite ^/acme-dns/(.*)$ /$1 break;
    proxy_pass $acme_server_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_read_timeout 30s;
    client_max_body_size 64k;
}

location ~ ^/(health|version) {
    proxy_pass $backend_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
}

location /openbao/ {
    rewrite ^/openbao/(.*)$ /$1 break;
    proxy_pass $openbao_upstream;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $real_scheme;
    proxy_set_header X-SSL-Client-Verify "";
    proxy_set_header X-SSL-Client-S-DN "";
    proxy_read_timeout 60s;
    client_max_body_size 1m;
}

location = /manifest.webmanifest {
    default_type application/manifest+json;
    add_header Cache-Control "no-cache";
    include /etc/nginx/snippets/proxy-security-headers.conf;
}

# ES module assets (.mjs — e.g. the pdf.js worker). Served as JavaScript
# so the browser accepts the module worker; without this nginx serves
# .mjs as octet-stream and in-browser PDF rendering breaks.
location ~* \.mjs$ {
    default_type application/javascript;
    expires 1y;
    add_header Cache-Control "public, immutable";
    include /etc/nginx/snippets/proxy-security-headers.conf;
}

location /assets/ {
    expires 1y;
    add_header Cache-Control "public, immutable";
    include /etc/nginx/snippets/proxy-security-headers.conf;
}

location / {
    try_files $uri $uri/ /index.html;
    add_header Cache-Control "no-cache, no-store, must-revalidate" always;
    add_header Pragma "no-cache" always;
    add_header Expires "0" always;
    include /etc/nginx/snippets/proxy-security-headers.conf;
}
EOF
        ;;
    *)
        cat > "$HTTP_MODE" <<EOF
# Default: redirect everything to https://\$host:${PUBLIC_HTTPS_PORT}. Locations
# more specific than \`/\` (e.g. the install bootstrap surface in
# http-extra.conf) take precedence and bypass this redirect.
location / {
    return 301 https://\$host:${PUBLIC_HTTPS_PORT}\$request_uri;
}
EOF
        ;;
esac

# Render the PROXY-protocol snippet included from the 8443 server{}
# block. When STREAM_PROXY_ENABLED is true we add a second `listen
# 8444 ssl proxy_protocol` plus the trusted-IP whitelist for
# set_real_ip_from. When false the snippet stays empty so a deployment
# without an upstream stream proxy never opens 8444 at all.
PROXY_PROTOCOL=/etc/nginx/snippets/proxy-protocol.conf
case "$(echo "$STREAM_PROXY_ENABLED" | tr '[:upper:]' '[:lower:]')" in
    1|true|yes|on)
        {
            echo "listen 8444 ssl proxy_protocol;"
            # Split STREAM_PROXY_TRUSTED_IPS on commas / whitespace and
            # emit one set_real_ip_from per entry. Without any entry
            # nginx silently ignores the PROXY header, so we fail
            # loudly into the log instead.
            if [ -z "${STREAM_PROXY_TRUSTED_IPS}" ]; then
                echo "[frontend-entrypoint] STREAM_PROXY_ENABLED=true but STREAM_PROXY_TRUSTED_IPS is empty — \$remote_addr will NOT be rewritten." >&2
            else
                # shellcheck disable=SC2086
                set -- $(echo "$STREAM_PROXY_TRUSTED_IPS" | tr ',' ' ')
                for cidr in "$@"; do
                    [ -n "$cidr" ] || continue
                    echo "set_real_ip_from $cidr;"
                done
            fi
            echo "real_ip_header proxy_protocol;"
        } > "$PROXY_PROTOCOL"
        ;;
    *)
        : > "$PROXY_PROTOCOL"
        ;;
esac

log() { echo "[frontend-entrypoint] $*" >&2; }

wait_for_creds() {
    i=0
    while [ ! -s "$CRED_DIR/role_id" ] || [ ! -s "$CRED_DIR/secret_id" ]; do
        i=$((i + 1))
        if [ $i -gt 60 ]; then
            log "Timed out waiting for AppRole credentials in $CRED_DIR"
            exit 1
        fi
        log "Waiting for AppRole credentials in $CRED_DIR ..."
        sleep 2
    done
}

vault_login() {
    role_id="$(cat "$CRED_DIR/role_id")"
    secret_id="$(cat "$CRED_DIR/secret_id")"
    resp="$(curl -fsS \
        --request POST \
        --data "{\"role_id\":\"$role_id\",\"secret_id\":\"$secret_id\"}" \
        "$VAULT_ADDR/v1/auth/approle/login")"
    echo "$resp" | jq -r '.auth.client_token'
}

# Names the pki_internal "frontend" role always allows. Used as a temporary
# fallback when the configured names are rejected: only the post-upgrade
# bootstrap job updates the role, so a new hostname (a changed
# ingress.host or agentService.hostname) is refused until that job has
# run. Exiting instead would crash-loop the new pod, keep the rollout
# from ever becoming ready and, under `helm upgrade --wait`, keep that
# job from running at all.
FALLBACK_CN="frontend.certdax.internal"
FALLBACK_ALT_NAMES="frontend,frontend.certdax.internal,localhost"
# Retry interval for the configured names while on the fallback cert.
DEGRADED_RETRY_INTERVAL="${DEGRADED_RETRY_INTERVAL:-60}"

# issue_cert <token> [cn] [alt_names]
issue_cert() {
    token="$1"
    cn="${2:-$FRONTEND_HOSTNAME}"
    alt="${3:-$FRONTEND_ALT_NAMES}"
    payload="$(jq -n \
        --arg cn "$cn" \
        --arg alt "$alt" \
        --arg ip  "$FRONTEND_IP_SANS" \
        --arg ttl "$FRONTEND_TTL" \
        '{common_name:$cn, alt_names:$alt, ip_sans:$ip, ttl:$ttl, format:"pem"}')"
    curl -fsS \
        --header "X-Vault-Token: $token" \
        --request POST \
        --data "$payload" \
        "$VAULT_ADDR/v1/pki_internal/issue/frontend"
}

fetch_ca_chain() {
    # ca_chain is unauthenticated.
    curl -fsS "$VAULT_ADDR/v1/pki_internal/ca_chain" || true
}

write_certs() {
    json="$1"
    cert="$(echo "$json" | jq -r '.data.certificate')"
    key="$(echo "$json" | jq -r '.data.private_key')"
    issuing_ca="$(echo "$json" | jq -r '.data.issuing_ca')"
    chain="$(echo "$json" | jq -r '.data.ca_chain // [] | join("\n")')"

    if [ -z "$cert" ] || [ "$cert" = "null" ] || [ -z "$key" ] || [ "$key" = "null" ]; then
        log "Vault response missing certificate/private_key"
        return 1
    fi

    # server.crt = leaf + chain (helps clients without ca trust)
    {
        printf '%s\n' "$cert"
        if [ -n "$chain" ]; then printf '%s\n' "$chain"; fi
    } > "$TLS_DIR/server.crt.new"
    printf '%s\n' "$key" > "$TLS_DIR/server.key.new"

    # ca.crt: full chain used for verifying agent client certs.
    if [ -s "$CRED_DIR/ca.pem" ]; then
        cat "$CRED_DIR/ca.pem" > "$TLS_DIR/ca.crt.new"
    elif [ -n "$issuing_ca" ] && [ "$issuing_ca" != "null" ]; then
        printf '%s\n' "$issuing_ca" > "$TLS_DIR/ca.crt.new"
    else
        # Fallback: pull the root via the unauth ca/pem endpoint.
        curl -fsS "$VAULT_ADDR/v1/pki_internal/ca/pem" > "$TLS_DIR/ca.crt.new"
    fi

    chmod 0644 "$TLS_DIR/server.crt.new" "$TLS_DIR/ca.crt.new"
    chmod 0600 "$TLS_DIR/server.key.new"
    mv "$TLS_DIR/server.crt.new" "$TLS_DIR/server.crt"
    mv "$TLS_DIR/server.key.new" "$TLS_DIR/server.key"
    mv "$TLS_DIR/ca.crt.new"     "$TLS_DIR/ca.crt"
}

# issue_and_install [fallback]: issue with the configured names, or with
# FALLBACK_CN / FALLBACK_ALT_NAMES when called with "fallback".
issue_and_install() {
    token="$(vault_login)"
    if [ -z "$token" ] || [ "$token" = "null" ]; then
        log "AppRole login failed"
        return 1
    fi
    if [ "${1:-}" = "fallback" ]; then
        req_cn="$FALLBACK_CN"; req_alt="$FALLBACK_ALT_NAMES"
    else
        req_cn="$FRONTEND_HOSTNAME"; req_alt="$FRONTEND_ALT_NAMES"
    fi
    json="$(issue_cert "$token" "$req_cn" "$req_alt")" || {
        log "Issuing frontend certificate failed (CN=$req_cn)"
        return 1
    }
    write_certs "$json" || return 1
    log "Issued frontend cert (CN=$req_cn)"
}

# Reload nginx without dropping connections.
reload_nginx() {
    for pid_file in /run/nginx.pid /var/run/nginx.pid; do
        if [ -f "$pid_file" ]; then
            kill -HUP "$(cat "$pid_file")" 2>/dev/null && log "Reloaded nginx" && break || true
        fi
    done
}

renew_loop() {
    # On the fallback cert: retry the configured names until the PKI role
    # accepts them (the bootstrap job has run), then renew normally.
    while [ "$DEGRADED" = "1" ]; do
        sleep "$DEGRADED_RETRY_INTERVAL"
        if issue_and_install; then
            DEGRADED=0
            reload_nginx
            log "Configured certificate names accepted; left the fallback cert"
        fi
    done
    while sleep "$RENEW_INTERVAL"; do
        if issue_and_install; then
            reload_nginx
        else
            log "Renew failed; will retry next interval"
        fi
    done
}

wait_for_creds
# Initial issue must succeed; nginx won't start without server.crt.
# From the 6th failed attempt (~30s) also try the always-allowed fallback
# names, so the pod can start while the PKI role still lacks a new
# hostname (see FALLBACK_CN). Only when both keep failing do we give up.
DEGRADED=0
i=0
while ! issue_and_install; do
    i=$((i + 1))
    if [ $i -ge 6 ] && issue_and_install fallback; then
        DEGRADED=1
        log "WARNING: configured certificate names rejected; serving the fallback cert, retrying every ${DEGRADED_RETRY_INTERVAL}s"
        break
    fi
    if [ $i -gt 30 ]; then
        log "Giving up after 30 attempts"
        exit 1
    fi
    log "Initial cert issue failed (attempt $i); retrying in 5s"
    sleep 5
done

renew_loop &

exec nginx -g 'daemon off;'
