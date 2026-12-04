# =============================================================================
# Grafana Mimir module outputs
# =============================================================================

output "namespace" {
  description = "Namespace where Mimir is installed."
  value       = kubernetes_namespace_v1.mimir.metadata[0].name
}

output "chart_version" {
  description = "Version of the local COELHONexus Helm chart."
  value       = local.chart_metadata.version
}

output "app_version" {
  description = "Grafana Mimir server image tag."
  value       = var.image_tag
}

output "service_name" {
  description = "ClusterIP Service name for the Mimir HTTP API."
  value       = local.service_name
}

output "service_port" {
  description = "ClusterIP HTTP port for the Mimir API."
  value       = var.service_port
}

output "service_cluster_ip" {
  description = "ClusterIP assigned to the Mimir HTTP Service."
  value       = data.kubernetes_service_v1.mimir.spec[0].cluster_ip
}

output "service_dns_endpoint" {
  description = "In-cluster DNS endpoint for the Mimir HTTP API."
  value       = "${local.service_name}.${var.namespace}.svc.cluster.local:${var.service_port}"
}

output "remote_write_url" {
  description = "Prometheus remote-write endpoint for Alloy."
  value       = "http://${local.service_name}.${var.namespace}.svc.cluster.local:${var.service_port}/api/v1/push"
}

output "query_url" {
  description = "Prometheus-compatible query endpoint base URL for Grafana."
  value       = "http://${local.service_name}.${var.namespace}.svc.cluster.local:${var.service_port}/prometheus"
}

output "release_status" {
  description = "Helm release status; 'deployed' when Mimir is ready."
  value       = helm_release.mimir.status
}
