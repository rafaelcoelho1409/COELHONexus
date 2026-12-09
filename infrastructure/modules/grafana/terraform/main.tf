# Grafana uses a local parent chart to install the pinned upstream chart and
# render the PostgreSQL bootstrap Job, sidecar RBAC, dashboards, and optional
# Tailscale Ingress. OpenTofu owns the namespace and write-only Secrets.

locals {
  chart_metadata   = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  module_values    = yamldecode(file("${path.module}/../helm/values.yaml"))
  grafana_defaults = local.module_values.grafana

  service_name               = var.release_name
  admin_secret_name          = "${var.release_name}-admin"
  credentials_secret_name    = "${var.release_name}-credentials"
  postgres_admin_secret_name = "${var.release_name}-postgresql-admin"

  grafana_ini = merge(local.grafana_defaults["grafana.ini"], {
    server = merge(local.grafana_defaults["grafana.ini"].server, {
      domain   = var.tailscale_ingress_enabled ? "${var.tailscale_hostname}.${var.tailscale_domain}" : "localhost"
      root_url = var.tailscale_ingress_enabled ? "https://${var.tailscale_hostname}.${var.tailscale_domain}/" : "http://localhost:${var.service_port}/"
    })
    database = merge(local.grafana_defaults["grafana.ini"].database, {
      host = "${var.postgres_host}:${var.postgres_port}"
      name = var.grafana_database_name
      user = var.grafana_database_user
    })
    remote_cache = merge(local.grafana_defaults["grafana.ini"].remote_cache, {
      connstr = format(
        "network=tcp,addr=%s:%d,pool_size=10,db=%d,username=default,password=$__env{VALKEY_PASSWORD},ssl=false",
        var.valkey_host,
        var.valkey_port,
        var.valkey_database,
      )
    })
  })

  datasource_values = {
    "datasources.yaml" = {
      apiVersion = 1
      datasources = [
        {
          name      = "Mimir"
          uid       = "mimir"
          type      = "prometheus"
          access    = "proxy"
          url       = var.mimir_url
          isDefault = true
          editable  = false
          jsonData = {
            httpMethod     = "POST"
            prometheusType = "Mimir"
            timeInterval   = "15s"
            exemplarTraceIdDestinations = [
              {
                datasourceUid   = "tempo"
                name            = "trace_id"
                urlDisplayLabel = "View trace"
              }
            ]
          }
        },
        {
          name     = "Loki"
          uid      = "loki"
          type     = "loki"
          access   = "proxy"
          url      = var.loki_url
          editable = false
          jsonData = {
            maxLines = 1000
            derivedFields = [
              {
                name            = "TraceID"
                matcherRegex    = "trace_id=([a-fA-F0-9]{32})"
                datasourceUid   = "tempo"
                url             = "$$${__value.raw}"
                urlDisplayLabel = "View trace"
              }
            ]
          }
        },
      ]
    }
  }

  grafana_values = merge(local.grafana_defaults, {
    fullnameOverride = var.release_name
    replicas         = 1
    admin = merge(local.grafana_defaults.admin, {
      existingSecret = local.admin_secret_name
    })
    envFromSecrets = [
      {
        name     = local.credentials_secret_name
        optional = false
      }
    ]
    "grafana.ini" = local.grafana_ini
    datasources   = local.datasource_values
    service = merge(local.grafana_defaults.service, {
      type       = "ClusterIP"
      port       = var.service_port
      targetPort = 3000
    })
    ingress = merge(local.grafana_defaults.ingress, {
      enabled = false
    })
    persistence = merge(local.grafana_defaults.persistence, {
      enabled = false
    })
    resources = {
      requests = {
        cpu    = var.grafana_cpu_request
        memory = var.grafana_memory_request
      }
      limits = {
        memory = var.grafana_memory_limit
      }
    }
    serviceMonitor = merge(local.grafana_defaults.serviceMonitor, {
      enabled       = var.servicemonitor_enabled
      interval      = "30s"
      scrapeTimeout = "10s"
      labels = merge(local.grafana_defaults.serviceMonitor.labels, {
        release = var.prometheus_release
      })
    })
    rbac = merge(local.grafana_defaults.rbac, {
      create = false
    })
    serviceAccount = merge(local.grafana_defaults.serviceAccount, {
      create = true
      name   = var.release_name
    })
    podAnnotations = merge(try(local.grafana_defaults.podAnnotations, {}), {
      "coelhonexus.io/credentials-revision"          = tostring(var.credentials_revision)
      "coelhonexus.io/postgresql-admin-revision"     = tostring(var.postgres_admin_password_revision)
      "coelhonexus.io/grafana-admin-secret-revision" = tostring(var.admin_password_revision)
    })
  })

  dashboard_namespaces = [
    "mimir",
    "loki",
    "tempo",
    "monitoring",
  ]

  dashboard_values = {
    for name, dashboard in local.dashboards_to_provision : name => {
      id          = dashboard.id
      folder      = dashboard.folder
      description = dashboard.description
      json        = local.processed_dashboards[name]
    }
  }

  coelhonexus_values = merge(local.module_values.coelhonexus, {
    database = merge(local.module_values.coelhonexus.database, {
      host                  = var.postgres_host
      port                  = var.postgres_port
      adminUser             = var.postgres_admin_user
      name                  = var.grafana_database_name
      user                  = var.grafana_database_user
      adminSecretName       = local.postgres_admin_secret_name
      credentialsSecretName = local.credentials_secret_name
    })
    sidecar = merge(local.module_values.coelhonexus.sidecar, {
      dashboardNamespaces = local.dashboard_namespaces
    })
    tailscaleIngress = merge(local.module_values.coelhonexus.tailscaleIngress, {
      enabled          = var.tailscale_ingress_enabled
      hostname         = var.tailscale_hostname
      domain           = var.tailscale_domain
      ingressClassName = var.tailscale_ingress_class
      serviceName      = local.service_name
      servicePort      = var.service_port
    })
    dashboards = local.dashboard_values
  })

  helm_values = {
    coelhonexus = local.coelhonexus_values
    grafana     = local.grafana_values
  }
}

# Protect Grafana's Kubernetes resources and the credentials Secrets from an
# accidental release teardown. The application database itself lives in the
# PostgreSQL module.
resource "kubernetes_namespace_v1" "grafana" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "grafana"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

# data_wo keeps the admin password out of OpenTofu state and Helm values.
resource "kubernetes_secret_v1" "admin" {
  metadata {
    name      = local.admin_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "grafana"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    "admin-user"     = "admin"
    "admin-password" = var.admin_password
  }
  data_wo_revision = var.admin_password_revision

  depends_on = [kubernetes_namespace_v1.grafana]
}

# data_wo keeps the dedicated PostgreSQL and Valkey credentials out of state.
resource "kubernetes_secret_v1" "credentials" {
  metadata {
    name      = local.credentials_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "grafana"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    GF_DATABASE_PASSWORD = var.grafana_database_password
    VALKEY_PASSWORD      = var.valkey_auth_password
  }
  data_wo_revision = var.credentials_revision

  depends_on = [kubernetes_namespace_v1.grafana]
}

# The PostgreSQL admin password is available to the one-shot bootstrap hook,
# not to Grafana's Deployment.
resource "kubernetes_secret_v1" "postgres_admin" {
  metadata {
    name      = local.postgres_admin_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "grafana"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "database-bootstrap-credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    PGPASSWORD = var.postgres_admin_password
  }
  data_wo_revision = var.postgres_admin_password_revision

  depends_on = [kubernetes_namespace_v1.grafana]
}

resource "helm_release" "grafana" {
  name              = var.release_name
  chart             = "${path.module}/../helm"
  version           = local.chart_metadata.version
  namespace         = var.namespace
  create_namespace  = false
  dependency_update = true
  upgrade_install   = true

  values = [yamlencode(local.helm_values)]

  wait          = true
  wait_for_jobs = true
  timeout       = var.helm_timeout

  depends_on = [
    kubernetes_namespace_v1.grafana,
    kubernetes_secret_v1.admin,
    kubernetes_secret_v1.credentials,
    kubernetes_secret_v1.postgres_admin,
  ]
}

data "kubernetes_service_v1" "grafana" {
  metadata {
    name      = local.service_name
    namespace = var.namespace
  }

  depends_on = [helm_release.grafana]
}
