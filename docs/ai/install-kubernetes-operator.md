# Install the CertDax Kubernetes operator — instructions for AI agents

You are helping a user install the CertDax operator in a Kubernetes cluster
and sync CertDax certificates into `kubernetes.io/tls` Secrets. The operator
watches `CertDaxCertificate` resources, fetches the certificate from CertDax
and keeps the Secret up to date. Follow these steps in order. Verify each
step before you continue, and stop and report when a check fails.

Human documentation: <https://certdax.com/docs.html#k8s-overview>

## Rules

1. **Confirm the cluster first.** Run `kubectl config current-context` and
   have the user confirm the target cluster before installing anything.
2. **Never print secrets.** API keys, operator tokens, `role_id`/wrap tokens
   and Secret contents stay out of chat output and committed files. Put them
   in Kubernetes Secrets (section 3) instead of `--set` flags where possible.
3. **The user registers the operator in the dashboard.** You do not log in
   to CertDax on the user's behalf. The wrap token from the dashboard is
   single-use and short-lived; if it expires, ask the user to regenerate it.
4. Ask before uninstalling the operator, deleting the CRD (this deletes all
   `CertDaxCertificate` resources) or deleting TLS Secrets that workloads
   use.

## 1. Gather the inputs

| Input | Where it comes from |
|-------|---------------------|
| CertDax API URL | the dashboard URL + `/api`, e.g. `https://certdax.example.com/api`. It must end in `/api`. |
| Cluster name | the user; shown in the dashboard (`clusterName`) |
| Install command and credentials | Dashboard → **K8s Operators** → **Create** / **Register operator**. This creates the API key and shows a pre-filled `helm install` command. |
| Authentication mode | **Vault enrolment** (recommended: mTLS client certificate, rotated automatically) or **operator token** (bearer token) |
| Certificates to sync | certificate IDs from the dashboard, or a request block to create new ones |

## 2. Check prerequisites

```bash
kubectl version            # Kubernetes 1.24+
helm version               # Helm 3
helm list -n certdax-system
kubectl run certdax-check --rm -i --restart=Never --image=curlimages/curl -- \
  curl -sS -o /dev/null -w '%{http_code}\n' https://certdax.example.com/
```

The operator pods must reach the CertDax API URL. With Vault enrolment they
also need the OpenBao URL (`https://<host>/openbao`) and the mTLS endpoint:
port 10443 on Docker Compose, or the Helm `agentService` address /
NodePort. The dashboard fills these in.

## 3. Install

### Option A — Vault enrolment (recommended)

Use the command the dashboard shows after **Register operator**. It writes
the CA bundle to `ca.pem` and then runs:

```bash
helm repo add certdax https://charts.certdax.com
helm repo update

helm install certdax-operator certdax/certdax-operator \
  --namespace certdax-system --create-namespace \
  --set certdax.apiUrl=https://certdax.example.com/api \
  --set certdax.mtlsApiUrl=https://certdax.example.com:10443/api \
  --set certdax.existingSecret=certdax-api-credentials \
  --set clusterName=my-cluster \
  --set vault.enabled=true \
  --set vault.addr=https://certdax.example.com/openbao \
  --set vault.roleId=<role-id> \
  --set vault.wrapToken=<wrap-token> \
  --set vault.commonName=<common-name> \
  --set-file certdax.caBundle=./ca.pem
```

Run the dashboard's command as the user gave it. The dashboard version has
`--set certdax.apiKey=...`; replace that with an existing Secret if the user
agrees:

```bash
kubectl create namespace certdax-system
kubectl create secret generic certdax-api-credentials -n certdax-system \
  --from-literal=api-key="$CERTDAX_API_KEY"      # value from the user's environment
```

Delete `ca.pem` after the install. It is public CA material, but it does
not belong in the working directory.

### Option B — operator token

```bash
kubectl create namespace certdax-system
kubectl create secret generic certdax-api-credentials -n certdax-system \
  --from-literal=api-key="$CERTDAX_API_KEY"
kubectl create secret generic certdax-operator-token -n certdax-system \
  --from-literal=operator-token="$CERTDAX_OPERATOR_TOKEN"

helm install certdax-operator certdax/certdax-operator -n certdax-system \
  --set certdax.apiUrl=https://certdax.example.com/api \
  --set certdax.existingSecret=certdax-api-credentials \
  --set certdax.existingOperatorTokenSecret=certdax-operator-token \
  --set clusterName=my-cluster
```

Optional values: `watchNamespace` (default: all namespaces),
`certdax.syncInterval` (default `1h`).

## 4. Check the installation

```bash
kubectl get pods -n certdax-system                 # certdax-operator ... 1/1 Running
kubectl get crd certdaxcertificates.certdax.com
kubectl logs -n certdax-system deploy/certdax-operator --tail=50
```

The operator appears as connected under **K8s Operators** in the dashboard.

## 5. Sync a certificate

```yaml
apiVersion: certdax.com/v1alpha1
kind: CertDaxCertificate
metadata:
  name: webapp-cert
  namespace: default
spec:
  certificateId: 42          # ID from the dashboard
  type: selfsigned           # "selfsigned" (also CA-signed) or "acme"
  secretName: webapp-tls     # TLS Secret to create
  syncInterval: "1h"
  includeCA: true
```

```bash
kubectl apply -f webapp-cert.yaml
kubectl get cdxcert -n default                     # READY must become true
kubectl get secret webapp-tls -n default -o jsonpath='{.type}'   # kubernetes.io/tls
```

Reference the Secret from an Ingress (`spec.tls[].secretName`) or a Traefik
IngressRoute (`tls.secretName`). Do not print the Secret's data.

Since v7.14.0 a hand-written `certificateId` only works in namespaces listed
in the Helm value `security.certificateIdNamespaces` (otherwise the resource
stays not ready, reason `CertificateIdNotAllowed`); prefer deploying the
certificate from the dashboard, or a `request` block. A `secretNamespace`
other than the resource's own needs `security.secretNamespaces`.

Other spec fields: `secretNamespace`, `secretLabels`, `secretAnnotations`,
and `request` (with `certificateId: 0`) to create a new certificate. See
<https://certdax.com/docs.html#k8s-request-cert>.

## 6. Troubleshooting

`kubectl describe cdxcert <name>` shows the status message.

| Message | Cause | Fix |
|---------|-------|-----|
| `API returned 401` | invalid API key | check `certdax.apiKey` or the referenced Secret |
| `API returned 404` | wrong certificate ID or no access | check the ID and the API key's permissions |
| `connection refused` | API not reachable from the cluster | check `certdax.apiUrl` (ends in `/api`) and network policies |
| `Failed to create secret: forbidden` | RBAC | the operator's ServiceAccount needs to create Secrets in the target namespace (`watchNamespace`) |
| Enrolment fails, wrap token error | wrap token used or expired | ask the user to regenerate it in the dashboard, then `helm upgrade` with the new value |
| Heartbeat fails with Vault enrolment | `mtlsApiUrl` points at a TLS-terminating Ingress | use the mTLS endpoint (port 10443 / `agentService`) |

## 7. Upgrade and uninstall

```bash
helm repo update
helm upgrade certdax-operator certdax/certdax-operator -n certdax-system --reuse-values
```

Uninstall only after the user confirms. Existing TLS Secrets remain, but
they are no longer renewed:

```bash
helm uninstall certdax-operator -n certdax-system
```
