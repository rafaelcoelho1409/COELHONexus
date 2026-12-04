# =============================================================================
# Neo4j module inputs
# =============================================================================

variable "namespace" {
  description = "Kubernetes namespace for Neo4j and its module-owned resources."
  type        = string
  default     = "neo4j"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace)) && length(var.namespace) <= 63
    error_message = "namespace must be a valid lowercase Kubernetes namespace name of at most 63 characters."
  }
}

variable "release_name" {
  description = "Helm release and primary Neo4j ClusterIP Service name."
  type        = string
  default     = "neo4j"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.release_name)) && length(var.release_name) <= 53
    error_message = "release_name must be a valid lowercase Helm/Kubernetes name of at most 53 characters."
  }
}

variable "image_tag" {
  description = "Pinned Neo4j Community Edition image tag. Keep aligned with the official Helm chart release."
  type        = string
  default     = "2026.10.2"

  validation {
    condition     = can(regex("^[0-9]{4}\\.[0-9]{2}\\.[0-9]+$", var.image_tag))
    error_message = "image_tag must use Neo4j's calendar version format, for example '2026.10.2'."
  }
}

variable "neo4j_password" {
  description = "Initial password for the built-in neo4j user, supplied by the local demo environment."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.neo4j_password) >= 16 && var.neo4j_password != "neo4j"
    error_message = "neo4j_password must contain at least 16 characters and cannot be the default password 'neo4j'."
  }
}

variable "neo4j_password_revision" {
  description = "Increment when rotating the write-only Kubernetes authentication Secret."
  type        = number
  default     = 1

  validation {
    condition     = var.neo4j_password_revision >= 1 && floor(var.neo4j_password_revision) == var.neo4j_password_revision
    error_message = "neo4j_password_revision must be a positive integer."
  }
}

variable "storage_class" {
  description = "StorageClass used for Neo4j's persistent data volume."
  type        = string
  default     = "local-path"
}

variable "storage_size" {
  description = "Requested size of Neo4j's persistent data volume."
  type        = string
  default     = "10Gi"
}

variable "cpu_request" {
  description = "CPU request for the single Neo4j Community Edition server; upstream minimum is 500m."
  type        = string
  default     = "500m"
}

variable "cpu_limit" {
  description = "CPU limit for the Neo4j server."
  type        = string
  default     = "2"
}

variable "memory_request" {
  description = "Memory request for the Neo4j server; upstream chart minimum is 2Gi."
  type        = string
  default     = "3Gi"
}

variable "memory_limit" {
  description = "Memory limit for Neo4j. Leave room for JVM heap, page cache, and native process overhead."
  type        = string
  default     = "3Gi"
}

variable "heap_initial_size" {
  description = "Initial Java heap size."
  type        = string
  default     = "1G"
}

variable "heap_max_size" {
  description = "Maximum Java heap size."
  type        = string
  default     = "1G"
}

variable "pagecache_size" {
  description = "Neo4j page cache size."
  type        = string
  default     = "512m"
}

variable "tailscale_ingress_enabled" {
  description = "Create an optional Tailscale Ingress for the Neo4j Browser HTTP interface. Keep false for ClusterIP-only access."
  type        = bool
  default     = false
}

variable "tailscale_hostname" {
  description = "Hostname label for the optional Tailscale Browser Ingress."
  type        = string
  default     = "neo4j"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.tailscale_hostname)) && length(var.tailscale_hostname) <= 63
    error_message = "tailscale_hostname must be a DNS-style hostname label of at most 63 characters."
  }
}

variable "tailscale_domain" {
  description = "Tailnet DNS domain used by the optional Tailscale Browser Ingress."
  type        = string
  default     = ""
}

variable "tailscale_ingress_class" {
  description = "IngressClass used by the optional Tailscale Ingress."
  type        = string
  default     = "tailscale"
}

variable "helm_timeout" {
  description = "Maximum time to wait for the Neo4j Helm release to become ready."
  type        = number
  default     = 900

  validation {
    condition     = var.helm_timeout >= 60 && floor(var.helm_timeout) == var.helm_timeout
    error_message = "helm_timeout must be an integer number of seconds of at least 60."
  }
}
