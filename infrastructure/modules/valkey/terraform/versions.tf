# =============================================================================
# Valkey module provider requirements
# =============================================================================
# OpenTofu manages the local parent Helm release, the write-only ACL Secret,
# and the namespace. The local chart includes the upstream Valkey chart as a
# dependency and provides the optional Tailscale TCP Service template.
# =============================================================================

terraform {
  required_version = ">= 1.11"

  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.1"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 3.2.1"
    }
  }
}
