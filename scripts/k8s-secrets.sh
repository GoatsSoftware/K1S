#!/usr/bin/env bash
# Creates the Secrets the cluster needs. Nothing sensitive is stored in the repository.
#   ./scripts/k8s-secrets.sh            # postgres credentials + self-signed TLS for goat.local
# Existing secrets are left untouched.
set -euo pipefail

NS="${NAMESPACE:-goatgambling}"
HOST="${TLS_HOST:-goat.local}"

command -v kubectl >/dev/null || { echo "kubectl is required" >&2; exit 1; }
command -v openssl >/dev/null || { echo "openssl is required" >&2; exit 1; }

kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS"

if ! kubectl -n "$NS" get secret postgres-credentials >/dev/null 2>&1; then
  # Hex only, so the password is safe to embed in DATABASE_URL.
  kubectl -n "$NS" create secret generic postgres-credentials \
    --from-literal=POSTGRES_USER=goat \
    --from-literal=POSTGRES_DB=leaderboard \
    --from-literal=POSTGRES_PASSWORD="$(openssl rand -hex 24)"
fi

if ! kubectl -n "$NS" get secret goat-tls >/dev/null 2>&1; then
  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=$HOST" \
    -addext "subjectAltName=DNS:$HOST" -keyout "$TMP/tls.key" -out "$TMP/tls.crt" 2>/dev/null
  kubectl -n "$NS" create secret tls goat-tls --cert="$TMP/tls.crt" --key="$TMP/tls.key"
  # The Istio ingress gateway reads its certificate from its own namespace.
  if kubectl get namespace istio-system >/dev/null 2>&1; then
    kubectl -n istio-system create secret tls goat-tls --cert="$TMP/tls.crt" --key="$TMP/tls.key" \
      --dry-run=client -o yaml | kubectl apply -f -
  fi
fi

echo "Secrets ready in namespace $NS"
