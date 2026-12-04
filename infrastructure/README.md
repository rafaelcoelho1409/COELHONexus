# COELHO Nexus infrastructure

This directory contains the local k3d/Terragrunt environment for COELHO Nexus. It uses a local state backend, public demo credentials, local RustFS and Valkey, and no private DNS or external ingress. The modules follow the reusable IaC structure used by COELHO Cloud while keeping the Nexus demo self-contained.

## Requirements

Install Docker, k3d, kubectl, Terragrunt, and OpenTofu 1.11 or newer. The copied Terraform modules declare provider constraints, include versioned Helm charts, and use provider lockfiles from the matching COELHO Cloud dev units; no cloud account, SOPS setup, API key, or private infrastructure is needed for the local stack.

Allow roughly 15 GB of free disk and 12–16 GB RAM for the full set of data, observability, and application services. Smaller machines can apply only selected Terragrunt units.

## Start the local stack

From the repository root:

```bash
cd infrastructure/live/coelhonexus
terragrunt run --all apply --non-interactive --parallelism 1
```

The local k3d kubeconfig is written to `00-bootstrap/k3d/kubeconfig`. To use it in a new shell:

```bash
export KUBECONFIG="$PWD/00-bootstrap/k3d/kubeconfig"
kubectl get nodes
```

Terragrunt stores state under `infrastructure/.tfstate/`; k3d persistent volumes use `infrastructure/.data/`. Both are local and gitignored. The previous MinIO and Redis state files are preserved at their old paths and were not migrated to RustFS and Valkey. Back up and migrate state, or start with a clean local demo, before applying this replacement to an existing cluster.

## Local credentials

Demo credentials are centralized in [`env.hcl`](env.hcl). They are intentionally public and suitable only for a disposable local demo. The shared root config does not pass the entire environment map as Terraform variables; each Terragrunt unit passes only the values it uses.

The app-facing backing-service credentials match the repository's `.env.example`, so it can be uploaded directly for a local demo with `python upload_env_to_k3d.py .env.example coelhonexus`. The sample Valkey URL points to `valkey.valkey.svc.cluster.local` with password `replace-me`; RustFS uses the sample's `replace-with-rustfs-access-key` and `replace-with-rustfs-secret-key` values. Internal bootstrap credentials for services such as Grafana and Langfuse are also demo-only and are kept in `env.hcl`. These values are public demo credentials only.

## Access services

No module enables Tailscale ingress. Use `kubectl port-forward` from a shell with the kubeconfig set as shown above:

| Service | Command | URL or login |
|---|---|---|
| Argo CD | `kubectl port-forward -n argocd svc/argocd-server 23023:80` | <http://localhost:23023>, user `admin`; retrieve the initial password from `argocd-initial-admin-secret` |
| Elasticsearch | `kubectl port-forward -n elasticsearch svc/elasticsearch-es-http 23013:9200` | <http://localhost:23013>, user `elastic`, password `coelhonexus-demo-password` |
| Neo4j | `kubectl port-forward -n neo4j svc/neo4j 23001:7474 23012:7687` | <http://localhost:23001>, Bolt `bolt://localhost:23012`; `neo4j / neo4j-demo-password` |
| Qdrant | `kubectl port-forward -n qdrant svc/qdrant 23011:6333` | <http://localhost:23011>, use API key `qdrant-demo-api-key` |
| RustFS API | `kubectl port-forward -n rustfs svc/rustfs-svc 23015:9000` | <http://localhost:23015>, `replace-with-rustfs-access-key / replace-with-rustfs-secret-key` |
| RustFS Console | `kubectl port-forward -n rustfs svc/rustfs-svc 23016:9001` | <http://localhost:23016>, `replace-with-rustfs-access-key / replace-with-rustfs-secret-key` |
| Valkey | `kubectl port-forward -n valkey svc/valkey 26379:6379` | `default / replace-me` |
| Langfuse | `kubectl port-forward -n langfuse svc/langfuse-web 23017:3000` | <http://localhost:23017>, `admin@demo.local / admin-demo-password` |
| Rancher | `kubectl port-forward -n cattle-system svc/rancher 23021:443` | <https://localhost:23021>, user `admin`, bootstrap password `rancher-demo-bootstrap` |
| Grafana | `kubectl port-forward -n grafana svc/grafana 23022:3000` | <http://localhost:23022>, `admin / admin` |
| PostgreSQL | `kubectl port-forward -n postgresql svc/postgresql 25432:5432` | user `postgres`, password `postgres` |

For Argo CD, retrieve its generated initial password with:

```bash
kubectl -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d
```

Playwright and observability endpoints are in-cluster by default. Their module outputs and Kubernetes Services show the local `port-forward` targets when needed.

## Layout

- `modules/` contains reusable Terraform and Helm modules. The 17 COELHO Cloud modules used by Nexus are mapped in [`COELHO-CLOUD-MODULE-MAP.md`](COELHO-CLOUD-MODULE-MAP.md).
- `live/coelhonexus/` contains the Terragrunt deployment units and dependency graph.
- `env.hcl` holds local cluster identity and demo credentials.
- `root.hcl` configures Terragrunt and local state.
- `modules/cert-manager` is a Nexus-local module used by Rancher and Langfuse.

## Destroy the local environment

Use Terragrunt's reverse dependency order when possible:

```bash
cd infrastructure/live/coelhonexus
terragrunt run --all destroy --non-interactive
```

To remove the cluster and all persisted demo data manually, first stop any port-forward commands, then run:

```bash
k3d cluster delete coelhonexus
cd ../../..
rm -rf infrastructure/.tfstate infrastructure/.data
```

Deleting `.data` permanently removes the local service data.
