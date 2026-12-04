include "root" {
  path   = find_in_parent_folders("root.hcl")
  expose = true
}

terraform {
  source = "${get_repo_root()}/infrastructure/modules/argocd//terraform"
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
dependency "valkey" {
  config_path = "../../20-data/valkey"

  mock_outputs = {
    host = "valkey.valkey.svc.cluster.local"
    port = 6379
  }
  mock_outputs_allowed_terraform_commands = ["validate", "init", "plan"]
}
dependencies {
  paths = ["../monitoring-crds"]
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
  kubeconfig_path           = dependency.k3d.outputs.kubeconfig_path
  valkey_host               = dependency.valkey.outputs.host
  valkey_port               = dependency.valkey.outputs.port
  valkey_password           = include.root.locals.env.demo.valkey_password
  k3d_registry_endpoint     = dependency.k3d.outputs.registry_in_cluster
  k3d_host_registry_endpoint = dependency.k3d.outputs.registry_host
  tailscale_ingress_enabled = false
}
