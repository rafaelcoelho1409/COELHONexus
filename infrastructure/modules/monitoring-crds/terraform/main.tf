# =============================================================================
# monitoring-crds — Prometheus Operator CRD definitions
# =============================================================================
# Installs the upstream CRDs only. It does not deploy Prometheus Operator,
# Prometheus, a collector, a Service, or any ingress. The Helm release's
# namespace stores its release metadata; the CRDs are cluster-scoped.
#
# CRDs enable modules to create ServiceMonitor, PodMonitor, PrometheusRule,
# Probe, and related custom resources. Alloy discovers the scrape resources;
# Mimir remains the metrics backend.
# =============================================================================

resource "helm_release" "crds" {
  name       = var.release_name
  repository = "https://prometheus-community.github.io/helm-charts"
  chart      = "prometheus-operator-crds"
  version    = var.chart_version

  namespace        = var.namespace
  create_namespace = true
  take_ownership   = true

  values = [file("${path.module}/../helm/values.yaml")]

  wait    = true
  timeout = var.helm_timeout

  # Removing these CRDs also removes every custom resource using them. Keep
  # Terraform from uninstalling this foundational cluster-wide release.
  lifecycle {
    prevent_destroy = true
  }
}
