#!/usr/bin/env bash
set -euo pipefail

: "${KUBECONFIG_PATH:?KUBECONFIG_PATH is required}"

if [[ -L "$KUBECONFIG_PATH" ]]; then
  echo "Refusing to remove kubeconfig symlink: $KUBECONFIG_PATH" >&2
  exit 1
elif [[ -f "$KUBECONFIG_PATH" ]]; then
  rm -f -- "$KUBECONFIG_PATH"
fi
