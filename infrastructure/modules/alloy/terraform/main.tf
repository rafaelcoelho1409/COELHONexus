# Grafana Alloy is installed from a local wrapper chart. The metrics/OTLP
# StatefulSet and file-based log DaemonSet are separate Helm releases so log
# collection cannot starve the cluster-wide receiver and scrape pipelines.
locals {
  chart_metadata = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  chart_values   = yamldecode(file("${path.module}/../helm/values.yaml"))
  logs_values    = local.chart_values.coelhonexus.profiles.logs

  parent_chart_version              = local.chart_metadata.version
  chart_version                     = local.chart_metadata.dependencies[0].version
  app_version                       = local.chart_metadata.appVersion

  metrics_env = [
    { name = "MIMIR_REMOTE_WRITE_URL", value = var.mimir_remote_write_url },
    { name = "LOKI_OTLP_HTTP_ENDPOINT", value = var.loki_otlp_http_endpoint },
    { name = "TEMPO_OTLP_GRPC_ENDPOINT", value = var.tempo_otlp_grpc_endpoint },
    { name = "COELHONEXUS_CLUSTER", value = var.cluster_label },
    { name = "GOMEMLIMIT", value = "600MiB" },
    { name = "GOGC", value = "75" },
  ]

  logs_env = [
    { name = "LOKI_PUSH_URL", value = var.loki_push_url },
    { name = "COELHONEXUS_CLUSTER", value = var.cluster_label },
    { name = "LOG_NAMESPACE_DENYLIST", value = format("^(%s)$", join("|", var.logs_excluded_namespaces)) },
    { name = "GOMEMLIMIT", value = "190MiB" },
    { name = "GOGC", value = "75" },
  ]

  metrics_upstream_values = merge(local.chart_values.alloy, {
    fullnameOverride = var.release_name
    controller = merge(local.chart_values.alloy.controller, {
      type     = "statefulset"
      replicas = 1
      volumeClaimTemplates = [
        {
          metadata = { name = "alloy-data" }
          spec = {
            accessModes      = ["ReadWriteOnce"]
            storageClassName = var.storage_class
            resources = {
              requests = { storage = var.storage_size }
            }
          }
        }
      ]
    })
    alloy = merge(local.chart_values.alloy.alloy, {
      storagePath = "/var/lib/alloy"
      mounts = merge(local.chart_values.alloy.alloy.mounts, {
        extra = [
          {
            name      = "alloy-data"
            mountPath = "/var/lib/alloy"
          }
        ]
      })
      listenPort = var.service_port
      configMap = merge(local.chart_values.alloy.alloy.configMap, {
        content = file("${path.module}/../helm/files/metrics.alloy")
      })
      extraEnv = local.metrics_env
      extraPorts = [
        {
          name        = "otlp-grpc"
          port        = var.otlp_grpc_port
          targetPort  = var.otlp_grpc_port
          protocol    = "TCP"
          appProtocol = "h2c"
        },
        {
          name       = "otlp-http"
          port       = var.otlp_http_port
          targetPort = var.otlp_http_port
          protocol   = "TCP"
        },
      ]
      resources = {
        requests = {
          cpu    = var.metrics_cpu_request
          memory = var.metrics_memory_request
        }
        limits = {
          memory = var.metrics_memory_limit
        }
      }
    })
    crds = { create = false }
    rbac = merge(local.chart_values.alloy.rbac, { create = true })
    service = merge(local.chart_values.alloy.service, {
      enabled = true
      type    = "ClusterIP"
    })
    serviceAccount = merge(local.chart_values.alloy.serviceAccount, {
      create                       = true
      name                         = var.release_name
      automountServiceAccountToken = true
    })
    serviceMonitor = merge(local.chart_values.alloy.serviceMonitor, {
      enabled = var.servicemonitor_enabled
      additionalLabels = merge(
        local.chart_values.alloy.serviceMonitor.additionalLabels,
        { release = var.prometheus_release },
      )
    })
  })

  logs_upstream_values = merge(local.logs_values.alloy, {
    fullnameOverride = var.logs_release_name
    controller = merge(local.logs_values.alloy.controller, {
      type = "daemonset"
    })
    alloy = merge(local.logs_values.alloy.alloy, {
      configMap = merge(local.logs_values.alloy.alloy.configMap, {
        content = file("${path.module}/../helm/files/logs.alloy")
      })
      extraEnv = local.logs_env
      resources = {
        requests = {
          cpu    = var.logs_cpu_request
          memory = var.logs_memory_request
        }
        limits = {
          memory = var.logs_memory_limit
        }
      }
    })
    crds = { create = false }
    # The upstream chart renders an invalid ClusterRole when custom rules are
    # set alongside an empty clusterRules list. The wrapper chart owns the
    # narrowly scoped pod-discovery RBAC for this log DaemonSet instead.
    rbac    = merge(local.logs_values.alloy.rbac, { create = false })
    service = merge(local.logs_values.alloy.service, { enabled = false })
    serviceAccount = merge(local.logs_values.alloy.serviceAccount, {
      create                       = true
      name                         = var.logs_release_name
      automountServiceAccountToken = true
    })
    serviceMonitor = merge(local.logs_values.alloy.serviceMonitor, { enabled = false })
  })

  tailscale_ingress = merge(local.chart_values.coelhonexus.tailscaleIngress, {
    enabled          = var.tailscale_ingress_enabled
    hostname         = var.tailscale_hostname
    domain           = var.tailscale_domain
    ingressClassName = var.tailscale_ingress_class
    serviceName      = var.release_name
    servicePort      = var.otlp_http_port
  })

  metrics_helm_values = {
    coelhonexus = {
      kubeletScrape = merge(local.chart_values.coelhonexus.kubeletScrape, {
        enabled            = true
        serviceAccountName = var.release_name
      })
      logsRbac         = local.chart_values.coelhonexus.logsRbac
      tailscaleIngress = local.tailscale_ingress
    }
    alloy = local.metrics_upstream_values
  }

  logs_helm_values = {
    coelhonexus = {
      kubeletScrape = merge(local.logs_values.kubeletScrape, {
        enabled = false
      })
      logsRbac = local.logs_values.logsRbac
      tailscaleIngress = merge(local.logs_values.tailscaleIngress, {
        enabled = false
      })
    }
    alloy = local.logs_upstream_values
  }
}

resource "kubernetes_namespace_v1" "alloy" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "alloy"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "telemetry-collector"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "helm_release" "alloy" {
  name             = var.release_name
  chart            = "${path.module}/../helm"
  version          = local.parent_chart_version
  namespace        = var.namespace
  create_namespace = false

  dependency_update = true
  upgrade_install   = true
  atomic            = true
  wait              = true
  timeout           = var.helm_timeout
  max_history       = 5

  values = [yamlencode(local.metrics_helm_values)]

  depends_on = [kubernetes_namespace_v1.alloy]
}

resource "helm_release" "alloy_logs" {
  name             = var.logs_release_name
  chart            = "${path.module}/../helm"
  version          = local.parent_chart_version
  namespace        = var.namespace
  create_namespace = false

  dependency_update = true
  upgrade_install   = true
  atomic            = true
  wait              = true
  timeout           = var.helm_timeout
  max_history       = 5

  values = [yamlencode(local.logs_helm_values)]

  depends_on = [
    kubernetes_namespace_v1.alloy,
    helm_release.alloy,
  ]
}

data "kubernetes_service_v1" "alloy" {
  metadata {
    name      = var.release_name
    namespace = var.namespace
  }

  depends_on = [helm_release.alloy]
}
