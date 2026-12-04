# =============================================================================
# monitoring-crds — outputs
# =============================================================================

output "release_name" {
  description = "Helm release name managing the Prometheus Operator CRD definitions."
  value       = helm_release.crds.name
}

output "namespace" {
  description = "Namespace containing the Helm release record; the CRDs themselves are cluster-scoped."
  value       = helm_release.crds.namespace
}

output "chart_version" {
  description = "Installed prometheus-community/prometheus-operator-crds chart version."
  value       = helm_release.crds.version
}

output "app_version" {
  description = "Prometheus Operator version supplying the installed CRD definitions."
  value       = helm_release.crds.metadata.app_version
}

output "ready" {
  description = "Helm release status; expected to be 'deployed' after a successful apply."
  value       = helm_release.crds.status
}
