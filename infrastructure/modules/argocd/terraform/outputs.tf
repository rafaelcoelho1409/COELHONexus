output "namespace" {
  description = "Kubernetes namespace containing Argo CD and Image Updater."
  value       = var.namespace
}

output "chart_version" {
  description = "Pinned upstream Argo CD Helm chart version."
  value       = local.chart_dependencies["argo-cd"].version
}

output "app_version" {
  description = "Argo CD application version from the parent chart metadata."
  value       = local.chart_metadata.appVersion
}

output "image_updater_chart_version" {
  description = "Pinned upstream Argo CD Image Updater Helm chart version."
  value       = local.chart_dependencies["argocd-image-updater"].version
}

output "image_updater_app_version" {
  description = "Argo CD Image Updater container version selected by this module."
  value       = var.image_updater_image_tag
}

output "release_status" {
  description = "Status of the Argo CD and Image Updater workload Helm release."
  value       = helm_release.argocd.status
}

output "server_service_name" {
  description = "ClusterIP Service name for the Argo CD API and web UI."
  value       = local.server_service_name
}

output "server_service_cluster_ip" {
  description = "Dynamically assigned ClusterIP address for the Argo CD server."
  value       = data.kubernetes_service_v1.server.spec[0].cluster_ip
}

output "http_service_port" {
  description = "ClusterIP HTTP service port for the web UI and API."
  value       = var.http_service_port
}

output "https_service_port" {
  description = "Upstream HTTPS-designated Service port; the server listener is plaintext while server.insecure is enabled."
  value       = var.https_service_port
}

output "http_cluster_endpoint" {
  description = "Literal in-cluster HTTP endpoint using the Argo CD server ClusterIP."
  value       = "http://${data.kubernetes_service_v1.server.spec[0].cluster_ip}:${var.http_service_port}"
}

output "in_cluster_url" {
  description = "Stable in-cluster DNS endpoint for Argo CD HTTP access."
  value       = "http://${local.server_service_name}.${var.namespace}.svc.cluster.local:${var.http_service_port}"
}

output "url" {
  description = "Browser URL through Tailscale when enabled, otherwise the local port-forward URL."
  value       = local.argocd_url
}

output "tailscale_url" {
  description = "Tailscale URL for the optional web Ingress; empty while disabled."
  value       = var.tailscale_ingress_enabled && local.tailscale_fqdn != "" ? "https://${local.tailscale_fqdn}" : ""
}

output "port_forward_command" {
  description = "kubectl command for browser access without an external ingress."
  value       = "kubectl --kubeconfig=${var.kubeconfig_path} -n ${var.namespace} port-forward svc/${local.server_service_name} ${var.port_forward_local_port}:${var.http_service_port}"
}

output "admin_password_command" {
  description = "Command to read the generated initial Argo CD administrator password."
  value       = "kubectl --kubeconfig=${var.kubeconfig_path} -n ${var.namespace} get secret ${var.release_name}-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d"
}

output "valkey_service_endpoint" {
  description = "Configured external Redis-protocol endpoint backed by Valkey."
  value       = "${var.valkey_host}:${var.valkey_port}"
}

output "alloy_otlp_grpc_endpoint" {
  description = "Alloy ClusterIP DNS endpoint receiving Argo CD traces."
  value       = var.alloy_otlp_grpc_endpoint
}

output "image_updater_enabled" {
  description = "Whether Argo CD Image Updater and its opt-in ImageUpdater resource are installed."
  value       = var.image_updater_enabled
}

output "argocd_image_updater_release_status" {
  description = "Status of the ImageUpdater custom-resource Helm release, or disabled when Image Updater is off."
  value       = var.image_updater_enabled ? helm_release.argocd_image_updater[0].status : "disabled"
}

output "service_monitor_enabled" {
  description = "Whether upstream ServiceMonitors are enabled for Alloy discovery."
  value       = var.service_monitor_enabled
}
