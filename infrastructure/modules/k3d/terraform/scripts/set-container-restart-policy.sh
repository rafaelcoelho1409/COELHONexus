#!/usr/bin/env bash
set -euo pipefail

: "${CLUSTER_NAME:?CLUSTER_NAME is required}"

mapfile -t container_ids < <(
  docker ps -aq --filter "name=k3d-$CLUSTER_NAME"
)

if ((${#container_ids[@]} > 0)); then
  docker update --restart=unless-stopped "${container_ids[@]}"
fi
