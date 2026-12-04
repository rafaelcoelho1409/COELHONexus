include "root" {
  path   = find_in_parent_folders("root.hcl")
  expose = true
}

terraform {
  source = "${get_repo_root()}/infrastructure/modules/langfuse//terraform"
}
dependency "k3d" {
  config_path = "../../00-bootstrap/k3d"

  mock_outputs = {
    cluster_name      = "coelhonexus"
    kubeconfig_path   = "/tmp/nonexistent-kubeconfig"
    registry_host     = "127.0.0.1:5001"
    registry_in_cluster = "coelhonexus-registry:5000"
  }
  mock_outputs_allowed_terraform_commands = ["validate", "init", "plan"]
}
dependency "postgresql" {
  config_path = "../../20-data/postgresql"

  mock_outputs = {
    host         = "postgresql.postgresql.svc.cluster.local"
    service_port = 5432
  }
  mock_outputs_allowed_terraform_commands = ["validate", "init", "plan"]
}
dependency "valkey" {
  config_path = "../../20-data/valkey"

  mock_outputs = {
    host = "valkey.valkey.svc.cluster.local"
    port = 6379
  }
  mock_outputs_allowed_terraform_commands = ["validate", "init", "plan"]
}
dependency "rustfs" {
  config_path = "../../20-data/rustfs"

  mock_outputs = {
    api_dns_endpoint = "http://rustfs-svc.rustfs.svc.cluster.local:9000"
  }
  mock_outputs_allowed_terraform_commands = ["validate", "init", "plan"]
}
dependencies {
  paths = ["../../10-platform/cert-manager", "../../10-platform/monitoring-crds"]
}
generate "providers" {
  path      = "providers.tf"
  if_exists = "overwrite_terragrunt"
  contents  = <<-EOF
    provider "kubernetes" {
      config_path = "${dependency.k3d.outputs.kubeconfig_path}"
    }
    provider "helm" {
      kubernetes = {
        config_path = "${dependency.k3d.outputs.kubeconfig_path}"
      }
    }
  EOF
}

inputs = {
  kubeconfig_path       = dependency.k3d.outputs.kubeconfig_path
  postgres_host         = dependency.postgresql.outputs.host
  postgres_port         = dependency.postgresql.outputs.service_port
  postgres_admin_user   = include.root.locals.env.demo.postgres_user
  postgres_admin_password = include.root.locals.env.demo.postgres_password
  postgres_password     = include.root.locals.env.demo.langfuse_postgres_password
  valkey_host           = dependency.valkey.outputs.host
  valkey_port           = dependency.valkey.outputs.port
  valkey_password       = include.root.locals.env.demo.valkey_password
  s3_endpoint           = dependency.rustfs.outputs.api_dns_endpoint
  s3_access_key         = include.root.locals.env.demo.rustfs_access_key
  s3_secret_key         = include.root.locals.env.demo.rustfs_secret_key
  nextauth_url          = "http://langfuse-web.langfuse.svc.cluster.local:3000"
  clickhouse_password   = include.root.locals.env.demo.langfuse_clickhouse_password
  salt                  = include.root.locals.env.demo.langfuse_salt
  encryption_key        = include.root.locals.env.demo.langfuse_encryption_key
  nextauth_secret       = include.root.locals.env.demo.langfuse_nextauth_secret
  init_org_id           = include.root.locals.env.demo.langfuse_init_org_id
  init_project_id       = include.root.locals.env.demo.langfuse_init_project_id
  init_project_public_key = include.root.locals.env.demo.langfuse_public_key
  init_project_secret_key = include.root.locals.env.demo.langfuse_secret_key
  init_user_email       = include.root.locals.env.demo.langfuse_init_user_email
  init_user_password    = include.root.locals.env.demo.langfuse_init_user_password
  tailscale_ingress_enabled = false
}
