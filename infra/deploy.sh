#!/usr/bin/env bash
set -euo pipefail
if [ "$#" -ne 2 ]; then echo "usage: $0 registry-prefix image-tag" >&2; exit 2; fi
export REGISTRY="$1" IMAGE_TAG="$2"
kubectl apply -f infra/namespace.yaml
get_secret() {
  local key="$1" value
  value="$(kubectl -n dfs get secret dfs-secrets -o "jsonpath={.data.$key}" 2>/dev/null || true)"
  if [ -n "$value" ]; then printf '%s' "$value" | base64 -d; else openssl rand -hex 24; fi
}
export INTERNAL_TOKEN="$(get_secret INTERNAL_TOKEN)"
export JWT_SECRET="$(get_secret JWT_SECRET)"
export DB_PASSWORD="$(get_secret DB_PASSWORD)"
export GRAFANA_PASSWORD="$(get_secret GRAFANA_PASSWORD)"
kubectl -n dfs create secret generic dfs-secrets --from-literal=INTERNAL_TOKEN="$INTERNAL_TOKEN" --from-literal=JWT_SECRET="$JWT_SECRET" --from-literal=DB_PASSWORD="$DB_PASSWORD" --from-literal=GRAFANA_PASSWORD="$GRAFANA_PASSWORD" --dry-run=client -o yaml | kubectl apply -f -
for file in infra/postgres/*.yaml services/*/k8s/*.yaml; do
  envsubst '${REGISTRY} ${IMAGE_TAG} ${INTERNAL_TOKEN} ${JWT_SECRET} ${DB_PASSWORD}' < "$file" | kubectl apply -f -
done
kubectl -n dfs create configmap grafana-dashboard --from-file=dashboard.json=infra/monitoring/dashboard.json --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f infra/monitoring/prometheus.yaml -f infra/monitoring/grafana.yaml
for service in auth metadata node-registry replication; do
  kubectl -n dfs rollout status "statefulset/postgres-$service" --timeout=180s
  kubectl -n dfs rollout status "deployment/$service" --timeout=180s
done
kubectl -n dfs rollout status statefulset/storage --timeout=180s

kubectl -n dfs rollout status deployment/prometheus --timeout=180s
kubectl -n dfs rollout status deployment/grafana --timeout=180s
