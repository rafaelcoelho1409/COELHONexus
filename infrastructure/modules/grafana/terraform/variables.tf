# Grafana module inputs.

variable "namespace" {
  description = "Kubernetes namespace for Grafana."
  type        = string
  default     = "grafana"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace)) && length(var.namespace) <= 63
    error_message = "namespace must be a valid Kubernetes namespace name of at most 63 characters."
  }
}

variable "release_name" {
  description = "Helm release and Grafana ClusterIP Service name."
  type        = string
  default     = "grafana"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.release_name)) && length(var.release_name) <= 53
    error_message = "release_name must be a valid lowercase Helm/Kubernetes name of at most 53 characters."
  }
}

variable "service_port" {
  description = "Grafana ClusterIP HTTP port. The native Grafana listener uses TCP/3000."
  type        = number
  default     = 3000

  validation {
    condition     = var.service_port >= 1 && var.service_port <= 65535 && floor(var.service_port) == var.service_port
    error_message = "service_port must be a valid TCP port number."
  }
}

variable "admin_password" {
  description = "Grafana initial admin password supplied by the local demo environment."
  type        = string
  sensitive   = true
}

variable "admin_password_revision" {
  description = "Increment when updating the write-only Grafana admin Secret. Grafana must also be updated through its CLI after initial account creation."
  type        = number
  default     = 1

  validation {
    condition     = var.admin_password_revision >= 1 && floor(var.admin_password_revision) == var.admin_password_revision
    error_message = "admin_password_revision must be a positive integer."
  }
}

variable "grafana_database_password" {
  description = "Password for the dedicated Grafana PostgreSQL role in the local demo environment."
  type        = string
  sensitive   = true
}

variable "valkey_auth_password" {
  description = "Existing Valkey default-user password used by Grafana remote_cache."
  type        = string
  sensitive   = true

  validation {
    condition     = !strcontains(var.valkey_auth_password, ",")
    error_message = "valkey_auth_password cannot contain a comma because Grafana's Redis remote-cache connection string uses commas as field separators."
  }
}

variable "credentials_revision" {
  description = "Increment when rotating the Grafana PostgreSQL or Valkey password Secret."
  type        = number
  default     = 1

  validation {
    condition     = var.credentials_revision >= 1 && floor(var.credentials_revision) == var.credentials_revision
    error_message = "credentials_revision must be a positive integer."
  }
}

variable "postgres_admin_user" {
  description = "Existing PostgreSQL administrator role used only by the bootstrap hook."
  type        = string
  default     = "postgres"
}

variable "postgres_admin_password" {
  description = "Existing PostgreSQL administrator password from the PostgreSQL dependency output."
  type        = string
  sensitive   = true
}

variable "postgres_admin_password_revision" {
  description = "Increment when rotating the PostgreSQL administrator password copied to the Grafana bootstrap Secret."
  type        = number
  default     = 1

  validation {
    condition     = var.postgres_admin_password_revision >= 1 && floor(var.postgres_admin_password_revision) == var.postgres_admin_password_revision
    error_message = "postgres_admin_password_revision must be a positive integer."
  }
}

variable "postgres_host" {
  description = "In-cluster PostgreSQL Service DNS name."
  type        = string
  default     = "postgresql.postgresql.svc.cluster.local"
}

variable "postgres_port" {
  description = "PostgreSQL Service TCP port."
  type        = number
  default     = 5432
}

variable "grafana_database_name" {
  description = "Dedicated PostgreSQL database created for Grafana."
  type        = string
  default     = "grafana"

  validation {
    condition     = can(regex("^[a-z_][a-z0-9_]*$", var.grafana_database_name))
    error_message = "grafana_database_name must contain only lowercase letters, digits, and underscores and start with a letter or underscore."
  }
}

variable "grafana_database_user" {
  description = "Dedicated PostgreSQL role created for Grafana."
  type        = string
  default     = "grafana"

  validation {
    condition     = can(regex("^[a-z_][a-z0-9_]*$", var.grafana_database_user))
    error_message = "grafana_database_user must contain only lowercase letters, digits, and underscores and start with a letter or underscore."
  }
}

variable "valkey_host" {
  description = "In-cluster Valkey Service DNS name."
  type        = string
  default     = "valkey.valkey.svc.cluster.local"
}

variable "valkey_port" {
  description = "Valkey Service TCP port."
  type        = number
  default     = 6379
}

variable "valkey_database" {
  description = "Valkey logical database reserved for Grafana's remote authentication cache."
  type        = number
  default     = 5

  validation {
    condition     = var.valkey_database >= 0 && floor(var.valkey_database) == var.valkey_database
    error_message = "valkey_database must be a non-negative integer."
  }
}

variable "mimir_url" {
  description = "Mimir Prometheus-compatible query URL used by the Grafana datasource."
  type        = string
  default     = "http://mimir.mimir.svc.cluster.local:8080/prometheus"
}

variable "loki_url" {
  description = "Loki HTTP API URL used by the Grafana datasource."
  type        = string
  default     = "http://loki.loki.svc.cluster.local:3100"
}

variable "grafana_cpu_request" {
  description = "Grafana container CPU request."
  type        = string
  default     = "100m"
}

variable "grafana_memory_request" {
  description = "Grafana container memory request."
  type        = string
  default     = "256Mi"
}

variable "grafana_memory_limit" {
  description = "Grafana container memory limit."
  type        = string
  default     = "512Mi"
}

variable "servicemonitor_enabled" {
  description = "Create the Grafana chart's ServiceMonitor for Prometheus Operator-compatible scraping."
  type        = bool
  default     = true
}

variable "prometheus_release" {
  description = "Release label matched by the installed Prometheus Operator."
  type        = string
  default     = "kube-prometheus-stack"
}

variable "dashboard_provisioning_enabled" {
  description = "Fetch the curated dashboard catalog from Grafana.com during planning and include it in the Helm release. Disable for offline operation."
  type        = bool
  default     = true
}

variable "tailscale_ingress_enabled" {
  description = "Create the optional Tailscale Ingress. Keep false until the Tailscale operator is intentionally enabled for this cluster."
  type        = bool
  default     = false
}

variable "tailscale_hostname" {
  description = "Short Tailscale hostname used by the optional Grafana Ingress."
  type        = string
  default     = "grafana"
}

variable "tailscale_domain" {
  description = "Tailnet DNS domain used by the optional Grafana Ingress."
  type        = string
  default     = ""
}

variable "tailscale_ingress_class" {
  description = "IngressClass supplied by the Tailscale operator."
  type        = string
  default     = "tailscale"
}

variable "helm_timeout" {
  description = "Maximum time Helm waits for Grafana and the PostgreSQL bootstrap Job."
  type        = number
  default     = 900

  validation {
    condition     = var.helm_timeout >= 60 && floor(var.helm_timeout) == var.helm_timeout
    error_message = "helm_timeout must be an integer of at least 60 seconds."
  }
}
