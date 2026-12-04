# =============================================================================
# Qdrant module outputs
# =============================================================================

output "namespace" {
  description = "Kubernetes namespace where Qdrant is installed."
  value       = var.namespace
}

output "chart_version" {
  description = "Pinned official Qdrant chart dependency version."
  value       = local.chart_metadata.dependencies[0].version
}

output "app_version" {
  description = "Qdrant server image version."
  value       = var.image_tag
}

output "ready" {
  description = "Qdrant Helm release status."
  value       = helm_release.qdrant.status
}

output "service_name" {
  description = "ClusterIP Service name for the Qdrant REST and gRPC APIs."
  value       = local.service_name
}

output "service_cluster_ip" {
  description = "Dynamically assigned Qdrant ClusterIP; it can change if the Service is recreated."
  value       = data.kubernetes_service_v1.qdrant.spec[0].cluster_ip
}

output "rest_endpoint" {
  description = "Stable in-cluster DNS endpoint for REST clients and the dashboard."
  value       = format("http://%s.%s.svc.cluster.local:%d", local.service_name, var.namespace, var.http_port)
}

output "rest_cluster_ip_endpoint" {
  description = "Current ClusterIP:port endpoint for Qdrant REST API and dashboard."
  value       = format("http://%s:%d", data.kubernetes_service_v1.qdrant.spec[0].cluster_ip, var.http_port)
}

output "dashboard_cluster_ip_url" {
  description = "Qdrant web dashboard URL on the ClusterIP Service."
  value       = format("http://%s:%d/dashboard", data.kubernetes_service_v1.qdrant.spec[0].cluster_ip, var.http_port)
}

output "grpc_endpoint" {
  description = "Stable in-cluster DNS endpoint for Qdrant gRPC clients."
  value       = format("%s.%s.svc.cluster.local:%d", local.service_name, var.namespace, var.grpc_port)
}

output "grpc_cluster_ip_endpoint" {
  description = "Current ClusterIP:port endpoint for Qdrant gRPC clients."
  value       = format("%s:%d", data.kubernetes_service_v1.qdrant.spec[0].cluster_ip, var.grpc_port)
}

output "snapshot_bucket" {
  description = "RustFS bucket used by Qdrant snapshots."
  value       = var.snapshot_bucket
}

output "snapshot_prefix" {
  description = "RustFS key prefix used by Qdrant snapshots."
  value       = var.snapshot_prefix
}

output "tailscale_url" {
  description = "Optional dashboard/REST URL through Tailscale; empty while its Ingress is disabled."
  value       = var.tailscale_ingress_enabled && var.tailscale_domain != "" ? format("https://%s.%s", var.tailscale_hostname, var.tailscale_domain) : ""
}
