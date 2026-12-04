# Valkey cache and queue service for the local Nexus cluster.

include "root" {
  path   = find_in_parent_folders("root.hcl")
  expose = true
}

terraform {
  source = "${get_repo_root()}/infrastructure/modules/valkey//terraform"
}

dependency "k3d" {
  config_path = "../../00-bootstrap/k3d"

  mock_outputs = {
    cluster_name    = "mock"
    kubeconfig_path = "/tmp/nonexistent-kubeconfig"
  }
  mock_outputs_allowed_terraform_commands = ["validate", "init", "plan"]
}

dependencies {
  paths = ["../../10-platform/monitoring-crds"]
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
  namespace    = "valkey"
  release_name = "valkey"
  image_tag    = "9.2.1"
  storage_size = "2Gi"

  auth_password          = include.root.locals.env.demo.valkey_password
  auth_password_revision = 1

  servicemonitor_enabled = true
  prometheus_release     = "kube-prometheus-stack"
  tailscale_service_enabled = false
}
