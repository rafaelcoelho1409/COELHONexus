#!/usr/bin/env bash
set -euo pipefail

: "${CLUSTER_NAME:?CLUSTER_NAME is required}"
: "${SERVERS:?SERVERS is required}"
: "${AGENTS:?AGENTS is required}"
: "${K3S_IMAGE:?K3S_IMAGE is required}"
: "${REGISTRY_NAME:?REGISTRY_NAME is required}"
: "${REGISTRY_BIND_ADDRESS:?REGISTRY_BIND_ADDRESS is required}"
: "${REGISTRY_PORT:?REGISTRY_PORT is required}"
: "${DATA_PATH:?DATA_PATH is required}"
: "${DISABLE_TRAEFIK:?DISABLE_TRAEFIK is required}"
: "${CREATE_TIMEOUT:?CREATE_TIMEOUT is required}"
: "${REGISTRIES_CONFIG_PATH:?REGISTRIES_CONFIG_PATH is required}"

# Memory limits are optional; an empty value leaves k3d's defaults in place.
SERVER_MEMORY_LIMIT="${SERVER_MEMORY_LIMIT-}"
AGENT_MEMORY_LIMIT="${AGENT_MEMORY_LIMIT-}"

if k3d cluster list -o json 2>/dev/null | jq -e \
  --arg cluster "$CLUSTER_NAME" \
  '.[] | select(.name == $cluster)' >/dev/null; then
  echo "Cluster $CLUSTER_NAME already exists; leaving it in place."
  exit 0
fi

echo "Creating k3d cluster $CLUSTER_NAME..."
umask 077
mkdir -p -- "$DATA_PATH/storage"

create_args=(
  cluster create "$CLUSTER_NAME"
  --servers "$SERVERS"
  --agents "$AGENTS"
  --image "$K3S_IMAGE"
  --registry-create "$REGISTRY_NAME:$REGISTRY_BIND_ADDRESS:$REGISTRY_PORT"
  --registry-config "$REGISTRIES_CONFIG_PATH"
  --volume "$DATA_PATH/storage:/var/lib/rancher/k3s/storage@all"
  --wait
  --timeout "$CREATE_TIMEOUT"
)

if [[ -n "$SERVER_MEMORY_LIMIT" ]]; then
  create_args+=(--servers-memory "$SERVER_MEMORY_LIMIT")
fi
if [[ -n "$AGENT_MEMORY_LIMIT" && $AGENTS -gt 0 ]]; then
  create_args+=(--agents-memory "$AGENT_MEMORY_LIMIT")
fi
if [[ "$DISABLE_TRAEFIK" == "true" ]]; then
  create_args+=(--k3s-arg "--disable=traefik@server:*")
fi

# Kubeconfig generation/merging is managed separately so k3d cannot change
# the user's current kubectl context as a side effect of cluster creation.
create_args+=(--kubeconfig-update-default=false)

k3d "${create_args[@]}"
