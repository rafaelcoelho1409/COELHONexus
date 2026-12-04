# Rancher runs against Kubernetes' own API/etcd state. It has no external
# PostgreSQL or Valkey datastore; Alloy scrapes its optional ServiceMonitor.
locals {
  chart_metadata   = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  support_defaults = yamldecode(file("${path.module}/../helm/values.yaml"))
  rancher_defaults = yamldecode(file("${path.module}/../helm/rancher-values.yaml"))

  labels = {
    "app.kubernetes.io/name"       = "rancher"
    "app.kubernetes.io/instance"   = var.release_name
    "app.kubernetes.io/managed-by" = "terraform"
  }

  tailscale_fqdn   = var.tailscale_domain != "" ? "${var.tailscale_hostname}.${var.tailscale_domain}" : ""
  rancher_hostname = var.tailscale_ingress_enabled && local.tailscale_fqdn != "" ? local.tailscale_fqdn : "${var.tailscale_hostname}.localhost"
  namespace_name = var.manage_namespace ? (
    kubernetes_namespace_v1.rancher[0].metadata[0].name
  ) : data.kubernetes_namespace_v1.rancher[0].metadata[0].name

  rancher_extra_env = concat(
    [
      {
        name  = "GOMEMLIMIT"
        value = var.gomemlimit
      },
      {
        name  = "GOGC"
        value = tostring(var.gogc)
      },
      {
        name  = "CATTLE_WORKER_COUNT"
        value = tostring(var.cattle_worker_count)
      },
      {
        name  = "CATTLE_RESYNC_DEFAULT"
        value = tostring(var.cattle_resync_seconds)
      },
    ],
    var.enable_prometheus_metrics ? [
      {
        name  = "CATTLE_PROMETHEUS_METRICS"
        value = "true"
      }
    ] : []
  )

  uses_legacy_image_values = startswith(var.chart_version, "2.14.")
  rancher_image_values = {
    image = merge(local.rancher_defaults.image, {
      repository = var.rancher_image_repository
      tag        = var.rancher_image_tag
    })
    rancherImage           = local.uses_legacy_image_values ? var.rancher_image_repository : ""
    rancherImageTag        = local.uses_legacy_image_values ? var.rancher_image_tag : ""
    rancherImagePullPolicy = local.uses_legacy_image_values ? local.rancher_defaults.image.pullPolicy : ""
  }

  rancher_values = merge(
    local.rancher_defaults,
    {
      nameOverride = var.release_name
      hostname     = local.rancher_hostname
      replicas     = var.replicas
      service = merge(local.rancher_defaults.service, {
        type        = "ClusterIP"
        disableHTTP = false
      })
      networkExposure = merge(local.rancher_defaults.networkExposure, {
        type = "none"
      })
      ingress = merge(local.rancher_defaults.ingress, {
        enabled = false
      })
      auditLog = merge(local.rancher_defaults.auditLog, {
        enabled = var.audit_log_level > 0
        level   = var.audit_log_level
      })
      resources = {
        requests = {
          cpu    = var.cpu_request
          memory = var.memory_request
        }
        limits = {
          memory = var.memory_limit
        }
      }
      extraEnv = local.rancher_extra_env
    },
    local.rancher_image_values,
  )

  rancher_values_with_features = merge(local.rancher_values, {
    features = var.rancher_features
  })

  service_monitor_values = merge(local.support_defaults.coelhonexus.serviceMonitor, {
    enabled             = var.servicemonitor_enabled
    prometheusRelease   = var.prometheus_release
    rancherVersion      = var.chart_version
    scrapeInterval      = var.scrape_interval
    scrapeTimeout       = var.scrape_timeout
    serviceSelectorName = var.release_name
  })

  support_values = {
    coelhonexus = {
      serviceMonitor = local.service_monitor_values
    }
  }
}

resource "kubernetes_namespace_v1" "rancher" {
  count = var.manage_namespace ? 1 : 0

  metadata {
    name   = var.namespace
    labels = local.labels
  }

  lifecycle {
    prevent_destroy = true
  }
}

data "kubernetes_namespace_v1" "rancher" {
  count = var.manage_namespace ? 0 : 1

  metadata {
    name = var.namespace
  }
}

resource "helm_release" "rancher" {
  name       = var.release_name
  repository = var.chart_repository
  chart      = "rancher"
  version    = var.chart_version
  namespace  = local.namespace_name

  values = [yamlencode(local.rancher_values_with_features)]

  set_sensitive = var.bootstrap_password == "" ? [] : [
    {
      name  = "bootstrapPassword"
      value = var.bootstrap_password
    }
  ]

  wait          = true
  wait_for_jobs = true
  timeout       = var.helm_timeout
}

# The local support chart owns only custom resources. It does not create or
# adopt the upstream Rancher Service, namespace, or workload.
resource "helm_release" "rancher_support" {
  name      = "${var.release_name}-support"
  chart     = "${path.module}/../helm"
  version   = local.chart_metadata.version
  namespace = local.namespace_name

  values = [yamlencode(local.support_values)]

  wait    = true
  timeout = 300

  depends_on = [helm_release.rancher]
}

# Keep the existing Terraform-managed Ingress address for the homelab unit.
# The resource is absent in dev while Tailscale exposure remains disabled.
resource "kubernetes_manifest" "rancher_ingress" {
  count = var.tailscale_ingress_enabled ? 1 : 0

  manifest = {
    apiVersion = "networking.k8s.io/v1"
    kind       = "Ingress"
    metadata = {
      name      = "${var.release_name}-tailscale"
      namespace = var.namespace
      labels = merge(local.labels, {
        "app.kubernetes.io/component" = "web-ingress"
      })
      annotations = {
        "tailscale.com/hostname" = var.tailscale_hostname
      }
    }
    spec = {
      ingressClassName = var.tailscale_ingress_class
      rules = [
        {
          host = local.tailscale_fqdn
          http = {
            paths = [
              {
                path     = "/"
                pathType = "Prefix"
                backend = {
                  service = {
                    name = var.release_name
                    port = {
                      number = 80
                    }
                  }
                }
              }
            ]
          }
        }
      ]
      tls = [
        {
          hosts = [local.tailscale_fqdn]
        }
      ]
    }
  }

  depends_on = [helm_release.rancher]
}

moved {
  from = kubernetes_manifest.rancher_ingress
  to   = kubernetes_manifest.rancher_ingress[0]
}

data "kubernetes_service_v1" "rancher" {
  metadata {
    name      = var.release_name
    namespace = var.namespace
  }

  depends_on = [helm_release.rancher]
}
