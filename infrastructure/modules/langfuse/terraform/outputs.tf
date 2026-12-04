# =============================================================================
# Langfuse module outputs
# =============================================================================

output "namespace" {
  description = "Kubernetes namespace where Langfuse runs."
  value       = kubernetes_namespace_v1.langfuse.metadata[0].name
}

output "release_name" {
  description = "Langfuse Helm release name."
  value       = helm_release.langfuse.name
}

output "chart_version" {
  description = "Pinned upstream Langfuse chart version."
  value       = local.chart_metadata.dependencies[0].version
}

output "app_version" {
  description = "Pinned Langfuse application image version."
  value       = var.image_tag
}

output "ready" {
  description = "Status reported by the Langfuse Helm release."
  value       = helm_release.langfuse.status
}

output "service_name" {
  description = "ClusterIP Service exposing the Langfuse web UI and API."
  value       = local.web_service_name
}

output "service_cluster_ip" {
  description = "Dynamically assigned ClusterIP; it can change if the Service is recreated."
  value       = data.kubernetes_service_v1.langfuse_web.spec[0].cluster_ip
}

output "service_port" {
  description = "ClusterIP port for the Langfuse web UI and API."
  value       = var.service_port
}

output "service_dns_endpoint" {
  description = "Stable in-cluster Langfuse endpoint."
  value       = "${local.web_service_name}.${var.namespace}.svc.cluster.local:${var.service_port}"
}

output "url_internal" {
  description = "In-cluster Langfuse base URL."
  value       = "http://${local.web_service_name}.${var.namespace}.svc.cluster.local:${var.service_port}"
}

output "tailscale_ingress_enabled" {
  description = "Whether the optional Tailscale Ingress is enabled."
  value       = var.tailscale_ingress_enabled
}

output "tailscale_url" {
  description = "Langfuse URL through Tailscale, or empty while the Ingress is disabled."
  value       = var.tailscale_ingress_enabled && var.tailscale_domain != "" ? "https://${var.tailscale_hostname}.${var.tailscale_domain}" : ""
}

output "cert_manager_status" {
  description = "Cert-manager is supplied by the shared platform unit."
  value       = "external"
}

output "clickhouse_operator_status" {
  description = "Status of the ClickHouse Operator prerequisite release."
  value       = helm_release.clickhouse_operator.status
}
