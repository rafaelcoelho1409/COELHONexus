# =============================================================================
# Grafana Loki module inputs
# =============================================================================

variable "namespace" {
  description = "Kubernetes namespace for Loki."
  type        = string
  default     = "loki"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace)) && length(var.namespace) <= 63
    error_message = "namespace must be a valid Kubernetes namespace name of at most 63 characters."
  }
}

variable "release_name" {
  description = "Helm release name and Loki HTTP Service name."
  type        = string
  default     = "loki"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.release_name)) && length(var.release_name) <= 53
    error_message = "release_name must be a valid lowercase Helm/Kubernetes name of at most 53 characters."
  }
}

variable "image_tag" {
  description = "Pinned stable Grafana Loki image version, aligned with the upstream chart appVersion."
  type        = string
  default     = "3.7.11"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.image_tag))
    error_message = "image_tag must be a stable SemVer value such as '3.7.11'."
  }
}

variable "service_port" {
  description = "Loki HTTP API port exposed by its ClusterIP Service."
  type        = number
  default     = 3100

  validation {
    condition     = var.service_port >= 1 && var.service_port <= 65535 && floor(var.service_port) == var.service_port
    error_message = "service_port must be an integer TCP port from 1 to 65535."
  }
}

variable "storage_class" {
  description = "StorageClass for Loki's local WAL and working data."
  type        = string
  default     = "local-path"
}

variable "storage_size" {
  description = "Persistent volume capacity for Loki's local WAL and working data."
  type        = string
  default     = "10Gi"
}

variable "s3_endpoint" {
  description = "RustFS S3 endpoint including scheme, for example http://rustfs-svc.rustfs.svc.cluster.local:9000."
  type        = string

  validation {
    condition     = startswith(var.s3_endpoint, "http://") || startswith(var.s3_endpoint, "https://")
    error_message = "s3_endpoint must begin with http:// or https://."
  }
}

variable "s3_region" {
  description = "S3 region sent by Loki and the bucket bootstrap Job."
  type        = string
  default     = "us-east-1"
}

variable "s3_insecure" {
  description = "Use HTTP for the Thanos S3 client when RustFS has no TLS endpoint."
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

variable "chunks_bucket" {
  description = "RustFS bucket used for Loki log chunks and TSDB index objects."
  type        = string
  default     = "coelhonexus-loki-chunks"
}

variable "ruler_bucket" {
  description = "RustFS bucket used by Loki's ruler storage."
  type        = string
  default     = "coelhonexus-loki-ruler"
}

variable "retention_period" {
  description = "How long Loki retains log data in RustFS."
  type        = string
  default     = "720h"

  validation {
    condition     = can(regex("^[1-9][0-9]*(h|d|w|y)$", var.retention_period))
    error_message = "retention_period must be a positive duration such as 24h, 30d, or 4w."
  }
}

variable "cpu_request" {
  description = "CPU request for the Loki monolithic process. CPU is left unbounded."
  type        = string
  default     = "250m"
}

variable "memory_request" {
  description = "Memory request for the Loki monolithic process."
  type        = string
  default     = "512Mi"
}

variable "memory_limit" {
  description = "Memory limit for the Loki monolithic process."
  type        = string
  default     = "1Gi"
}

variable "servicemonitor_enabled" {
  description = "Create a ServiceMonitor for Prometheus Operator."
  type        = bool
  default     = true
}

variable "prometheus_release" {
  description = "Release label used by the Prometheus Operator ServiceMonitor selector."
  type        = string
  default     = "kube-prometheus-stack"
}

variable "helm_timeout" {
  description = "Maximum time Helm waits for Loki and its bucket bootstrap Job."
  type        = number
  default     = 900

  validation {
    condition     = var.helm_timeout >= 60 && floor(var.helm_timeout) == var.helm_timeout
    error_message = "helm_timeout must be an integer of at least 60 seconds."
  }
}
