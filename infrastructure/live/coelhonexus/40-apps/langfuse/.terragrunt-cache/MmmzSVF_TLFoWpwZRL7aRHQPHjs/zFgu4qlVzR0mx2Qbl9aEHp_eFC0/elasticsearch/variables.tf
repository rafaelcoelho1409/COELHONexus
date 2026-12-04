# =============================================================================
# elasticsearch module — inputs
# =============================================================================
# THIRD ATTEMPT, FINAL APPROACH: ECK Operator (Elastic Cloud on Kubernetes).
#
# Why we landed here:
#   1. elastic/elasticsearch chart 8.5.1 → archived 2023, broken with newer ES
#      images (keystore format mismatch + Kibana node binary path), failed
#      cleanup of orphaned Helm hook ServiceAccounts blocked re-installs.
#   2. bitnami/elasticsearch → broken since 2025 because Bitnami pulled their
#      free Docker images from Docker Hub (commercial transition); chart's
#      pinned tags like `bitnami/os-shell:12-debian-12-r43` return 404.
#   3. ECK Operator → official Elastic, actively maintained, operator pattern
#      with CRDs. Two helm releases: eck-operator (controller + CRDs) +
#      eck-stack (Elasticsearch + Kibana CRs).
#
# Charts:
#   - elastic/eck-operator v3.3.2 (CRDs + controller)
#   - elastic/eck-stack v0.18.2 (wraps eck-elasticsearch + eck-kibana sub-charts)
#
# Why ES 8.x not 9.x: Nexus's pyproject.toml pins
# `elasticsearch[async]>=8.0.0,<9.0.0` — Python client constrained to 8.x.
# We pin ES version to 8.18.0 in the eck-stack values.
# =============================================================================

variable "operator_chart_version" {
  description = "elastic/eck-operator chart version. 3.3.2 is the latest."
  type        = string
  default     = "3.3.2"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.operator_chart_version))
    error_message = "operator_chart_version must be SemVer."
  }
}

variable "stack_chart_version" {
  description = "elastic/eck-stack chart version. 0.18.2 wraps eck-elasticsearch + eck-kibana."
  type        = string
  default     = "0.18.2"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.stack_chart_version))
    error_message = "stack_chart_version must be SemVer."
  }
}

variable "es_version" {
  description = "Elasticsearch version. 8.18.8 — latest 8.18 patch (2026); ships ES|QL STATS memory fix + Transform health + Entitlements patches. Still <9.0.0 → Nexus's elasticsearch[async] client constraint satisfied."
  type        = string
  default     = "8.18.8"
}

variable "kibana_version" {
  description = "Kibana version. Should match es_version."
  type        = string
  default     = "8.18.8"
}

variable "namespace" {
  description = "Kubernetes namespace for ES + Kibana. The operator runs in elastic-system; this namespace is for the CRs only."
  type        = string
  default     = "elasticsearch"
}

variable "operator_namespace" {
  description = "Namespace where the ECK operator pod lives (cluster-wide install)."
  type        = string
  default     = "elastic-system"
}

# -----------------------------------------------------------------------------
# Storage
# -----------------------------------------------------------------------------

variable "storage_size" {
  description = "ES PVC size for Nexus's transcript volume."
  type        = string
  default     = "10Gi"
}

variable "storage_class" {
  description = "StorageClass for the ES PVC."
  type        = string
  default     = "local-path"
}

# -----------------------------------------------------------------------------
# Resource sizing
# -----------------------------------------------------------------------------

variable "es_memory_request" {
  description = "ES pod memory REQUEST. Burstable QoS (request < limit) gives JVM headroom for off-heap allocations (Lucene FS cache, ML controller, native code) without inflating steady-state. Was 2Gi=2Gi (Guaranteed) → kubelet evicted pod when off-heap pushed cgroup ceiling."
  type        = string
  default     = "1Gi"
}

variable "es_memory_limit" {
  description = "ES pod memory LIMIT. 1.5Gi limit + 640m heap (es_java_heap) leaves ~900 MiB for Lucene FS cache + JVM overhead + off-heap allocations."
  type        = string
  default     = "1.5Gi"
}

variable "es_java_heap" {
  description = "Explicit JVM -Xms/-Xmx (passed via ES_JAVA_OPTS). Overrides ECK's auto-derived 50%-of-limit default. 640m on 1.5Gi pod ≈ 42% — leaves more for FS cache, which accelerates search far more than heap at small-index scale."
  type        = string
  default     = "640m"
}

variable "es_cpu_request" {
  type    = string
  default = "200m"
}

variable "kibana_memory_request" {
  type    = string
  default = "400Mi"
}

variable "kibana_memory_limit" {
  description = "Kibana pod memory limit. 600Mi accommodates Node.js heap (400m) + ~200 MiB overhead. Was 1Gi=1Gi."
  type        = string
  default     = "600Mi"
}

variable "kibana_node_max_old_space_mb" {
  description = "Kibana Node.js heap cap (NODE_OPTIONS --max-old-space-size). Pod limit must be > this + ~150 MiB Node overhead."
  type        = number
  default     = 400
}

variable "kibana_cpu_request" {
  type    = string
  default = "100m"
}

# -----------------------------------------------------------------------------
# Optional application user
# -----------------------------------------------------------------------------

variable "app_user_enabled" {
  description = "Create a deterministic, least-privilege Elasticsearch app user via ECK file realm. Intended for public demo/local stacks; private stacks can keep their own secret workflow."
  type        = bool
  default     = false
}

variable "app_username" {
  description = "Elasticsearch app username created when app_user_enabled=true."
  type        = string
  default     = "coelhonexus"
}

variable "app_password" {
  description = "Elasticsearch app password created when app_user_enabled=true. Demo-only if committed in env.hcl."
  type        = string
  default     = ""
  sensitive   = true
}

variable "app_role_name" {
  description = "Elasticsearch role name assigned to the app user."
  type        = string
  default     = "coelhonexus_ycs"
}

# -----------------------------------------------------------------------------
# Optional deterministic built-in `elastic` password (local/demo only)
# -----------------------------------------------------------------------------

variable "elastic_password_override" {
  description = "Optional deterministic password for the built-in `elastic` user. Intended for local/demo stacks that must keep a shared app/chart contract expecting username `elastic` without editing app or Helm code."
  type        = string
  default     = ""
  sensitive   = true
}

# -----------------------------------------------------------------------------
# Note: by default ECK auto-generates the built-in `elastic` superuser password
# and stores it in Secret `elasticsearch-es-elastic-user`. The optional
# `elastic_password_override` above is intended only for local/demo stacks that
# must preserve a shared app/chart contract outside this module.
# -----------------------------------------------------------------------------

# -----------------------------------------------------------------------------
# RustFS — snapshot backups (ported from COELHO Cloud, 2026-09-28)
# -----------------------------------------------------------------------------
# Cloud registers the RustFS bucket as an ES snapshot repository and runs a
# CronJob against it; Nexus's main.tf never wired this up even though the
# k8s/backup-cronjob.yaml.tpl template already existed on disk (dead code).
# This closes that gap using the same RustFS-backed-backup idiom already used
# by Nexus's own qdrant/neo4j/postgresql/redis modules.
#
# ES 8.18 rejects inline S3 credentials in snapshot repo settings — creds
# must go through ES's keystore (secureSettings in the Helm values, loaded
# by ECK from kubernetes_secret_v1.es_s3_keystore in main.tf).
# -----------------------------------------------------------------------------

variable "s3_endpoint" {
  description = "RustFS S3 endpoint (in-cluster, with scheme)."
  type        = string
  default     = "http://rustfs.rustfs.svc.cluster.local:9000"
}

variable "s3_access_key" {
  description = "RustFS access key."
  type        = string
  sensitive   = true
}

variable "s3_secret_key" {
  description = "RustFS secret key."
  type        = string
  sensitive   = true
}

variable "backup_bucket" {
  description = "RustFS bucket for ES snapshots. Uses the shared `backups` bucket with an `elasticsearch/` prefix (set as the snapshot repo's base_path)."
  type        = string
  default     = "backups"
}

variable "snapshot_repo_name" {
  description = "ES snapshot repository name."
  type        = string
  default     = "rustfs-backup"
}

variable "backup_schedule" {
  description = "Cron schedule for the snapshot CronJob. Default: every 6 hours."
  type        = string
  default     = "30 */6 * * *"
}

variable "backup_retention" {
  description = "Number of snapshots to keep in the ES repo."
  type        = number
  default     = 20
}

# -----------------------------------------------------------------------------
# Local access (k3d dev clusters only — e.g. coelhonexus standalone)
# -----------------------------------------------------------------------------
# Opt-in NodePort Services so a human on their own laptop can open Kibana and
# hit the Elasticsearch REST API at localhost:<port> during development.
# Leave `enable_local_expose` unset (default false) on any environment where
# external Ingress already provides access — neither module below is
# instantiated in that case. See infrastructure/modules/k3d_expose/.
#
# Both Services carry ECK's auto-generated self-signed TLS (port name
# "https" on both elasticsearch-es-http and kibana-kb-http) — browsers need
# a one-time "accept the certificate" step, same as Rancher's setup.
# Elasticsearch and Kibana are reconciled by the ECK operator into TWO
# separate sets of pods with different label selectors, so this needs two
# k3d_expose instances, not one.

variable "enable_local_expose" {
  description = "Create NodePort Services for localhost access via k3d's loadbalancer port mapping. Only meaningful on k3d-based dev clusters."
  type        = bool
  default     = false
}

variable "k3d_es_node_port" {
  description = "NodePort for local Elasticsearch REST API access (target port 9200, HTTPS/self-signed). Required only when enable_local_expose = true; must be unique across the whole cluster."
  type        = number
  default     = null
}

variable "k3d_kibana_node_port" {
  description = "NodePort for local Kibana dashboard access (target port 5601, HTTPS/self-signed). Required only when enable_local_expose = true; must be unique across the whole cluster."
  type        = number
  default     = null
}
