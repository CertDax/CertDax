# CertDax Kubernetes Operator

A Kubernetes operator that syncs certificates from CertDax to Kubernetes TLS secrets — similar to cert-manager, but backed by your CertDax instance.

## How It Works

```
┌──────────────┐     CRD watch      ┌───────────────────┐    API call    ┌─────────────┐
│  Kubernetes  │ ◄────────────────── │  CertDax Operator │ ─────────────► │   CertDax   │
│  TLS Secret  │   create/update     │   (controller)    │  fetch cert    │   Backend   │
└──────┬───────┘                     └───────────────────┘                └─────────────┘
       │
       │ references
       ▼
┌──────────────┐
│   Traefik /  │
│ nginx-ingress│
│   / other    │
└──────────────┘
```

1. You create a `CertDaxCertificate` custom resource specifying the certificate ID
2. The operator fetches the certificate from the CertDax API
3. A standard Kubernetes TLS secret is created/updated
4. Traefik, nginx-ingress, or any other ingress controller uses the secret
5. The operator periodically re-syncs to pick up renewals automatically

## Installation

### Prerequisites

- Kubernetes 1.24+
- Helm 3.x
- A CertDax instance with an API key

### Install via Helm

```bash
# Add the Helm repo (when published)
helm repo add certdax https://charts.certdax.com
helm repo update

# Or install from local chart
helm install certdax-operator ./helm/certdax-operator \
  --namespace certdax-system \
  --create-namespace \
  --set certdax.apiUrl=https://certdax.example.com \
  --set certdax.apiKey=your-api-key-here
```

### Using an Existing Secret

If you prefer not to pass the API key via Helm values:

```bash
# Create the secret manually
kubectl create secret generic certdax-api-credentials \
  --namespace certdax-system \
  --from-literal=api-key=your-api-key-here

# Install with existing secret reference
helm install certdax-operator ./helm/certdax-operator \
  --namespace certdax-system \
  --create-namespace \
  --set certdax.apiUrl=https://certdax.example.com \
  --set certdax.existingSecret=certdax-api-credentials
```

## Usage

### Who may use which certificate

The operator's API key can read every certificate in CertDax, private key
included. Since v7.14.0 a `CertDaxCertificate` therefore cannot pick an
arbitrary certificate:

- **`request` block (recommended):** the operator requests the certificate
  and binds its ID to the resource with a signature (annotations
  `certdax.com/*-sig`, key in the Secret `<release>-binding-key`). Editing or
  copying the `certdax.com/certificate-id` annotation has no effect.
- **Deployed from the CertDax dashboard:** allowed everywhere.
- **`certificateId` written by hand** (the examples below): only in namespaces
  listed in the Helm value `security.certificateIdNamespaces` (`["*"]` = all,
  the behaviour before v7.14.0). Elsewhere the resource stays not ready with
  reason `CertificateIdNotAllowed`.
- **`secretNamespace`** other than the resource's own namespace: only for
  namespaces in `security.secretNamespaces` (reason `SecretNamespaceNotAllowed`).
- An existing Secret is only taken over when it is a `kubernetes.io/tls`
  Secret not owned by another resource (reason `SecretNotOwned`).

Upgrading with resources that set `certificateId` by hand:

```bash
helm upgrade certdax-operator certdax/certdax-operator --reuse-values \
  --set-json 'security.certificateIdNamespaces=["default","web"]'
```

### Basic: Self-Signed Certificate

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: my-app-cert
  namespace: default
spec:
  certificateId: 42
  type: selfsigned
  secretName: my-app-tls
```

### ACME Certificate

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: my-acme-cert
  namespace: default
spec:
  certificateId: 15
  type: acme
  secretName: my-acme-tls
  syncInterval: "30m"
```

### With Traefik IngressRoute

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: webapp-cert
  namespace: default
spec:
  certificateId: 42
  type: selfsigned
  secretName: webapp-tls
  syncInterval: "1h"
---
apiVersion: traefik.io/v1alpha1
kind: IngressRoute
metadata:
  name: webapp
  namespace: default
spec:
  entryPoints:
    - websecure
  routes:
    - match: Host(`webapp.example.com`)
      kind: Rule
      services:
        - name: webapp
          port: 80
  tls:
    secretName: webapp-tls
```

### With Standard Ingress (nginx/Traefik)

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: api-cert
  namespace: default
spec:
  certificateId: 10
  type: acme
  secretName: api-tls
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: api-ingress
  namespace: default
spec:
  tls:
    - hosts:
        - api.example.com
      secretName: api-tls
  rules:
    - host: api.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: api-service
                port:
                  number: 80
```

### With the Gateway API

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: wildcard-cert
  namespace: gateway
spec:
  certificateId: 12
  type: acme
  secretName: wildcard-tls
---
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: main
  namespace: gateway
spec:
  gatewayClassName: traefik
  listeners:
    - name: websecure
      protocol: HTTPS
      port: 443
      hostname: "*.example.com"
      tls:
        certificateRefs:
          - name: wildcard-tls
```

### PKCS#12 keystore (Windows, IIS, Java)

Software that cannot read PEM gets a PFX next to `tls.crt` and `tls.key`.
The shape matches cert-manager's `spec.keystores`, so tools written for a
cert-manager Secret keep working:

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: winvm-cert
  namespace: vms
spec:
  type: selfsigned
  request:
    commonName: winvm.example.internal
    caId: 2
    keyType: rsa
    keySize: 2048
    autoRenew: true
  secretName: winvm-tls
  keystores:
    pkcs12:
      create: true
      passwordSecretRef:        # or: password: "..."
        name: winvm-pfx
        key: password
      profile: LegacyDES        # LegacyRC2 (default) | LegacyDES | Modern2023
```

The Secret then also holds `keystore.p12` (key, certificate and chain) and,
when a CA is known, `truststore.p12`. Use `LegacyDES` for Windows Server
2016 and older, `Modern2023` (AES-256) where OpenSSL 3 or Windows Server
2019+ reads it. The keystore is only rebuilt when the certificate, key, CA,
password or profile changes; a missing password Secret leaves the TLS data
in place and is reported in the status message.

### Where a certificate is used

The dashboard's **Used by** column shows, per certificate, what uses its
Secret: Ingresses and Traefik IngressRoutes (`tls.secretName`), Gateway API
Gateways (listener `tls.certificateRefs`) with the HTTPRoutes attached to those
listeners, and the Deployments, StatefulSets, DaemonSets, CronJobs or Pods that
mount the Secret. For this the operator needs `get`/`list` on `gateways`,
`httproutes` and `pods`; the Helm chart grants that. Without the Gateway API
CRDs or that access the column simply shows less.

### With Traefik TLSStore (Default Certificate)

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: default-cert
  namespace: traefik
spec:
  certificateId: 1
  type: selfsigned
  secretName: default-tls
  includeCA: true
---
apiVersion: traefik.io/v1alpha1
kind: TLSStore
metadata:
  name: default
  namespace: traefik
spec:
  defaultCertificate:
    secretName: default-tls
```

### CA Certificate with Custom Labels

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: internal-ca
  namespace: cert-store
spec:
  certificateId: 5
  type: selfsigned
  secretName: internal-ca-tls
  includeCA: true
  secretLabels:
    environment: production
    team: platform
  secretAnnotations:
    description: "Internal CA for service mesh"
```

## CRD Reference

### Spec Fields

| Field              | Type              | Default      | Description                                                |
|--------------------|-------------------|--------------|------------------------------------------------------------|
| `certificateId`    | int               | `0`          | Certificate ID in CertDax. Set to `0` with a `request` block to create a new certificate. A hand-written ID needs `security.certificateIdNamespaces` (see [Who may use which certificate](#who-may-use-which-certificate)) |
| `type`             | string            | `selfsigned` | Certificate type: `selfsigned` or `acme`                   |
| `request`          | object            | —            | Request block to create a new certificate (see below)      |
| `secretName`       | string            | *required*   | Name of the TLS secret to create                           |
| `secretNamespace`  | string            | CR namespace | Override namespace for the secret; another namespace needs `security.secretNamespaces` |
| `syncInterval`     | string            | `1h`         | Re-sync interval (Go duration: `30m`, `1h`, `24h`)        |
| `includeCA`        | bool              | `true`       | Include CA cert in `ca.crt` field of the secret (ACME: the intermediates) |
| `secretLabels`     | map[string]string | `{}`         | Additional labels for the TLS secret                       |
| `secretAnnotations`| map[string]string | `{}`         | Additional annotations for the TLS secret                  |
| `deletePolicy`     | string            | `Retain`     | `Delete`: remove the certificates this resource requested from CertDax when it is deleted or its request changes (not while another `CertDaxCertificate` uses them; never an id from `certificateId`, never a CA) |

### Request Block Fields

When `certificateId` is `0`, the operator can request a new certificate via the `request` block:

| Field            | Type   | Default | Description                                                        |
|------------------|--------|---------|--------------------------------------------------------------------|
| `commonName`     | string | *required* | Primary domain / CN for the certificate                         |
| `sanDomains`     | string | `""`    | Comma-separated Subject Alternative Names                         |
| `providerId`     | int    | —       | ACME provider ID (required when `type: acme`)                      |
| `dnsProviderId`  | int    | —       | DNS provider ID for dns-01 challenge (required when `type: acme`)  |
| `caId`           | int    | —       | CA certificate ID for CA-signed self-signed certs                  |
| `isCA`           | bool   | `false` | Create a CA certificate instead of a regular certificate           |
| `autoRenew`      | bool   | `true`  | Enable automatic renewal in CertDax                                |
| `reuseKey`       | bool   | `false` | ACME: keep the private key on renewal, for a pinned key (e.g. a DANE TLSA `3 1 1` record). Revoking the certificate turns it off |
| `validityDays`   | int    | `365`   | Validity period (self-signed only, ACME is determined by the CA)   |
| `keyType`        | string | `rsa` (self-signed) / `ec` (ACME) | Private key algorithm: `rsa` or `ec` |
| `keySize`        | int    | `4096` / `256` | `2048`/`3072`/`4096` for rsa, `256`/`384` for ec (ACME: rsa `2048`/`4096`) |
| `country`        | string | —       | ISO 3166-1 alpha-2 country code (e.g. `NL`)                       |
| `state`          | string | —       | State or province name                                             |
| `locality`       | string | —       | City or locality name                                              |
| `organization`   | string | —       | Organization name                                                  |
| `organizational_unit` | string | — | Department / Organizational Unit (OU)                              |

> **Note:** Subject fields (`country`, `state`, `locality`, `organization`, `organizational_unit`) are included in the CSR. Let's Encrypt ignores these fields, but other CA providers may include them in the issued certificate.

An ACME request that matches an existing certificate in CertDax (same names, provider, DNS provider and key
algorithm) gets that certificate back instead of a new order, so re-creating a `CertDaxCertificate` does not
use up the CA's rate limits. If that certificate's last request failed, re-applying retries it.

The CA (`providerId`) must be a global CA or one of the API user's groups and switched on; the DNS provider
must belong to the API user's groups. The API user has to be in a group.

#### ACME certificates in the secret

- `tls.crt` holds the full chain (certificate + intermediates), as web and mail servers serve it as-is.
  Private-CA certificates keep the certificate only; their CA is in `ca.crt`.
- While CertDax renews, or after a renewal failed, the secret keeps the last issued certificate.
  The status says so (`renewal in progress` / `renewal failed in CertDax: <reason>`) and the operator
  looks again every 5 minutes.
- A first request that failed shows CertDax's reason in the status (reason `Failed`).
  CertDax retries failed requests of auto-renew certificates every 12 hours
  (`ACME_ERROR_RETRY_HOURS`); Renew in the dashboard retries at once.

### Changing a request

Changing `type` or the `request` block orders a new certificate. The secret keeps the current
certificate until CertDax has issued the new one, then switches (`status.certificateId` follows).
The status says `New certificate (id=N) for the changed request is being issued` meanwhile. With
`deletePolicy: Delete` the replaced certificate is then removed from CertDax. A change CertDax
answers with the same certificate (e.g. only `reuseKey`) does not order anything.

### Renewing on demand

Set the annotation `certdax.com/renew-requested` to a new value (for example a timestamp):

```bash
kubectl annotate cdxcert my-acme-cert certdax.com/renew-requested="$(date +%s)" --overwrite
```

The operator asks CertDax to renew once per value and writes the outcome to
`certdax.com/renew-result` (`requested`, or `refused: <reason>`, e.g. a renewal already running
or a certificate issued less than 7 days ago). Requires CertDax 7.12 or later.

### Status Fields

| Field          | Description                              |
|----------------|------------------------------------------|
| `ready`        | Whether the TLS secret is up to date     |
| `secretName`   | Name of the managed TLS secret           |
| `commonName`   | CN from the certificate                  |
| `expiresAt`    | Certificate expiry (ISO 8601)            |
| `lastSyncedAt` | Last successful sync time                |
| `message`      | Human-readable status message            |
| `certdaxStatus`| State in CertDax: `valid`, `pending`, `processing`, `renewing` or `error` |
| `conditions`   | Standard Kubernetes conditions           |

### kubectl Examples

```bash
# List all CertDax certificates
kubectl get certdaxcertificates
kubectl get cdxcert  # short name

# Check status
kubectl describe cdxcert my-app-cert

# Watch for changes
kubectl get cdxcert -w

# Example output:
# NAME           TYPE         SECRET        READY   CN                EXPIRES                    AGE
# my-app-cert    selfsigned   my-app-tls    true    *.example.com     2027-04-13T00:00:00Z       5m
# my-acme-cert   acme         my-acme-tls   true    api.example.com   2026-07-12T00:00:00Z       2m
```

## Configuration

### Helm Values

| Value                       | Default                                    | Description                          |
|-----------------------------|--------------------------------------------|--------------------------------------|
| `certdax.apiUrl`            | `""`                                       | CertDax backend URL (required)       |
| `certdax.apiKey`            | `""`                                       | API key for authentication           |
| `certdax.existingSecret`    | `""`                                       | Existing K8s secret with `api-key`   |
| `certdax.syncInterval`      | `"1h"`                                     | Default sync interval                |
| `watchNamespace`            | `""`                                       | Restrict to single namespace         |
| `security.certificateIdNamespaces` | `[]`                                | Namespaces where `spec.certificateId` may be set by hand; `["*"]` = all |
| `security.secretNamespaces` | `[]`                                       | Namespaces `spec.secretNamespace` may point to; `["*"]` = all |
| `image.repository`          | `ghcr.certdax.com/certdax/certdax/operator` | Operator image                      |
| `image.tag`                 | `""` (= `v<appVersion>`)                   | Image tag; empty follows the chart   |
| `image.pullPolicy`          | `IfNotPresent`                             | Image pull policy                    |

## Building

```bash
# Build binary
make build

# Build Docker image
make docker

# Run tests
make test
```

## Architecture

The operator uses [controller-runtime](https://github.com/kubernetes-sigs/controller-runtime) and follows the standard Kubernetes operator pattern:

- **CRD** (`CertDaxCertificate`): Declarative desired state
- **Controller**: Watches CRDs, reconciles by fetching from CertDax API
- **TLS Secret**: Standard `kubernetes.io/tls` secret compatible with all ingress controllers
- **Owner References**: Secrets are garbage-collected when the CR is deleted (same-namespace only)

The operator communicates with CertDax via the `/api/k8s/certificate/{type}/{id}` endpoints using API key authentication.
