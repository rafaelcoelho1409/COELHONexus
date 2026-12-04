# Grafana module outputs.

output "namespace" {
  description = "Namespace where Grafana is installed."
  value       = kubernetes_namespace_v1.grafana.metadata[0].name
}

output "chart_version" {
  description = "Pinned Grafana Community Helm chart dependency version."
  value       = local.chart_metadata.dependencies[0].version
}

output "app_version" {
  description = "Grafana application version pinned by the parent chart."
  value       = local.chart_metadata.appVersion
}

output "service_name" {
  description = "ClusterIP Service name for Grafana's HTTP interface."
  value       = local.service_name
}

output "service_cluster_ip" {
  description = "Dynamically assigned ClusterIP. It can change if the Service is recreated."
  value       = data.kubernetes_service_v1.grafana.spec[0].cluster_ip
}

output "service_port" {
  description = "ClusterIP TCP port for Grafana's native HTTP listener."
  value       = var.service_port
}

output "cluster_ip_url" {
  description = "Literal ClusterIP URL for Grafana from a network that can route to the cluster."
  value       = "http://${data.kubernetes_service_v1.grafana.spec[0].cluster_ip}:${var.service_port}"
}

output "service_dns_url" {
  description = "In-cluster DNS URL used by services and port-forwarding."
  value       = "http://${local.service_name}.${var.namespace}.svc.cluster.local:${var.service_port}"
}

output "port_forward_command" {
  description = "Command to access Grafana locally through the k3d-coelhonexus kubeconfig."
  value       = "kubectl --kubeconfig infrastructure/live/dev/00-bootstrap/k3d/kubeconfig --namespace ${var.namespace} port-forward service/${local.service_name} ${var.service_port}:${var.service_port}"
}

output "release_status" {
  description = "Helm release status; 'deployed' indicates successful installation."
  value       = helm_release.grafana.status
}

output "servicemonitor_enabled" {
  description = "Whether the Grafana chart creates a ServiceMonitor."
  value       = var.servicemonitor_enabled
}

output "tailscale_ingress_enabled" {
  description = "Whether the optional Tailscale Ingress is enabled."
  value       = var.tailscale_ingress_enabled
}

output "dashboard_count" {
  description = "Number of Grafana.com dashboards installed as Helm-managed ConfigMaps."
  value       = length(local.dashboard_values)
}

output "dashboard_label_selector" {
  description = "Label selector for dashboard ConfigMaps consumed by the Grafana sidecar."
  value = {
    grafana_dashboard = "1"
  }
}

output "datasource_label_selector" {
  description = "Label selector for the Tempo datasource ConfigMap consumed by the Grafana sidecar."
  value = {
    grafana_datasource = "1"
  }
}
