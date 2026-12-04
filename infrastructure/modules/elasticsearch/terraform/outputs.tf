output "namespace" {
  description = "Namespace containing the Elasticsearch ECK resource."
  value       = var.namespace
}

output "service_name" {
  description = "ECK-managed Elasticsearch HTTP ClusterIP Service."
  value       = format("%s-es-http", var.release_name)
}

output "service_port" {
  description = "Standard Elasticsearch HTTP API port."
  value       = 9200
}

output "in_cluster_url" {
  description = "HTTP endpoint for services running in the development Kubernetes cluster."
  value       = format("http://%s-es-http.%s.svc.cluster.local:9200", var.release_name, var.namespace)
}

output "elasticsearch_version" {
  description = "Elasticsearch application version."
  value       = var.elasticsearch_version
}

output "operator_chart_version" {
  description = "Installed ECK operator Helm chart version."
  value       = helm_release.eck_operator.version
}

output "password_secret_name" {
  description = "ECK-managed Secret holding the configured elastic password."
  value       = format("%s-es-elastic-user", var.release_name)
}

output "password_retrieval_command" {
  description = "Command to retrieve the configured administrator password."
  value       = format("kubectl get secret -n %s %s-es-elastic-user -o jsonpath='{.data.elastic}' | base64 -d", var.namespace, var.release_name)
}

output "snapshot_bucket" {
  description = "RustFS bucket used for Elasticsearch snapshots."
  value       = var.backup_bucket
}

output "ready" {
  description = "Elasticsearch Helm release status."
  value       = helm_release.elasticsearch.status
}
