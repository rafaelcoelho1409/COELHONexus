# =============================================================================
# Grafana Tempo module inputs
# =============================================================================

variable "namespace" {
  description = "Kubernetes namespace for Tempo."
  type        = string
  default     = "tempo"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace)) && length(var.namespace) <= 63
    error_message = "namespace must be a valid Kubernetes namespace name of at most 63 characters."
  }
}

variable "release_name" {
  description = "Helm release and Tempo ClusterIP Service name."
  type        = string
  default     = "tempo"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.release_name)) && length(var.release_name) <= 53
    error_message = "release_name must be a valid lowercase Helm/Kubernetes name of at most 53 characters."
  }
}

variable "image_tag" {
  description = "Pinned Grafana Tempo server image version aligned with the chart's appVersion."
  type        = string
  default     = "3.1.1"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.image_tag))
    error_message = "image_tag must be a stable SemVer value such as '3.1.1'."
  }
}

variable "s3_endpoint" {
  description = "RustFS S3 API endpoint including scheme, for example http://rustfs-svc.rustfs.svc.cluster.local:9000."
  type        = string

  validation {
    condition     = startswith(var.s3_endpoint, "http://") || startswith(var.s3_endpoint, "https://")
    error_message = "s3_endpoint must begin with http:// or https://."
  }
}

variable "s3_region" {
  description = "S3 signing region sent by Tempo and the bucket bootstrap Job."
  type        = string
  default     = "us-east-1"
}

variable "s3_insecure" {
  description = "Use HTTP for the S3 client when RustFS has no TLS endpoint."
  type        = bool
  default     = true
}

variable "s3_access_key" {
  description = "S3-compatible storage access key supplied by the local demo environment."
  type        = string
  sensitive   = true
}

variable "s3_secret_key" {
  description = "S3-compatible storage secret key supplied by the local demo environment."
  type        = string
  sensitive   = true
}

variable "s3_credentials_revision" {
  description = "Increment when rotating the write-only RustFS credentials Secret."
  type        = number
  default     = 1

  validation {
    condition     = var.s3_credentials_revision >= 1 && floor(var.s3_credentials_revision) == var.s3_credentials_revision
    error_message = "s3_credentials_revision must be a positive integer."
  }
}

variable "traces_bucket" {
  description = "RustFS bucket used by Tempo for trace blocks."
  type        = string
  default     = "coelhonexus-tempo-traces"

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", var.traces_bucket))
    error_message = "traces_bucket must be a valid 3-63 character S3 bucket name."
  }
}

variable "retention_period" {
  description = "Tempo trace block retention as a Go duration, such as 720h (30 days)."
  type        = string
  default     = "720h"

  validation {
    condition     = can(regex("^[1-9][0-9]*(h|m|s)$", var.retention_period))
    error_message = "retention_period must be a positive Go duration such as 24h, 720h, or 1800s."
  }
}

variable "mimir_remote_write_url" {
  description = "Mimir Prometheus remote-write endpoint used for Tempo span and service-graph metrics."
  type        = string
  default     = "http://mimir.mimir.svc.cluster.local:8080/api/v1/push"

  validation {
    condition     = startswith(var.mimir_remote_write_url, "http://") || startswith(var.mimir_remote_write_url, "https://")
    error_message = "mimir_remote_write_url must begin with http:// or https://."
  }
}

variable "storage_class" {
  description = "StorageClass for Tempo's WAL and metrics-generator working data."
  type        = string
  default     = "local-path"
}

variable "storage_size" {
  description = "Persistent volume capacity for Tempo's WAL and metrics-generator data."
  type        = string
  default     = "10Gi"
}

variable "cpu_request" {
  description = "CPU request for the single Tempo monolithic process. CPU is left unbounded."
  type        = string
  default     = "250m"
}

variable "memory_request" {
  description = "Memory request for the Tempo monolithic process."
  type        = string
  default     = "512Mi"
}

variable "memory_limit" {
  description = "Memory limit for the Tempo monolithic process."
  type        = string
  default     = "1Gi"
}

variable "servicemonitor_enabled" {
  description = "Create a ServiceMonitor for the Prometheus Operator."
  type        = bool
  default     = true
}

variable "prometheus_release" {
  description = "Release label used by the Prometheus Operator ServiceMonitor selector."
  type        = string
  default     = "kube-prometheus-stack"
}

variable "helm_timeout" {
  description = "Maximum time Helm waits for Tempo and its RustFS bucket bootstrap Job."
  type        = number
  default     = 900

  validation {
    condition     = var.helm_timeout >= 60 && floor(var.helm_timeout) == var.helm_timeout
    error_message = "helm_timeout must be an integer of at least 60 seconds."
  }
}
