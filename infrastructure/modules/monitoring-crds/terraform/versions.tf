# =============================================================================
# monitoring-crds — provider requirements
# =============================================================================
# This module manages one upstream Helm release. The leaf Terragrunt unit
# supplies the Helm provider configured for the target cluster.
# =============================================================================

terraform {
  required_version = ">= 1.10"

  required_providers {
    helm = {
      source  = "hashicorp/helm"
      version = "~> 3.1"
    }
  }
}
