#!/usr/bin/env bash
set -euo pipefail

: "${AGENT_NAME:?AGENT_NAME is required}"
: "${AGENT_IDENTITY:?AGENT_IDENTITY is required}"
: "${KUBECONFIG_PATH:?KUBECONFIG_PATH is required}"

agent_container_id="$(docker ps -aq \
  --filter "label=coelho.cloud/managed-agent=$AGENT_IDENTITY" \
  | head -n 1)"
if [[ -z "$agent_container_id" ]]; then
  echo "Agent $AGENT_NAME is already absent."
  exit 0
fi

agent_container_name="$(docker inspect --format '{{.Name}}' "$agent_container_id" | sed 's#^/##')"
agent_hostname="$(docker inspect --format '{{.Config.Hostname}}' "$agent_container_id")"
agent_ip="$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$agent_container_id")"

if [[ ! -f "$KUBECONFIG_PATH" ]]; then
  echo "Cannot safely remove agent: kubeconfig $KUBECONFIG_PATH is missing." >&2
  exit 1
fi

node_name="$(kubectl --kubeconfig="$KUBECONFIG_PATH" get nodes -o json | jq -r \
  --arg hostname "$agent_hostname" --arg ip "$agent_ip" \
  '.items[] | select(.metadata.name == $hostname or any(.status.addresses[]?; .type == "InternalIP" and .address == $ip)) | .metadata.name' \
  | head -n 1)"
if [[ -z "$node_name" ]]; then
  echo "Cannot safely remove agent: Kubernetes node identity was not found." >&2
  exit 1
fi

hostpath_pod_count="$(kubectl --kubeconfig="$KUBECONFIG_PATH" get pods -A \
  --field-selector "spec.nodeName=$node_name" -o json | jq -r \
  '[.items[] | select(any(.spec.volumes[]?; has("hostPath"))) | select(([.metadata.ownerReferences[]? | select(.kind == "DaemonSet")] | length) == 0)] | length')"
if [[ "$hostpath_pod_count" != "0" ]]; then
  echo "Refusing to remove $node_name: $hostpath_pod_count non-DaemonSet pod(s) use hostPath storage." >&2
  echo "Move or back up that data before scaling this agent down." >&2
  exit 1
fi

pv_count="$(kubectl --kubeconfig="$KUBECONFIG_PATH" get pv -o json | jq -r \
  --arg node "$node_name" \
  '[.items[] | select(any(.spec.nodeAffinity.required.nodeSelectorTerms[]?.matchExpressions[]?; .key == "kubernetes.io/hostname" and any(.values[]?; . == $node)))] | length')"
if [[ "$pv_count" != "0" ]]; then
  echo "Refusing to remove $node_name: $pv_count persistent volume(s) are node-affined to it." >&2
  echo "Back up/migrate the data and remove those PVCs/PVs before scaling this agent down." >&2
  exit 1
fi

kubectl --kubeconfig="$KUBECONFIG_PATH" cordon "$node_name"
kubectl --kubeconfig="$KUBECONFIG_PATH" drain "$node_name" \
  --ignore-daemonsets --timeout=5m
k3d node delete "$agent_container_name"
