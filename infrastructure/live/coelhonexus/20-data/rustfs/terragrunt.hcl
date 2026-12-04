# RustFS S3-compatible object storage for the local Nexus cluster.

include "root" {
  path   = find_in_parent_folders("root.hcl")
  expose = true
}

terraform {
  source = "${get_repo_root()}/infrastructure/modules/rustfs//terraform"
}

dependency "k3d" {
  config_path = "../../00-bootstrap/k3d"

  mock_outputs = {
    cluster_name    = "mock"
    kubeconfig_path = "/tmp/nonexistent-kubeconfig"
  }
  mock_outputs_allowed_terraform_commands = ["validate", "init", "plan"]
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
  namespace     = "rustfs"
  release_name  = "rustfs"
  chart_version = "1.0.7"
  image_tag     = "1.0.7"
  storage_size  = "5Gi"

  root_access_key              = include.root.locals.env.demo.rustfs_access_key
  root_secret_key              = include.root.locals.env.demo.rustfs_secret_key
  root_credentials_revision    = 1
  allow_placeholder_access_key = true

  tailscale_ingress_enabled = false
}
