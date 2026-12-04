output "namespace" {
  description = "Namespace where Rancher Manager is installed."
  value       = var.namespace
}

output "release_name" {
  description = "Installed Rancher Helm release name."
  value       = helm_release.rancher.name
}

output "chart_version" {
  description = "Pinned upstream Rancher chart version."
  value       = helm_release.rancher.version
}

output "app_version" {
  description = "Rancher application version reported by Helm."
  value       = helm_release.rancher.metadata.app_version
}

output "ready" {
  description = "Status reported by the Rancher Helm release."
  value       = helm_release.rancher.status
}

output "service_name" {
  description = "ClusterIP Service name for Rancher UI and API."
  value       = var.release_name
}

output "service_cluster_ip" {
  description = "Dynamically assigned ClusterIP for the Rancher Service."
  value       = data.kubernetes_service_v1.rancher.spec[0].cluster_ip
}

output "service_port" {
  description = "Rancher ClusterIP HTTP port used by TLS termination, Tailscale, and port-forward access."
  value       = 80
}

output "service_ports" {
  description = "TCP ports exposed by Rancher's ClusterIP Service."
  value       = [for service_port in data.kubernetes_service_v1.rancher.spec[0].port : service_port.port]
}

output "service_dns_endpoint" {
  description = "Stable in-cluster DNS endpoint for Rancher HTTP."
  value       = "${var.release_name}.${var.namespace}.svc.cluster.local:80"
}

output "local_url" {
  description = "Local browser URL when accessing Rancher through the generated port-forward command."
  value       = "http://${var.tailscale_hostname}.localhost:${var.port_forward_local_port}"
}

output "port_forward_command" {
  description = "Command that forwards Rancher's internal HTTP ClusterIP port to the local development port."
  value       = "kubectl --kubeconfig='${var.kubeconfig_path}' --namespace='${var.namespace}' port-forward --address 127.0.0.1 svc/${var.release_name} ${var.port_forward_local_port}:80"
}

output "bootstrap_secret_name" {
  description = "Kubernetes Secret containing Rancher's generated initial password when bootstrap_password is empty."
  value       = "bootstrap-secret"
}

output "bootstrap_password_generated" {
  description = "Whether Rancher generates the initial password instead of receiving it as an input."
  value       = nonsensitive(var.bootstrap_password) == ""
}

output "tailscale_ingress_enabled" {
  description = "Whether the optional Tailscale Ingress is enabled."
  value       = var.tailscale_ingress_enabled
}

output "tailscale_url" {
  description = "Rancher HTTPS URL through Tailscale, empty while the optional Ingress is disabled."
  value       = var.tailscale_ingress_enabled && local.tailscale_fqdn != "" ? "https://${local.tailscale_fqdn}" : ""
}

output "servicemonitor_enabled" {
  description = "Whether Rancher metrics are exposed to Alloy's ServiceMonitor discovery."
  value       = var.servicemonitor_enabled
}
