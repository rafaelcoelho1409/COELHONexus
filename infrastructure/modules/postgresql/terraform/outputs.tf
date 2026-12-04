# =============================================================================
# PostgreSQL module outputs
# =============================================================================

output "namespace" {
  description = "Kubernetes namespace where PostgreSQL is installed."
  value       = var.namespace
}

output "release_name" {
  description = "PostgreSQL Helm release name."
  value       = helm_release.postgresql.name
}

output "chart_version" {
  description = "Version of the local PostgreSQL Helm chart."
  value       = local.chart_metadata.version
}

output "app_version" {
  description = "Pinned official PostgreSQL image tag."
  value       = var.postgres_image_tag
}

output "ready" {
  description = "Status reported by the PostgreSQL Helm release."
  value       = helm_release.postgresql.status
}

output "service_name" {
  description = "ClusterIP Service exposing PostgreSQL and internal exporter metrics."
  value       = var.release_name
}

output "service_cluster_ip" {
  description = "Dynamically assigned ClusterIP for PostgreSQL. It can change if the Service is recreated."
  value       = data.kubernetes_service_v1.postgresql.spec[0].cluster_ip
}

output "host" {
  description = "Stable in-cluster DNS name for the PostgreSQL Service."
  value       = "${var.release_name}.${var.namespace}.svc.cluster.local"
}

output "endpoint" {
  description = "PostgreSQL TCP endpoint using the ClusterIP and standard PostgreSQL port."
  value       = "${data.kubernetes_service_v1.postgresql.spec[0].cluster_ip}:${var.service_port}"
}

output "dns_endpoint" {
  description = "PostgreSQL TCP endpoint using stable Kubernetes Service DNS."
  value       = "${var.release_name}.${var.namespace}.svc.cluster.local:${var.service_port}"
}

output "connection_uri" {
  description = "PostgreSQL connection URI without a password."
  value       = "postgresql://${var.admin_user}@${var.release_name}.${var.namespace}.svc.cluster.local:${var.service_port}/${var.default_database}"
}

output "service_port" {
  description = "ClusterIP TCP port used for PostgreSQL client connections."
  value       = var.service_port
}

output "metrics_port" {
  description = "Internal ClusterIP Service port for postgres_exporter metrics."
  value       = local.defaults.service.metricsPort
}

output "backup_enabled" {
  description = "Whether the PostgreSQL-to-S3 backup CronJob is configured."
  value       = var.backup_enabled
}

output "tailscale_service_enabled" {
  description = "Whether the optional Tailscale TCP LoadBalancer Service is enabled."
  value       = var.tailscale_service_enabled
}
