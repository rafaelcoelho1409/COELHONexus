# =============================================================================
# RustFS module provider requirements
# =============================================================================
# Helm installs the pinned official RustFS chart and the local module chart.
# Kubernetes manages the root credential Secret without retaining its data in
# Terraform state and reads the created Service ClusterIP for module outputs.
# =============================================================================

terraform {
  required_version = ">= 1.10"

  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.1"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 3.0"
    }
  }
}
