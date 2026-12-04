variable "namespace" {
  description = "Namespace containing the Elasticsearch ECK resource."
  type        = string
  default     = "elasticsearch"
}

variable "release_name" {
  description = "Helm release name and Elasticsearch resource name."
  type        = string
  default     = "elasticsearch"
}

variable "operator_release_name" {
  description = "Helm release name for the cluster-wide ECK operator."
  type        = string
  default     = "eck-operator"
}

variable "operator_namespace" {
  description = "Namespace where the cluster-wide ECK operator runs."
  type        = string
  default     = "elastic-system"
}

variable "operator_chart_version" {
  description = "Pinned Elastic Cloud on Kubernetes operator chart version."
  type        = string
  default     = "3.5.0"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.operator_chart_version))
    error_message = "operator_chart_version must be a semantic version."
  }
}

variable "elasticsearch_version" {
  description = "Pinned Elasticsearch patch release. Keep Kibana on the same version."
  type        = string
  default     = "9.5.7"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.elasticsearch_version))
    error_message = "elasticsearch_version must be a semantic version."
  }
}

variable "storage_class" {
  description = "StorageClass used by the Elasticsearch data PVC."
  type        = string
  default     = "local-path"
}

variable "storage_size" {
  description = "Persistent volume capacity requested for the single Elasticsearch node."
  type        = string
  default     = "10Gi"
}

variable "cpu_request" {
  description = "Elasticsearch CPU request. No CPU limit is set to avoid Kubernetes CPU throttling."
  type        = string
  default     = "500m"
}

variable "memory_request" {
  description = "Elasticsearch memory request."
  type        = string
  default     = "2Gi"
}

variable "memory_limit" {
  description = "Elasticsearch memory limit; ECK derives the JVM heap from available memory."
  type        = string
  default     = "2Gi"
}

variable "rustfs_endpoint" {
  description = "In-cluster RustFS S3 API URL used for snapshots."
  type        = string
  default     = "http://rustfs-svc.rustfs.svc.cluster.local:9000"

  validation {
    condition     = can(regex("^http://[^[:space:]]+$", var.rustfs_endpoint))
    error_message = "rustfs_endpoint must be an in-cluster HTTP S3 endpoint URL."
  }
}

variable "rustfs_region" {
  description = "S3 signing region used by RustFS and Elasticsearch."
  type        = string
  default     = "us-east-1"
}

variable "rustfs_access_key" {
  description = "S3-compatible storage access key supplied by the local demo environment."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "rustfs_secret_key" {
  description = "S3-compatible storage secret key supplied by the local demo environment."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "elastic_password" {
  description = "Deterministic local demo password for ECK's built-in elastic user."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.elastic_password) >= 8
    error_message = "elastic_password must contain at least 8 characters."
  }
}

variable "elastic_password_revision" {
  description = "Increment when rotating the built-in elastic user's password."
  type        = number
  default     = 1

  validation {
    condition     = var.elastic_password_revision >= 1 && floor(var.elastic_password_revision) == var.elastic_password_revision
    error_message = "elastic_password_revision must be a positive integer."
  }
}

variable "rustfs_credentials_revision" {
  description = "Increment to rewrite the write-only RustFS credential Secrets."
  type        = number
  default     = 1

  validation {
    condition     = var.rustfs_credentials_revision >= 1 && floor(var.rustfs_credentials_revision) == var.rustfs_credentials_revision
    error_message = "rustfs_credentials_revision must be a positive integer."
  }
}

variable "alloy_monitoring_password" {
  description = "Hex-encoded password for the dedicated read-only Alloy monitoring user in the local demo environment."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = can(regex("^[A-Fa-f0-9]{64}$", var.alloy_monitoring_password))
    error_message = "alloy_monitoring_password must be 64 hexadecimal characters (for example, generated with openssl rand -hex 32)."
  }
}

variable "alloy_monitoring_password_revision" {
  description = "Increment to rotate the password assigned to Alloy's Elasticsearch monitoring user."
  type        = number
  default     = 1

  validation {
    condition     = var.alloy_monitoring_password_revision >= 1 && floor(var.alloy_monitoring_password_revision) == var.alloy_monitoring_password_revision
    error_message = "alloy_monitoring_password_revision must be a positive integer."
  }
}

variable "backup_bucket" {
  description = "Dedicated RustFS bucket for Elasticsearch snapshots."
  type        = string
  default     = "elasticsearch-backups"
}

variable "snapshot_repository" {
  description = "Elasticsearch snapshot repository name."
  type        = string
  default     = "rustfs-snapshots"
}

variable "snapshot_policy" {
  description = "Elasticsearch SLM policy identifier."
  type        = string
  default     = "coelhonexus-snapshots"
}

variable "snapshot_schedule" {
  description = "Elasticsearch SLM schedule in Quartz cron syntax."
  type        = string
  default     = "0 30 */6 * * ?"
}

variable "snapshot_retention" {
  description = "How long SLM keeps snapshots."
  type        = string
  default     = "30d"
}

variable "prometheus_release" {
  description = "Release label for the ECK operator ServiceMonitor."
  type        = string
  default     = "kube-prometheus-stack"
}

variable "tailscale_ingress_enabled" {
  description = "Create an optional Tailscale Ingress for the Elasticsearch HTTP API."
  type        = bool
  default     = false
}

variable "tailscale_hostname" {
  description = "Short Tailscale hostname for the optional Elasticsearch API Ingress."
  type        = string
  default     = "elasticsearch"
}

variable "tailscale_domain" {
  description = "Tailnet DNS suffix."
  type        = string
  default     = ""
}

variable "tailscale_ingress_class" {
  description = "IngressClass provided by the Tailscale operator."
  type        = string
  default     = "tailscale"
}

variable "helm_timeout" {
  description = "Maximum wait for ECK and the Elasticsearch Helm release."
  type        = number
  default     = 1800
}
