include "root" {
  path   = find_in_parent_folders("root.hcl")
  expose = true
}

terraform {
  source = "${get_repo_root()}/infrastructure/modules/mimir//terraform"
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
dependency "rustfs" {
  config_path = "../../20-data/rustfs"

  mock_outputs = {
    api_dns_endpoint = "http://rustfs-svc.rustfs.svc.cluster.local:9000"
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
  s3_endpoint   = dependency.rustfs.outputs.api_dns_endpoint
  s3_access_key = include.root.locals.env.demo.rustfs_access_key
  s3_secret_key = include.root.locals.env.demo.rustfs_secret_key
}
