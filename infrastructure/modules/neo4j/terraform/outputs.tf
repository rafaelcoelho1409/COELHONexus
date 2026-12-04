# =============================================================================
# Neo4j module outputs
# =============================================================================

output "namespace" {
  description = "Kubernetes namespace where Neo4j is installed."
  value       = var.namespace
}

output "release_name" {
  description = "Neo4j Helm release name."
  value       = helm_release.neo4j.name
}

output "chart_version" {
  description = "Pinned official Neo4j Helm chart version."
  value       = local.chart_metadata.dependencies[0].version
}

output "app_version" {
  description = "Pinned Neo4j Community Edition server image tag."
  value       = var.image_tag
}

output "ready" {
  description = "Status reported by the Neo4j Helm release."
  value       = helm_release.neo4j.status
}

output "service_name" {
  description = "Primary ClusterIP Service name used by in-cluster Bolt and Browser clients."
  value       = local.service_name
}

output "service_cluster_ip" {
  description = "Dynamically assigned ClusterIP; it can change if the Service is recreated."
  value       = data.kubernetes_service_v1.neo4j.spec[0].cluster_ip
}

output "service_dns_endpoint" {
  description = "Stable in-cluster Neo4j Service DNS name."
  value       = "${local.service_name}.${var.namespace}.svc.cluster.local"
}

output "bolt_endpoint" {
  description = "Bolt endpoint for COELHO Nexus and other in-cluster Neo4j drivers."
  value       = "${local.service_name}.${var.namespace}.svc.cluster.local:${local.bolt_port}"
}

output "bolt_url" {
  description = "In-cluster Bolt URL."
  value       = "bolt://${local.service_name}.${var.namespace}.svc.cluster.local:${local.bolt_port}"
}

output "bolt_cluster_ip_endpoint" {
  description = "Current ClusterIP:port endpoint for Neo4j Bolt clients."
  value       = "${data.kubernetes_service_v1.neo4j.spec[0].cluster_ip}:${local.bolt_port}"
}

output "http_endpoint" {
  description = "Neo4j Browser and HTTP API endpoint inside the cluster."
  value       = "http://${local.service_name}.${var.namespace}.svc.cluster.local:${local.http_port}"
}

output "http_cluster_ip_endpoint" {
  description = "Current ClusterIP:port endpoint for Neo4j Browser and HTTP clients."
  value       = "http://${data.kubernetes_service_v1.neo4j.spec[0].cluster_ip}:${local.http_port}"
}

output "username" {
  description = "Built-in Neo4j administrator username."
  value       = "neo4j"
}

output "tailscale_ingress_enabled" {
  description = "Whether the optional Browser Tailscale Ingress is enabled."
  value       = var.tailscale_ingress_enabled
}

output "tailscale_browser_url" {
  description = "Optional Browser URL through Tailscale; empty while the Ingress is disabled."
  value       = var.tailscale_ingress_enabled && var.tailscale_domain != "" ? "https://${var.tailscale_hostname}.${var.tailscale_domain}" : ""
}
