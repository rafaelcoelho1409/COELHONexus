# =============================================================================
# PostgreSQL module provider requirements
# =============================================================================
# OpenTofu supplies both Helm and Kubernetes providers. The Kubernetes
# provider's write-only Secret fields keep database and S3 credentials out of
# the Terraform state.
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
      version = ">= 3.2.1, < 4.0.0"
    }
  }
}
