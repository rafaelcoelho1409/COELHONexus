include "root" {
  path   = find_in_parent_folders("root.hcl")
  expose = true
}

terraform {
  source = "${get_repo_root()}/infrastructure/modules/k3d//terraform"
}

inputs = {
  cluster_name                 = include.root.locals.env.cluster_name
  data_path                    = include.root.locals.env.data_path
  kubeconfig_path              = "${get_repo_root()}/infrastructure/live/coelhonexus/00-bootstrap/k3d/kubeconfig"
  servers                      = 1
  agents                       = 2
  registry_port                = 5001
  registry_bind_address        = "127.0.0.1"
  kubeconfig_update_default    = false
  disable_traefik              = true
}
