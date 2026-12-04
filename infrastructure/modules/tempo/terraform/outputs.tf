# =============================================================================
# Grafana Tempo module outputs
# =============================================================================

output "namespace" {
  description = "Namespace where Tempo is installed."
  value       = kubernetes_namespace_v1.tempo.metadata[0].name
}

output "chart_version" {
  description = "Pinned Grafana Community Tempo Helm chart version."
  value       = local.chart_metadata.dependencies[0].version
}

output "app_version" {
  description = "Grafana Tempo server image version."
  value       = var.image_tag
}

output "service_name" {
  description = "ClusterIP Service name for Tempo's HTTP API and OTLP receivers."
  value       = local.service_name
}

output "service_cluster_ip" {
  description = "ClusterIP assigned to the Tempo Service."
  value       = data.kubernetes_service_v1.tempo.spec[0].cluster_ip
}

output "api_port" {
  description = "Tempo HTTP API and query port on the ClusterIP Service."
  value       = 3200
}

output "api_cluster_ip_endpoint" {
  description = "Tempo HTTP API URL using the dynamically assigned ClusterIP."
  value       = "http://${data.kubernetes_service_v1.tempo.spec[0].cluster_ip}:3200"
}

output "query_url" {
  description = "In-cluster HTTP endpoint Grafana uses to query Tempo."
  value       = "http://${local.service_name}.${var.namespace}.svc.cluster.local:3200"
}

output "otlp_grpc_port" {
  description = "OTLP gRPC ingest port on the ClusterIP Service."
  value       = 4317
}

output "otlp_grpc_endpoint" {
  description = "In-cluster OTLP gRPC endpoint for instrumented applications and collectors."
  value       = "${local.service_name}.${var.namespace}.svc.cluster.local:4317"
}

output "otlp_grpc_cluster_ip_endpoint" {
  description = "OTLP gRPC endpoint using the dynamically assigned ClusterIP."
  value       = "${data.kubernetes_service_v1.tempo.spec[0].cluster_ip}:4317"
}

output "otlp_http_port" {
  description = "OTLP HTTP ingest port on the ClusterIP Service."
  value       = 4318
}

output "otlp_http_endpoint" {
  description = "In-cluster OTLP HTTP endpoint for instrumented applications and collectors."
  value       = "http://${local.service_name}.${var.namespace}.svc.cluster.local:4318"
}

output "otlp_http_cluster_ip_endpoint" {
  description = "OTLP HTTP endpoint using the dynamically assigned ClusterIP."
  value       = "http://${data.kubernetes_service_v1.tempo.spec[0].cluster_ip}:4318"
}

output "release_status" {
  description = "Helm release status; 'deployed' when Tempo is ready."
  value       = helm_release.tempo.status
}
