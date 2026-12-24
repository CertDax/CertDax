# Changelog

## v7.14.1 — 2026-12-24

### ✨ Features
- feat(operator): show Rook CephClusters in "Used by" (8409ee8)

### 🏗️ Chores & maintenance
- chore(release): v7.14.1 (ed26b03)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.14.0...v7.14.1)

---


## v7.14.0 — 2026-12-24

### ✨ Features
- feat(operator)!: bind certificate IDs to the resource that requested them (e23d322)

### 🏗️ Chores & maintenance
- chore(release): v7.14.0 (edf0c59)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.13.5...v7.14.0)

---


## v7.13.5 — 2026-12-24

### 🐛 Fixes
- fix(operator): cache only the operator's own Secrets (7d7586b)

### 🏗️ Chores & maintenance
- chore(release): v7.13.5 (64b88de)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.13.4...v7.13.5)

---


## v7.13.4 — 2026-12-23

### 🐛 Fixes
- fix(frontend): show the full "Used by" entries on the operator page (a32cd3f)

### 🏗️ Chores & maintenance
- chore(release): v7.13.4 (691fe4d)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.13.3...v7.13.4)

---


## v7.13.3 — 2026-12-23

### 🐛 Fixes
- fix(operator): release the cleanup finalizer without re-adding foregroundDeletion (ad3c523)

### 🏗️ Chores & maintenance
- chore(release): v7.13.3 (3fb2168)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.13.2...v7.13.3)

---


## v7.13.2 — 2026-12-23

### 🐛 Fixes
- fix(frontend): stop the dashboard from being framed behind a reverse proxy (fd8a4aa)

### 🏗️ Chores & maintenance
- chore(release): v7.13.2 (dbe4346)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.13.1...v7.13.2)

---


## v7.13.1 — 2026-12-23

### ✨ Features
- feat(frontend): keep CertDax instances out of search engines (5acc83e)

### 🏗️ Chores & maintenance
- chore(release): v7.13.1 (8022743)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.13.0...v7.13.1)

---


## v7.13.0 — 2026-12-23

### ✨ Features
- feat(operator): PKCS#12 keystore in the Secret (spec.keystores.pkcs12) (b0f2f17)
- feat(operator): show Gateway API routes and workloads in "Used by" (c824870)

### 🐛 Fixes
- fix(operator): build the usage collectors with ./main.go (cf67144)

### 🏗️ Chores & maintenance
- chore(release): v7.13.0 (aa0c8f0)
- chore(release): v7.13.0 (b1011ef)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.12.1...v7.13.0)

---


## v7.12.1 — 2026-12-23

### 🐛 Fixes
- fix(agent): keep trusting the configured CA chain for Vault calls (71c34d3)

### 🏗️ Chores & maintenance
- chore(release): v7.12.1 (e4ee795)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.12.0...v7.12.1)

---


## v7.12.0 — 2026-12-23

### ✨ Features
- feat(operator): follow request changes, renew on demand, deletePolicy (f9b865c)

### 🏗️ Chores & maintenance
- chore(release): v7.12.0 (c85ba8b)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.11.2...v7.12.0)

---


## v7.11.2 — 2026-12-23

### 🐛 Fixes
- fix(acme): publish all dns-01 challenges together, add TXT values (c8501e2)

### 🏗️ Chores & maintenance
- chore(release): v7.11.2 (0515a60)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.11.1...v7.11.2)

---


## v7.11.1 — 2026-12-22

### 🐛 Fixes
- fix(acme): full chain for the operator, visible failures and recovery (de75441)

### 🏗️ Chores & maintenance
- chore(release): v7.11.1 (6250c54)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.11.0...v7.11.1)

---


## v7.11.0 — 2026-12-22

### ✨ Features
- feat(acme): keep the private key on renewal (e39a267)

### 🏗️ Chores & maintenance
- chore(release): v7.11.0 (c074e1d)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.10.6...v7.11.0)

---


## v7.10.6 — 2026-12-22

### 🐛 Fixes
- fix(agents): trust the dashboard's CA when installing agents (0fd70dd)

### 🏗️ Chores & maintenance
- chore(release): v7.10.6 (4ad72bf)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.10.5...v7.10.6)

---


## v7.10.5 — 2026-12-22

### 🐛 Fixes
- fix(ca): take the Authority Key Identifier from the CA's own SKI (4b89454)

### 🏗️ Chores & maintenance
- chore(release): v7.10.5 (d258397)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.10.4...v7.10.5)

---


## v7.10.4 — 2026-12-22

### 🐛 Fixes
- fix(k8s): reuse a self-signed certificate only for the same request (186c33f)

### 🏗️ Chores & maintenance
- chore(release): v7.10.4 (ec1e35a)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.10.3...v7.10.4)

---


## v7.10.3 — 2026-12-22

### 🐛 Fixes
- fix(selfsigned): put IP addresses in the SAN as iPAddress entries (1fc9f7f)

### 🏗️ Chores & maintenance
- chore(release): v7.10.3 (1be6a1a)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.10.2...v7.10.3)

---


## v7.10.2 — 2026-12-22

### 🐛 Fixes
- fix(operator): stay quiet when a certificate's namespace is deleted (361af31)

### 🏗️ Chores & maintenance
- chore(release): v7.10.2 (c164f2b)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.10.1...v7.10.2)

---


## v7.10.1 — 2026-12-22

### 🐛 Fixes
- fix(helm): pin the operator image to the chart's appVersion (0e39932)

### 🏗️ Chores & maintenance
- chore(release): v7.10.1 (01f46c2)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.10.0...v7.10.1)

---


## v7.10.0 — 2026-12-22

### ✨ Features
- feat(operator): choose the key type for requested self-signed certs (ba02e14)

### 🏗️ Chores & maintenance
- chore(release): v7.10.0 (2ddbbab)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.9.1...v7.10.0)

---


## v7.9.1 — 2026-12-22

### ✨ Features
- feat(operator): derive the operator identity from its Vault token (2ded3cd)

### 🏗️ Chores & maintenance
- chore(release): v7.9.1 (5725589)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.9.0...v7.9.1)

---


## v7.9.0 — 2026-12-21

### ✨ Features
- feat(operator): keep Vault identity across reschedules and renew it (3037696)

### 🏗️ Chores & maintenance
- chore(release): v7.9.0 (7dd1c6b)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.8.0...v7.9.0)

---


## v7.8.0 — 2026-12-21

### ✨ Features
- feat(operator): trust a CA bundle in token mode too (0fc968e)

### 🏗️ Chores & maintenance
- chore(release): v7.8.0 (be4130f)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.7.1...v7.8.0)

---


## v7.7.1 — 2026-12-21

### ✨ Features
- feat(self-signed): import an existing root CA (bd5e91a)

### 🐛 Fixes
- fix(frontend): store setup-token comments as valid UTF-8 (1a04a46)

### 🏗️ Chores & maintenance
- chore(release): v7.7.1 (9e4381e)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.7.0...v7.7.1)

---


## v7.6.2 — 2026-12-21

### 🐛 Fixes
- fix(ci): only send type=issues to Forgejo when looking up the CVE tracker (a3b12de)
- fix(agents): give agents an HTTPS OpenBao address in direct mode (2c54da3)

### 🏗️ Chores & maintenance
- chore(release): v7.6.2 (e60c9ed)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.6.1...v7.6.2)

---


## v7.6.1 — 2026-12-21

### 🐛 Fixes
- fix(ci): write the CVE tracker issue to GitHub and never fail the release on it (b47b9ed)

### 🏗️ Chores & maintenance
- chore(release): v7.6.1 (e579e9d)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.6.0...v7.6.1)

---


## v7.5.0 — 2026-12-18

### ✨ Features
- feat(helm): comply with Pod Security Standard "restricted" (8847d21)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.4.4...v7.5.0)

---


## v7.4.4 — 2026-12-18

### 🏗️ Chores & maintenance
- ci: avoid SIGPIPE (exit 141) in tag lookups under pipefail (7a9257f)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.4.3...v7.4.4)

---


## v7.4.2 — 2026-11-20

### 🏗️ Chores & maintenance
- ci: remove buildx builders and their state after each job (9ea8b0c)
- docs(helm): backups are the cluster's job on Kubernetes (c22fe1b)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.4.1...v7.4.2)

---


## v7.4.1 — 2026-11-20

### 🐛 Fixes
- fix(helm): run OpenBao init job in the backend image (5ff9ad8)

### 🔧 Other changes
- Set version to v7.3.1 [skip ci] (49ef8db)
- Set version to v7.3.0 [skip ci] (5db815b)
- Set version to v7.2.0 [skip ci] (bf097e4)

### 🏗️ Chores & maintenance
- docs(changelog): v7.3.1 [skip ci] (84f7a33)
- docs(changelog): v7.3.0 [skip ci] (a03a39f)
- docs(changelog): v7.2.0 [skip ci] (6506a75)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.4.0...v7.4.1)

---


## v7.4.0 — 2026-11-20

### ✨ Features
- feat: one source of truth for versions, OpenBao 2.7 parity on Kubernetes (3c39849)

### 🏗️ Chores & maintenance
- chore(release): v7.4.0 (6a8ac22)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.3.1...v7.4.0)

---


## v7.3.1 — 2026-11-19

### 🐛 Fixes
- fix(agents): keep installs off the mTLS port, survive new cert names (c19d6ca)

### 🏗️ Chores & maintenance
- chore(release): v7.3.1 (4db97f8)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.3.0...v7.3.1)

---


## v7.3.0 — 2026-11-19

### ✨ Features
- feat(helm): optional agent LoadBalancer Service for direct mTLS access (c1c815d)

### 🐛 Fixes
- fix(ci): tag a clean release commit in the automated release (a95c83a)
- fix(ci): stop the release when the CVE retry build fails (9fd9496)

### 🏗️ Chores & maintenance
- chore(release): v7.3.0 (7092bf6)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.2.0...v7.3.0)

---


## v7.2.0 — 2026-11-19

### 🐛 Fixes
- fix(ci): pin one version per Python package in the CVE retry (89c7cd2)
- fix(ci): run signing-tools script from the workflow's own commit (51fef62)
- fix(ci): pass signing smoke test over stdin instead of a bind mount (09f712c)
- fix(ci): run python dependency update in a python:3.13 container (b41c3e3)
- fix(ci): run nightly helm index check without python3 (eadad6e)
- fix(ci): stop CVE scan on failed retry builds, scan registry images only (3e68be6)
- fix(ci): run maintenance and nightly workflows on release-container (17ade1b)
- fix(ci): run maintenance and nightly workflows on release-container (3975344)
- fix(ci): build amd64 on the runner's DinD, drop retired builder host [skip ci] (63e182b)
- fix(ci): let auto-release tags trigger the release pipeline [skip ci] (1e8d353)

### 🔧 Other changes
- Set version to v7.1.6 [skip ci] (5bf118d)
- Set version to v7.1.6 [skip ci] (0ce6c1f)
- Set version to v7.1.6 [skip ci] (0db16ba)
- Set version to v7.1.6 [skip ci] (3ce8122)
- Update SECURITY.md (a4a1c77)
- Set version to v7.1.3 [skip ci] (762da40)
- Set version to v7.1.2 [skip ci] (5d26d42)
- Set version to v7.1.1 [skip ci] (0000a62)
- Set version to v7.1.0 [skip ci] (ceeba12)
- Set version to v7.0.5 [skip ci] (283fca9)
- Set version to v7.0.4 [skip ci] (7d53d92)
- Set version to v7.0.3 [skip ci] (0fce73f)
- Set version to v7.0.2 [skip ci] (329d294)
- Set version to v7.0.1 [skip ci] (86604f4)
- Set version to v7.0.0 [skip ci] (c3c2799)
- Set version to v6.3.0 [skip ci] (a6ae763)

### 🏗️ Chores & maintenance
- chore(release): v7.2.0 (2191f57)
- docs(changelog): v7.1.6 [skip ci] (03bc89a)
- chore(frontend): update Node dependencies [skip ci] (df0f68c)
- chore(backend): bump signing tools to osslsigncode 2.16, NSIS 3.13 [skip ci] (a615891)
- docs(changelog): v7.1.3 [skip ci] (01b3a76)
- docs(changelog): v7.1.2 [skip ci] (98b6df1)
- docs(changelog): v7.1.1 [skip ci] (4c30362)
- docs(changelog): v7.1.0 [skip ci] (ca99458)
- docs(changelog): v7.0.5 [skip ci] (741203f)
- docs(changelog): v7.0.4 [skip ci] (2ada3da)
- ci(maintenance): gate Node dependency updates on a successful build (81cd971)
- ci(maintenance): actually upgrade pinned Python dependencies (71de1c6)
- ci(maintenance): use npm 11 for Node dependency updates (326e146)
- ci(maintenance): drop the Helm chart prune workflow (1cc0b55)
- ci(nightly): also check the public chart repository URL (dd3382f)
- ci(nightly): check that the Helm index matches the package registry (7a2ddc1)
- docs(changelog): v7.0.3 [skip ci] (4eff856)
- docs(changelog): v7.0.2 [skip ci] (011db20)
- docs(changelog): v7.0.1 [skip ci] (cb5681c)
- docs(changelog): v7.0.0 [skip ci] (fdc77d3)
- ci(maintenance): weekly check for new NSIS/osslsigncode releases (2dbf712)
- ci(mirror): mirror python:3.13-alpine instead of python:3.13-slim (d1938ab)
- docs(changelog): v6.3.0 [skip ci] (45350e0)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.1.6...v7.2.0)

---


## v7.1.6 — 2026-11-19

### 🐛 Fixes
- fix(ci): build amd64 on the runner's DinD, drop retired builder host [skip ci] (d4a2e52)
- fix(ci): let auto-release tags trigger the release pipeline [skip ci] (9afaecd)
- fix(helm): set BEHIND_REVERSE_PROXY when ingress is enabled (c492af8)

### 🏗️ Chores & maintenance
- chore(release): v7.1.6 (5baa47a)
- chore(helm): add chart icon for certdax and certdax-operator (4dcb763)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.1.5...v7.1.6)

---


## v7.1.3 — 2026-10-26

### 🐛 Fixes
- fix(dns): repair TXT record cleanup and broken provider APIs (3bf9075)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.1.2...v7.1.3)

---


## v7.1.2 — 2026-10-26

### 🐛 Fixes
- fix(dns): make IONOS TXT cleanup stateless (41579fa)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.1.1...v7.1.2)

---


## v7.1.1 — 2026-10-26

### 🐛 Fixes
- fix(frontend): match DNS provider name placeholder to selected type (25da947)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.1.0...v7.1.1)

---


## v7.1.0 — 2026-10-26

### ✨ Features
- feat(dns): add IONOS DNS provider (82472a4)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.0.5...v7.1.0)

---


## v7.0.5 — 2026-10-26

### 🐛 Fixes
- fix(auth): close MFA bypass and password-reset link forgery (5adcc4b)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.0.4...v7.0.5)

---


## v7.0.4 — 2026-10-25

### 🔐 Security — CVEs fixed since v7.0.3

| Severity | CVE | Package | Was | Fixed in | Image |
|---|---|---|---|---|---|
| CRITICAL | CVE-2026-112393 | pillow | 12.3.0 | 13.0.0 | backend |
| CRITICAL | CVE-2026-112398 | pillow | 12.3.0 | 13.0.0 | backend |
| CRITICAL | CVE-2026-112403 | pillow | 12.3.0 | 13.0.0 | backend |
| CRITICAL | CVE-2026-112900 | pillow | 12.3.0 | 13.0.0 | backend |
| CRITICAL | CVE-2026-96639 | pillow | 12.3.0 | 13.0.0 | backend |
| CRITICAL | GHSA-6q48-6c7w-9gw2 | certifi | 2026.7.22 | 2026.10.19 | backend |
| HIGH | CVE-2026-111497 | brotli-libs | 1.2.0-r1 | 1.2.1-r0 | frontend |
| HIGH | CVE-2026-111943 | stdlib | v1.26.9 | 1.26.10, 1.27.3 | acme-server |
| HIGH | CVE-2026-111943 | stdlib | v1.26.9 | 1.26.10, 1.27.3 | backend |
| HIGH | CVE-2026-111943 | stdlib | v1.26.9 | 1.26.10, 1.27.3 | operator |
| HIGH | CVE-2026-112390 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112392 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112397 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112399 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112400 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112402 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112404 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112405 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112406 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112892 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112893 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112894 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112895 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112896 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112897 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-112902 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-88806 | libx11 | 1.8.13-r0 | 1.8.14-r0 | frontend |
| HIGH | CVE-2026-96637 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-96640 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-96642 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-96643 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-96644 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | CVE-2026-96778 | pillow | 12.3.0 | 13.0.0 | backend |
| HIGH | GHSA-78g4-xqwv-q3g8 | pillow | 12.3.0 | 13.0.0 | backend |

### 🐛 Fixes
- fix(backend): bump pillow to 13.0.0 and certifi to 2026.10.23 (2a4ea73)

### 🔧 Other changes
- Revert "chore(frontend): update Node dependencies [skip ci]" (4f1a28c)

### 🏗️ Chores & maintenance
- ci(maintenance): gate Node dependency updates on a successful build (21bfd77)
- ci(maintenance): actually upgrade pinned Python dependencies (c3f674c)
- chore(frontend): update Node dependencies [skip ci] (c326a3f)
- ci(maintenance): use npm 11 for Node dependency updates (c256ee3)
- ci(maintenance): drop the Helm chart prune workflow (e445dfc)
- ci(nightly): also check the public chart repository URL (215501d)
- ci(nightly): check that the Helm index matches the package registry (c6ed514)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.0.3...v7.0.4)

---


## v7.0.3 — 2026-10-17

### 🐛 Fixes
- fix(agent): remove certificate from the Windows store when a deployment is removed (0b44f15)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.0.2...v7.0.3)

---


## v7.0.2 — 2026-10-17

### 🐛 Fixes
- fix(agents): clear stale enrolment state when the NSIS installer reinstalls (05e16b9)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.0.1...v7.0.2)

---


## v7.0.1 — 2026-10-17

### 🐛 Fixes
- fix(agents): point the Windows NSIS installer at the agent mTLS endpoint (d09c054)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v7.0.0...v7.0.1)

---


## v7.0.0 — 2026-10-17

### 🔐 Security — CVEs fixed since v6.3.0

| Severity | CVE | Package | Was | Fixed in | Image |
|---|---|---|---|---|---|
| CRITICAL | CVE-2025-70888 | osslsigncode | 2.9-2 | - | backend |
| HIGH | CVE-2025-69720 | libncursesw6 | 6.5+20250216-2 | - | backend |
| HIGH | CVE-2026-16742 | libsystemd0 | 257.13-1~deb13u1 | - | backend |
| HIGH | CVE-2026-54369 | libacl1 | 2.3.2-2+b1 | - | backend |
| HIGH | CVE-2026-76642 | bsdutils | 1:2.41.5-0+deb13u1 | - | backend |
| HIGH | CVE-2026-78408 | bsdutils | 1:2.41.5-0+deb13u1 | - | backend |
| HIGH | CVE-2026-78409 | bsdutils | 1:2.41.5-0+deb13u1 | - | backend |
| HIGH | CVE-2026-78410 | bsdutils | 1:2.41.5-0+deb13u1 | - | backend |
| HIGH | CVE-2026-9538 | perl-base | 5.40.1-6+deb13u1 | - | backend |

### 🏗️ Chores & maintenance
- ci(maintenance): weekly check for new NSIS/osslsigncode releases (e168d4f)
- ci(scripts): add updater and smoke test for source-built signing tools (1be1a29)
- ci(mirror): mirror python:3.13-alpine instead of python:3.13-slim (187441c)
- build(backend): move backend image from Debian to Alpine (ed69d8a)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.3.0...v7.0.0)

---


## v6.3.0 — 2026-10-17

### 🐛 Fixes
- fix(mobile): keep layout within visible viewport and darken PWA nav bar (2fcf108)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.20...v6.3.0)

---


## v6.2.19 — 2026-10-12

### 🔧 Other changes
- Set version to v6.2.18 [skip ci] (609cb94)
- Set version to v6.2.18 [skip ci] (bb59a6c)

### 🏗️ Chores & maintenance
- ci(release): remediate fixable Go-module CVEs in the CVE retry build (d465958)
- docs(changelog): v6.2.18 [skip ci] (5dfd3d9)
- ci(release): avoid SIGPIPE (exit 141) from awk exiting early in pipelines (6363bdc)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.18...v6.2.19)

---


## v6.2.18 — 2026-10-12

### 🐛 Fixes
- fix(ci): treat registry referrers 404 as unsupported (e4e4318)
- fix(ci): tolerate registry API auth limits in attestation gate (c3b8c89)
- fix(ci): use GHCR bearer token for attestation checks (6b38786)
- fix(ci): accept oci referrers response shapes (a25453d)
- fix(ci): verify ghcr attestation referrers directly (176ca2e)
- fix(ci): fall back to release tag refs in scan jobs (2378b30)
- fix(ci): gate helm chart publish on image release (846804e)
- fix(ci): fallback to metadata refs for sbom and attestation jobs (280963f)
- fix(ci): escape literal ${ in digest FROM guard (6cb8e8d)
- fix(ci): queue gate waits on running jobs, not pipeline status (0804b96)

### 🔧 Other changes
- Set version to v6.2.18 [skip ci] (6d9d2e1)
- Add release container runner smoke workflow (1fdbaa9)
- Set version to v6.2.17 [skip ci] (7636871)
- Set version to v6.2.16 [skip ci] (2c9ac9d)
- Set version to v6.2.15 [skip ci] (a643afd)
- Set version to v6.2.14 [skip ci] (17d8104)
- Set version to v6.2.13 [skip ci] (3d20986)
- Set version to v6.2.12 [skip ci] (83c95a6)
- Set version to v6.2.11 [skip ci] (98ca7f9)
- Set version to v6.2.10 [skip ci] (3492d50)
- Set version to v6.2.9 [skip ci] (f536e0d)
- Set version to v6.2.8 [skip ci] (7fd1f8c)
- Set version to v6.2.7 [skip ci] (934b02b)
- Set version to v6.2.6 [skip ci] (b2a218f)
- Set version to v6.2.6 [skip ci] (ff62b4b)
- Set version to v6.2.5 [skip ci] (7d5b2ab)
- Set version to v6.2.4 [skip ci] (a65355d)
- Set version to v6.2.3 [skip ci] (52c6695)
- Set version to v6.2.2 [skip ci] (e74789c)
- Set version to v6.2.1 [skip ci] (5f71bd7)
- Set version to v6.2.0 [skip ci] (4b527db)
- Harden cleanup auth with token+basic fallback (fb6a7bf)
- Make cleanup debug inputs optional (259a56c)
- Add manual cleanup debug workflow (7128795)
- Set version to v6.1.3 [skip ci] (afddab0)
- Set version to v6.1.2 [skip ci] (1a4e624)
- Set version to v6.1.1 [skip ci] (1337cc1)
- Set version to v6.1.0 [skip ci] (dffee72)
- Set version to v6.0.2 [skip ci] (5dceb17)
- Set version to v6.0.1 [skip ci] (4c7b4fa)
- Set version to v6.0.0 [skip ci] (20f0585)
- frontend: upgrade recharts to v3 (6bcaba6)
- Set version to v5.2.43 [skip ci] (47f1813)
- Set version to v5.2.42 [skip ci] (b6fdf7d)
- Set version to v5.2.41 [skip ci] (64d3843)
- Set version to v5.2.40 [skip ci] (6f630ab)
- Set version to v5.2.39 [skip ci] (faba3ec)
- Set version to v5.2.38 [skip ci] (c87687b)
- Set version to v5.2.37 [skip ci] (6fb2c51)
- Set version to v5.2.36 [skip ci] (f3fc159)
- Set version to v5.2.35 [skip ci] (59e9355)
- Set version to v5.2.34 [skip ci] (d3a14a9)
- Set version to v5.2.33 [skip ci] (b3d83e4)
- Set version to v5.2.32 [skip ci] (dc1224d)
- Set version to v5.2.32 [skip ci] (7ddf228)
- Set version to v5.2.32 [skip ci] (6a5d484)
- Set version to v5.2.31 [skip ci] (37fdca0)
- Set version to v5.2.30 [skip ci] (ea91ff1)
- Set version to v5.2.29 [skip ci] (d89df02)
- Set version to v5.2.28 [skip ci] (bb8624f)
- Set version to v5.2.27 [skip ci] (1d384d0)
- Set version to v5.2.26 [skip ci] (5b71ee2)
- Set version to v5.2.25 [skip ci] (1efbbf0)
- Set version to v5.2.24 [skip ci] (2e1631c)
- Set version to v5.2.23 [skip ci] (67b3fe2)
- Set version to v5.2.22 [skip ci] (5fd0953)
- sync(main): make main content identical to develop (ec17e93)
- Set version to v5.2.19 [skip ci] (ce0b11a)
- Set version to v5.2.17 [skip ci] (d4921fd)
- Set version to v5.2.16 [skip ci] (edbec83)
- Set version to v5.2.15 [skip ci] (d535d2c)
- Set version to v5.2.13 [skip ci] (f692bc2)
- Set version to v5.2.11 [skip ci] (1c42992)
- Set version to v5.2.10 [skip ci] (681cc2c)
- Set version to v5.2.7 [skip ci] (d6d3d60)
- Set version to v5.2.6 [skip ci] (f5d0ae7)
- Set version to v5.2.6 [skip ci] (fcc5079)
- Set version to v4.0.7 [skip ci] (4b5dfcf)
- Set version to v4.0.5 [skip ci] (cc4a48a)
- Set version to v4.0.4 [skip ci] (6a1ce94)
- Set version to v4.0.3 [skip ci] (689c577)
- Set version to v4.0.2 [skip ci] (d0fe843)
- Set version to v4.0.1 [skip ci] (063e8e0)
- Set version to v4.0.0 [skip ci] (b10c961)
- Set version to v3.4.24 [skip ci] (fd522d1)
- Set version to v3.4.23 [skip ci] (6e14a8e)
- Set version to v3.4.22 [skip ci] (e09d64d)
- Set version to v3.4.21 [skip ci] (8b898ae)
- Set version to v3.4.20 [skip ci] (deb9538)
- Set version to v3.4.19 [skip ci] (930b136)
- Set version to v3.4.18 [skip ci] (479bb4a)
- Set version to v3.4.17 [skip ci] (68bbb26)
- Set version to v3.4.16 [skip ci] (e65e8f1)
- Set version to v3.4.14 [skip ci] (39ce84d)
- Set version to v3.4.13 [skip ci] (1885b9c)
- Set version to v3.4.12 [skip ci] (f2fa54e)
- Set version to v3.4.11 [skip ci] (0ff53e8)
- Set version to v3.4.10 [skip ci] (0a78e39)
- Set version to v3.4.9 [skip ci] (1ff138d)
- Set version to v3.4.8 [skip ci] (c1ce1fb)
- Set version to v3.4.7 [skip ci] (7ce1c93)
- Set version to v3.4.6 [skip ci] (22e94c0)
- Set version to v3.4.5 [skip ci] (3179d51)
- Set version to v3.4.4 [skip ci] (0a22819)
- Set version to v3.4.3 [skip ci] (6b9c65b)
- Set version to v3.4.2 [skip ci] (c4a397d)
- Set version to v3.4.1 [skip ci] (7aa5319)
- Set version to v3.4.0 [skip ci] (6a868fc)
- Set version to v3.3.1 [skip ci] (5bda5e3)
- Set version to v3.3.0 [skip ci] (1a63d03)
- Set version to v3.2.0 [skip ci] (115782a)
- Set version to v3.1.2 [skip ci] (5ecbb92)
- Set version to v3.1.1 [skip ci] (0a2384f)
- Set version to v3.1.0 [skip ci] (3be394c)
- Set version to v3.0.6 [skip ci] (db7fcd2)
- Set version to v3.0.5 [skip ci] (65f95af)
- Set version to v3.0.4 [skip ci] (d862e48)
- Set version to v3.0.3 [skip ci] (516ecbb)
- Set version to v3.0.2 [skip ci] (453e104)
- Set version to v3.0.1 [skip ci] (4a7201b)
- Set version to v3.0.0 [skip ci] (7edf4a5)
- Set version to v2.48.10 [skip ci] (593cb01)
- Set version to v2.48.9 [skip ci] (f4f03b9)
- Set version to v2.48.8 [skip ci] (a43d831)
- Set version to v2.48.7 [skip ci] (3f108b5)
- Set version to v2.48.6 [skip ci] (4fc0a60)
- Set version to v2.48.5 [skip ci] (fe09b7f)
- Set version to v2.48.4 [skip ci] (fe76fbc)
- Set version to v2.48.3 [skip ci] (3e55fc4)
- Set version to v2.48.2 [skip ci] (d88e7ac)
- Set version to v2.48.1 [skip ci] (084e662)
- Set version to v2.48.0 [skip ci] (addd525)
- Set version to v2.47.5 [skip ci] (cd751cb)
- Set version to v2.47.4 [skip ci] (a1c6024)
- Set version to v2.47.3 [skip ci] (b38c1b8)
- Set version to v2.47.2 [skip ci] (fd54901)
- Set version to v2.47.1 [skip ci] (5c4cdcf)
- Set version to v2.47.0 [skip ci] (76257c9)
- Set version to v2.46.0 [skip ci] (e9e2877)
- Set version to v2.45.0 [skip ci] (03fe4d3)
- Set version to v2.44.0 [skip ci] (4d79fa1)
- Set version to v2.43.0 [skip ci] (0e0f8cb)
- Set version to v2.42.9 [skip ci] (b22d417)
- Set version to v2.42.8 [skip ci] (a8f45ff)
- Set version to v2.42.7 [skip ci] (5421531)
- Set version to v2.42.6 [skip ci] (f629395)
- Set version to v2.42.5 [skip ci] (998088d)
- Set version to v2.42.4 [skip ci] (fd8cec0)
- Set version to v2.42.3 [skip ci] (0a41cb0)
- Set version to v2.42.2 [skip ci] (3352f39)
- Set version to v2.42.1 [skip ci] (d92a675)
- Set version to v2.42.0 [skip ci] (7956a81)
- Set version to v2.41.2 [skip ci] (1b7bd92)
- Set version to v2.41.1 [skip ci] (a616fcb)
- Set version to v2.41.0 [skip ci] (7d5ba37)
- Set version to v1.1.10 [skip ci] (1f3c32d)
- Set version to v0.1.1 [skip ci] (c3c8301)
- Set version to v2.40.0 [skip ci] (27772dd)
- Set version to v2.39.0 [skip ci] (a511209)
- Add new file (d68baf1)
- Set version to v2.38.2 [skip ci] (9e586cc)
- Set version to v2.38.1 [skip ci] (6b05da2)
- Set version to v2.38.0 [skip ci] (91902d4)
- Set version to v2.37.0 [skip ci] (ff4351b)
- Set version to v2.36.4 [skip ci] (c7d702d)
- Set version to v2.36.3 [skip ci] (4c87fef)
- Set version to v2.36.2 [skip ci] (c0f1e18)
- Set version to v2.36.1 [skip ci] (811fb1d)
- Set version to v2.36.0 [skip ci] (33d44c2)
- Set version to v2.35.0 [skip ci] (e18163f)
- Set version to v2.34.1 [skip ci] (2bae069)
- Set version to v2.34.0 [skip ci] (bc5a611)
- Set version to v2.33.0 [skip ci] (288a3ee)
- Set version to v2.32.2 [skip ci] (3017939)
- Set version to v2.32.1 [skip ci] (6818446)
- Set version to v2.32.0 [skip ci] (6a03d1a)
- Set version to v2.31.0 [skip ci] (cf543df)
- Set version to v2.30.4 [skip ci] (9ed343c)
- Set version to v2.30.3 [skip ci] (62cc364)
- Set version to v2.30.2 [skip ci] (74b6fa0)
- Set version to v2.30.1 [skip ci] (13918f0)
- Set version to v2.30.0 [skip ci] (5d41701)
- Set version to v2.29.1 [skip ci] (f31fd34)
- Set version to v2.29.0 [skip ci] (518b420)
- Set version to v2.28.4 [skip ci] (07845f3)
- Set version to v2.28.3 [skip ci] (c2b53d1)
- Set version to v2.28.2 [skip ci] (b883030)
- Set version to v2.28.1 [skip ci] (dce9ce6)
- Set version to v2.28.0 [skip ci] (aff63c2)
- Set version to v2.27.3 [skip ci] (a1ba50f)
- Set version to v2.27.2 [skip ci] (b1d68f9)
- Set version to v2.27.1 [skip ci] (111ccfb)
- Set version to v2.27.0 [skip ci] (9068176)
- Set version to v2.26.8 [skip ci] (323a5ce)
- Set version to v2.26.7 [skip ci] (5116c02)
- Set version to v2.26.6 [skip ci] (b4538ae)
- Set version to v2.26.5 [skip ci] (05b3805)
- Set version to v2.26.4 [skip ci] (34689c4)
- Set version to v2.26.3 [skip ci] (1b00816)
- Set version to v2.26.2 [skip ci] (de96b24)
- Set version to v2.26.1 [skip ci] (3ec6ef0)
- Set version to v2.26.0 [skip ci] (07dedfd)
- Set version to v2.25.0 [skip ci] (2430fa7)
- Set version to v2.24.0 [skip ci] (1483b33)
- Set version to v2.23.5 [skip ci] (78e12c9)
- Set version to v2.23.4 [skip ci] (1620d17)
- Set version to v2.23.3 [skip ci] (ea576a6)
- Set version to v2.23.2 [skip ci] (3633610)
- Set version to v2.23.1 [skip ci] (fbe3d19)
- Set version to v2.23.0 [skip ci] (c93287f)
- Set version to v2.22.2 [skip ci] (bdd1006)
- Set version to v2.22.1 [skip ci] (d786bb1)
- Set version to v2.22.0 [skip ci] (a45629a)
- Set version to v2.21.1 [skip ci] (baa962d)
- Set version to v2.21.0 [skip ci] (15b24d7)
- Set version to v2.20.2 [skip ci] (1ffa7c2)
- Set version to v2.20.1 [skip ci] (4dd00cd)
- Set version to v2.20.0 [skip ci] (9b90f4b)
- Set version to v2.19.0 [skip ci] (f3f922c)
- Set version to v2.18.3 [skip ci] (ec6ec17)
- Set version to v2.18.2 [skip ci] (959ff66)
- Set version to v2.18.1 [skip ci] (efabdb2)
- Set version to v2.18.0 [skip ci] (b32728e)
- Set version to v2.17.10 [skip ci] (1a4ac4a)
- Set version to v2.17.10 [skip ci] (c4b97d5)
- Set version to v2.17.9 [skip ci] (f817b88)
- Set version to v2.17.8 [skip ci] (698642f)
- Set version to v2.17.7 [skip ci] (fbc7672)
- Set version to v2.17.6 [skip ci] (0a51e35)
- Set version to v2.17.5 [skip ci] (3974c2b)
- Set version to v2.17.4 [skip ci] (01a6335)
- Set version to v2.17.3 [skip ci] (414b190)
- Set version to v2.17.2 [skip ci] (1a2934a)
- Set version to v2.17.1 [skip ci] (8050a24)
- Set version to v2.17.0 [skip ci] (6809ab1)
- Set version to v2.16.0 [skip ci] (bf327d5)
- Set version to v2.15.1 [skip ci] (d8ddc14)
- Set version to v2.15.0 [skip ci] (0634f4e)
- Set version to v2.14.0 [skip ci] (4ac0b13)
- Set version to v2.13.6 [skip ci] (9214640)
- Set version to v2.13.5 [skip ci] (cea4528)
- Set version to v2.13.4 [skip ci] (c72269b)
- Set version to v2.13.3 [skip ci] (ab8efb4)
- Set version to v2.13.2 [skip ci] (22c02b5)
- Set version to v2.13.1 [skip ci] (823e08f)
- Set version to v2.13.0 [skip ci] (108d1ac)
- Set version to v2.12.1 [skip ci] (4af2a2d)
- Set version to v2.12.0 [skip ci] (43d8409)
- Set version to v2.11.0 [skip ci] (507bf8a)
- Set version to v2.10.3 [skip ci] (baedae4)
- Set version to v2.10.2 [skip ci] (96b2ba1)
- Set version to v2.10.1 [skip ci] (cb67c5d)
- Set version to v2.10.0 [skip ci] (58511ef)
- Set version to v2.9.3 [skip ci] (829d19b)
- Set version to v2.9.2 [skip ci] (4f6866d)
- Set version to v2.9.1 [skip ci] (dd06e77)
- Set version to v2.9.0 [skip ci] (0dc3b13)
- Set version to v2.8.3 [skip ci] (5d5045e)

### 🏗️ Chores & maintenance
- ci(release): use the external amd64 builder in the runner smoke test (2ea9393)
- ci(release): build linux/amd64 on the external builder VM (14839b1)
- ci(release): allow an external amd64 buildx builder via AMD64_BUILDER_HOST (a4eb40f)
- ci(release): drop registry build cache for multi-node builds (01caefc)
- ci(release): build amd64 and arm64 natively via buildx over ssh (34ef3e0)
- docs(changelog): v6.2.17 [skip ci] (c4944ba)
- docs(changelog): v6.2.16 [skip ci] (cf0fc6f)
- docs(changelog): v6.2.15 [skip ci] (d06b31d)
- docs(changelog): v6.2.14 [skip ci] (6203b33)
- docs(changelog): v6.2.13 [skip ci] (f953d02)
- docs(changelog): v6.2.12 [skip ci] (7731082)
- docs(changelog): v6.2.11 [skip ci] (5155156)
- docs(changelog): v6.2.10 [skip ci] (f22b4b8)
- docs(changelog): v6.2.9 [skip ci] (d133e0a)
- docs(changelog): v6.2.8 [skip ci] (6bfd15c)
- docs(changelog): v6.2.7 [skip ci] (c044368)
- docs(changelog): v6.2.6 [skip ci] (199730c)
- ci(release): serialize release runs and scope candidate cleanup (bb3134d)
- docs(changelog): v6.2.5 [skip ci] (65b0bd2)
- docs(changelog): v6.2.4 [skip ci] (d84fb97)
- docs(changelog): v6.2.2 [skip ci] (08fe04d)
- docs(changelog): v6.2.1 [skip ci] (4016450)
- docs(changelog): v6.2.0 [skip ci] (3c21066)
- docs(changelog): v6.1.3 [skip ci] (d52c51f)
- docs(changelog): v6.1.2 [skip ci] (8869fa1)
- docs(changelog): v6.1.1 [skip ci] (492ad85)
- docs(changelog): v6.1.0 [skip ci] (2cedbce)
- docs(changelog): v6.0.2 [skip ci] (60d8ac2)
- docs(changelog): v6.0.1 [skip ci] (4a2d0e9)
- docs(changelog): v6.0.0 [skip ci] (56c25b3)
- docs(changelog): v5.2.43 [skip ci] (adefe85)
- ci(go): skip failing module updates during maintenance (aeb8dc1)
- ci(go): patch direct deps only in maintenance updates (1d36c83)
- ci(go): constrain maintenance updates to patch releases (318a213)
- ci(nightly): trigger immediate patching only for critical CVEs (32cd323)
- ci(forgejo): make dependency upgrades CVE-driven with monthly fallback (7542d30)
- ci(forgejo): use mirrored base registries in builds (f313ae3)
- ci(forgejo): move maintenance schedules to Tuesday night (ac7c752)
- ci(forgejo): split maintenance into per-task workflows (ffad40e)
- ci: remove temporary schedule-gate test (ecc3714)
- ci: temporary schedule-gate end-to-end test (to be reverted) (964d342)
- docs(changelog): v5.2.42 [skip ci] (d04a301)
- docs(changelog): v5.2.41 [skip ci] (aa76404)
- docs(changelog): v5.2.40 [skip ci] (eb4138b)
- docs(changelog): v5.2.39 [skip ci] (c3314b7)
- docs(changelog): v5.2.38 [skip ci] (d3352b9)
- docs(changelog): v5.2.37 [skip ci] (b6cb001)
- docs(changelog): v5.2.36 [skip ci] (15f3bb4)
- docs(changelog): v5.2.35 [skip ci] (e8a62c8)
- docs(changelog): v5.2.34 [skip ci] (a8a7fd1)
- docs(changelog): v5.2.33 [skip ci] (245fa68)
- docs(changelog): v5.2.32 [skip ci] (8efae40)
- chore(go): weekly dependency + builder bump for kubernetes-operator [skip ci] (2b898e6)
- docs(changelog): v5.2.31 [skip ci] (ce511a0)
- docs(changelog): v5.2.30 [skip ci] (07a807f)
- docs(changelog): v5.2.29 [skip ci] (b402e61)
- chore(go): weekly dependency + builder bump for kubernetes-operator certdax-acme-server [skip ci] (50ab74f)
- chore(go): weekly dependency + builder bump for kubernetes-operator certdax-acme-server [skip ci] (16b377e)
- chore(go): weekly dependency + builder bump for agent [skip ci] (695ed9e)
- docs(changelog): v5.2.28 [skip ci] (3b54513)
- docs(changelog): v5.2.27 [skip ci] (aacf5de)
- docs(changelog): v5.2.26 [skip ci] (0c10b74)
- docs(changelog): v5.2.23 [skip ci] (dbf26d8)
- ci(release): enforce tags originate from develop (722e201)
- ci(cosign): run cosign containers as root to fix mounted volume permissions (12452f1)
- ci(security): switch release attestation gate to cosign sign+verify (48b2372)
- docs(changelog): v5.2.7 [skip ci] (bc14d41)
- chore(ci): enforce digest pinning and attestations (5f38d6f)
- docs(changelog): v5.2.6 [skip ci] (02ce229)
- docs(changelog): v4.0.7 [skip ci] (da1dbbf)
- chore(go): weekly dependency + builder bump for kubernetes-operator [skip ci] (9552ef6)
- chore(go): weekly dependency + builder bump for kubernetes-operator [skip ci] (aa9d0f1)
- chore(go): weekly dependency + builder bump for kubernetes-operator [skip ci] (8fb2aed)
- docs(changelog): v4.0.3 [skip ci] (d7ca0c0)
- docs(changelog): v4.0.2 [skip ci] (11445e2)
- docs(changelog): v4.0.1 [skip ci] (5af0108)
- docs(changelog): v4.0.0 [skip ci] (3e0d645)
- docs(changelog): v3.4.24 [skip ci] (661223d)
- docs(changelog): v3.4.23 [skip ci] (0a1a0c2)
- docs(changelog): v3.4.22 [skip ci] (a099433)
- docs(changelog): v3.4.21 [skip ci] (e0591e5)
- docs(changelog): v3.4.20 [skip ci] (0f3617e)
- docs(changelog): v3.4.14 [skip ci] (67b2eea)
- docs(changelog): v3.4.13 [skip ci] (cfedeb4)
- chore(go): weekly dependency + builder bump for kubernetes-operator agent certdax-acme-server [skip ci] (50fa1f7)
- docs(changelog): v3.4.12 [skip ci] (6ae66f9)
- docs(changelog): v3.4.11 [skip ci] (7522ec2)
- docs(changelog): v3.4.10 [skip ci] (66fe0e1)
- docs(changelog): v3.4.9 [skip ci] (cee9dda)
- docs(changelog): v3.4.8 [skip ci] (40de370)
- docs(changelog): v3.4.7 [skip ci] (e93bdc6)
- docs(changelog): v3.4.6 [skip ci] (dc24056)
- docs(changelog): v3.4.5 [skip ci] (1c50a65)
- docs(changelog): v3.4.4 [skip ci] (5d9f3dd)
- docs(changelog): v3.4.3 [skip ci] (5de3b41)
- docs(changelog): v3.4.2 [skip ci] (575796b)
- docs(changelog): v3.4.1 [skip ci] (2cc2842)
- docs(changelog): v3.4.0 [skip ci] (7185501)
- docs(changelog): v3.3.1 [skip ci] (9a6cbb1)
- docs(changelog): v3.3.0 [skip ci] (3b667a2)
- docs(changelog): v3.2.0 [skip ci] (bfc1b2e)
- docs(changelog): v3.1.2 [skip ci] (a4e1d0c)
- docs(changelog): v3.1.1 [skip ci] (07b5508)
- docs(changelog): v3.1.0 [skip ci] (87f92c8)
- docs(changelog): v3.0.6 [skip ci] (2b5c261)
- docs(changelog): v3.0.5 [skip ci] (0444bf1)
- docs(changelog): v3.0.4 [skip ci] (c27ec62)
- docs(changelog): v3.0.3 [skip ci] (7f8607a)
- docs(changelog): v3.0.2 [skip ci] (cdb1be5)
- docs(changelog): v3.0.1 [skip ci] (aae1340)
- docs(changelog): v3.0.0 [skip ci] (2526232)
- chore(go): weekly dependency + builder bump for kubernetes-operator [skip ci] (3c22615)
- chore(go): weekly dependency + builder bump for kubernetes-operator certdax-acme-server [skip ci] (93ea8a7)
- chore(go): weekly dependency + builder bump for kubernetes-operator certdax-acme-server [skip ci] (6cb01cd)
- docs(changelog): v2.48.10 [skip ci] (8c59683)
- docs(changelog): v2.48.9 [skip ci] (3d2dfdb)
- docs(changelog): v2.48.8 [skip ci] (3af16df)
- docs(changelog): v2.48.7 [skip ci] (cf5bff9)
- docs(changelog): v2.48.6 [skip ci] (610a999)
- docs(changelog): v2.48.5 [skip ci] (fc76c09)
- docs(changelog): v2.48.4 [skip ci] (c1f2a66)
- docs(changelog): v2.48.3 [skip ci] (48bf43d)
- docs(changelog): v2.48.2 [skip ci] (18a03d2)
- chore(go): weekly dependency + builder bump for kubernetes-operator agent certdax-acme-server [skip ci] (585e9b2)
- docs(changelog): v2.48.1 [skip ci] (9f32e74)
- chore(go): weekly dependency + builder bump for kubernetes-operator [skip ci] (7c3bfa2)
- docs(changelog): v2.48.0 [skip ci] (bf053ba)
- docs(changelog): v2.47.5 [skip ci] (8f7750b)
- docs(changelog): v2.47.4 [skip ci] (2893615)
- docs(changelog): v2.47.3 [skip ci] (bf4cd17)
- docs(changelog): v2.47.2 [skip ci] (94a2598)
- docs(changelog): v2.47.1 [skip ci] (a7b427e)
- docs(changelog): v2.47.0 [skip ci] (37f1ca5)
- docs(changelog): v2.46.0 [skip ci] (86d20a1)
- docs(changelog): v2.45.0 [skip ci] (7535981)
- docs(changelog): v2.44.0 [skip ci] (866da4b)
- docs(changelog): v2.43.0 [skip ci] (4f74b52)
- docs(changelog): v2.42.9 [skip ci] (2d48b21)
- docs(changelog): v2.42.8 [skip ci] (30b89c6)
- docs(changelog): v2.42.7 [skip ci] (06c89b2)
- docs(changelog): v2.42.6 [skip ci] (8457879)
- docs(changelog): v2.42.5 [skip ci] (355a998)
- docs(changelog): v2.42.4 [skip ci] (66ec7a5)
- docs(changelog): v2.42.3 [skip ci] (c41bfbf)
- docs(changelog): v2.42.2 [skip ci] (051ec85)
- docs(changelog): v2.42.1 [skip ci] (71e976e)
- docs(changelog): v2.42.0 [skip ci] (1918c88)
- chore(go): weekly dependency + builder bump for kubernetes-operator [skip ci] (32db59b)
- chore(go): weekly dependency + builder bump for kubernetes-operator agent certdax-acme-server [skip ci] (986c52b)
- chore(go): weekly dependency + builder bump for kubernetes-operator [skip ci] (a175d93)
- docs(changelog): v2.41.2 [skip ci] (caf3c05)
- chore(go): weekly dependency + builder bump for kubernetes-operator agent certdax-acme-server [skip ci] (66782ea)
- docs(changelog): v2.41.1 [skip ci] (94b094a)
- docs(changelog): v2.41.0 [skip ci] (ece0a20)
- docs(changelog): v2.40.0 [skip ci] (4865db2)
- docs(changelog): v2.39.0 [skip ci] (9553011)
- docs(changelog): v2.38.2 [skip ci] (21535a6)
- docs(changelog): v2.38.1 [skip ci] (04e068a)
- docs(changelog): v2.38.0 [skip ci] (dbf5a2d)
- docs(changelog): v2.37.0 [skip ci] (3c01ef7)
- docs(changelog): v2.36.4 [skip ci] (1bd7d36)
- docs(changelog): v2.36.3 [skip ci] (86ee519)
- docs(changelog): v2.36.2 [skip ci] (da722a0)
- docs(changelog): v2.36.1 [skip ci] (d9aeeb6)
- docs(changelog): v2.36.0 [skip ci] (1dab736)
- docs(changelog): v2.35.0 [skip ci] (53a55fc)
- docs(changelog): v2.34.1 [skip ci] (e25f9b8)
- docs(changelog): v2.34.0 [skip ci] (4c4f15d)
- docs(changelog): v2.33.0 [skip ci] (a6d7200)
- docs(changelog): v2.32.2 [skip ci] (ea8fd2f)
- docs(changelog): v2.32.1 [skip ci] (a0407e5)
- docs(changelog): v2.32.0 [skip ci] (02ff407)
- docs(changelog): v2.31.0 [skip ci] (7b8b07a)
- docs(changelog): v2.30.4 [skip ci] (67b9234)
- docs(changelog): v2.30.3 [skip ci] (d811043)
- docs(changelog): v2.30.2 [skip ci] (1571440)
- docs(changelog): v2.30.1 [skip ci] (855dc16)
- docs(changelog): v2.30.0 [skip ci] (12aa20e)
- docs(changelog): v2.29.1 [skip ci] (5d9d406)
- docs(changelog): v2.29.0 [skip ci] (1528090)
- docs(changelog): v2.28.4 [skip ci] (a5d7757)
- docs(changelog): v2.28.3 [skip ci] (098968a)
- docs(changelog): v2.28.2 [skip ci] (b37ce78)
- docs(changelog): v2.28.1 [skip ci] (582e316)
- docs(changelog): v2.28.0 [skip ci] (73af849)
- docs(changelog): v2.27.3 [skip ci] (1a099ed)
- docs(changelog): v2.27.2 [skip ci] (d659008)
- docs(changelog): v2.27.1 [skip ci] (aed3013)
- docs(changelog): v2.27.0 [skip ci] (824072d)
- docs(changelog): v2.26.8 [skip ci] (2185651)
- docs(changelog): v2.26.7 [skip ci] (d8a1f64)
- docs(changelog): v2.26.6 [skip ci] (471127b)
- docs(changelog): v2.26.5 [skip ci] (b6b404d)
- docs(changelog): v2.26.4 [skip ci] (4378bdd)
- docs(changelog): v2.26.3 [skip ci] (44db188)
- docs(changelog): v2.26.2 [skip ci] (87ff2eb)
- docs(changelog): v2.26.1 [skip ci] (8701e7a)
- docs(changelog): v2.26.0 [skip ci] (b0ac6a0)
- docs(changelog): v2.25.0 [skip ci] (3e7cd05)
- docs(changelog): v2.24.0 [skip ci] (d2ca00c)
- docs(changelog): v2.23.5 [skip ci] (14137a0)
- docs(changelog): v2.23.4 [skip ci] (bcba664)
- docs(changelog): v2.23.3 [skip ci] (412c235)
- docs(changelog): v2.23.2 [skip ci] (bf05171)
- docs(changelog): v2.23.1 [skip ci] (9e4c42f)
- docs(changelog): v2.23.0 [skip ci] (1e60429)
- docs(changelog): v2.22.2 [skip ci] (d7d216e)
- docs(changelog): v2.22.1 [skip ci] (40f4d76)
- docs(changelog): v2.22.0 [skip ci] (2736704)
- docs(changelog): v2.21.1 [skip ci] (c1fed5f)
- docs(changelog): v2.21.0 [skip ci] (7dfb470)
- docs(changelog): v2.20.2 [skip ci] (0257e66)
- docs(changelog): v2.20.1 [skip ci] (c62d4ac)
- docs(changelog): v2.20.0 [skip ci] (529d5e2)
- docs(changelog): v2.19.0 [skip ci] (1c51b1a)
- docs(changelog): v2.18.3 [skip ci] (d40ae4f)
- docs(changelog): v2.18.2 [skip ci] (4e213b0)
- docs(changelog): v2.18.1 [skip ci] (636179c)
- docs(changelog): v2.18.0 [skip ci] (fb7b9c1)
- docs(changelog): v2.17.10 [skip ci] (d993cc2)
- docs(changelog): v2.17.10 [skip ci] (7d3760b)
- docs(changelog): v2.17.9 [skip ci] (e40c067)
- docs(changelog): v2.17.8 [skip ci] (a7001c9)
- docs(changelog): v2.17.7 [skip ci] (b224b7b)
- docs(changelog): v2.17.6 [skip ci] (dbb0441)
- docs(changelog): v2.17.5 [skip ci] (088bc14)
- docs(changelog): v2.17.4 [skip ci] (3aca927)
- docs(changelog): v2.17.3 [skip ci] (785b21b)
- docs(changelog): v2.17.2 [skip ci] (fee9bc9)
- docs(changelog): v2.17.1 [skip ci] (8c1e69b)
- docs(changelog): v2.17.0 [skip ci] (d4dc262)
- docs(changelog): v2.16.0 [skip ci] (3a6aeb5)
- docs(changelog): v2.15.1 [skip ci] (f50892f)
- docs(changelog): v2.15.0 [skip ci] (1f3e4cd)
- docs(changelog): v2.14.0 [skip ci] (84f9ae9)
- docs(changelog): v2.13.6 [skip ci] (b414323)
- docs(changelog): v2.13.5 [skip ci] (f0318b0)
- docs(changelog): v2.13.4 [skip ci] (0dc0aea)
- docs(changelog): v2.13.3 [skip ci] (addef12)
- docs(changelog): v2.13.2 [skip ci] (9b42d4b)
- docs(changelog): v2.13.1 [skip ci] (3505e24)
- docs(changelog): v2.13.0 [skip ci] (4d24035)
- docs(changelog): v2.12.1 [skip ci] (0b1d246)
- docs(changelog): v2.12.0 [skip ci] (6ea47e2)
- docs(changelog): v2.11.0 [skip ci] (4fa94d7)
- docs(changelog): v2.10.3 [skip ci] (4d9bbed)
- docs(changelog): v2.10.2 [skip ci] (3cec6ad)
- docs(changelog): v2.10.1 [skip ci] (e8da4de)
- docs(changelog): v2.10.0 [skip ci] (db8f0ad)
- docs(changelog): v2.9.3 [skip ci] (cf13fa9)
- docs(changelog): v2.9.2 [skip ci] (a5b0c1c)
- docs(changelog): v2.9.1 [skip ci] (b0423da)
- docs(changelog): v2.9.0 [skip ci] (a949b64)
- docs(changelog): v2.8.3 [skip ci] (d614b8b)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.17...v6.2.18)

---


## v6.2.17 — 2026-10-11

### 🐛 Fixes
- fix(agent-groups): redirect to overview when a deleted group's detail 404s (6435012)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.16...v6.2.17)

---


## v6.2.16 — 2026-10-11

### 🐛 Fixes
- fix(self-signed): redirect to dashboard when a deleted cert's detail 404s (1cd6f4c)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.15...v6.2.16)

---


## v6.2.15 — 2026-10-11

### 🐛 Fixes
- fix(notifications): point deletion pushes to the dashboard and harden click routing (021d23e)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.14...v6.2.15)

---


## v6.2.14 — 2026-10-11

### 🐛 Fixes
- fix(certificates): redirect to dashboard when a deleted cert's detail 404s (562cc19)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.13...v6.2.14)

---


## v6.2.13 — 2026-10-11

### 🐛 Fixes
- fix(update): don't reload the self-update modal before the job finishes (85048ae)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.12...v6.2.13)

---


## v6.2.12 — 2026-10-10

### ✨ Features
- feat(pwa): make push notifications alerting (vibrate) to help smartwatch bridging (38de675)
- feat(pdf): cap preview width, centre it, and add zoom controls (a0ab576)

### 🐛 Fixes
- fix(audit): render audit-log & OpenBao PDF previews with PdfViewer (1c8d5dc)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.11...v6.2.12)

---


## v6.2.11 — 2026-10-10

### 🐛 Fixes
- fix(update): keep the self-update modal open until the job finishes (90f40d8)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.10...v6.2.11)

---


## v6.2.10 — 2026-10-10

### ✨ Features
- feat(notifications): make the domain in notification emails a deep-link (3966d8b)
- feat(notifications): land on the deep-linked item after logging in (2139ddc)
- feat(notifications): add a "send test notification" push diagnostic (c19d842)

### 🐛 Fixes
- fix(pwa): regenerate app icons from the lock vector (clean shackle) (8b93850)
- fix(pwa): render the notification badge from the lock vector (no seam) (6f270d7)
- fix(pwa): use a monochrome badge icon so notifications show the lock, not a white square (8e3eb13)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.9...v6.2.10)

---


## v6.2.9 — 2026-10-10

### ✨ Features
- feat(pwa): badge the app icon with the unread notification count (d06fa9a)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.8...v6.2.9)

---


## v6.2.8 — 2026-10-10

### ✨ Features
- feat(setup): add one-click self-update step to the web install wizard (6bf309d)
- feat(bootstrap): offer one-click self-update when Docker Compose is detected (50fa4ba)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.7...v6.2.8)

---


## v6.2.7 — 2026-10-10

### 🐛 Fixes
- fix(users,pdf): allow deleting referenced users and load pdf worker reliably (3dcc35f)

### 🏗️ Chores & maintenance
- build(docker): retry `go mod download` up to 3 times in Go builders (865149f)
- chore(gitignore): ignore local AGENTS.md agent memory file (54f496b)
- ci(release): serialize release runs and scope candidate cleanup (3ce6196)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.6...v6.2.7)

---


## v6.2.6 — 2026-10-09

### 🐛 Fixes
- fix(pdf,pwa): serve .mjs as JS and stop the SW intercepting the worker (c7589b5)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.5...v6.2.6)

---


## v6.2.5 — 2026-10-09

### ✨ Features
- feat(frontend): let ACME certs be assigned to an agent group at request time (f76722a)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.4...v6.2.5)

---


## v6.2.4 — 2026-10-09

### 🏗️ Chores & maintenance
- ci: build Go components from upstream golang during CVE rebuilds (ecee55b)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.3...v6.2.4)

---


## v6.2.2 — 2026-10-09

### 🐛 Fixes
- fix(mobile,deployments): mobile UX fixes and clearer self-signed deploys (2973325)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.1...v6.2.2)

---


## v6.2.1 — 2026-10-09

### ✨ Features
- feat(notifications): add browser Web Push for certificate alerts (88c8562)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.2.0...v6.2.1)

---


## v6.2.0 — 2026-10-09

### ✨ Features
- feat(frontend): serve the dashboard as an installable PWA (5deb778)

### 🔧 Other changes
- Harden cleanup auth with token+basic fallback (55b3681)
- Make cleanup debug inputs optional (b964a72)
- Add manual cleanup debug workflow (01d6773)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.1.3...v6.2.0)

---


## v6.1.3 — 2026-10-09

### 🐛 Fixes
- fix(updater): drive compose with the in-container project dir (dff6232)
- fix(updater): inject .env into compose env instead of --env-file (a8e70a6)

### 🔧 Other changes
- Add cleanup delete fallback for registry auth (dc8d849)
- Fix release tag resolution and missing-tag guard (42b201b)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.1.1...v6.1.3)

---


## v6.1.2 — 2026-10-09

### 🐛 Fixes
- fix(updater): drive compose with the in-container project dir (dff6232)
- fix(updater): inject .env into compose env instead of --env-file (a8e70a6)

### 🔧 Other changes
- Fix release tag resolution and missing-tag guard (42b201b)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.1.1...v6.1.2)

---


## v6.1.1 — 2026-10-08

### ✨ Features
- feat(restore): roll back the image version, not just the data (fe7e187)
- feat(backup): log the retention policy on every snapshot (fc674d1)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.0.2...v6.1.1)

---


## v6.1.0 — 2026-10-07

### ✨ Features
- feat(restore): roll back the image version, not just the data (fe7e187)
- feat(backup): log the retention policy on every snapshot (fc674d1)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.0.2...v6.1.0)

---


## v6.0.2 — 2026-10-07

### ✨ Features
- feat(updater): structured, debuggable logs to stdout (6f2de00)

### 🐛 Fixes
- fix(updater): make the web self-update actually work end to end (c07b8e6)
- fix(frontend): install rollup musl binary for the build arch (1921655)
- fix(updater): build the local helper image instead of pulling it (30a6530)

### 🏗️ Chores & maintenance
- ci(cleanup): surface HTTP status when deleting candidate tags (c9784fa)
- docs: recommend COMPOSE_PROFILES=updater for the self-update helper (6de6c2a)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.0.1...v6.0.2)

---


## v6.0.1 — 2026-10-07

### 🐛 Fixes
- fix(backup): resolve backup dir to an absolute path before docker -v (6f694b3)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v6.0.0...v6.0.1)

---


## v6.0.0 — 2026-10-07

### ✨ Features
- feat: backups & restore management from the Settings menu (831e64c)
- feat: full snapshot + rollback around in-place upgrades (1e37f62)
- feat: one-click self-update from the web UI (docker-compose) (cb49aaa)

### 🔧 Other changes
- vex: mark CVE-2026-85394 (python-jose) not_affected (56ec31e)
- frontend: upgrade recharts to v3 (cabd683)

### 🏗️ Chores & maintenance
- ci: only release critical CVE patches when the fix actually lands (d6949d3)
- chore(frontend): update Node dependencies [skip ci] (f226e6e)
- chore(go): dependency + builder bump for certdax-acme-server [skip ci] (22b829f)
- ci(go): skip failing module updates during maintenance (0609f9d)
- ci(go): patch direct deps only in maintenance updates (f674da2)
- ci(go): constrain maintenance updates to patch releases (fe9dd2d)
- chore(frontend): update Node dependencies [skip ci] (3fe5568)
- ci(nightly): trigger immediate patching only for critical CVEs (afb1d82)
- ci(forgejo): make dependency upgrades CVE-driven with monthly fallback (8e2888d)
- ci(forgejo): use mirrored base registries in builds (96f8687)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.44...v6.0.0)

---


## v5.2.43 — 2026-10-07

### 🏗️ Chores & maintenance
- chore(frontend): update Node dependencies [skip ci] (81dd415)
- ci(maintenance): fix skipped scheduled jobs on Forgejo + move to Tuesday (99fd836)
- ci(forgejo): list CVEs fixed since previous release in the release notes (66ca77b)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.42...v5.2.43)

---


## v5.2.42 — 2026-10-02

### 🏗️ Chores & maintenance
- ci(forgejo): cut rebuild tag from release source branch (develop) to satisfy release gate (dd854d9)
- ci(forgejo): dispatch release.yml from nightly rebuild (token tag-push doesn't trigger it) (36954f6)
- ci(forgejo): include fixable CVE details table in tracking issue (01e29c5)
- ci(forgejo): split nightly CVE scan from monthly rebuild cadence (99f0175)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.41...v5.2.42)

---


## v5.2.41 — 2026-09-30

### 🔧 Other changes
- deploy: verify cosign signatures before make upgrade (f0f7ed5)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.40...v5.2.41)

---


## v5.2.40 — 2026-09-30

### 🏗️ Chores & maintenance
- ci(forgejo): remediate fixable OS CVEs and bound the loop (dd19127)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.39...v5.2.40)

---


## v5.2.39 — 2026-09-30

### 🐛 Fixes
- fix(backend): switch from psycopg2 to psycopg (v3) (9d01699)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.38...v5.2.39)

---


## v5.2.38 — 2026-09-30

### 🐛 Fixes
- fix(backend): drop pip from runtime image to clear pip-vendored CVEs (b67c555)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.37...v5.2.38)

---


## v5.2.37 — 2026-09-30

### 🐛 Fixes
- fix(openbao): migrate file storage to pebbledb (OpenBao 2.7.0) (f4cd7af)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.36...v5.2.37)

---


## v5.2.36 — 2026-09-30

### 🐛 Fixes
- fix(backend): clear vendored setuptools CVEs (wheel/jaraco.context) (55e95d2)

### 🏗️ Chores & maintenance
- ci(forgejo): fix prune-helm-charts pagination to walk all pages (b2a6225)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.35...v5.2.36)

---


## v5.2.35 — 2026-09-30

### 🏗️ Chores & maintenance
- ci(forgejo): sign only promoted release images, not candidates (fa3b63e)
- ci(forgejo): fix cleanup pagination; keep gitlab-ci as reference only (364a96b)
- ci: sweep all orphaned candidate/cve-retry image tags (5b33501)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.34...v5.2.35)

---


## v5.2.34 — 2026-09-29

### ✨ Features
- feat(backend): point update-check at Forgejo releases API (b08b53d)

### 🏗️ Chores & maintenance
- docs: replace remaining GitLab URLs with Forgejo/registry equivalents (bdade27)
- ci(forgejo): remove temporary ping test workflow (2e5eaf5)
- ci(forgejo): add auto-release job for hands-off weekly update releases (63fcc31)
- ci(forgejo): dependency updates target develop (release source branch) (0bcc78f)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.33...v5.2.34)

---


## v5.2.33 — 2026-09-29

### 🏗️ Chores & maintenance
- docs: add release + CVE status badges (2230b46)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.32...v5.2.33)

---


## v5.2.32 — 2026-09-29

### 🏗️ Chores & maintenance
- ci(forgejo): cleanup all candidate/cve-retry tags via package API (5bd118c)
- ci(forgejo): use mktemp for temp files (avoid stale /tmp permission clashes) (e9698df)
- ci(forgejo): scan/sbom/sign/verify by candidate tag (registry lacks digest resolution) (7a59cba)
- ci: remove secret-length diagnostic (9fd1cf9)
- ci: add secret-length diagnostic to ping (f47dbf0)
- ci(forgejo): move secrets to job-level env; force tag fetches (9332a51)
- ci(forgejo): drop workflow-level concurrency gate (eef1dca)
- ci: add minimal ping workflow to test host runner (6b7ad24)
- ci(forgejo): use host runner label (5cfde96)
- ci: add Forgejo Actions workflows (converted from GitLab CI) (6e5d4de)

---
[Full changelog](https://forgejo.certdax.com/CertDax/CertDax/compare/v5.2.31...v5.2.32)

---


## v5.2.31 — 2026-08-30

### 🐛 Fixes
- fix: stop fallback from triggering post_deploy on remove (771c05ece)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.30...v5.2.31)

---


## v5.2.30 — 2026-08-30

### ✨ Features
- feat: add post-remove script support for agents (5734dd88b)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.29...v5.2.30)

---


## v5.2.29 — 2026-08-30

### 🐛 Fixes
- fix: order private key last in combined PEM bundles (64b0a2e60)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.28...v5.2.29)

---


## v5.2.28 — 2026-08-09

### 🔧 Other changes
- security(vex): mark non-fixable perl-base CVEs as not_affected with rationale (9f35b3def)

### 🏗️ Chores & maintenance
- ci(cve): apply fixed-version pins in iterative remediation passes (d3c7bf5dc)
- ci(queue): disable wait-for-pipeline-turn by default (a615c5a06)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.27...v5.2.28)

---


## v5.2.27 — 2026-08-09

### 🏗️ Chores & maintenance
- ci(cve): single retry rebuild with eager fixed-version pin upgrades (a4a64f4fd)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.26...v5.2.27)

---


## v5.2.26 — 2026-08-09

### 🏗️ Chores & maintenance
- ci(cve): auto-apply trivy fixed versions in retry and default report-only gate (635565f0e)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.25...v5.2.26)

---


## v5.2.23 — 2026-08-09

### 🏗️ Chores & maintenance
- ci(cosign): fail fast when encrypted key has no COSIGN_PASSWORD (810f37a6f)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.22...v5.2.23)

---


## v2.8.2 — 2026-05-05

### 🐛 Fixes
- fix(agent): use wall-clock scheduling so suspended laptops still renew (8c4aeaa95)

### 🔧 Other changes
- Set version to v2.8.1 [skip ci] (4a570fcf0)
- Set version to v2.8.1 [skip ci] (4a2d859aa)
- Set version to v2.8.0 [skip ci] (92c0d082b)

### 🏗️ Chores & maintenance
- docs(changelog): v2.8.1 [skip ci] (fb97bdfeb)
- docs(changelog): v2.8.1 [skip ci] (689cf4dcb)
- docs(changelog): v2.8.0 [skip ci] (cb2cd10fe)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.8.1...v2.8.2)

---


## v2.8.1 — 2026-05-05

### 🐛 Fixes
- fix(agent): refresh ca.pem on every issuance and keep Vault token alive (103c3dcc2)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.8.0...v2.8.1)

---


## v2.8.1 — 2026-05-05

### 🐛 Fixes
- fix(agent): refresh ca.pem on every issuance and keep Vault token alive (103c3dcc2)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.8.0...v2.8.1)

---


## v2.8.0 — 2026-05-04

### ✨ Features
- feat(agent): add --uninstall and --logs CLI flags on Linux & Windows (36f77d234)

### 🔧 Other changes
- Set version to v2.7.4 [skip ci] (def7954d2)

### 🏗️ Chores & maintenance
- docs(changelog): v2.7.4 [skip ci] (00be3349a)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.7.4...v2.8.0)

---


## v2.7.4 — 2026-05-04

### 🐛 Fixes
- fix(self-signed): default to ECDSA P-256 instead of P-384 (7c3660662)

### 🔧 Other changes
- Set version to v2.7.3 [skip ci] (f6c100829)

### 🏗️ Chores & maintenance
- docs(changelog): v2.7.3 [skip ci] (7aae047e3)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.7.3...v2.7.4)

---


## v2.7.3 — 2026-05-04

### ✨ Features
- feat(self-signed): default to ECDSA P-384 in dashboard form (eb195da21)

### 🔧 Other changes
- Set version to v2.7.2 [skip ci] (039995a9b)

### 🏗️ Chores & maintenance
- docs(readme): reflect ECDSA defaults in features and self-signed API examples (410ae5510)
- docs(changelog): v2.7.2 [skip ci] (8c972bcd2)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.7.2...v2.7.3)

---


## v2.7.2 — 2026-05-04

### 🐛 Fixes
- fix(agent): route Windows chain certs to correct store (5a7c85056)

### 🔧 Other changes
- Set version to v2.7.1 [skip ci] (aa6901e3d)

### 🏗️ Chores & maintenance
- docs(changelog): v2.7.1 [skip ci] (fdec062be)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.7.1...v2.7.2)

---


## v2.7.1 — 2026-05-04

### ✨ Features
- feat(pki): generate internal Root CA as ECDSA P-384 (350ac878)

### 🔧 Other changes
- Set version to v2.7.0 [skip ci] (d99a12d2)

### 🏗️ Chores & maintenance
- docs(changelog): v2.7.0 [skip ci] (9c507082)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.7.0...v2.7.1)

---


## v2.7.0 — 2026-05-04

### ✨ Features
- feat(certs): add ECDSA support to ACME issuance with RSA fallback (d9f541de)

### 🔧 Other changes
- Set version to v2.6.0 [skip ci] (58129184)
- Set version to v2.6.0 [skip ci] (b80b0771)

### 🏗️ Chores & maintenance
- docs(changelog): v2.6.0 [skip ci] (55bc47f8)
- docs(changelog): v2.6.0 [skip ci] (5a0aaed9)
- ci: install latest stable Go on shell runner for go-deps job (b2dc87ff)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.6.0...v2.7.0)

---


## v2.6.0 — 2026-05-04

### ✨ Features
- feat(frontend)!: harden 10443 mTLS listener — default to ssl_verify_client on, drop dashboard paths (44a64ac3)

### 🔧 Other changes
- Set version to v2.5.22 [skip ci] (de1e3fe8)

### 🏗️ Chores & maintenance
- ci(cve-scan): rename badges branch to cve-report for clarity (945cc93e)
- ci(cve-scan): point tracker issue REPORT_URL to https://cve.certdax.com/ (0a9c9a69)
- docs(changelog): v2.5.22 [skip ci] (52ab866d)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.22...v2.6.0)

---


## v2.6.0 — 2026-05-04

### ✨ Features
- feat(frontend)!: harden 10443 mTLS listener — default to ssl_verify_client on, drop dashboard paths (44a64ac3)

### 🔧 Other changes
- Set version to v2.5.22 [skip ci] (de1e3fe8)

### 🏗️ Chores & maintenance
- ci(cve-scan): rename badges branch to cve-report for clarity (945cc93e)
- ci(cve-scan): point tracker issue REPORT_URL to https://cve.certdax.com/ (0a9c9a69)
- docs(changelog): v2.5.22 [skip ci] (52ab866d)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.22...v2.6.0)

---


## v2.5.22 — 2026-05-04

### 🔧 Other changes
- Set version to v2.5.22 [skip ci] (65c14f9b)
- Set version to v2.5.22 [skip ci] (b98cc773)
- Set version to v2.5.21 [skip ci] (360562f4)

### 🏗️ Chores & maintenance
- ci: trigger pipeline for v2.5.22 (09839bdc)
- docs(changelog): v2.5.22 [skip ci] (78faf4da)
- ci(pages): publish cve-badge.svg + cve-report.html via GitLab Pages for proper MIME types (1ca0073e)
- docs(changelog): v2.5.22 [skip ci] (829f7e15)
- ci(release): make create-release idempotent (POST then PUT on 409) (8637dd2d)
- ci(cve-scan): replace heredoc with echo to fix YAML parse error (ff84f69e)
- ci(security): apt/apk upgrade, scheduled rebuild, dep updates, tracker issue, clean CVE table; bump agent-builder to go1.26 and purge build deps (3f314f00)
- docs(changelog): v2.5.21 [skip ci] (a62b3c16)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.21...v2.5.22)

---


## v2.5.22 — 2026-05-04

### 🔧 Other changes
- Set version to v2.5.21 [skip ci] (360562f4)

### 🏗️ Chores & maintenance
- ci(pages): publish cve-badge.svg + cve-report.html via GitLab Pages for proper MIME types (1ca0073e)
- ci(release): make create-release idempotent (POST then PUT on 409) (8637dd2d)
- ci(cve-scan): replace heredoc with echo to fix YAML parse error (ff84f69e)
- ci(security): apt/apk upgrade, scheduled rebuild, dep updates, tracker issue, clean CVE table; bump agent-builder to go1.26 and purge build deps (3f314f00)
- docs(changelog): v2.5.21 [skip ci] (a62b3c16)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.21...v2.5.22)

---


## v2.5.22 — 2026-05-04

### 🔧 Other changes
- Set version to v2.5.21 [skip ci] (360562f4)

### 🏗️ Chores & maintenance
- ci(release): make create-release idempotent (POST then PUT on 409) (8637dd2d)
- ci(cve-scan): replace heredoc with echo to fix YAML parse error (ff84f69e)
- ci(security): apt/apk upgrade, scheduled rebuild, dep updates, tracker issue, clean CVE table; bump agent-builder to go1.26 and purge build deps (3f314f00)
- docs(changelog): v2.5.21 [skip ci] (a62b3c16)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.21...v2.5.22)

---


## v2.5.21 — 2026-05-04

### 🔧 Other changes
- Set version to v2.5.20 [skip ci] (eea63a04)

### 🏗️ Chores & maintenance
- ci(cve-scan): publish badge + report to dedicated 'badges' branch for inline rendering (ed33de55)
- docs(changelog): v2.5.20 [skip ci] (b1020490)
- ci(cve-scan): generate HTML report and host on Generic Package Registry (069b1b29)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.20...v2.5.21)

---


## v2.5.20 — 2026-05-04

### 🔧 Other changes
- Set version to v2.5.19 [skip ci] (8e1dc122)

### 🏗️ Chores & maintenance
- ci(cve-scan): avoid SIGPIPE when resolving latest trivy version (319ca98d)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.19...v2.5.20)

---


## v2.5.18 — 2026-05-04

### 🔧 Other changes
- Set version to v2.5.17 [skip ci] (203d5dc5)

### 🏗️ Chores & maintenance
- ci(go-deps): install latest Go + auto-sync operator Dockerfile to go.mod version (435473a4)
- build(operator): bump builder image to golang:1.26-alpine (f9d19ac6)
- chore(operator): update Go dependencies [skip ci] (2fa4f5ec)
- docs(changelog): v2.5.17 [skip ci] (5a2e0463)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.17...v2.5.18)

---


## v2.5.17 — 2026-05-03

### 🐛 Fixes
- fix(selfsigned): CA-rollover invalid signature on Windows agents (ba2d1a6a)

### 🔧 Other changes
- Set version to v2.5.16 [skip ci] (41b130fe)
- Set version to v2.5.15 [skip ci] (5bfdd2c6)

### 🏗️ Chores & maintenance
- docs(changelog): v2.5.16 [skip ci] (01c258dc)
- docs(changelog): v2.5.15 [skip ci] (63fe43ef)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.16...v2.5.17)

---


## v2.5.16 — 2026-05-03

### ✨ Features
- feat(frontend): pre-fill --set certdax.mtlsApiUrl in operator install command (ad6177db)

### 🐛 Fixes
- fix(operator): send mTLS heartbeat to dedicated mTLS endpoint (4bbe2565)

### 🔧 Other changes
- Set version to v2.5.14 [skip ci] (e7380035)
- Set version to v2.5.13 [skip ci] (3b368941)

### 🏗️ Chores & maintenance
- docs(changelog): v2.5.14 [skip ci] (44b6474d)
- docs(changelog): v2.5.13 [skip ci] (8af42917)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.15...v2.5.16)

---


## v2.5.15 — 2026-05-03

### 🐛 Fixes
- fix(operator): send mTLS heartbeat to dedicated mTLS endpoint (31847402)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.14...v2.5.15)

---


## v2.5.14 — 2026-05-03

### ✨ Features
- feat(frontend): split operator setup into Install + Usage guides (d6832c1e)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.13...v2.5.14)

---


## v2.5.13 — 2026-05-03

### ✨ Features
- feat(openbao): user-friendly CLI recovery export/restore (1f18d75b)

### 🐛 Fixes
- fix(operator): trust system CAs for OpenBao TLS (a1a10a34)
- fix(recovery): label the keys volume so docker compose adopts it (cb584d8b)

### 🔧 Other changes
- Set version to v2.5.12 [skip ci] (fbe2116e)

### 🏗️ Chores & maintenance
- docs(recovery): point post-export hint at make recovery-restore (89ff4b64)
- docs(readme): clone into /opt/certdax for parity with openbao docs (2a02132b)
- docs: add openbao recovery export/restore for Helm chart (84529a77)
- docs(readme): document recovery export/restore (8427d836)
- docs(changelog): v2.5.12 [skip ci] (eded5421)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.12...v2.5.13)

---


## v2.5.12 — 2026-05-03

### 🐛 Fixes
- fix(openbao): audit stanza takes two labels (type, path) (50125028)
- fix(openbao): nest audit file_path under options block (cc0b8ff9)
- fix(openbao): add path to audit stanza (a50d2298)
- fix(openbao): add explicit type to audit stanza (a4f82a30)
- fix(openbao): declare file audit device in server.hcl (1098b033)
- fix(openbao): chown data/audit volumes from openbao-init (a869bad5)
- fix(openbao-init): probe seal-status via HTTP, not bao CLI (4ebfa6c2)
- fix(openbao-init): capture real bao exit code in wait_for_api (0dc99573)
- fix(openbao): allow setuid/setgid caps so su-exec entrypoint works (f9e9eda2)

### 🔧 Other changes
- Set version to v2.5.11 [skip ci] (04af90e3)

### 🏗️ Chores & maintenance
- chore(openbao-init): surface real bao error when audit enable fails (81591dc0)
- docs(changelog): v2.5.11 [skip ci] (17395a93)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.11...v2.5.12)

---


## v2.5.11 — 2026-05-03

### ✨ Features
- feat(openbao)!: switch from dev-mode to file-storage with persistent unseal (7a5bee6a)

### 🔧 Other changes
- bootstrap: ask if stream proxy is on a separate host; set STREAM_PROXY_BIND (3c41f3b3)
- Set version to v2.5.10 [skip ci] (dcaf37a5)

### 🏗️ Chores & maintenance
- docs(changelog): v2.5.10 [skip ci] (a2c66503)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.10...v2.5.11)

---


## v2.5.10 — 2026-05-03

### 🏗️ Chores & maintenance
- ci: rebase-and-retry on push rejection in tag pipeline (057fba80)
- ci: use --password-stdin for docker login (silence warning) (0e71a3cd)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.9...v2.5.10)

---


## v2.5.8 — 2026-05-03

### 🐛 Fixes
- fix(agent): trust system CAs for Vault HTTPS so bootstrap unwrap via public frontend works (b1671ceb)

### 🔧 Other changes
- Set version to v2.5.7 [skip ci] (15f54431)

### 🏗️ Chores & maintenance
- docs(changelog): v2.5.7 [skip ci] (b4248381)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.7...v2.5.8)

---


## v2.5.7 — 2026-05-03

### 🐛 Fixes
- fix(agent): route binary download + vault_addr via bootstrap URL, not mTLS port (cbfd3852)

### 🔧 Other changes
- Set version to v2.5.7 [skip ci] (3623b44c)

### 🏗️ Chores & maintenance
- ci: drop alpine/helm image, install helm on demand for shell executor (a18c755f)
- docs(changelog): v2.5.7 [skip ci] (5372edf3)
- ci: hard-reset local default branch to origin in all jobs (e65bc5e0)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.6...v2.5.7)

---


## v2.5.7 — 2026-05-03

### 🐛 Fixes
- fix(agent): route binary download + vault_addr via bootstrap URL, not mTLS port (cbfd3852)

### 🏗️ Chores & maintenance
- ci: hard-reset local default branch to origin in all jobs (e65bc5e0)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.6...v2.5.7)

---


## v2.5.5 — 2026-05-02

### 🐛 Fixes
- fix(ci): pull base images directly from docker.io with auth (973dda1e)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.5.4...v2.5.5)

---


## v2.5.1 — 2026-05-02

### ✨ Features
- feat(ansible): CERTDAX_GROUPS for inventory-driven group membership (48637667)
- feat(ansible): uninstaller scripts + auth-gate bootstrap endpoints (ca1fafd4)
- feat: reverse-proxy mode with ACME-friendly TLS termination (9a279a9b)

### 🐛 Fixes
- fix(nginx): use http2 on directive (deprecation warning) (b033d902)
- fix(nginx): repeat security headers in location / and /assets/ (d1f065bc)
- fix: AGENT_BACKEND_URL takes priority over DB api_base_url in install scripts (feaa2f93)

### 🔧 Other changes
- security: lock down port 10443 surface (v2.5.1) (3adee2ba)
- Release v2.4.0 — Windows OS version detection + Ansible bootstrap installers (4484fb82)
- Release v2.3.0 — k8s operator CA trust-anchor distribution (3da82543)
- Release v2.2.0 — ca-cert deploy format (fd60a1cd)
- Release v2.1.9 — refuse to deploy CA certs to agents (3d8ace71)
- Release v2.1.8 — Windows installer uses certutil for CA install (24826c18)
- release: v2.1.7 - uninstaller wipes state dir + windows admin check (205747d1)
- release: v2.1.6 (79ede596)
- release: v2.1.5 (f48b452a)
- release: v2.1.4 (ca26c504)
- Bootstrap: chmod AppRole credential files 0o444 (was 0o400) (9ad4280f)
- Include FRONTEND_HOSTNAME/ALT_NAMES in PKI frontend role allowed_domains (8c5c5315)
- Default mTLS host port to 10443 (was 8443) (c087a5eb)

### 🏗️ Chores & maintenance
- docs: explain why exposing port 10443 is safe (c27f21f4)
- docs: document Ansible bootstrap installers in README + docs.html (2362f445)
- docs: clarify agent cert rotation + Tamper Protection compatibility (8a8c3577)
- ci: bump Go image to 1.26 for dependency update job (76fbf19a)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.1.3...v2.5.1)

---


## v2.5.1 — 2026-05-02

### ✨ Features
- feat(ansible): CERTDAX_GROUPS for inventory-driven group membership (48637667)
- feat(ansible): uninstaller scripts + auth-gate bootstrap endpoints (ca1fafd4)
- feat: reverse-proxy mode with ACME-friendly TLS termination (9a279a9b)

### 🐛 Fixes
- fix: AGENT_BACKEND_URL takes priority over DB api_base_url in install scripts (feaa2f93)

### 🔧 Other changes
- security: lock down port 10443 surface (v2.5.1) (3adee2ba)
- Release v2.4.0 — Windows OS version detection + Ansible bootstrap installers (4484fb82)
- Release v2.3.0 — k8s operator CA trust-anchor distribution (3da82543)
- Release v2.2.0 — ca-cert deploy format (fd60a1cd)
- Release v2.1.9 — refuse to deploy CA certs to agents (3d8ace71)
- Release v2.1.8 — Windows installer uses certutil for CA install (24826c18)
- release: v2.1.7 - uninstaller wipes state dir + windows admin check (205747d1)
- release: v2.1.6 (79ede596)
- release: v2.1.5 (f48b452a)
- release: v2.1.4 (ca26c504)
- Bootstrap: chmod AppRole credential files 0o444 (was 0o400) (9ad4280f)
- Include FRONTEND_HOSTNAME/ALT_NAMES in PKI frontend role allowed_domains (8c5c5315)
- Default mTLS host port to 10443 (was 8443) (c087a5eb)

### 🏗️ Chores & maintenance
- docs: explain why exposing port 10443 is safe (c27f21f4)
- docs: document Ansible bootstrap installers in README + docs.html (2362f445)
- docs: clarify agent cert rotation + Tamper Protection compatibility (8a8c3577)
- ci: bump Go image to 1.26 for dependency update job (76fbf19a)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.1.3...v2.5.1)

---


## v2.5.0 — 2026-05-02

### ✨ Features
- feat(ansible): CERTDAX_GROUPS for inventory-driven group membership (48637667)
- feat(ansible): uninstaller scripts + auth-gate bootstrap endpoints (100eec97)

### 🔧 Other changes
- Set version to v2.4.1 [skip ci] (eb603877)
- Set version to v2.4.0 [skip ci] (e5bd697b)

### 🏗️ Chores & maintenance
- docs(changelog): v2.4.1 [skip ci] (74e7a230)
- docs: document Ansible bootstrap installers in README + docs.html (1860ea33)
- docs(changelog): v2.4.0 [skip ci] (6f484c50)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.4.1...v2.5.0)

---


## v2.4.1 — 2026-05-02

### ✨ Features
- feat(ansible): uninstaller scripts + auth-gate bootstrap endpoints (ca1fafd4)

### 🏗️ Chores & maintenance
- docs: document Ansible bootstrap installers in README + docs.html (2362f445)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.4.0...v2.4.1)

---


## v2.4.0 — 2026-05-02

### 🔧 Other changes
- Release v2.4.0 — Windows OS version detection + Ansible bootstrap installers (4484fb82)
- Set version to v2.3.0 [skip ci] (17ced096)

### 🏗️ Chores & maintenance
- docs(changelog): v2.3.0 [skip ci] (e638e492)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.3.0...v2.4.0)

---


## v2.3.0 — 2026-05-02

### 🔧 Other changes
- Release v2.3.0 — k8s operator CA trust-anchor distribution (3da82543)
- Set version to v2.2.0 [skip ci] (ec3db502)

### 🏗️ Chores & maintenance
- docs(changelog): v2.2.0 [skip ci] (a0729b7b)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.2.0...v2.3.0)

---


## v2.2.0 — 2026-05-02

### 🔧 Other changes
- Release v2.2.0 — ca-cert deploy format (fd60a1cd)
- Set version to v2.1.9 [skip ci] (9f74c31b)

### 🏗️ Chores & maintenance
- docs(changelog): v2.1.9 [skip ci] (13dbfef7)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.1.9...v2.2.0)

---


## v2.1.9 — 2026-05-02

### 🔧 Other changes
- Release v2.1.9 — refuse to deploy CA certs to agents (3d8ace71)
- Set version to v2.1.8 [skip ci] (de2558e1)

### 🏗️ Chores & maintenance
- docs: clarify agent cert rotation + Tamper Protection compatibility (8a8c3577)
- docs(changelog): v2.1.8 [skip ci] (e4aa99c4)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.1.8...v2.1.9)

---


## v2.1.8 — 2026-05-02

### 🔧 Other changes
- Release v2.1.8 — Windows installer uses certutil for CA install (24826c18)
- Set version to v2.1.7 [skip ci] (180c7967)

### 🏗️ Chores & maintenance
- docs(changelog): v2.1.7 [skip ci] (bf9944a5)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.1.7...v2.1.8)

---


## v2.1.7 — 2026-05-02

### 🔧 Other changes
- release: v2.1.7 - uninstaller wipes state dir + windows admin check (205747d1)
- Set version to v2.1.6 [skip ci] (83916645)

### 🏗️ Chores & maintenance
- ci: bump Go image to 1.26 for dependency update job (76fbf19a)
- docs(changelog): v2.1.6 [skip ci] (2e6c4ad9)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.1.6...v2.1.7)

---


## v2.1.6 — 2026-05-02

### 🔧 Other changes
- release: v2.1.6 (79ede596)
- Set version to v2.1.5 [skip ci] (1ba63c5e)

### 🏗️ Chores & maintenance
- docs(changelog): v2.1.5 [skip ci] (2de673f8)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.1.5...v2.1.6)

---


## v2.1.5 — 2026-05-02

### 🐛 Fixes
- fix: AGENT_BACKEND_URL takes priority over DB api_base_url in install scripts (feaa2f9)
- fix: AGENT_BACKEND_URL takes priority over DB api_base_url in install scripts (136d2d5)

### 🔧 Other changes
- release: v2.1.5 (f48b452)
- Set version to v2.1.4 [skip ci] (4a33159)

### 🏗️ Chores & maintenance
- docs(changelog): v2.1.4 [skip ci] (099e7a1)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.1.4...v2.1.5)

---


## v2.1.4 — 2026-05-01

### ✨ Features
- feat: reverse-proxy mode with ACME-friendly TLS termination (9a279a9)

### 🔧 Other changes
- release: v2.1.4 (ca26c50)
- Bootstrap: chmod AppRole credential files 0o444 (was 0o400) (9ad4280)
- Include FRONTEND_HOSTNAME/ALT_NAMES in PKI frontend role allowed_domains (8c5c531)
- Default mTLS host port to 10443 (was 8443) (c087a5e)
- Set version to v2.1.3 [skip ci] (a5bc970)

### 🏗️ Chores & maintenance
- docs(changelog): v2.1.3 [skip ci] (49b7986)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v2.1.3...v2.1.4)

---


## v2.1.3 — 2026-05-01

### ✨ Features
- feat(operator+ui): Phase 6 - Vault-enrolled K8s operator + /openbao reverse-proxy (44eedf3)
- feat(setup): add 'Public URL' as wizard Step 2 (16936ec)
- feat(setup): drop ACME/CORS/URL fields from .env in favour of Setup Wizard (bc719dd)
- feat(setup): zero-config helm install + make/setup.cmd wrappers (5d2006c)
- feat(setup): bootstrap.sh + bootstrap.ps1 to auto-generate .env (6c78921)

### 🐛 Fixes
- fix(bootstrap): probe PKI issuer via list_issuers, not read_ca_certificate (0bac182)
- fix(backend): drop stale crypto imports + serialize init_db across workers (d132c22)

### 🔧 Other changes
- release: v2.1.3 (7d6df28)
- OpenBao Phase 5c + finalisation: raft HA, schema migration, changelog (84bba50)
- OpenBao Phase 5: in-cluster OpenBao + auto-init + Vault K8s auth (a5f02cf)
- OpenBao Phase 4e: Vault-backed install-token signing (Ed25519 Transit) (468720f)
- OpenBao Phase 4d: drop legacy bearer auth, mTLS-only agent identity (ff71837)
- agent: ignore built binaries (agent.exe was accidentally committed) (c4ecfb4)
- agent: gofmt + comment cleanup (formatter) (3d9d11e)
- OpenBao Phase 4c: Go agent rewrite for mTLS via Vault PKI (44becfc)
- OpenBao Phase 4b: agent enrolment via Vault AppRole + wrapped secret_id (a4afa61)
- OpenBao Phase 4a: Vault helpers for agent enrolment (4eb1b54)
- OpenBao Phase 3: customer cert keys + EAB via Transit (ea8d14e)
- Set version to v1.3.2 [skip ci] (fe8940d)
- OpenBao Phase 2: app secrets to KV (OIDC, SMTP, providers, ACME, TOTP) (a07ea9e)
- OpenBao Phase 1: Vault client, bootstrap CLI, compose integration (1c05f4b)
- RFC 0001: OpenBao integration design (294d362)
- Set version to v1.3.1 [skip ci] (402adb5)
- Set version to v1.3.0 [skip ci] (ecad9cf)
- Set version to v1.2.2 [skip ci] (e5199bf)
- Set version to v1.2.1 [skip ci] (96fe5f6)
- Set version to v1.2.0 [skip ci] (5d6c199)
- Set version to v1.1.5 [skip ci] (7660554)
- Set version to v1.1.4 [skip ci] (a5888d2)
- Set version to v1.1.3 [skip ci] (007508e)
- Set version to v1.1.2 [skip ci] (dc00eef)
- Set version to v1.1.1 [skip ci] (7ff9c26)
- Set version to v1.1.0 [skip ci] (2d2a009)
- Set version to v1.0.7 [skip ci] (5829fe6)
- Set version to v1.0.6 [skip ci] (98d28ee)
- Set version to v1.0.5 [skip ci] (ebe529c)
- Set version to v1.0.4 [skip ci] (ce9e580)
- Set version to v1.0.3 [skip ci] (47ba003)
- Set version to v1.0.2 [skip ci] (f023fa9)
- Set version to v5.2.5 [skip ci] (ba8a256)
- Set version to v5.2.4 [skip ci] (1ff514f)
- Set version to v5.2.3 [skip ci] (58af978)
- Set version to v5.2.1 [skip ci] (ca4bf12)
- Set version to v5.2.0 [skip ci] (f7a325f)
- Set version to v5.1.30 [skip ci] (c79abab)
- Set version to v5.1.29 [skip ci] (934087b)
- Set version to v5.1.28 [skip ci] (cf86d84)
- Set version to v5.1.27 [skip ci] (d2aa042)
- Set version to v5.1.26 [skip ci] (94f0c3c)
- Set version to v5.1.25 [skip ci] (876a594)
- Set version to v5.1.24 [skip ci] (286458f)
- Set version to v5.1.23 [skip ci] (e0c08c5)
- Set version to v5.1.22 [skip ci] (1e8afe2)
- Set version to v5.1.21 [skip ci] (bc3f0ac)
- Set version to v5.1.20 [skip ci] (36c92ed)
- Set version to v5.1.19 [skip ci] (bb7e168)
- Set version to v5.1.18 [skip ci] (48e9967)
- Set version to v5.1.17 [skip ci] (2c230d4)
- Set version to v5.1.16 [skip ci] (d3c70b6)

### 🏗️ Chores & maintenance
- chore(release): pin compose images to :latest, document v6.0.0 (972d935)
- ci: build :openbao-beta images on every push to feature/openbao (c52f881)
- docs(changelog): add 'Action Required' upgrade notes for v6.0.0 (e4adc7c)
- docs(changelog): v1.3.2 [skip ci] (ae99cd8)
- docs(changelog): v1.3.1 [skip ci] (3bb7f40)
- docs(changelog): v1.3.0 [skip ci] (075b857)
- docs(changelog): v1.2.2 [skip ci] (07d3d66)
- docs(changelog): v1.2.1 [skip ci] (ab3f88d)
- docs(changelog): v1.2.0 [skip ci] (ce46082)
- docs(changelog): v1.1.5 [skip ci] (c1d6c68)
- docs(changelog): v1.1.4 [skip ci] (7c353f1)
- docs(changelog): v1.1.3 [skip ci] (0a1e819)
- docs(changelog): v1.1.2 [skip ci] (0034d21)
- docs(changelog): v1.1.1 [skip ci] (e92dd68)
- docs(changelog): v1.1.0 [skip ci] (05b9576)
- docs(changelog): v1.0.7 [skip ci] (39d7abe)
- docs(changelog): v1.0.6 [skip ci] (7641886)
- docs(changelog): v1.0.5 [skip ci] (8ee1e5a)
- docs(changelog): v1.0.4 [skip ci] (afb5e32)
- docs(changelog): v1.0.3 [skip ci] (5580d10)
- docs(changelog): v1.0.2 [skip ci] (f9cdf12)
- docs(changelog): v5.2.5 [skip ci] (44e0eb9)
- docs(changelog): v5.2.4 [skip ci] (1108a90)
- docs(changelog): v5.2.3 [skip ci] (6248692)
- docs(changelog): v5.2.1 [skip ci] (b2f735a)
- docs(changelog): v5.2.0 [skip ci] (2754b58)
- docs(changelog): v5.1.30 [skip ci] (5c9d9b1)
- docs(changelog): v5.1.29 [skip ci] (cfeeb4f)
- docs(changelog): v5.1.28 [skip ci] (15fca97)
- docs(changelog): v5.1.27 [skip ci] (2cc03c4)
- docs(changelog): v5.1.26 [skip ci] (ec788b1)
- docs(changelog): v5.1.25 [skip ci] (c1d73ac)
- docs(changelog): v5.1.24 [skip ci] (2e7dcb6)
- docs(changelog): v5.1.23 [skip ci] (1bd797d)
- docs(changelog): v5.1.22 [skip ci] (f158302)
- docs(changelog): v5.1.21 [skip ci] (686e3d2)
- docs(changelog): v5.1.20 [skip ci] (cf344d7)
- docs(changelog): v5.1.19 [skip ci] (92c5655)
- docs(changelog): v5.1.18 [skip ci] (d8bd3fa)
- docs(changelog): v5.1.17 [skip ci] (cf5edfe)
- docs(changelog): v5.1.16 [skip ci] (2683282)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.3.2...v2.1.3)

---



## v2.5.5 — 2026-05-03

### 🛠️ CI fix — drop GitLab CR base image mirror
- The mirror approach (copying upstream base images into
  `ghcr.certdax.com/certdax/certdax/{library,distroless}/*`)
  produced "Invalid tag: missing manifest digest" errors during
  release builds because GitLab Container Registry returned manifest
  responses without the expected digest field for OCI manifest
  lists copied via `docker buildx imagetools create`.
- Dockerfiles now pull directly from `docker.io/library` and
  `gcr.io/distroless` again. The release build job logs in to
  Docker Hub up-front using the existing `DOCKERHUB_USER` /
  `DOCKERHUB_TOKEN` CI variables so anonymous rate limits no longer
  apply. The weekly mirror schedule still exists but is now a
  belt-and-braces measure rather than a hard dependency.


## v2.5.4 — 2026-05-03

### 🛠️ CI fix — base image mirror path
- Mirrored base images are now pushed under
  `ghcr.certdax.com/certdax/certdax/library/*` and
  `ghcr.certdax.com/certdax/certdax/distroless/*`. The GitLab
  Container Registry only accepts pushes to paths that resolve to a
  real GitLab project, so the previous top-level `library/` and
  `distroless/` paths returned `insufficient_scope`. `BASE_REGISTRY`
  / `DISTROLESS_REGISTRY` defaults in all four Dockerfiles
  (backend, frontend, agent, kubernetes-operator) updated to match.


## v2.5.3 — 2026-05-02

### 🚀 High-availability hardening (Helm chart)
- **Backend PodDisruptionBudget.** `pdb-backend.yaml` keeps voluntary
  disruptions (node drains, autoscaler evictions) from taking down
  more than one backend replica at a time.
- **OpenBao auto-unseal sidecar.** New busybox sidecar in the
  `certdax-openbao` StatefulSet replays the unseal key from the
  `certdax-openbao-keys` Secret every 10s, so the pod recovers on
  its own from any restart without manual `bao operator unseal`.
- **`wait-for-vault` init container hardened.** Now polls
  `/v1/sys/seal-status` for `initialized=true && sealed=false`
  instead of just probing the TCP port, so backend pods no longer
  crash-loop when Vault is reachable-but-sealed (e.g. just after a
  restore or reconcile).
- **OpenBao PDB** added so single-replica file-storage deployments
  can never be evicted out from under the auto-unseal sidecar.

### 🐛 Fixes
- **Audit-log preview / export no longer 502s on large logs.** Three
  independent issues compounded into a generic
  `Could not generate audit log preview` in the UI:
  1. Frontend axios had a 10s global timeout — PDF generation for
     a few thousand rows easily exceeds that, so the browser aborted
     with `NS_BINDING_ABORTED` before any backend response. The
     audit-log export, monthly-report download and report preview
     now use a 300s per-call timeout.
  2. Backend memory limit (`512Mi`) was too tight for reportlab to
     render larger PDFs, so the worker was OOM-killed (exit 137)
     mid-stream and nginx returned 502
     (`upstream prematurely closed connection`). Default backend
     limits raised to `1Gi` memory / `1000m` CPU (request: `256Mi`).
  3. The `kubernetes` auth method in OpenBao was configured with
     the bootstrap Job's own short-lived projected ServiceAccount
     token as `token_reviewer_jwt`. After ~1h that token expired,
     OpenBao could no longer call TokenReview, every backend login
     started returning `403 permission denied`, and pods crashed at
     startup. The bootstrap now configures kubernetes auth without
     a `token_reviewer_jwt`, letting OpenBao use its own continuously
     rotated pod ServiceAccount token via `disable_local_ca_jwt=false`.


## v2.5.2 — 2026-05-02

### ✨ Features
- **Optional PROXY-protocol listener on port 8444 (off by default).**
  Frontend nginx can now expose a second HTTPS listener that speaks
  the HAProxy PROXY protocol (v1/v2) so the real client IP survives
  an upstream stream proxy doing TLS pass-through. Without it, hosts
  reaching CertDax via an upstream nginx (or via WireGuard / VPN /
  NAT) all show up with the upstream's IP. Direct TLS clients keep
  using `8443` unchanged. Wire your upstream as:
  `stream { server { listen 443; proxy_pass certdax:8444; proxy_protocol on; } }`.
  Configurable via two new env vars rendered into a snippet by
  `frontend/entrypoint.sh`:
  - `STREAM_PROXY_ENABLED` — opens the 8444 listener when `true`.
  - `STREAM_PROXY_TRUSTED_IPS` — comma- / whitespace-separated list of
    IPs / CIDRs allowed to send PROXY headers (one
    `set_real_ip_from` line per entry; without entries the rewrite is
    silently ignored).
- **`bootstrap.sh` / `bootstrap.ps1` interview extended** to ask
  about the upstream stream proxy and prompt for the trusted source
  IP(s) so neither needs to be hand-edited in `.env` afterwards.

### 🏗️ Build / CI
- **Mirror upstream base images.** All Dockerfiles now pull base images
  from `ghcr.certdax.com/library` (and `ghcr.certdax.com/distroless`
  for the operator) by default, decoupling the release pipeline from
  Docker Hub's anonymous pull rate limit which broke the v2.5.1
  release build. Override at build time with
  `--build-arg BASE_REGISTRY=docker.io/library`.
- **`mirror-base-images` CI job.** New scheduled job
  (`MIRROR_BASE_IMAGES=true`, runs in the existing `update-deps`
  stage alongside `update-go-dependencies`) that copies the upstream
  multi-arch manifest lists into ghcr.certdax.com using
  `docker buildx imagetools create`. Schedule it weekly together
  with the Go-deps refresh.


## v2.5.1 — 2026-05-02

### � Fixes
- **Linux agent: cleaner logs during transient backend blips.** When
  the backend is briefly unreachable (502/503/504 from the nginx
  edge), the Linux agent now treats the failure the same as a
  transport-layer error: a single `Network connectivity lost`
  warning, then silence until recovery, ending with
  `Network connectivity restored (was offline for ...)`. Previously
  every poll/heartbeat would log a separate `[WARN] ... returned
  status 502` line, matching the noisier pre-Windows behaviour.

### �🔒 Security hardening
- **nginx server tokens off.** The HTTP `Server` header no longer leaks
  the nginx version (`nginx/1.29.x` &rarr; `nginx`).
- **Stronger response headers.** Added `Content-Security-Policy`,
  `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy`, and
  tightened `Strict-Transport-Security` (now 2 years + `preload`),
  `X-Frame-Options: DENY` and `Referrer-Policy: no-referrer`.
- **OpenBao introspection paths blocked at the edge.** Requests to
  `/openbao/v1/sys/*` (except `sys/wrapping/unwrap`),
  `/openbao/v1/identity/*`, and unscoped `/openbao/v1/auth/token/*`
  now return 404 from nginx so external callers can no longer learn
  OpenBao's version, cluster ID, seal status, mount layout or
  policies. Agents and operators continue to use AppRole login,
  wrap-token unwrap, transit and pki_internal as before.
- **`/health` slimmed down.** The public liveness endpoint now returns
  only `{"status":"ok"}`; vault address, auth method and token TTL are
  no longer leaked to unauthenticated callers.


## v2.5.0 — 2026-05-02

### ✨ Features
- **Group assignment in Ansible bootstrap.** The Linux + Windows
  bootstrap installers now accept `CERTDAX_GROUPS` (or `--groups` /
  `-Groups`) &mdash; a comma-separated list of agent-group names to
  attach the new agent to. Missing groups are auto-created. Pairs
  naturally with Ansible's `group_names` magic variable so your
  inventory layout (`webservers`, `haproxy`, `prod`, &hellip;)
  propagates straight into CertDax without any UI clicks.


## v2.4.1 — 2026-05-02

### ✨ Features
- **Ansible uninstaller scripts.** Companion scripts to the v2.4.0
  bootstrap installers: `agent/ansible/uninstall.sh` and
  `agent/ansible/uninstall.ps1` stop and remove the service, delete
  the binary, config and state directories, and &mdash; if
  `CERTDAX_URL` + `CERTDAX_API_KEY` are provided &mdash; also delete
  the matching agent record from the CertDax dashboard so the host
  is fully cleaned up server-side as well as locally. Served publicly
  at `GET /api/agents/install/ansible-uninstall.{sh,ps1}`. Supports
  `--keep-remote` (local cleanup only) and `--keep-local` (only
  delete the dashboard record).


## v2.4.0 — 2026-05-02

### ✨ Features
- **Detailed Windows OS detection.** The agent now reports the full
  Windows release in its heartbeat, e.g. `Windows 11 Pro 24H2 (Build
  26100)` or `Windows Server 2022 Datacenter (Build 20348)`, instead
  of the bare string `Windows`. Linux already reported the
  `PRETTY_NAME` from `/etc/os-release` (e.g. `Ubuntu 24.04.1 LTS`).
  The Windows variant is implemented in `agent/osinfo_windows.go` via
  `HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion` and corrects
  the `Windows 10`-vs-`Windows 11` ProductName quirk using the build
  number.
- **Ansible / unattended bootstrap installers.** Two scripts under
  `agent/ansible/` (`install.sh` and `install.ps1`) wrap the existing
  install flow with API-key authentication. They auto-detect the
  hostname (e.g. `dietpi.local` -> agent name `dietpi`,
  `WIN-FOO.corp.local` -> `WIN-FOO`), call `POST /api/agents` to
  create the agent record, then download and execute the per-agent
  install script. The backend now serves them publicly at
  `GET /api/agents/install/ansible.sh` and
  `GET /api/agents/install/ansible.ps1` so Ansible playbooks can
  `curl | sh` / `iwr | iex` without vendoring. See
  [`agent/ansible/README.md`](agent/ansible/README.md) for ready-to-use
  Ansible playbook snippets.


## v2.3.0 — 2026-05-02

### ✨ Features
- **K8s operator: CA trust-anchor distribution.** The Kubernetes
  operator now mirrors the agent `ca-cert` behaviour from v2.2.0. When
  a CertDaxCertificate references a self-signed CA, the operator
  materialises an `Opaque` secret with a single `ca.crt` entry instead
  of a `kubernetes.io/tls` secret. This lets you mount your internal
  CA into pods (e.g. via `volumeMounts` -> `/etc/ssl/certs/`) without
  ever exposing the CA private key to the cluster.

### 🔒 Security
- Backend `GET /k8s/certificate/selfsigned/{id}` now strips
  `private_key_pem` from the response when the certificate is a CA
  (defense in depth, regardless of how the operator was configured).
- The operator transparently handles a Secret type switch (TLS ↔
  Opaque) by deleting and recreating the secret, since Kubernetes
  forbids changing a Secret's type in place.


## v2.2.0 — 2026-05-02

### ✨ Features
- **`ca-cert` deploy format — distribute trust anchors safely.** A new
  deploy format writes only the public CA certificate (`<name>-ca.crt`)
  to the agent host, never the private key. Use it to push your
  internal Root CA / intermediate CA to agent hosts so OS / browsers /
  services trust it. CAs may now be assigned to agents and agent
  groups again, but only with this format — the backend rejects any
  other format for `is_ca=true` certificates and the UI auto-locks the
  format dropdown when a CA is selected. (Defense in depth: the
  `agent/cert/{deployment_id}` endpoint also strips the private key
  whenever the cert is a CA, regardless of format.)

### 🔄 Reverted
- The blanket CA-assignment block from v2.1.9 has been replaced by the
  format guard above. The original goal — never write a CA private key
  to a host — is now enforced at three layers (request validation,
  response payload, and on-disk file set) instead of by refusing the
  whole assignment.


## v2.1.9 — 2026-05-02

### 🔒 Security
- **Refuse to deploy CA certificates to agents.** Both the agent and
  agent-group assignment endpoints now reject self-signed certificates
  with `is_ca=true`. Previously the UI listed CAs as selectable deploy
  targets, which would have written the CA private key (the trust
  anchor for code-signing the Windows agent binary and — when used as
  the internal CA — the mTLS chain) to the agent host filesystem. The
  frontend assignment dropdown now also filters out CAs.


## v2.1.8 — 2026-05-02

### 🐛 Fixes
- **Windows installer: use `certutil` for CA cert install.** On hosts
  with Microsoft Defender Tamper Protection enabled, the
  `Import-Certificate` PowerShell cmdlet fails with `Access is denied`
  even from an elevated session, because the PKI module's writes into
  `Cert:\LocalMachine\Root` are blocked. `certutil.exe -addstore -f Root`
  uses a different CryptoAPI code path that Tamper Protection allows,
  and is what the NSIS installer already uses. The PowerShell installer
  now tries `certutil` first and falls back to `Import-Certificate`,
  with a clear error message pointing at Tamper Protection / ASR / GPO
  if both fail.


## v2.1.7 — 2026-05-02

### 🐛 Fixes
- **Linux uninstaller now removes agent state directory.** The
  uninstaller previously left `/var/lib/certdax/` in place, which
  contains the cached mTLS client cert, key and Vault token. After a
  reinstall the agent would reuse the old cert (with the previous
  agent's CN), causing every request to be rejected with HTTP 401.
  `rm -rf /var/lib/certdax` is now part of the self-uninstall script.
- **Windows installer: runtime Administrator check.** The
  `#Requires -RunAsAdministrator` directive is silently ignored when the
  script is piped through `iwr | iex`, so users running a non-elevated
  PowerShell session got an opaque `Access is denied` error from
  `Import-Certificate`. The installer now performs an explicit
  `WindowsPrincipal` check at startup and aborts with a clear message
  asking the user to re-run from an elevated PowerShell.


## v2.1.6 — 2026-05-02

### 🐛 Fixes
- **Install script: CA cert used for binary download.** The agent binary
  is served over the mTLS endpoint which uses the internal CertDax CA.
  `curl` failed to verify the certificate, causing the binary download to
  fail silently and the service to crash with `status=203/EXEC`. The
  install script now writes the CA chain to a temp file and passes it to
  `curl --cacert` for the binary download.
- **Install script: exit on failed binary download.** Previously the
  script continued (writing config + systemd unit) even if no binary
  was downloaded. Now it exits with an error unless an existing binary
  is already present at the install path.


## v2.1.5 — 2026-05-02

### 🐛 Fixes
- **Install script uses correct mTLS port.** `AGENT_BACKEND_URL` (which
  includes the mTLS port, e.g. `:10443`) now takes priority over the
  dashboard's API Base URL (which is the frontend URL without port).
  Previously the DB value won, causing install scripts to generate an
  agent config pointing at port 443 instead of 10443.
- **Makefile `clean` target** added: `make clean` runs
  `docker compose down -v` to wipe volumes for a truly clean reinstall.


## v2.1.4 — 2026-05-02

### 🐛 Fixes
- **Bootstrap credential permissions.** The OpenBao bootstrap container
  wrote `role_id` / `secret_id` files as `0o400 root:root`, which the
  non-root backend then could not read — startup failed with
  `"VAULT_ROLE_ID is empty and no role_id file found"`. Files are now
  written `0o444` so the backend can read them via its read-only mount.
- **PKI "frontend" role allowed_domains.** Setting `FRONTEND_HOSTNAME`
  to a custom value (e.g. a public FQDN) caused the frontend container's
  cert-issue request to fail with HTTP 400 ("common name not allowed by
  this role"). The bootstrap now reads `FRONTEND_HOSTNAME` and
  `FRONTEND_ALT_NAMES` and merges them into the role's allowed_domains.

### ✨ Improvements
- **Default external mTLS port is now 10443** (was 8443). Port 8443 is
  commonly used by other Docker stacks (mailcow's nginx-mailcow binds
  `127.0.0.1:8443` for SOGo / SnappyMail). The container internal
  listener stays on 8443; only the host-side port mapping and external
  URLs change. Override with `FRONTEND_HTTPS_PORT` in `.env`.
- **Reverse-proxy mode (`BEHIND_REVERSE_PROXY=true`)** for ACME-friendly
  TLS termination. The frontend container serves the dashboard over
  plain HTTP on `:8081` so a public-CA reverse proxy (nginx, Apache,
  HAProxy, Traefik) can terminate TLS with Let's Encrypt. Agent /
  Kubernetes-operator mTLS endpoints stay on the mTLS listener with the
  internal CertDax CA — they cannot be terminated by a public-CA proxy.
- **Interactive bootstrap.sh / bootstrap.ps1** asks once whether the
  install will sit behind a reverse proxy and pre-fills `.env`
  accordingly (`FRONTEND_HOSTNAME`, `BEHIND_REVERSE_PROXY`,
  `AGENT_BACKEND_URL`, `INSTALL_BOOTSTRAP_URL`).
- **`PUBLIC_HTTPS_PORT` env var** parametrises the HTTP→HTTPS redirect
  target so reverse-proxy users land on the correct external port.
- Documentation: new "Remote reverse proxy (WireGuard / VPN)" and
  "Recipe: stream a TCP port through nginx" sections covering the
  `stream {}` module, dual-stack IPv4/IPv6 listening, SNI routing, and
  PROXY protocol.


## v2.1.3 — 2026-05-01

### ⚠️ Action Required (upgrade from 5.x)

1. **Provision OpenBao before backend rollout.** With `openbao.enabled=true`
   (default) the chart bootstraps a single-node OpenBao + post-install Jobs
   automatically. With an external Vault, set `openbao.enabled=false`,
   `openbao.externalAddr`, and run `python -m app.bootstrap.vault` once
   against your cluster.
2. **Re-enrol every existing agent.** Bearer-token auth is gone — on
   first contact after upgrade, agents will be rejected by nginx (no
   client cert) and disappear from the dashboard until re-enrolled. Open
   each agent in the UI → *Re-enrol* → run the new install bundle on the
   host. The old `/agents/{id}/regenerate-token` endpoint has been
   removed; use `/agents/{id}/re-enroll` + `/agents/{id}/install-token`.
3. **Front the agent ingress with mTLS-terminating nginx.** See
   `docs/nginx-agent-mtls.example.conf` — public 443 (UI/API) stays as-is,
   a separate 8443 listener terminates mTLS and forwards
   `X-SSL-Client-Verify` + `X-SSL-Client-S-DN`. The frontend nginx
   stanza now strips those headers from the public path.
4. **Database migration runs automatically** on first backend start:
   adds `vault_role_name` + `cert_serial` to `deployment_targets`, drops
   `agent_token_hash`. Take a DB backup first if you're paranoid.
5. **Old encryption keys (Fernet) are no longer used.** You can remove
   `CERTDAX_ENCRYPTION_KEY` from your env after the migration succeeds —
   all secret material is now in Vault.

### 💥 Breaking
- **OpenBao integration**: every long-lived secret (customer cert keys, app
  secrets, agent enrolment, mTLS PKI, install-token signing) now lives in
  OpenBao/Vault. Single-binary CertDax with Fernet-encrypted DB columns is
  gone. New deployments require Vault to be reachable; the bundled Helm chart
  ships an in-cluster OpenBao by default.
- Agent identity is now mTLS only — the legacy `Authorization: Bearer …`
  agent-token path has been removed. Old agents must be re-enrolled.
- `deployment_targets.agent_token_hash` column dropped (auto-migrated).

### ✨ Features
- Phase 2: app secrets (OIDC, SMTP, providers, ACME, TOTP) moved to KV v2
- Phase 3: customer cert private keys + EAB credentials wrapped via Transit
- Phase 4a/4b: per-agent AppRole + wrapped secret_id enrolment
- Phase 4c: Go agent rewrite — unwraps secret_id, AppRole login,
  PKI-issued mTLS cert with 50%-lifetime renewLoop, hot-reloading TLS client
- Phase 4d: nginx mTLS proxy contract (`X-SSL-Client-*`), header stripping
- Phase 4e: install tokens are now Ed25519 JWTs signed by Vault Transit
- Phase 5: Helm chart with bundled OpenBao StatefulSet, post-install init Job
  (operator init + unseal loop, persists keys to a K8s Secret), Kubernetes
  auth method, bootstrap Job runs `app.bootstrap.vault`
- Phase 5c: Helm chart now supports `storage.type=raft` with multi-replica
  HA — init Job bootstraps pod-0 as raft leader and joins followers
  automatically
- Phase 6: K8s operator now enrols against OpenBao at startup (AppRole +
  wrap_token), receives an mTLS client cert from `pki_internal/issue/operator`,
  and posts heartbeats over mTLS. The dashboard emits a Vault-aware Helm
  install snippet; bundle is one-shot.
- OpenBao reverse-proxy at `/openbao/` on the public TLS port — single
  inbound endpoint for remote agents and operators in disconnected clusters.
  Backend derives `vault_addr` from the dashboard's URL, so no hardcoded
  hostnames in the install bundle.
- Schema: added `vault_role_name` + `cert_serial` to `deployment_targets`
  and `k8s_operators`

---


## v1.3.2 — 2026-05-01

### 🔧 Other changes
- Audit OIDC logins and fix Clear Filters stale state on Audit log page (0250232)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.3.1...v1.3.2)

---


## v1.3.1 — 2026-04-30

### 🔧 Other changes
- Data-driven Month/Year dropdowns on Audit log and Reports pages (13d53ee)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.3.0...v1.3.1)

---


## v1.3.0 — 2026-04-30

### ✨ Features
- feat(reports): split audit log into its own PDF export and embed previews (e017a60)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.2.2...v1.3.0)

---


## v1.2.2 — 2026-04-30

### 🐛 Fixes
- fix(ui): colorize audit log filter buttons (b403352)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.2.1...v1.2.2)

---


## v1.2.1 — 2026-04-28

### 🐛 Fixes
- fix(ui): polish audit log filters with monthly range and styled clear (38ef27f)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.2.0...v1.2.1)

---


## v1.2.0 — 2026-04-28

### ✨ Features
- feat(ui): add date and user filters to audit log (d961c09)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.1.5...v1.2.0)

---


## v1.1.5 — 2026-04-28

### 🐛 Fixes
- fix(ui): humanize and timezone-correct audit log table (4473f27)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.1.4...v1.1.5)

---


## v1.1.4 — 2026-04-28

### 🐛 Fixes
- fix(reports): include failed deployments without deployed_at (a72a3c8)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.1.3...v1.1.4)

---


## v1.1.3 — 2026-04-28

### 🐛 Fixes
- fix(reports): humanize resource column in PDF audit log (323ebc3)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.1.2...v1.1.3)

---


## v1.1.2 — 2026-04-28

### 🐛 Fixes
- fix(reports): use 12h clock in PDF for zones that conventionally use it (e4c36bd)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.1.1...v1.1.2)

---


## v1.1.1 — 2026-04-28

### 🐛 Fixes
- fix: PDF page-flow + timezone picker single-result selection (6fb5ff0)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.1.0...v1.1.1)

---


## v1.1.0 — 2026-04-28

### ✨ Features
- feat(reports): include self-signed certs and redesign monthly PDF (538f8f7)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.0.7...v1.1.0)

---


## v1.0.7 — 2026-04-28

### 🐛 Fixes
- fix(reports): drop redundant per-row timezone label (23bd3d5)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.0.6...v1.0.7)

---


## v1.0.6 — 2026-04-28

### 🐛 Fixes
- fix(reports): show deployment common name and use admin timezone (4a37963)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.0.5...v1.0.6)

---


## v1.0.5 — 2026-04-28

### ✨ Features
- feat: monthly PDF reports and audit log (a7c1902)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.0.4...v1.0.5)

---


## v1.0.4 — 2026-04-28

### 🐛 Fixes
- fix(profile): sync in-app notifications toggle with browser permission and certdax-notif-prompt-choice (4c66591)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.0.3...v1.0.4)

---


## v1.0.3 — 2026-04-28

### ✨ Features
- feat(profile): collapsible notification preferences and proper grid alignment (8bf9e1f)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v1.0.2...v1.0.3)

---


## v1.0.2 — 2026-04-28

### ✨ Features
- feat(profile): per-user notification preferences and equal-height columns (80b77b7)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.5...v1.0.2)

---


## v5.2.5 — 2026-04-28

### ✨ Features
- feat(profile): place password change card in right column next to TOTP (3a21f51)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.4...v5.2.5)

---


## v5.2.4 — 2026-04-28

### ✨ Features
- feat(profile): two-column layout on wide screens, single column on mobile (53f1a1a)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.3...v5.2.4)

---


## v5.2.3 — 2026-04-28

### 🐛 Fixes
- fix(profile): remove duplicate orphaned JSX block causing TS1381 build failure (388c74d)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.2...v5.2.3)

---


## v5.2.1 — 2026-04-28

### ✨ Features
- feat(auth): self-service TOTP enrolment from user profile (91e41a2)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.2.0...v5.2.1)

---


## v5.2.0 — 2026-04-28

### ✨ Features
- feat(auth): require TOTP/2FA enrolment with admin policy and reset (b639d30)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.30...v5.2.0)

---


## v5.1.30 — 2026-04-27

### 🐛 Fixes
- fix(agent): also remove certificates from Windows certificate store on uninstall (5798804)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.29...v5.1.30)

---


## v5.1.29 — 2026-04-27

### ✨ Features
- feat(agent,backend,frontend): opt-in deletion of deployed certificate files on uninstall (8915679)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.28...v5.1.29)

---


## v5.1.28 — 2026-04-27

### ✨ Features
- feat(agent): clean up deployed certificate files on self-uninstall (0934bb5)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.27...v5.1.28)

---


## v5.1.27 — 2026-04-27

### 🐛 Fixes
- fix(agent/linux): delay self-uninstaller and capture systemd-run errors (28f462f)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.26...v5.1.27)

---


## v5.1.26 — 2026-04-27

### 🐛 Fixes
- fix(agent/linux): write uninstall script outside PrivateTmp namespace (c7a86eb)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.25...v5.1.26)

---


## v5.1.25 — 2026-04-27

### 🐛 Fixes
- fix(backend): explicitly purge agent child rows on delete/uninstall ack (6fce4ee)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.24...v5.1.25)

---


## v5.1.24 — 2026-04-27

### 🐛 Fixes
- fix(backend): cascade delete certificate deployments when agent removed (1f588cf)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.23...v5.1.24)

---


## v5.1.23 — 2026-04-27

### 🐛 Fixes
- fix(agent,backend): make graceful uninstall robust against transient failures (7cc8518)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.22...v5.1.23)

---


## v5.1.22 — 2026-04-27

### 🐛 Fixes
- fix(frontend/agents): surface pending uninstall state and stay on detail page after graceful delete (b989764)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.21...v5.1.22)

---


## v5.1.21 — 2026-04-27

### 🐛 Fixes
- fix(frontend): K8s operator detail mobile portrait layout (b2f4233)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.20...v5.1.21)

---


## v5.1.20 — 2026-04-27

### ✨ Features
- feat(frontend): replace agent delete confirms with proper modal (53623d9)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.19...v5.1.20)

---


## v5.1.19 — 2026-04-27

### ✨ Features
- feat(frontend): safer agent/operator delete flow (cafa59e)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.18...v5.1.19)

---


## v5.1.18 — 2026-04-27

### 🐛 Fixes
- fix(agent/windows): use locale-independent XML for uninstall scheduled task (d42f589)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.17...v5.1.18)

---


## v5.1.17 — 2026-04-25

### 🐛 Fixes
- fix(notifications): apply admin timezone to deployment email timestamps (01ad752)

### 🔧 Other changes
- Set version to v5.1.15 [skip ci] (201664c)
- Set version to v5.1.14 [skip ci] (0f50f9b)
- Set version to v5.1.13 [skip ci] (80c3da0)
- Set version to v5.1.12 [skip ci] (47e5f55)

### 🏗️ Chores & maintenance
- docs(changelog): v5.1.15 [skip ci] (cf3dc29)
- docs(changelog): v5.1.14 [skip ci] (a11e8a2)
- docs(changelog): v5.1.13 [skip ci] (d8ab128)
- docs(changelog): v5.1.12 [skip ci] (f5b0414)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.16...v5.1.17)

---


## v5.1.16 — 2026-04-25

### 🐛 Fixes
- fix(notifications): emit k8s deployment success on first ready observation (1909b63)

### 🏗️ Chores & maintenance
- chore(helm): bump certdax-operator to 0.4.0 and certdax to 0.2.8 (e63bb6a)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.15...v5.1.16)


---


## v5.1.15 — 2026-04-25

### ✨ Features
- feat(notifications): per-template recipient routing & deployment emails (d9b67bc)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.14...v5.1.15)

---


## v5.1.14 — 2026-04-25

### 🐛 Fixes
- fix(frontend): auto-refresh app version after backend upgrade (7f20cae)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.12...v5.1.14)

---


## v5.1.13 — 2026-04-25

### 🐛 Fixes
- fix(frontend): auto-refresh app version after backend upgrade (7f20cae)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.12...v5.1.13)

---


## v5.1.12 — 2026-04-25

### 🐛 Fixes
- fix(agent/windows): run uninstaller via Scheduled Task to escape service Job (000277f)

### 🔧 Other changes
- chart version bump kubernetes operator (9393848)
- Set version to v5.1.11 [skip ci] (1180dd1)
- Set version to v5.1.10 [skip ci] (5759249)
- Set version to v5.1.9 [skip ci] (b0c4c4d)
- Set version to v5.1.8 [skip ci] (8fbcbf9)
- Set version to v5.1.6 [skip ci] (7ab472c)
- Set version to v5.1.5 [skip ci] (8aed52c)
- Set version to v5.1.4 [skip ci] (7b7f3d7)
- Set version to v5.1.3 [skip ci] (779cd51)
- Set version to v4.1.3 [skip ci] (0ec34b6)
- Set version to v3.1.3 [skip ci] (39c91ed)
- Set version to v2.0.1 [skip ci] (088d5e3)
- Set version to v1.1.12 [skip ci] (66c4877)
- Set version to v1.1.11 [skip ci] (11cbac9)

### 🏗️ Chores & maintenance
- docs(changelog): v5.1.11 [skip ci] (06a172a)
- docs(changelog): v5.1.10 [skip ci] (4926572)
- docs(changelog): v5.1.9 [skip ci] (85d24b8)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.11...v5.1.12)

---


## v5.1.11 — 2026-04-24

### ✨ Features
- feat(ci): sync tagged commit into default branch before build (6638354)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.10...v5.1.11)

---


## v5.1.10 — 2026-04-24

### 🐛 Fixes
- fix(agent/windows): detach uninstaller from service job object (b8f91f2)

### 🔧 Other changes
- update (c65794c)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.9...v5.1.10)

---


## v5.1.9 — 2026-04-24

### 🐛 Fixes
- fix(ci): support shell executor in create-release (apk/apt/yum fallback) (5dc2568)

---
[Full changelog](https://gitlab.certdax.com/certdax/certdax/-/compare/v5.1.8...v5.1.9)

---


All notable changes to CertDax are documented here.

---

## 2026-04-21

### Agent — Self-Update improvements
- **Fixed infinite update loop** — the agent now passes its running version in the update check request instead of relying on the potentially stale value stored in the database. This prevents a restart cycle where the agent would see itself as outdated immediately after updating.
- **Fixed Windows file lock error** — the new binary is now downloaded to the system temp directory before the service is stopped. A detached PowerShell script stops the service, replaces the binary, and restarts the service, avoiding the file lock held by the running process.

### Backend — Version & Operator notifications
- **New CertDax version email** — the scheduler checks for a new release once every 24 hours. When a newer version is found, all admin users receive a one-time email notification. Uses the distributed lock so only one backend instance sends the email in a scaled deployment.
- **Kubernetes Operator outdated email** — the scheduler now checks all registered operators daily. If an operator is running a major version behind the current CertDax release, the group members receive a reminder email. The reminder is sent once per outdated major version and clears automatically when the operator is updated.

### Email template editor
- **New templates** — `operator_outdated` and `new_version_available` are now available in the template editor and can be fully customized.
- **Fixed preview rendering** — variables used inside HTML attributes (e.g. `href="{{reset_url}}"`) were incorrectly wrapped in a `<span>` element, causing the button style to leak as visible text. The preview renderer now substitutes attribute-context variables with plain text first.
- **Variable tooltips** — hovering over an available variable chip in the editor now shows a tooltip describing what the variable contains and when it is populated.
