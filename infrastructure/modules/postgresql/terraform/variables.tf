# =============================================================================
# PostgreSQL module inputs
# =============================================================================

variable "namespace" {
  description = "Kubernetes namespace for PostgreSQL and its supporting resources."
  type        = string
  default     = "postgresql"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace)) && length(var.namespace) <= 63
    error_message = "namespace must be a valid Kubernetes namespace name of at most 63 characters."
  }
}

variable "release_name" {
  description = "Helm release name and PostgreSQL Service name."
  type        = string
  default     = "postgresql"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.release_name)) && length(var.release_name) <= 53
    error_message = "release_name must be a valid lowercase Helm/Kubernetes name of at most 53 characters."
  }
}

variable "admin_user" {
  description = "Initial PostgreSQL superuser name."
  type        = string
  default     = "postgres"

  validation {
    condition     = can(regex("^[a-zA-Z_][a-zA-Z0-9_$]*$", var.admin_user))
    error_message = "admin_user must be a valid PostgreSQL role name."
  }
}

variable "default_database" {
  description = "Initial database created by the official PostgreSQL image."
  type        = string
  default     = "postgres"

  validation {
    condition     = can(regex("^[a-zA-Z_][a-zA-Z0-9_$]*$", var.default_database))
    error_message = "default_database must be a valid PostgreSQL database name."
  }
}

variable "admin_password" {
  description = "Initial PostgreSQL superuser password supplied by the local demo environment."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.admin_password) >= 8
    error_message = "admin_password must contain at least 8 characters."
  }
}

variable "admin_password_revision" {
  description = "Increment when updating the write-only Kubernetes credential Secret. Changing this does not alter an existing PostgreSQL role password; rotate it with SQL as well."
  type        = number
  default     = 1

  validation {
    condition     = var.admin_password_revision >= 1 && floor(var.admin_password_revision) == var.admin_password_revision
    error_message = "admin_password_revision must be a positive integer."
  }
}

variable "postgres_image_repository" {
  description = "Official PostgreSQL container image repository."
  type        = string
  default     = "postgres"
}

variable "postgres_image_tag" {
  description = "Pinned PostgreSQL patch release and Debian base image tag."
  type        = string
  default     = "18.7-bookworm"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+(-[a-z0-9]+)?$", var.postgres_image_tag))
    error_message = "postgres_image_tag must use a pinned major.minor version with an optional base image suffix, such as 18.7-bookworm."
  }
}

variable "service_port" {
  description = "ClusterIP TCP port for PostgreSQL clients. PostgreSQL's standard port 5432 is recommended."
  type        = number
  default     = 5432

  validation {
    condition     = var.service_port >= 1 && var.service_port <= 65535 && floor(var.service_port) == var.service_port
    error_message = "service_port must be an integer TCP port from 1 to 65535."
  }
}

variable "storage_class" {
  description = "StorageClass used by the PostgreSQL data volume."
  type        = string
  default     = "local-path"
}

variable "storage_size" {
  description = "Requested persistent volume size for PostgreSQL data."
  type        = string
  default     = "10Gi"
}

variable "cpu_request" {
  description = "CPU request for the PostgreSQL container."
  type        = string
  default     = "50m"
}

variable "memory_request" {
  description = "Memory request for the PostgreSQL container."
  type        = string
  default     = "512Mi"
}

variable "memory_limit" {
  description = "Memory limit for the PostgreSQL container."
  type        = string
  default     = "1Gi"
}

variable "servicemonitor_enabled" {
  description = "Create a Prometheus Operator ServiceMonitor. Its CRD must exist first."
  type        = bool
  default     = true
}

variable "prometheus_release" {
  description = "Release label selected by the Prometheus Operator for ServiceMonitors."
  type        = string
  default     = "kube-prometheus-stack"
}

variable "backup_enabled" {
  description = "Create a daily pg_dumpall backup CronJob that uploads to the configured S3-compatible endpoint."
  type        = bool
  default     = false
}

variable "backup_schedule" {
  description = "Backup CronJob schedule, interpreted as UTC."
  type        = string
  default     = "0 2 * * *"
}

variable "backup_retention" {
  description = "Number of dated PostgreSQL backup objects to retain in the target prefix."
  type        = number
  default     = 30

  validation {
    condition     = var.backup_retention >= 1 && floor(var.backup_retention) == var.backup_retention
    error_message = "backup_retention must be a positive whole number."
  }
}

variable "backup_endpoint" {
  description = "In-cluster S3-compatible endpoint URL, such as the RustFS Service DNS endpoint."
  type        = string
  default     = ""

  validation {
    condition     = var.backup_endpoint == "" || can(regex("^https?://[^[:space:]]+$", var.backup_endpoint))
    error_message = "backup_endpoint must be empty or an http(s) URL without whitespace."
  }
}

variable "backup_bucket" {
  description = "S3 bucket where PostgreSQL backups are stored. The CronJob creates it on first run if absent."
  type        = string
  default     = "backups"
}

variable "backup_prefix" {
  description = "Object prefix used for PostgreSQL backup files."
  type        = string
  default     = "postgresql"
}

variable "backup_region" {
  description = "AWS-compatible signing region used by the S3 client."
  type        = string
  default     = "us-east-1"
}

variable "backup_access_key" {
  description = "S3-compatible storage access key supplied by the local demo environment."
  type        = string
  sensitive   = true
  ephemeral   = true
  default     = ""

  validation {
    condition     = !var.backup_enabled || length(var.backup_access_key) > 0
    error_message = "backup_access_key is required when backup_enabled is true."
  }
}

variable "backup_secret_key" {
  description = "S3-compatible storage secret key supplied by the local demo environment."
  type        = string
  sensitive   = true
  ephemeral   = true
  default     = ""

  validation {
    condition     = !var.backup_enabled || length(var.backup_secret_key) > 0
    error_message = "backup_secret_key is required when backup_enabled is true."
  }
}

variable "backup_credentials_revision" {
  description = "Increment when rotating the write-only S3 credential Secret."
  type        = number
  default     = 1

  validation {
    condition     = var.backup_credentials_revision >= 1 && floor(var.backup_credentials_revision) == var.backup_credentials_revision
    error_message = "backup_credentials_revision must be a positive integer."
  }
}

variable "tailscale_service_enabled" {
  description = "Create a separate Tailscale LoadBalancer Service for TCP access. Keep disabled until tailnet access is intentionally enabled."
  type        = bool
  default     = false
}

variable "tailscale_hostname" {
  description = "Hostname registered by the optional Tailscale TCP Service."
  type        = string
  default     = "postgresql"
}
