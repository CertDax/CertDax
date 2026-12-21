# Deploy CertDax on Kubernetes with Helm — instructions for AI agents

You are helping a user install, upgrade or recover CertDax on a Kubernetes
cluster with the `certdax/certdax` Helm chart. Follow these steps in order.
Verify each step before you continue, and stop and report when a check
fails.

Human documentation: <https://certdax.com/docs.html#quick-start-helm>

## Rules

1. **Confirm the cluster first.** Run `kubectl config current-context` and
   have the user confirm that this is the right cluster and namespace before
   you create or change anything.
2. **Ask before destructive actions.** Never run any of these without the
   user's explicit approval for that specific command: `helm uninstall`,
   `kubectl delete` on the release namespace, a PVC, a StatefulSet or the
   `<release>-openbao-keys` Secret, `helm rollback`, or restoring a backup.
   The OpenBao PVCs and the keys Secret together hold the encryption keys
   for every stored private key. Losing either makes the data unrecoverable.
3. **Never print secrets.** Do not output Secret contents
   (`kubectl get secret -o yaml`, `-o jsonpath`, `base64 -d`) to the
   conversation, and do not put secrets in files you commit. When you export
   the keys Secret for the user, write it to a file with restricted
   permissions and only report the path.
4. **Backups are the cluster's job.** The Helm chart has no snapshot or
   restore feature (unlike `make upgrade` on Docker Compose). Do not build
   a backup solution unless the user asks. Do check that one exists before
   an upgrade (section 8).
5. Keep the install reproducible: put every setting in a values file (for
   example `certdax-values.yaml`) instead of a long list of `--set` flags,
   and keep that file without secrets.

## 1. Gather the inputs

| Input | Default | Values |
|-------|---------|--------|
| Release name and namespace | `certdax` / `certdax` | `helm install <release> -n <ns>` |
| Dashboard hostname | — | `ingress.host` |
| Ingress class | cluster default | `ingress.className` (`nginx`, `traefik`, `haproxy`, ...) |
| TLS for the Ingress | off | `ingress.tls.enabled`, `ingress.tls.secretName` (cert-manager or the CertDax operator can fill it) |
| Built-in PostgreSQL or external | built-in | `postgresql.enabled=false` + `certdax.externalDatabaseUrl` |
| Storage class | cluster default | `postgresql.storage.storageClass`, `openbao.storage.storageClass` |
| High availability | no | `-f examples/values-ha.yaml` (needs ≥ 3 worker nodes) |
| How agents reach the mTLS port | — | `agentService` (LoadBalancer, e.g. MetalLB) or NodePorts (`examples/values-reverse-proxy.yaml`) |
| Enforce Pod Security "restricted" on the namespace | no | namespace label (section 4) |
| Chart version | latest | `--version <x.y.z>` |

The Ingress serves only the dashboard. Agents and Kubernetes operators need
end-to-end mTLS with CertDax's internal CA on a separate port (10443). An
Ingress or TLS-terminating proxy cannot carry that traffic. Ask the user
which of the two options above they want if agents will be used.

## 2. Check prerequisites

```bash
kubectl version
helm version                                   # Helm 3
kubectl get ingressclass
kubectl get storageclass
kubectl get ns <namespace> 2>/dev/null || echo "namespace does not exist yet"
helm list -n <namespace>                       # an existing release means: upgrade, see section 8
```

The images come from `ghcr.certdax.com`. They are public, so no pull secret
is needed.

## 3. Write the values file

Minimal example:

```yaml
# certdax-values.yaml (no secrets in this file)
ingress:
  host: certdax.example.com
  className: nginx
  tls:
    enabled: true
    secretName: certdax-tls
```

Add what the user chose:

```yaml
# Dedicated LoadBalancer address for agent mTLS (MetalLB or a cloud LB)
agentService:
  enabled: true
  loadBalancerIP: 10.0.0.60                 # fixed IP, also added to the cert
  hostname: agents.certdax.example.com      # optional DNS name for agents
  loadBalancerSourceRanges: ["10.0.0.0/8"]  # optional: who may connect

# External database instead of the built-in PostgreSQL. Get the URL from
# the user; prefer certdax.existingSecret over putting it in this file.
postgresql:
  enabled: false
```

Notes:

- `SECRET_KEY` and the PostgreSQL password are generated on first install
  and kept across upgrades. Do not set them unless the user wants their own
  (`certdax.existingSecret`, `postgresql.auth.existingSecret`).
- Image tags default to the chart's `appVersion`. Do not pin `image.tag`
  unless the user asks.
- `BEHIND_REVERSE_PROXY` is set automatically when the Ingress is enabled.
- OpenBao defaults: version 2.7.0 (the chart refuses older versions),
  Shamir 5 shares with threshold 3, auto-unseal sidecar on, audit log on.
- For HA, start from the chart's `examples/values-ha.yaml` and set the real
  `storageClass` values in it.

## 4. Install

```bash
helm repo add certdax https://charts.certdax.com
helm repo update

# Optional, if the user wants Pod Security "restricted" enforced:
kubectl create namespace certdax
kubectl label ns certdax pod-security.kubernetes.io/enforce=restricted

helm install certdax certdax/certdax -n certdax --create-namespace \
  -f certdax-values.yaml --wait --timeout 15m
```

The chart meets the "restricted" Pod Security Standard. Warnings about it
during install mean an outdated chart: run `helm repo update`.

## 5. Check the installation

```bash
kubectl get pods,jobs,pvc -n certdax
kubectl logs -n certdax job/certdax-openbao-init
kubectl get secret certdax-openbao-keys -n certdax -o name    # only check that it exists
kubectl exec -n certdax certdax-openbao-0 -c openbao -- \
  env BAO_ADDR=http://127.0.0.1:8200 bao status                    # Sealed: false
```

Expected:

- All pods are `Running`/`Ready`. The OpenBao pod has 3 containers:
  `openbao`, `unseal-watcher` and `audit-shipper`.
- The `openbao-init` and `openbao-bootstrap` Jobs completed. A failed init
  Job is kept for 24 hours; read its log.
- The Secret `<release>-openbao-keys` exists.
- `https://<ingress.host>/` shows the dashboard.

With `agentService` enabled:
`kubectl get svc -n certdax certdax-agent` shows the external IP.

## 6. Hand over to the user

1. **Export the keys Secret and move it off-cluster.** PVC backups cannot be
   unsealed without it:

   ```bash
   umask 077
   kubectl get secret certdax-openbao-keys -n certdax -o yaml > certdax-recovery.yaml
   # or encrypted:
   kubectl get secret certdax-openbao-keys -n certdax -o yaml | gpg -e -r you@example.com > certdax-recovery.yaml.gpg
   ```

   Report only the file path. Tell the user to store it apart from the
   volume backups and remove the plaintext copy afterwards.
2. **Make sure the cluster backup covers CertDax:** the PostgreSQL PVC (or
   the external database), the OpenBao data PVC(s) and the keys Secret, kept
   apart from the volume backups.
3. **Open the dashboard and create the first admin account.** The setup
   wizard asks for a one-time setup token. Get it with
   `kubectl logs deploy/<release>-backend -n <namespace> | grep 'Setup token'`
   and give it to the user; do not create the admin account yourself.

## 7. Common problems

| Symptom | Check |
|---------|-------|
| `ImagePullBackOff` | `kubectl describe pod`; is `ghcr.certdax.com` reachable from the nodes? |
| `post-upgrade hooks failed: job ...-openbao-init failed` | `kubectl logs job/<release>-openbao-init`. The Job runs in the backend image and waits up to 10 minutes for OpenBao. |
| OpenBao pod not ready after upgrading from OpenBao < 2.7 | `kubectl logs <release>-openbao-0 -c migrate-storage` (one-time migration to pebbledb; the old data stays in `/openbao/data/file-legacy`). |
| PostgreSQL CrashLoop with permission errors after upgrading to ≥ 7.5.0 | The volume is re-owned to uid/gid 70. Debian-based postgres images need uid/gid 999 in `postgresql.podSecurityContext`. |
| Backend not ready, "sealed" in the logs | `bao status` in the OpenBao pod (as in section 5); `kubectl logs <release>-openbao-0 -c unseal-watcher`. |
| Dashboard redirects to `:10443` | `BEHIND_REVERSE_PROXY` was overridden in `frontend.extraEnv`. |

## 8. Upgrade

1. Confirm with the user that a **fresh backup** exists (PVCs plus the keys
   Secret). `helm rollback` only reverts manifests, never data: database
   and OpenBao storage migrations are not undone.
2. Read the release notes for the target version.
3. Upgrade:

   ```bash
   helm repo update
   helm upgrade certdax certdax/certdax -n certdax -f certdax-values.yaml --wait --timeout 15m
   ```

4. Repeat the checks from section 5.

## 9. Restore on a new cluster

Restore order matters:

1. Restore the OpenBao data PVC(s) (and PostgreSQL) with the cluster's
   backup tooling.
2. Apply the keys Secret: `kubectl apply -n certdax -f certdax-recovery.yaml`.
3. Run `helm install` with the same values file.

The init Job sees the initialised OpenBao and leaves it alone. **Never**
apply only the Secret without the OpenBao PVC: OpenBao then initialises a
new, empty store and the init Job overwrites the Secret with new keys.
