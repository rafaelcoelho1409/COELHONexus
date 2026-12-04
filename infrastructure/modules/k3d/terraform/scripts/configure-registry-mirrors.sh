#!/usr/bin/env bash
set -euo pipefail

: "${CLUSTER_NAME:?CLUSTER_NAME is required}"
: "${KUBECONFIG_PATH:?KUBECONFIG_PATH is required}"
: "${REGISTRIES_CONFIG_PATH:?REGISTRIES_CONFIG_PATH is required}"

node_names="$(docker ps \
  --filter "name=k3d-$CLUSTER_NAME" \
  --format "{{.Names}}" \
  | grep -E '(server|agent)-[0-9]+$' || true)"
mapfile -t nodes < <(printf '%s\n' "$node_names" | grep -E 'agent-[0-9]+$' | sort || true)
mapfile -t server_nodes < <(printf '%s\n' "$node_names" | grep -E 'server-[0-9]+$' | sort || true)
nodes+=("${server_nodes[@]}")

for node in "${nodes[@]}"; do
  if docker exec "$node" cat /etc/rancher/k3s/registries.yaml 2>/dev/null \
    | cmp -s - "$REGISTRIES_CONFIG_PATH"; then
    echo "Registry configuration is current on $node."
    continue
  fi

  node_hostname="$(docker inspect --format '{{.Config.Hostname}}' "$node")"
  node_ip="$(docker inspect \
    --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$node")"
  kubernetes_node_name="$(
    kubectl --kubeconfig="$KUBECONFIG_PATH" get nodes -o json \
      | jq -r --arg hostname "$node_hostname" --arg ip "$node_ip" \
        '[.items[] | select(.metadata.name == $hostname or any(.status.addresses[]?; .type == "InternalIP" and .address == $ip)) | .metadata.name][0] // empty'
  )"
  if [[ -z "$kubernetes_node_name" ]]; then
    echo "Cannot map Docker node $node to a Kubernetes node; leaving it unchanged." >&2
    exit 1
  fi
  previous_heartbeat="$(
    kubectl --kubeconfig="$KUBECONFIG_PATH" get node "$kubernetes_node_name" -o json \
      | jq -r '[.status.conditions[]? | select(.type == "Ready")][0].lastHeartbeatTime // ""'
  )"

  docker cp "$REGISTRIES_CONFIG_PATH" \
    "$node:/etc/rancher/k3s/registries.yaml"
  echo "Restarting $node to load the updated registry configuration."
  docker restart "$node" >/dev/null

  node_ready=false
  for attempt in {1..150}; do
    node_json="$(kubectl --kubeconfig="$KUBECONFIG_PATH" get node "$kubernetes_node_name" -o json 2>/dev/null || true)"
    if [[ -n "$node_json" ]]; then
      current_ready="$(jq -r \
        '[.status.conditions[]? | select(.type == "Ready")][0].status // ""' \
        <<< "$node_json")"
      current_heartbeat="$(jq -r \
        '[.status.conditions[]? | select(.type == "Ready")][0].lastHeartbeatTime // ""' \
        <<< "$node_json")"
      if [[ "$current_ready" == "True" && -n "$current_heartbeat" \
        && "$current_heartbeat" != "$previous_heartbeat" ]]; then
        node_ready=true
        break
      fi
    fi
    sleep 2
  done

  if [[ "$node_ready" != "true" ]]; then
    echo "Kubernetes node $kubernetes_node_name did not report a fresh Ready heartbeat." >&2
    echo "The node container was restarted: $node" >&2
    exit 1
  fi
done
