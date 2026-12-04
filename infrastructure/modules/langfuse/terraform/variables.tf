# =============================================================================
# Langfuse module inputs
# =============================================================================

variable "namespace" {
  description = "Kubernetes namespace for Langfuse and its credentials."
  type        = string
  default     = "langfuse"
}

variable "kubeconfig_path" {
  description = "Kubeconfig path used to wait for the ClickHouse Operator and cert-manager CRDs before installing Langfuse."
  type        = string
}

variable "release_name" {
  description = "Helm release and Langfuse web Service name prefix."
  type        = string
  default     = "langfuse"
}

variable "image_tag" {
  description = "Pinned Langfuse application image tag."
  type        = string
  default     = "4.91.0"
}

variable "clickhouse_operator_chart_version" {
  description = "Pinned ClickHouse Operator Helm chart version."
  type        = string
  default     = "0.0.8"
}

variable "clickhouse_image_tag" {
  description = "Pinned ClickHouse and Keeper image version; use an LTS version compatible with Langfuse v4."
  type        = string
  default     = "26.8.36.3"
}

variable "service_port" {
  description = "ClusterIP TCP port for the Langfuse web UI and API."
  type        = number
  default     = 3000

  validation {
    condition     = var.service_port >= 1 && var.service_port <= 65535 && floor(var.service_port) == var.service_port
    error_message = "service_port must be an integer TCP port from 1 to 65535."
  }
}

variable "nextauth_url" {
  description = "Canonical Langfuse URL. Keep localhost for port-forward access; use the Tailscale URL when ingress is enabled."
  type        = string
  default     = "http://localhost:3000"

  validation {
    condition     = can(regex("^https?://[^[:space:]]+$", var.nextauth_url))
    error_message = "nextauth_url must be an http(s) URL without whitespace."
  }
}

variable "alloy_otlp_http_endpoint" {
  description = "In-cluster OTLP/HTTP endpoint where Langfuse exports its own traces to Alloy."
  type        = string
  default     = "http://alloy.alloy.svc.cluster.local:4318"

  validation {
    condition     = can(regex("^https?://[^[:space:]]+$", var.alloy_otlp_http_endpoint))
    error_message = "alloy_otlp_http_endpoint must be an http(s) URL without whitespace."
  }
}

# PostgreSQL — external COELHONexus PostgreSQL module.
variable "postgres_host" {
  description = "PostgreSQL Service DNS name."
  type        = string
}

variable "postgres_port" {
  description = "PostgreSQL Service port."
  type        = number
  default     = 5432
}

variable "postgres_database" {
  description = "Dedicated Langfuse PostgreSQL database."
  type        = string
  default     = "langfuse"

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{0,62}$", var.postgres_database))
    error_message = "postgres_database must be a lowercase PostgreSQL identifier."
  }
}

variable "postgres_user" {
  description = "Dedicated PostgreSQL role used by Langfuse."
  type        = string
  default     = "langfuse"

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{0,62}$", var.postgres_user))
    error_message = "postgres_user must be a lowercase PostgreSQL role name."
  }
}

variable "postgres_password" {
  description = "Dedicated Langfuse PostgreSQL password."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.postgres_password) >= 16
    error_message = "postgres_password must contain at least 16 characters."
  }
}

variable "postgres_admin_user" {
  description = "PostgreSQL administrator used only by the idempotent bootstrap Job."
  type        = string
  default     = "postgres"
}

variable "postgres_admin_password" {
  description = "PostgreSQL administrator password for the bootstrap Job."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "postgres_credentials_revision" {
  description = "Increment when rotating the Langfuse PostgreSQL role password."
  type        = number
  default     = 1
}

variable "postgres_admin_credentials_revision" {
  description = "Increment when rotating the PostgreSQL administrator password used by the bootstrap Job."
  type        = number
  default     = 1
}

# Valkey — external COELHONexus Valkey module.
variable "valkey_host" {
  description = "Valkey Service DNS name."
  type        = string
}

variable "valkey_port" {
  description = "Valkey RESP Service port."
  type        = number
  default     = 6379
}

variable "valkey_password" {
  description = "Password for the existing Valkey default ACL user. It is URL-encoded before Langfuse consumes it."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.valkey_password) >= 8 && !can(regex("[[:space:]]", var.valkey_password))
    error_message = "valkey_password must be at least 8 characters and contain no whitespace."
  }
}

variable "valkey_database" {
  description = "Valkey logical database index dedicated to Langfuse queue/cache keys."
  type        = number
  default     = 3

  validation {
    condition     = var.valkey_database >= 0 && floor(var.valkey_database) == var.valkey_database
    error_message = "valkey_database must be a non-negative integer."
  }
}

variable "valkey_credentials_revision" {
  description = "Increment when the Valkey ACL password changes."
  type        = number
  default     = 1
}

# RustFS S3-compatible object storage.
variable "s3_endpoint" {
  description = "RustFS S3 API endpoint URL."
  type        = string
}

variable "s3_bucket" {
  description = "Dedicated RustFS bucket for Langfuse events, media, and exports."
  type        = string
  default     = "langfuse"
}

variable "s3_region" {
  description = "S3 signing region configured on RustFS."
  type        = string
  default     = "us-east-1"
}

variable "s3_access_key" {
  description = "RustFS access key used for Langfuse storage and bucket bootstrap."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "s3_secret_key" {
  description = "RustFS secret key used for Langfuse storage and bucket bootstrap."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "s3_credentials_revision" {
  description = "Increment when rotating the RustFS credentials passed to Langfuse."
  type        = number
  default     = 1
}

# ClickHouse — managed through the ClickHouse Operator required by Langfuse.
variable "clickhouse_password" {
  description = "ClickHouse default-user password referenced by both Langfuse and the ClickHouse Operator."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.clickhouse_password) >= 16
    error_message = "clickhouse_password must contain at least 16 characters."
  }
}

variable "clickhouse_credentials_revision" {
  description = "Increment when rotating the ClickHouse password."
  type        = number
  default     = 1
}

variable "clickhouse_auto_migrate" {
  description = "Run Langfuse ClickHouse schema migrations automatically at startup. Disable only for a controlled manual migration recovery."
  type        = bool
  default     = true
}

variable "clickhouse_operator_external_secret_enabled" {
  description = "Use a retained external Secret for ClickHouse Operator internal credentials so the Keeper identity survives release recreation. Existing releases must seed it from the operator-generated Secret before applying."
  type        = bool
  default     = false
}

variable "clickhouse_max_concurrent_queries" {
  description = "ClickHouse query ceiling sized to the single-replica, 1.5-CPU deployment."
  type        = number
  default     = 20

  validation {
    condition     = var.clickhouse_max_concurrent_queries >= 1 && var.clickhouse_max_concurrent_queries <= 32 && floor(var.clickhouse_max_concurrent_queries) == var.clickhouse_max_concurrent_queries
    error_message = "clickhouse_max_concurrent_queries must be an integer from 1 to 32 for this resource profile."
  }
}

variable "clickhouse_storage_size" {
  description = "Persistent ClickHouse data volume size."
  type        = string
  default     = "10Gi"
}

variable "storage_class" {
  description = "StorageClass for ClickHouse and Keeper PVCs."
  type        = string
  default     = "local-path"
}

variable "clickhouse_cpu_request" {
  description = "ClickHouse CPU request."
  type        = string
  default     = "250m"
}

variable "clickhouse_cpu_limit" {
  description = "ClickHouse CPU limit to bound background and query CPU spikes."
  type        = string
  default     = "1500m"
}

variable "clickhouse_memory_request" {
  description = "ClickHouse memory request."
  type        = string
  default     = "768Mi"
}

variable "clickhouse_memory_limit" {
  description = "ClickHouse memory limit, leaving headroom above its 1.2 GiB server cap."
  type        = string
  default     = "1536Mi"
}

# Application secrets. Use stable values; changing salt or encryption key can
# make existing API keys or encrypted data unusable.
variable "salt" {
  description = "Stable Langfuse API-key hashing salt."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.salt) >= 32
    error_message = "salt must contain at least 32 characters."
  }
}

variable "encryption_key" {
  description = "Stable 256-bit hexadecimal key used to encrypt Langfuse credentials."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = can(regex("^[0-9a-fA-F]{64}$", var.encryption_key))
    error_message = "encryption_key must contain exactly 64 hexadecimal characters."
  }
}

variable "nextauth_secret" {
  description = "Stable NextAuth session-signing secret."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.nextauth_secret) >= 32
    error_message = "nextauth_secret must contain at least 32 characters."
  }
}

variable "init_org_id" {
  description = "Stable organization ID seeded on first startup."
  type        = string
  default     = "coelho"
}

variable "init_project_id" {
  description = "Stable project ID seeded on first startup."
  type        = string
  default     = "coelhonexus"
}

variable "init_project_public_key" {
  description = "Langfuse project public API key seeded on first startup."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = can(regex("^(pk-lf-|lf_pk_)[A-Za-z0-9_-]+$", var.init_project_public_key))
    error_message = "init_project_public_key must use a supported Langfuse key prefix (pk-lf- or lf_pk_)."
  }
}

variable "init_project_secret_key" {
  description = "Langfuse project secret API key seeded on first startup."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = can(regex("^(sk-lf-|lf_sk_)[A-Za-z0-9_-]+$", var.init_project_secret_key))
    error_message = "init_project_secret_key must use a supported Langfuse key prefix (sk-lf- or lf_sk_)."
  }
}

variable "init_user_email" {
  description = "Email address for the initial Langfuse administrator."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "init_user_password" {
  description = "Password for the initial Langfuse administrator."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.init_user_password) >= 16
    error_message = "init_user_password must contain at least 16 characters."
  }
}

variable "app_credentials_revision" {
  description = "Increment when rotating Langfuse application or initial-user credentials."
  type        = number
  default     = 1
}

# Optional Tailscale Ingress. Disabled in the dev leaf; the Langfuse Service is
# always ClusterIP and remains directly usable inside the cluster.
variable "tailscale_ingress_enabled" {
  description = "Create the optional Tailscale Ingress for the Langfuse web Service."
  type        = bool
  default     = false
}

variable "tailscale_hostname" {
  description = "Short hostname for a future Tailscale Ingress."
  type        = string
  default     = "langfuse"
}

variable "tailscale_domain" {
  description = "Tailnet DNS suffix for the optional Tailscale Ingress."
  type        = string
  default     = ""
}

variable "tailscale_ingress_class" {
  description = "IngressClass for a future Tailscale Ingress."
  type        = string
  default     = "tailscale"
}

variable "prerequisite_helm_timeout" {
  description = "Timeout for the cert-manager and ClickHouse Operator Helm releases."
  type        = number
  default     = 600
}

variable "helm_timeout" {
  description = "Timeout for the Langfuse Helm release, including its bootstrap hook and readiness waits."
  type        = number
  default     = 1800
}
