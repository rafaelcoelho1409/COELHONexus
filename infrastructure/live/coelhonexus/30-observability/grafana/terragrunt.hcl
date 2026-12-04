include "root" {
  path   = find_in_parent_folders("root.hcl")
  expose = true
}

terraform {
  source = "${get_repo_root()}/infrastructure/modules/grafana//terraform"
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
dependencies {
  paths = ["../../10-platform/monitoring-crds", "../loki", "../tempo", "../mimir"]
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
  admin_password          = include.root.locals.env.demo.grafana_admin_password
  grafana_database_password = include.root.locals.env.demo.grafana_database_password
  valkey_auth_password     = include.root.locals.env.demo.valkey_password
  valkey_host              = dependency.valkey.outputs.host
  valkey_port              = dependency.valkey.outputs.port
  postgres_admin_user      = include.root.locals.env.demo.postgres_user
  postgres_admin_password  = include.root.locals.env.demo.postgres_password
  postgres_host            = dependency.postgresql.outputs.host
  postgres_port            = dependency.postgresql.outputs.service_port
  tailscale_ingress_enabled = false
}
