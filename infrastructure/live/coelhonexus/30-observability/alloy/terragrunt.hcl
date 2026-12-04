include "root" {
  path   = find_in_parent_folders("root.hcl")
  expose = true
}

terraform {
  source = "${get_repo_root()}/infrastructure/modules/alloy//terraform"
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
dependencies {
  paths = ["../../10-platform/monitoring-crds", "../loki", "../mimir", "../tempo"]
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
  cluster_label             = include.root.locals.env.cluster_name
  tailscale_ingress_enabled = false
}
