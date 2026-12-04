#!/usr/bin/env bash
set -euo pipefail

: "${CLUSTER_NAME:?CLUSTER_NAME is required}"
: "${KUBECONFIG_PATH:?KUBECONFIG_PATH is required}"
: "${UPDATE_DEFAULT_KUBECONFIG:?UPDATE_DEFAULT_KUBECONFIG is required}"

umask 077
if [[ -L "$KUBECONFIG_PATH" ]]; then
  echo "Refusing to write kubeconfig through symlink: $KUBECONFIG_PATH" >&2
  exit 1
fi
if [[ -e "$KUBECONFIG_PATH" && ! -f "$KUBECONFIG_PATH" ]]; then
  echo "Refusing to overwrite a non-regular kubeconfig path: $KUBECONFIG_PATH" >&2
  exit 1
fi

mkdir -p -- "$(dirname "$KUBECONFIG_PATH")"
kubeconfig_tmp="$(mktemp "$KUBECONFIG_PATH.tmp.XXXXXX")"
trap 'rm -f -- "$kubeconfig_tmp"' EXIT
k3d kubeconfig get "$CLUSTER_NAME" > "$kubeconfig_tmp"
chmod 600 "$kubeconfig_tmp"
mv -f -- "$kubeconfig_tmp" "$KUBECONFIG_PATH"
trap - EXIT

if [[ "$UPDATE_DEFAULT_KUBECONFIG" == "true" ]]; then
  k3d kubeconfig merge "$CLUSTER_NAME" \
    --kubeconfig-merge-default \
    --kubeconfig-switch-context=false
fi
