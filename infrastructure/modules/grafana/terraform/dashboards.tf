# Grafana dashboard JSON is public configuration, fetched at plan time and
# installed as individual Helm-managed ConfigMaps for the chart sidecar.

locals {
  dashboard_catalog = jsondecode(file("${path.module}/files/dashboards.json"))

  dashboards_to_provision = var.dashboard_provisioning_enabled ? {
    for dashboard in local.dashboard_catalog.dashboards : dashboard.name => {
      id          = dashboard.id
      folder      = dashboard.folder
      description = dashboard.description
    }
  } : {}
}

data "http" "grafana_dashboard" {
  for_each = local.dashboards_to_provision

  url = "https://grafana.com/api/dashboards/${each.value.id}/revisions/latest/download"

  request_headers = {
    Accept = "application/json"
  }
}

locals {
  # Normalize common Grafana.com datasource placeholders to this cluster's UIDs.
  dashboard_datasource_loki = {
    for name in keys(local.dashboards_to_provision) : name => replace(
      data.http.grafana_dashboard[name].response_body,
      "/\\$\\{DS_LOKI[A-Za-z0-9_-]*\\}/",
      "Loki",
    )
  }

  dashboard_datasource_tempo = {
    for name, body in local.dashboard_datasource_loki : name => replace(
      body,
      "/\\$\\{DS_TEMPO[A-Za-z0-9_-]*\\}/",
      "Tempo",
    )
  }

  dashboard_datasource_metrics = {
    for name, body in local.dashboard_datasource_tempo : name => replace(
      replace(
        replace(body, "/\\$\\{DS_[A-Za-z0-9_-]+\\}/", "Mimir"),
        "/\\$DS_[A-Za-z0-9_-]+/",
        "Mimir",
      ),
      "\"datasource\": \"Prometheus\"",
      "\"datasource\": \"Mimir\"",
    )
  }

  processed_dashboards = {
    for name, body in local.dashboard_datasource_metrics : name => replace(
      replace(
        replace(body, "\"uid\": \"Prometheus\"", "\"uid\": \"mimir\""),
        "\"uid\": \"prometheus\"",
        "\"uid\": \"mimir\"",
      ),
      "\"text\": \"Prometheus\"",
      "\"text\": \"Mimir\"",
    )
  }
}
