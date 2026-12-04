#!/usr/bin/env bash
set -euo pipefail

: "${CLUSTER_NAME:?CLUSTER_NAME is required}"

if k3d cluster list -o json | jq -e \
  --arg cluster "$CLUSTER_NAME" \
  '.[] | select(.name == $cluster)' >/dev/null; then
  k3d cluster delete "$CLUSTER_NAME"
else
  echo "Cluster $CLUSTER_NAME is already absent."
fi
