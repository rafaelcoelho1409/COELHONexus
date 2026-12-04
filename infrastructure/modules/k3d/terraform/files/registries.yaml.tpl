# =============================================================================
# k3s/containerd registry mirrors — k3d cluster registry config
# =============================================================================
# Supplied to k3d at cluster creation and installed on each K3s node at
# /etc/rancher/k3s/registries.yaml. K3s reads this file at startup; Terraform
# copies changes to existing nodes and restarts them one at a time.
#
# Host tools push to localhost:${registry_port}; workloads can use that same
# image reference because containerd redirects it to the registry's Docker
# network address. The in-cluster name is also exposed by the module output.
#
# Variables interpolated:
#   ${cluster_name}    e.g. "coelhonexus"
#   ${registry_port}   e.g. 5001 (host port mapping)
# =============================================================================
mirrors:
  "localhost:${registry_port}":
    endpoint:
      - "http://${cluster_name}-registry:5000"
  "127.0.0.1:${registry_port}":
    endpoint:
      - "http://${cluster_name}-registry:5000"
  "${cluster_name}-registry:5000":
    endpoint:
      - "http://${cluster_name}-registry:5000"
