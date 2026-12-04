#!/usr/bin/env bash
set -euo pipefail

: "${AGENT_IDENTITY:?AGENT_IDENTITY is required}"
: "${CLUSTER_NAME:?CLUSTER_NAME is required}"
: "${K3S_IMAGE:?K3S_IMAGE is required}"
: "${NODE_CREATE_TIMEOUT:?NODE_CREATE_TIMEOUT is required}"

# k3d uses one cluster-named tools container while creating nodes. Serialize
# agent creation so parallel OpenTofu for_each provisioners cannot race to
# create that temporary container.
lock_file="${TMPDIR:-/tmp}/k3d-${CLUSTER_NAME}-agent-create.lock"
exec 9>"$lock_file"
flock -x 9

# The agent memory limit is optional; an empty value leaves Docker's default.
AGENT_MEMORY_LIMIT="${AGENT_MEMORY_LIMIT-}"

node_args=(
  "$AGENT_IDENTITY"
  --cluster "$CLUSTER_NAME"
  --role agent
  --image "$K3S_IMAGE"
  --runtime-label "coelho.cloud/managed-agent=$AGENT_IDENTITY"
  --wait
  --timeout "$NODE_CREATE_TIMEOUT"
)
if [[ -n "$AGENT_MEMORY_LIMIT" ]]; then
  node_args+=(--memory "$AGENT_MEMORY_LIMIT")
fi

if ! k3d node create "${node_args[@]}"; then
  agent_container_id="$(docker ps -aq \
    --filter "label=coelho.cloud/managed-agent=$AGENT_IDENTITY" \
    | head -n 1)"
  if [[ -n "$agent_container_id" ]]; then
    docker rm -f "$agent_container_id" || true
  fi
  exit 1
fi

agent_container_id="$(docker ps -q \
  --filter "label=coelho.cloud/managed-agent=$AGENT_IDENTITY")"
if [[ -z "$agent_container_id" ]]; then
  echo "Could not find the new agent container by its Terraform label." >&2
  docker ps -aq \
    --filter "label=coelho.cloud/managed-agent=$AGENT_IDENTITY" \
    | xargs -r docker rm -f
  exit 1
fi

docker update --restart=unless-stopped "$agent_container_id"
