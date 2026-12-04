# =============================================================================
# COELHO Nexus standalone — env.hcl
# =============================================================================
# Shared environment values for leaves under `live/coelhonexus/`. Read by
# root.hcl via `read_terragrunt_config(find_in_parent_folders("env.hcl"))`;
# individual leaves pass only module-specific values into Terraform.
#
# Demo credentials are HARDCODED below intentionally. They unlock only the
# local `coelhonexus` k3d cluster — reachable only from your own machine.
# Encrypting with SOPS would add tooling friction (sops + age install) for
# zero security benefit at this scope.
#
# Do not replace these values with real credentials. If this environment is
# adapted for sensitive workloads, move secrets to a secret manager first.
# =============================================================================

inputs = {
  # ---------------------------------------------------------------------------
  # Cluster identity
  # ---------------------------------------------------------------------------
  env_name     = "coelhonexus"
  cluster_name = "coelhonexus"                                # → k3d cluster + kubectl context k3d-coelhonexus
  data_path    = "${get_repo_root()}/infrastructure/.data"   # host bind-mount for PVCs

  # ---------------------------------------------------------------------------
  # Demo credentials — committed plaintext (intentional, demo-only scope).
  # ---------------------------------------------------------------------------
  demo = {
    postgres_user           = "postgres"
    postgres_password       = "postgres"
    valkey_password         = "replace-me"
    neo4j_username          = "neo4j"
    neo4j_password          = "neo4j-demo-password"
    elasticsearch_username  = "elastic"
    elasticsearch_password  = "coelhonexus-demo-password"
    # Keep these aligned with AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY in the
    # repository .env.example so upload_env_to_k3d.py creates matching app creds.
    rustfs_access_key       = "replace-with-rustfs-access-key"
    rustfs_secret_key       = "replace-with-rustfs-secret-key"
    qdrant_api_key          = "qdrant-demo-api-key"
    playwright_vnc_password = "vnc-demo"
    rancher_bootstrap_password = "rancher-demo-bootstrap"
    langfuse_public_key     = "lf_pk_demo000000000000000000000000"
    langfuse_secret_key     = "lf_sk_demo000000000000000000000000000000000000000000000000000000"
    # Langfuse module — additional secrets all demo-only:
    langfuse_postgres_password   = "langfuse-demo-password"
    langfuse_clickhouse_password = "clickhouse-demo-password"
    langfuse_salt                = "demo-salt-stable-across-restarts"
    langfuse_encryption_key      = "0000000000000000000000000000000000000000000000000000000000000000"  # 64 hex = 256-bit demo (insecure; local-only)
    langfuse_nextauth_secret     = "nextauth-secret-stable-across-restarts"
    langfuse_init_org_id         = "demo-org"
    langfuse_init_project_id     = "demo-project"
    langfuse_init_user_email     = "admin@demo.local"
    langfuse_init_user_password  = "admin-demo-password"
    grafana_admin_user      = "admin"
    grafana_admin_password  = "admin"
    grafana_database_password = "grafana-demo-database-password"
    argocd_admin_password   = "admin"
    elasticsearch_alloy_monitoring_password = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
  }
}
