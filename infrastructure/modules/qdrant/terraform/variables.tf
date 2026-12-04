# =============================================================================
# Qdrant module inputs
# =============================================================================

variable "namespace" {
  description = "Kubernetes namespace for Qdrant and its module-owned resources."
  type        = string
  default     = "qdrant"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace)) && length(var.namespace) <= 63
    error_message = "namespace must be a valid Kubernetes namespace name of at most 63 characters."
  }
}

variable "release_name" {
  description = "Helm release and Qdrant ClusterIP Service name."
  type        = string
  default     = "qdrant"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.release_name)) && length(var.release_name) <= 53
    error_message = "release_name must be a valid lowercase Helm/Kubernetes name of at most 53 characters."
  }
}

variable "image_tag" {
  description = "Pinned Qdrant server image version; keep aligned with the official chart release."
  type        = string
  default     = "v1.20.2"

  validation {
    condition     = can(regex("^v[0-9]+\\.[0-9]+\\.[0-9]+$", var.image_tag))
    error_message = "image_tag must be a stable version such as 'v1.20.2'."
  }
}

variable "http_port" {
  description = "ClusterIP TCP port for Qdrant REST API and dashboard; 6333 is the upstream default."
  type        = number
  default     = 6333

  validation {
    condition     = var.http_port >= 1 && var.http_port <= 65535 && floor(var.http_port) == var.http_port
    error_message = "http_port must be an integer TCP port from 1 to 65535."
  }
}

variable "grpc_port" {
  description = "ClusterIP TCP port for Qdrant gRPC; 6334 is the upstream default."
  type        = number
  default     = 6334

  validation {
    condition     = var.grpc_port >= 1 && var.grpc_port <= 65535 && floor(var.grpc_port) == var.grpc_port && var.grpc_port != var.http_port
    error_message = "grpc_port must be a distinct integer TCP port from 1 to 65535."
  }
}

variable "storage_class" {
  description = "StorageClass for Qdrant data and local snapshot working files."
  type        = string
  default     = "local-path"
}

variable "storage_size" {
  description = "Persistent volume size for Qdrant collection data."
  type        = string
  default     = "10Gi"
}

variable "snapshot_storage_size" {
  description = "Separate persistent volume size for snapshot working files."
  type        = string
  default     = "10Gi"
}

variable "cpu_request" {
  description = "CPU request for the single Qdrant server. CPU is left unbounded."
  type        = string
  default     = "500m"
}

variable "memory_request" {
  description = "Memory request for the single Qdrant server. Increase with the vector corpus and indexing workload."
  type        = string
  default     = "1Gi"
}

variable "memory_limit" {
  description = "Memory limit for Qdrant; vector/index memory requirements depend on corpus size and payload configuration."
  type        = string
  default     = "4Gi"
}

variable "s3_endpoint" {
  description = "RustFS S3 API endpoint including scheme, normally supplied by the RustFS dev unit output."
  type        = string

  validation {
    condition     = startswith(var.s3_endpoint, "http://") || startswith(var.s3_endpoint, "https://")
    error_message = "s3_endpoint must begin with http:// or https://."
  }
}

variable "s3_region" {
  description = "S3 region Qdrant and the bucket bootstrap job use."
  type        = string
  default     = "us-east-1"
}

variable "s3_access_key" {
  description = "S3-compatible storage access key supplied by the local demo environment."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "s3_secret_key" {
  description = "S3-compatible storage secret key supplied by the local demo environment."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "snapshot_bucket" {
  description = "Existing/shared RustFS bucket that stores Qdrant collection snapshots."
  type        = string
  default     = "backups"

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.snapshot_bucket))
    error_message = "snapshot_bucket must be a valid lowercase S3 bucket name."
  }
}

variable "snapshot_prefix" {
  description = "Qdrant-owned prefix inside the shared RustFS bucket."
  type        = string
  default     = "qdrant"

  validation {
    condition     = trim(var.snapshot_prefix, "/") != "" && !strcontains(var.snapshot_prefix, "..")
    error_message = "snapshot_prefix must be non-empty and must not contain '..'."
  }
}

variable "api_credentials" {
  description = "Distinct Qdrant read/write and read-only API keys for the local demo environment."
  type = object({
    api_key           = string
    read_only_api_key = string
  })
  sensitive = true
  ephemeral = true

  validation {
    condition = length(var.api_credentials.api_key) >= 16 && length(var.api_credentials.read_only_api_key) >= 16 && (
      var.api_credentials.api_key != var.api_credentials.read_only_api_key
    )
    error_message = "Qdrant API keys must each contain at least 16 characters and must be different."
  }
}

variable "credentials_revision" {
  description = "Increment whenever any Qdrant API or RustFS credential changes, forcing Secret writes and pod restarts."
  type        = number
  default     = 1

  validation {
    condition     = var.credentials_revision >= 1 && floor(var.credentials_revision) == var.credentials_revision
    error_message = "credentials_revision must be a positive integer."
  }
}

variable "snapshot_backup_enabled" {
  description = "Run the scheduled Qdrant snapshot-and-retention CronJob."
  type        = bool
  default     = true
}

variable "backup_schedule" {
  description = "Cron schedule for collection snapshots; defaults to every six hours."
  type        = string
  default     = "30 */6 * * *"
}

variable "snapshot_retention_count" {
  description = "Number of latest collection snapshots retained in RustFS."
  type        = number
  default     = 20

  validation {
    condition     = var.snapshot_retention_count >= 1 && floor(var.snapshot_retention_count) == var.snapshot_retention_count
    error_message = "snapshot_retention_count must be a positive integer."
  }
}

variable "servicemonitor_enabled" {
  description = "Create a ServiceMonitor for Alloy to scrape Qdrant metrics and send them to Mimir."
  type        = bool
  default     = true
}

variable "prometheus_release" {
  description = "Release label used by the ServiceMonitor convention in the upgraded modules."
  type        = string
  default     = "kube-prometheus-stack"
}

variable "scrape_interval" {
  description = "Prometheus scrape interval for Qdrant metrics."
  type        = string
  default     = "30s"
}

variable "scrape_timeout" {
  description = "Prometheus scrape timeout for Qdrant metrics."
  type        = string
  default     = "10s"
}

variable "tailscale_ingress_enabled" {
  description = "Create the optional Tailscale Ingress for the Qdrant dashboard and REST API. Keep false for ClusterIP-only access."
  type        = bool
  default     = false
}

variable "tailscale_hostname" {
  description = "Short tailnet hostname for the optional web Ingress."
  type        = string
  default     = "qdrant"
}

variable "tailscale_domain" {
  description = "Tailnet DNS domain from the dev environment configuration."
  type        = string
  default     = ""
}

variable "tailscale_ingress_class" {
  description = "IngressClass for the optional Tailscale Ingress."
  type        = string
  default     = "tailscale"
}

variable "helm_timeout" {
  description = "Maximum time Helm waits for Qdrant, including the RustFS bucket hook."
  type        = number
  default     = 900

  validation {
    condition     = var.helm_timeout >= 60 && floor(var.helm_timeout) == var.helm_timeout
    error_message = "helm_timeout must be an integer of at least 60 seconds."
  }
}
