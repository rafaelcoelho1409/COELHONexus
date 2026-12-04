#!/usr/bin/env bash
set -euo pipefail

: "${KUBECONFIG_PATH:?KUBECONFIG_PATH is required}"
SYSTEM_COMPONENTS_TIMEOUT="${SYSTEM_COMPONENTS_TIMEOUT:-10m}"

system_deployments=(
  deployment/coredns
  deployment/local-path-provisioner
  deployment/metrics-server
)

for attempt in {1..30}; do
  if kubectl --kubeconfig="$KUBECONFIG_PATH" cluster-info >/dev/null 2>&1; then
    kubectl --kubeconfig="$KUBECONFIG_PATH" wait \
      --for=condition=Ready nodes --all --timeout=120s

    echo "Waiting for essential Kubernetes system deployments..."
    kubectl --kubeconfig="$KUBECONFIG_PATH" --namespace=kube-system wait \
      --for=create \
      --timeout="$SYSTEM_COMPONENTS_TIMEOUT" \
      "${system_deployments[@]}"
    kubectl --kubeconfig="$KUBECONFIG_PATH" --namespace=kube-system wait \
      --for=condition=Available \
      --timeout="$SYSTEM_COMPONENTS_TIMEOUT" \
      "${system_deployments[@]}"
    exit 0
  fi
  echo "Kubernetes API is not ready (attempt $attempt/30)."
  sleep 2
done

echo "Timed out waiting for the Kubernetes API." >&2
exit 1
