# =============================================================================
# monitoring-crds — inputs
# =============================================================================

variable "release_name" {
  description = "Helm release name for the Prometheus Operator CRD definitions."
  type        = string
  default     = "prometheus-operator-crds"

  validation {
    condition = (
      length(var.release_name) <= 53 &&
      can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.release_name))
    )
    error_message = "release_name must be a lowercase DNS-style Helm release name with at most 53 characters."
  }
}

variable "chart_version" {
  description = "Pinned prometheus-community/prometheus-operator-crds chart version."
  type        = string
  default     = "33.0.2"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.chart_version))
    error_message = "chart_version must be a stable SemVer string such as '33.0.2' without a 'v' prefix."
  }
}

variable "namespace" {
  description = "Namespace for the Helm release record. Prometheus Operator CRDs are cluster-scoped."
  type        = string
  default     = "monitoring"

  validation {
    condition = (
      length(var.namespace) <= 63 &&
      can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace))
    )
    error_message = "namespace must be a lowercase RFC 1123 DNS label with at most 63 characters."
  }
}

variable "helm_timeout" {
  description = "Maximum seconds Helm waits for CRD installation or upgrade operations."
  type        = number
  default     = 300

  validation {
    condition     = var.helm_timeout >= 60
    error_message = "helm_timeout must be at least 60 seconds."
  }
}
