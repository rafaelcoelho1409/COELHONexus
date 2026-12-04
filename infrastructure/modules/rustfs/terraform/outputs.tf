# =============================================================================
# RustFS module outputs
# =============================================================================

output "namespace" {
  description = "Kubernetes namespace where RustFS is installed."
  value       = var.namespace
}

output "chart_version" {
  description = "Installed official RustFS Helm chart version."
  value       = helm_release.rustfs.version
}

output "app_version" {
  description = "RustFS server image tag."
  value       = var.image_tag
}

output "ready" {
  description = "RustFS Helm release status."
  value       = helm_release.rustfs.status
}

# -----------------------------------------------------------------------------
# In-cluster service access
# -----------------------------------------------------------------------------

output "service_name" {
  description = "ClusterIP Service name exposing the API and Console ports."
  value       = local.service_name
}

output "service_cluster_ip" {
  description = "Dynamically assigned ClusterIP. It can change if the Service is recreated."
  value       = data.kubernetes_service_v1.rustfs.spec[0].cluster_ip
}

output "host" {
  description = "Stable in-cluster DNS name for the RustFS Service."
  value       = format("%s.%s.svc.cluster.local", local.service_name, var.namespace)
}

output "api_endpoint" {
  description = "S3 endpoint in the requested literal ClusterIP:port form."
  value       = format("http://%s:%d", data.kubernetes_service_v1.rustfs.spec[0].cluster_ip, var.api_port)
}

output "api_dns_endpoint" {
  description = "S3 endpoint using stable Kubernetes Service DNS."
  value       = format("http://%s.%s.svc.cluster.local:%d", local.service_name, var.namespace, var.api_port)
}

output "console_endpoint" {
  description = "RustFS Console endpoint in the requested literal ClusterIP:port form."
  value       = format("http://%s:%d", data.kubernetes_service_v1.rustfs.spec[0].cluster_ip, var.console_port)
}

output "console_dns_endpoint" {
  description = "RustFS Console endpoint using Kubernetes Service DNS."
  value       = format("http://%s.%s.svc.cluster.local:%d", local.service_name, var.namespace, var.console_port)
}

output "api_port" {
  description = "ClusterIP Service port for the S3 API."
  value       = var.api_port
}

output "console_port" {
  description = "ClusterIP Service port for the RustFS Console."
  value       = var.console_port
}

output "region" {
  description = "S3 region configured on RustFS."
  value       = var.region
}

output "otlp_metrics_enabled" {
  description = "Whether RustFS metrics are configured to export to an OTLP Collector."
  value       = var.otlp_endpoint != ""
}

# -----------------------------------------------------------------------------
# Optional external (tailnet) URLs
# -----------------------------------------------------------------------------

output "console_url" {
  description = "RustFS Console URL through Tailscale, or empty while Ingress is disabled."
  value       = var.tailscale_ingress_enabled && var.tailscale_domain != "" ? format("https://%s.%s", var.tailscale_hostname_console, var.tailscale_domain) : ""
}

output "api_url" {
  description = "RustFS S3 API URL through Tailscale, or empty while Ingress is disabled."
  value       = var.tailscale_ingress_enabled && var.tailscale_domain != "" ? format("https://%s.%s", var.tailscale_hostname_api, var.tailscale_domain) : ""
}

output "tailscale_hostname_console" {
  description = "Short tailnet hostname for the Console route, or empty while disabled."
  value       = var.tailscale_ingress_enabled ? var.tailscale_hostname_console : ""
}

output "tailscale_hostname_api" {
  description = "Short tailnet hostname for the S3 API route, or empty while disabled."
  value       = var.tailscale_ingress_enabled ? var.tailscale_hostname_api : ""
}
