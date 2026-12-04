# COELHO Cloud modules used by COELHO Nexus

The COELHO Cloud source for this mapping is the current `infrastructure/modules/` tree in `~/COELHOCloud/`. The modules used by Nexus were copied from that source. Each copied Terraform module lives in `infrastructure/modules/<name>/terraform/`, with its Helm chart and assets alongside it where needed. Module caches and state files were not copied; matching provider lockfiles from the current COELHO Cloud dev units were placed beside the corresponding Nexus leaves.

| COELHO Nexus module | COELHO Cloud source module | Local Nexus adaptation |
|---|---|---|
| `alloy` | `alloy` | Targets the local Loki/Mimir/Tempo services; local ingress disabled. |
| `argocd` | `argocd` | Uses Nexus Valkey for cache and the local k3d registry; local ingress disabled. |
| `elasticsearch` | `elasticsearch` | Sends snapshots to Nexus RustFS and seeds the `elastic` password from the public demo value; local ingress disabled. |
| `grafana` | `grafana` | Uses Nexus PostgreSQL and Valkey; local ingress disabled. |
| `k3d` | `k3d` | Keeps a local-only registry binding and a private kubeconfig file. |
| `langfuse` | `langfuse` | Uses Nexus PostgreSQL, Valkey, and RustFS; reuses Nexus cert-manager instead of installing a second controller; accepts the public sample key format. |
| `loki` | `loki` | Uses Nexus RustFS for object storage. |
| `mimir` | `mimir` | Uses Nexus RustFS for object storage. |
| `monitoring-crds` | `monitoring-crds` | Installs the shared monitoring CRDs into the local cluster. |
| `neo4j` | `neo4j` | Uses the public demo password; local ingress disabled. |
| `playwright` | `playwright` | Uses the local k3d registry and an eight-character VNC demo password; local ingress disabled. |
| `postgresql` | `postgresql` | Uses the public demo password and backs up to Nexus RustFS; Tailscale service exposure disabled. |
| `qdrant` | `qdrant` | Uses Nexus RustFS and the public sample API key, plus a separate demo read-only key; local ingress disabled. |
| `rancher` | `rancher` | Uses the public bootstrap password and local cluster kubeconfig; local ingress disabled. |
| `rustfs` | `rustfs` | Local single-node S3-compatible storage with public demo credentials and ClusterIP services. |
| `tempo` | `tempo` | Uses Nexus RustFS for object storage. |
| `valkey` | `valkey` | Local authenticated Valkey using the public `replace-me` demo password and ClusterIP service. |

## Nexus-local modules kept in place

This Nexus module does not have a counterpart in the current COELHO Cloud module tree:

- `cert-manager` provides the cluster-wide cert-manager installation reused by Rancher and Langfuse.

The `rustfs` and `valkey` modules are included because Nexus's local application environment already targets those services. No private Cloud environment config, state, or domain values were imported. Tailscale ingress is disabled in the Nexus leaf inputs, and service access is via Kubernetes port-forward.
