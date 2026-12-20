#!/usr/bin/env bash
# Verify that the CertDax container images carry a valid cosign signature
# for certdax.com/cosign.pub before they are started. Run standalone or via
# `make verify` / `make upgrade` (which blocks `up -d` on failure).
#
# Usage: ./verify-images.sh [TAG]   (TAG defaults to "latest")
#    or: curl -fsSL https://certdax.com/verify.sh | bash -s -- [TAG]
# Override the key or image list with COSIGN_KEY / CERTDAX_IMAGES if needed.
#
# Tools: cosign and crane are used directly when installed on this machine.
# A tool that is missing runs as a disposable container instead, via Docker
# or, if Docker is not available, Podman. Force a choice with
# CERTDAX_VERIFY_RUNTIME=local|docker|podman.
set -euo pipefail

COSIGN_KEY="${COSIGN_KEY:-https://certdax.com/cosign.pub}"
COSIGN_IMAGE="${COSIGN_IMAGE:-ghcr.io/sigstore/cosign/cosign:v2.4.1}"
CRANE_IMAGE="${CRANE_IMAGE:-gcr.io/go-containerregistry/crane:debug}"
RUNTIME_PREF="${CERTDAX_VERIFY_RUNTIME:-auto}"

# Space-separated override via CERTDAX_IMAGES, else the default four.
if [ -n "${CERTDAX_IMAGES:-}" ]; then
  read -r -a IMAGES <<< "$CERTDAX_IMAGES"
else
  IMAGES=(
    "ghcr.certdax.com/certdax/certdax/backend"
    "ghcr.certdax.com/certdax/certdax/frontend"
    "ghcr.certdax.com/certdax/certdax/operator"
    "ghcr.certdax.com/certdax/certdax/acme-server"
  )
fi
TAG="${1:-latest}"

have() { command -v "$1" >/dev/null 2>&1; }

# Pick a container runtime whose engine is actually reachable. Sets RUNTIME
# (docker|podman) or leaves it empty; RUNTIME_ERR keeps the reason for the
# error message if nothing usable is found.
RUNTIME=""
RUNTIME_ERR=""
pick_runtime() {
  local rt err
  for rt in docker podman; do
    case "$RUNTIME_PREF" in auto|"$rt") ;; *) continue ;; esac
    have "$rt" || continue
    if err="$("$rt" version --format '{{.Server.Version}}' 2>&1 >/dev/null)"; then
      RUNTIME="$rt"
      return 0
    fi
    RUNTIME_ERR="${RUNTIME_ERR}${rt}: $(printf '%s\n' "$err" | tail -n 3)"$'\n'
  done
  return 1
}

# Per tool: local binary when present (and allowed), else a container.
COSIGN_CMD=()
CRANE_CMD=()
NEED_RUNTIME=0
if [ "$RUNTIME_PREF" != "docker" ] && [ "$RUNTIME_PREF" != "podman" ] && have cosign; then
  COSIGN_CMD=(cosign)
else
  NEED_RUNTIME=1
fi
if [ "$RUNTIME_PREF" != "docker" ] && [ "$RUNTIME_PREF" != "podman" ] && have crane; then
  CRANE_CMD=(crane)
else
  NEED_RUNTIME=1
fi

if [ "$NEED_RUNTIME" = 1 ]; then
  if [ "$RUNTIME_PREF" = "local" ] || ! pick_runtime; then
    echo "ERROR: cannot run cosign and crane." >&2
    echo "       This script needs either:" >&2
    echo "         - cosign and crane installed locally:" >&2
    echo "             https://docs.sigstore.dev/cosign/system_config/installation/" >&2
    echo "             https://github.com/google/go-containerregistry/tree/main/cmd/crane" >&2
    echo "         - or Docker (or Podman) to run them as containers:" >&2
    echo "             https://docs.docker.com/engine/install/" >&2
    have cosign || echo "       cosign: not found" >&2
    have crane || echo "       crane:  not found" >&2
    if [ "$RUNTIME_PREF" != "local" ]; then
      if ! have docker && ! have podman; then
        echo "       docker/podman: not found" >&2
      elif printf '%s' "$RUNTIME_ERR" | grep -qi 'permission denied'; then
        echo "       Docker is installed, but access to its socket was denied: run with sudo," >&2
        echo "       or add your user to the docker group (sudo usermod -aG docker \"\$USER\")" >&2
        echo "       and log in again." >&2
      else
        echo "       Docker/Podman is installed, but its engine is not reachable." >&2
        echo "       Is it running? Try: sudo systemctl start docker" >&2
      fi
      [ -n "$RUNTIME_ERR" ] && printf '%s' "$RUNTIME_ERR" | sed 's/^/         /' >&2
    fi
    exit 2
  fi
  [ ${#COSIGN_CMD[@]} -eq 0 ] && COSIGN_CMD=("$RUNTIME" run --rm "$COSIGN_IMAGE")
  [ ${#CRANE_CMD[@]} -eq 0 ] && CRANE_CMD=("$RUNTIME" run --rm "$CRANE_IMAGE")
fi

# Resolve the tag to an immutable digest with crane, so the signature is
# verified against the exact image that will run.
get_digest() {
  "${CRANE_CMD[@]}" digest "$1"
}

# Verify the signature with cosign. Retries a few times so a transient
# registry/network hiccup is not reported as a bad signature; the last
# cosign error is kept in VERIFY_ERR for the failure message.
VERIFY_ERR=""
verify_sig() {
  local out attempt
  VERIFY_ERR=""
  for attempt in 1 2 3; do
    if out="$("${COSIGN_CMD[@]}" verify --key "$COSIGN_KEY" "$1" 2>&1)"; then
      return 0
    fi
    VERIFY_ERR="$out"
    sleep 2
  done
  return 1
}

FAIL=0
OK_COUNT=0
FAIL_COUNT=0

echo "Verifying CertDax images (tag: ${TAG})"
echo "Using: cosign via ${COSIGN_CMD[0]}, crane via ${CRANE_CMD[0]}"

for image in "${IMAGES[@]}"; do
  tag_ref="${image}:${TAG}"
  if ! digest="$(get_digest "$tag_ref" 2>/dev/null)"; then
    echo "FAIL  ${tag_ref} (digest lookup failed)"
    FAIL=1
    FAIL_COUNT=$((FAIL_COUNT + 1))
    continue
  fi

  ref="${image}@${digest}"
  if verify_sig "$ref"; then
    echo "OK    ${ref}"
    OK_COUNT=$((OK_COUNT + 1))
  else
    echo "FAIL  ${ref} (verification against ${COSIGN_KEY} failed)"
    printf '%s\n' "$VERIFY_ERR" | tail -n 5 | sed 's/^/        /'
    FAIL=1
    FAIL_COUNT=$((FAIL_COUNT + 1))
  fi
done

echo
echo "Summary: ${OK_COUNT} OK, ${FAIL_COUNT} FAIL"

exit "$FAIL"
