# =============================================================================
# RustFS module inputs
# =============================================================================

variable "namespace" {
  description = "Kubernetes namespace for RustFS and its module-owned resources."
  type        = string
  default     = "rustfs"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace)) && length(var.namespace) <= 63
    error_message = "namespace must be a valid Kubernetes namespace name of at most 63 characters."
  }
}

variable "release_name" {
  description = "Helm release and official chart fullname; also determines the ClusterIP Service name."
  type        = string
  default     = "rustfs"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.release_name)) && length(var.release_name) <= 53
    error_message = "release_name must be a valid lowercase Helm/Kubernetes name of at most 53 characters."
  }
}

# -----------------------------------------------------------------------------
# Upstream chart and image pins
# -----------------------------------------------------------------------------

variable "chart_version" {
  description = "Pinned version of the official charts.rustfs.com/rustfs chart."
  type        = string
  default     = "1.0.7"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.chart_version))
    error_message = "chart_version must be a stable SemVer value such as '1.0.7'."
  }
}

variable "image_tag" {
  description = "Pinned RustFS server image tag; keep it aligned with the official chart release."
  type        = string
  default     = "1.0.7"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.image_tag))
    error_message = "image_tag must be a stable SemVer value such as '1.0.7'."
  }
}

variable "image_repository" {
  description = "RustFS server image repository."
  type        = string
  default     = "rustfs/rustfs"
}

variable "image_pull_policy" {
  description = "Kubernetes image pull policy for the pinned RustFS image."
  type        = string
  default     = "IfNotPresent"

  validation {
    condition     = contains(["Always", "IfNotPresent", "Never"], var.image_pull_policy)
    error_message = "image_pull_policy must be Always, IfNotPresent, or Never."
  }
}

# -----------------------------------------------------------------------------
# ClusterIP listeners
# -----------------------------------------------------------------------------

variable "api_port" {
  description = "ClusterIP Service port for the S3 API. No NodePort is created."
  type        = number
  default     = 9000

  validation {
    condition     = var.api_port >= 1 && var.api_port <= 65535 && floor(var.api_port) == var.api_port
    error_message = "api_port must be an integer TCP port from 1 to 65535."
  }
}

variable "console_port" {
  description = "ClusterIP Service port for the RustFS web console. No NodePort is created."
  type        = number
  default     = 9001

  validation {
    condition     = var.console_port >= 1 && var.console_port <= 65535 && floor(var.console_port) == var.console_port && var.console_port != var.api_port
    error_message = "console_port must be a distinct integer TCP port from 1 to 65535."
  }
}

variable "region" {
  description = "S3 region reported by RustFS to clients."
  type        = string
  default     = "us-east-1"
}

# -----------------------------------------------------------------------------
# Root credentials
# -----------------------------------------------------------------------------

variable "root_access_key" {
  description = "RustFS root access key. The local Nexus demo uses the value from the repository .env.example."
  type        = string
  sensitive   = true

  validation {
    condition = (
      can(regex("^[A-Z0-9]{3,128}$", var.root_access_key)) ||
      (var.allow_placeholder_access_key && var.root_access_key == "replace-with-rustfs-access-key")
    )
    error_message = "root_access_key must contain 3-128 uppercase ASCII letters or digits, unless the local placeholder is explicitly enabled."
  }
}

variable "allow_placeholder_access_key" {
  description = "Allow the exact .env.example access-key placeholder for a disposable local demo."
  type        = bool
  default     = false
}

variable "root_secret_key" {
  description = "RustFS root secret key. The local Nexus demo uses the value from the repository .env.example."
  type        = string
  sensitive   = true

  validation {
    condition     = length(var.root_secret_key) >= 8
    error_message = "root_secret_key must be at least 8 characters."
  }
}

variable "root_credentials_revision" {
  description = "Increment this value when rotating the write-only root credential Secret."
  type        = number
  default     = 1

  validation {
    condition     = var.root_credentials_revision >= 1 && floor(var.root_credentials_revision) == var.root_credentials_revision
    error_message = "root_credentials_revision must be a positive integer."
  }
}

# -----------------------------------------------------------------------------
# Persistence and resources
# -----------------------------------------------------------------------------

variable "storage_class" {
  description = "StorageClass for the RustFS data and log PVCs."
  type        = string
  default     = "local-path"
}

variable "storage_size" {
  description = "Requested size of the single-node RustFS data PVC."
  type        = string
  default     = "50Gi"
}

variable "log_storage_size" {
  description = "Requested size of the RustFS log PVC."
  type        = string
  default     = "1Gi"
}

variable "cpu_request" {
  description = "CPU request for the RustFS pod. No CPU limit is set so S3 operations are not throttled."
  type        = string
  default     = "100m"
}

variable "memory_request" {
  description = "Memory request for the RustFS pod."
  type        = string
  default     = "512Mi"
}

variable "memory_limit" {
  description = "Memory limit for the RustFS pod."
  type        = string
  default     = "2Gi"
}

# -----------------------------------------------------------------------------
# Optional OTLP metrics export
# -----------------------------------------------------------------------------

variable "otlp_endpoint" {
  description = "Optional OTLP/HTTP Collector base URL (for example http://otel-collector:4318); empty disables RustFS telemetry export."
  type        = string
  default     = ""

  validation {
    condition     = var.otlp_endpoint == "" || can(regex("^https?://[^[:space:]]+$", var.otlp_endpoint))
    error_message = "otlp_endpoint must be empty or an http(s) URL without whitespace."
  }
}

# -----------------------------------------------------------------------------
# Optional Tailscale Ingress (disabled for the initial ClusterIP-only stage)
# -----------------------------------------------------------------------------

variable "tailscale_ingress_enabled" {
  description = "Create the optional Tailscale Ingresses for the S3 API and Console. Disabled by default; Services stay ClusterIP."
  type        = bool
  default     = false
}

variable "tailscale_hostname_api" {
  description = "Short tailnet hostname for the RustFS S3 API Ingress."
  type        = string
  default     = "rustfs-api"
}

variable "tailscale_hostname_console" {
  description = "Short tailnet hostname for the RustFS Console Ingress."
  type        = string
  default     = "rustfs"
}

variable "tailscale_domain" {
  description = "Tailnet domain used to form external URL outputs; leave empty while Tailscale Ingress is disabled."
  type        = string
  default     = ""
}

variable "tailscale_ingress_class" {
  description = "IngressClass supplied by the Tailscale Kubernetes Operator."
  type        = string
  default     = "tailscale"
}
