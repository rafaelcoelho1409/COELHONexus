# =============================================================================
# Grafana Loki module outputs
# =============================================================================

output "namespace" {
  description = "Namespace where Loki is installed."
  value       = kubernetes_namespace_v1.loki.metadata[0].name
}

output "chart_version" {
  description = "Pinned upstream Grafana Community Loki chart version."
  value       = local.chart_metadata.dependencies[0].version
}

output "app_version" {
  description = "Grafana Loki server image version."
  value       = var.image_tag
}

output "service_name" {
  description = "ClusterIP Service name for Loki's HTTP API."
  value       = local.service_name
}

output "service_port" {
  description = "ClusterIP HTTP port for Loki's API."
  value       = var.service_port
}

output "service_cluster_ip" {
  description = "ClusterIP assigned to Loki's HTTP Service."
  value       = data.kubernetes_service_v1.loki.spec[0].cluster_ip
}

output "service_dns_endpoint" {
  description = "In-cluster DNS endpoint for Loki's HTTP API."
  value       = "${local.service_name}.${var.namespace}.svc.cluster.local:${var.service_port}"
}

output "push_url" {
  description = "Loki push API URL for Alloy or another compatible log collector."
  value       = "http://${local.service_name}.${var.namespace}.svc.cluster.local:${var.service_port}/loki/api/v1/push"
}

output "query_url" {
  description = "Loki base URL for a Grafana datasource."
  value       = "http://${local.service_name}.${var.namespace}.svc.cluster.local:${var.service_port}"
}

output "release_status" {
  description = "Helm release status; 'deployed' when Loki is ready."
  value       = helm_release.loki.status
}
