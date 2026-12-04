output "namespace" {
  description = "Namespace where Alloy is installed."
  value       = kubernetes_namespace_v1.alloy.metadata[0].name
}

output "chart_version" {
  description = "Pinned upstream grafana/alloy Helm chart version."
  value       = local.chart_version
}

output "app_version" {
  description = "Grafana Alloy image version selected by the upstream chart."
  value       = local.app_version
}

output "service_name" {
  description = "ClusterIP Service name for Alloy's UI, metrics and OTLP receivers."
  value       = var.release_name
}

output "service_cluster_ip" {
  description = "ClusterIP assigned to Alloy's in-cluster Service."
  value       = data.kubernetes_service_v1.alloy.spec[0].cluster_ip
}

output "otlp_grpc_endpoint" {
  description = "In-cluster OTLP gRPC endpoint for applications."
  value       = "${var.release_name}.${var.namespace}.svc.cluster.local:${var.otlp_grpc_port}"
}

output "otlp_grpc_cluster_ip_endpoint" {
  description = "OTLP gRPC endpoint using the dynamically assigned ClusterIP."
  value       = "${data.kubernetes_service_v1.alloy.spec[0].cluster_ip}:${var.otlp_grpc_port}"
}

output "otlp_http_endpoint" {
  description = "In-cluster OTLP HTTP endpoint for applications."
  value       = "http://${var.release_name}.${var.namespace}.svc.cluster.local:${var.otlp_http_port}"
}

output "otlp_http_cluster_ip_endpoint" {
  description = "OTLP HTTP endpoint using the dynamically assigned ClusterIP."
  value       = "http://${data.kubernetes_service_v1.alloy.spec[0].cluster_ip}:${var.otlp_http_port}"
}

output "ui_url" {
  description = "Alloy UI and debug endpoint, reachable inside the cluster or through port-forward."
  value       = "http://${var.release_name}.${var.namespace}.svc.cluster.local:${var.service_port}"
}

output "ui_port_forward_command" {
  description = "Local command to access Alloy's UI without exposing it outside the cluster."
  value       = "kubectl --kubeconfig=${var.kubeconfig_path} -n ${var.namespace} port-forward svc/${var.release_name} ${var.service_port}:${var.service_port}"
}

output "tailscale_otlp_http_url" {
  description = "Optional Tailscale OTLP/HTTP URL. Empty while Tailscale Ingress is disabled."
  value       = var.tailscale_ingress_enabled ? "https://${var.tailscale_hostname}.${var.tailscale_domain}" : ""
}

output "release_status" {
  description = "Status of the metrics and OTLP Helm release."
  value       = helm_release.alloy.status
}

output "logs_release_status" {
  description = "Status of the node log DaemonSet Helm release."
  value       = helm_release.alloy_logs.status
}
