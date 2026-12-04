# =============================================================================
# playwright module — provider requirements
# =============================================================================
# The local Helm chart owns all application manifests. Terraform uses Docker to
# publish the custom noVNC image, Helm to install the chart, and Kubernetes for
# the write-only VNC password Secret.
# =============================================================================

terraform {
  required_version = ">= 1.11"

  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "= 4.6.0"
    }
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
