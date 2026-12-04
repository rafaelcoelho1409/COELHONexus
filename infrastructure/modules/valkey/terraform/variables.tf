# =============================================================================
# Valkey module inputs
# =============================================================================

variable "namespace" {
  description = "Kubernetes namespace for Valkey and its module-owned resources."
  type        = string
  default     = "valkey"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace)) && length(var.namespace) <= 63
    error_message = "namespace must be a valid Kubernetes namespace name of at most 63 characters."
  }
}

variable "release_name" {
  description = "Helm release and primary Valkey ClusterIP Service name."
  type        = string
  default     = "valkey"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.release_name)) && length(var.release_name) <= 53
    error_message = "release_name must be a valid lowercase Helm name of at most 53 characters."
  }
}

variable "image_tag" {
  description = "Pinned Valkey server image tag."
  type        = string
  default     = "9.2.1"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.image_tag))
    error_message = "image_tag must be a stable SemVer value such as '9.2.1'."
  }
}

variable "exporter_image_tag" {
  description = "Pinned redis_exporter image tag; the exporter supports Valkey."
  type        = string
  default     = "v1.99.0"

  validation {
    condition     = can(regex("^v[0-9]+\\.[0-9]+\\.[0-9]+$", var.exporter_image_tag))
    error_message = "exporter_image_tag must be a stable version such as 'v1.99.0'."
  }
}

variable "service_port" {
  description = "ClusterIP TCP port for Valkey's RESP protocol. Keep the standard port 6379 unless a client constraint requires otherwise."
  type        = number
  default     = 6379

  validation {
    condition     = var.service_port >= 1 && var.service_port <= 65535 && floor(var.service_port) == var.service_port
    error_message = "service_port must be an integer TCP port from 1 to 65535."
  }
}

variable "storage_class" {
  description = "StorageClass for the standalone Valkey data volume."
  type        = string
  default     = "local-path"
}

variable "storage_size" {
  description = "Requested persistent volume size for Valkey data."
  type        = string
  default     = "5Gi"
}

variable "cpu_request" {
  description = "CPU request for the Valkey server container."
  type        = string
  default     = "25m"
}

variable "memory_request" {
  description = "Memory request for the Valkey server container."
  type        = string
  default     = "256Mi"
}

variable "memory_limit" {
  description = "Memory limit for the Valkey server container; leave headroom above maxmemory for process and persistence overhead."
  type        = string
  default     = "512Mi"
}

variable "auth_password" {
  description = "Password for the Valkey default ACL user. The local Nexus configuration uses the public demo value from env.hcl."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.auth_password) >= 8
    error_message = "auth_password must contain at least 8 characters."
  }
}

variable "auth_password_revision" {
  description = "Increment when updating the write-only Kubernetes ACL Secret."
  type        = number
  default     = 1

  validation {
    condition     = var.auth_password_revision >= 1 && floor(var.auth_password_revision) == var.auth_password_revision
    error_message = "auth_password_revision must be a positive integer."
  }
}

variable "servicemonitor_enabled" {
  description = "Create a Prometheus Operator ServiceMonitor. Its CRD must be installed first."
  type        = bool
  default     = true
}

variable "prometheus_release" {
  description = "Release label selected by the Prometheus Operator for ServiceMonitors."
  type        = string
  default     = "kube-prometheus-stack"
}

variable "tailscale_service_enabled" {
  description = "Create a separate Tailscale L3 Service for TCP access. Keep false for ClusterIP-only access."
  type        = bool
  default     = false
}

variable "tailscale_hostname" {
  description = "Tailnet hostname assigned to the optional Tailscale TCP Service."
  type        = string
  default     = "valkey"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.tailscale_hostname)) && length(var.tailscale_hostname) <= 63
    error_message = "tailscale_hostname must be a DNS-style hostname label of at most 63 characters."
  }
}
