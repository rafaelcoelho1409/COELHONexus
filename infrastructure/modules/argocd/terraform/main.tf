locals {
  chart_metadata = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  chart_values   = yamldecode(file("${path.module}/../helm/values.yaml"))

  chart_dependencies = {
    for dependency in local.chart_metadata.dependencies : dependency.name => dependency
  }

  labels = {
    "app.kubernetes.io/name"       = "argocd"
    "app.kubernetes.io/instance"   = var.release_name
    "app.kubernetes.io/managed-by" = "terraform"
  }

  valkey_secret_name  = "${var.release_name}-valkey-credentials"
  server_service_name = "${var.release_name}-server"
  tailscale_fqdn      = var.tailscale_domain != "" ? "${var.tailscale_hostname}.${var.tailscale_domain}" : ""
  argocd_domain       = var.tailscale_ingress_enabled && local.tailscale_fqdn != "" ? local.tailscale_fqdn : "localhost"
  argocd_url          = var.tailscale_ingress_enabled && local.tailscale_fqdn != "" ? "https://${local.tailscale_fqdn}/" : "http://localhost:${var.port_forward_local_port}/"

  service_monitor_labels = {
    release = var.prometheus_release
  }

  registry_config = [
    {
      name     = "coelhonexus"
      api_url  = "http://${var.k3d_registry_endpoint}"
      prefix   = var.k3d_registry_endpoint
      insecure = true
      default  = true
    },
    {
      name     = "coelhonexus-host-mirror"
      api_url  = "http://${var.k3d_registry_endpoint}"
      prefix   = var.k3d_host_registry_endpoint
      insecure = true
    },
  ]

  upstream_argocd_values = local.chart_values["argo-cd"]
  argocd_values = merge(local.upstream_argocd_values, {
    enabled          = true
    fullnameOverride = var.release_name
    global = merge(local.upstream_argocd_values.global, {
      domain = local.argocd_domain
    })
    configs = merge(local.upstream_argocd_values.configs, {
      cm = merge(local.upstream_argocd_values.configs.cm, {
        url = local.argocd_url
      })
      params = merge(local.upstream_argocd_values.configs.params, {
        "server.insecure"                        = "true"
        "controller.repo.server.timeout.seconds" = "300"
        "otlp.address"                           = var.alloy_otlp_grpc_endpoint
        "otlp.insecure"                          = "true"
        "otlp.sample.ratio"                      = "1.0"
      })
      rbac = merge(local.upstream_argocd_values.configs.rbac, {
        "policy.default" = var.rbac_default_policy
      })
    })
    server = merge(local.upstream_argocd_values.server, {
      service = merge(local.upstream_argocd_values.server.service, {
        type             = "ClusterIP"
        servicePortHttp  = var.http_service_port
        servicePortHttps = var.https_service_port
      })
      ingress = merge(local.upstream_argocd_values.server.ingress, {
        enabled = false
      })
      metrics = merge(local.upstream_argocd_values.server.metrics, {
        enabled = var.service_monitor_enabled
        serviceMonitor = merge(local.upstream_argocd_values.server.metrics.serviceMonitor, {
          enabled          = var.service_monitor_enabled
          interval         = var.scrape_interval
          additionalLabels = merge(local.upstream_argocd_values.server.metrics.serviceMonitor.additionalLabels, local.service_monitor_labels)
        })
      })
    })
    controller = merge(local.upstream_argocd_values.controller, {
      metrics = merge(local.upstream_argocd_values.controller.metrics, {
        enabled = var.service_monitor_enabled
        serviceMonitor = merge(local.upstream_argocd_values.controller.metrics.serviceMonitor, {
          enabled          = var.service_monitor_enabled
          interval         = var.scrape_interval
          additionalLabels = merge(local.upstream_argocd_values.controller.metrics.serviceMonitor.additionalLabels, local.service_monitor_labels)
        })
      })
    })
    repoServer = merge(local.upstream_argocd_values.repoServer, {
      metrics = merge(local.upstream_argocd_values.repoServer.metrics, {
        enabled = var.service_monitor_enabled
        serviceMonitor = merge(local.upstream_argocd_values.repoServer.metrics.serviceMonitor, {
          enabled          = var.service_monitor_enabled
          interval         = var.scrape_interval
          additionalLabels = merge(local.upstream_argocd_values.repoServer.metrics.serviceMonitor.additionalLabels, local.service_monitor_labels)
        })
      })
    })
    applicationSet = merge(local.upstream_argocd_values.applicationSet, {
      enabled = var.applicationset_enabled
      metrics = merge(local.upstream_argocd_values.applicationSet.metrics, {
        enabled = var.service_monitor_enabled
        serviceMonitor = merge(local.upstream_argocd_values.applicationSet.metrics.serviceMonitor, {
          enabled          = var.service_monitor_enabled
          interval         = var.scrape_interval
          additionalLabels = merge(local.upstream_argocd_values.applicationSet.metrics.serviceMonitor.additionalLabels, local.service_monitor_labels)
        })
      })
    })
    dex = merge(local.upstream_argocd_values.dex, {
      enabled = false
    })
    notifications = merge(local.upstream_argocd_values.notifications, {
      enabled = false
    })
    redis = merge(local.upstream_argocd_values.redis, {
      enabled = false
    })
    "redis-ha" = merge(local.upstream_argocd_values["redis-ha"], {
      enabled = false
    })
    externalRedis = merge(local.upstream_argocd_values.externalRedis, {
      host           = var.valkey_host
      username       = "default"
      password       = ""
      port           = var.valkey_port
      existingSecret = local.valkey_secret_name
    })
    redisSecretInit = merge(local.upstream_argocd_values.redisSecretInit, {
      enabled = false
    })
  })

  upstream_image_updater_values = local.chart_values["argocd-image-updater"]
  image_updater_values = merge(local.upstream_image_updater_values, {
    enabled           = var.image_updater_enabled
    fullnameOverride  = var.image_updater_release_name
    namespaceOverride = var.namespace
    image = merge(local.upstream_image_updater_values.image, {
      tag = var.image_updater_image_tag
    })
    extraArgs = ["--interval=${var.image_updater_check_interval}"]
    config = merge(local.upstream_image_updater_values.config, {
      registries = local.registry_config
    })
    metrics = merge(local.upstream_image_updater_values.metrics, {
      enabled = var.service_monitor_enabled
      serviceMonitor = merge(local.upstream_image_updater_values.metrics.serviceMonitor, {
        enabled          = var.service_monitor_enabled
        interval         = var.scrape_interval
        additionalLabels = merge(local.upstream_image_updater_values.metrics.serviceMonitor.additionalLabels, local.service_monitor_labels)
      })
    })
  })

  tailscale_ingress = merge(local.chart_values.coelhonexus.tailscaleIngress, {
    enabled          = var.tailscale_ingress_enabled
    hostname         = var.tailscale_hostname
    domain           = var.tailscale_domain
    ingressClassName = var.tailscale_ingress_class
    serviceName      = local.server_service_name
    servicePort      = var.http_service_port
  })

  release_values = merge(local.chart_values, {
    "argo-cd"              = local.argocd_values
    "argocd-image-updater" = local.image_updater_values
    imageUpdater = merge(local.chart_values.imageUpdater, {
      enabled = false
      name    = var.image_updater_release_name
    })
    coelhonexus = merge(local.chart_values.coelhonexus, {
      tailscaleIngress = local.tailscale_ingress
    })
  })

  image_updater_configuration_values = merge(local.release_values, {
    "argo-cd" = merge(local.argocd_values, {
      enabled = false
    })
    "argocd-image-updater" = merge(local.image_updater_values, {
      enabled = false
    })
    imageUpdater = merge(local.chart_values.imageUpdater, {
      enabled = true
      name    = var.image_updater_release_name
    })
    coelhonexus = merge(local.release_values.coelhonexus, {
      tailscaleIngress = merge(local.tailscale_ingress, {
        enabled = false
      })
    })
  })
}

resource "kubernetes_namespace_v1" "argocd" {
  metadata {
    name   = var.namespace
    labels = merge(local.labels, { "app.kubernetes.io/component" = "gitops" })
  }

  lifecycle {
    prevent_destroy = true
  }
}

# The chart consumes both Secret keys through externalRedis.existingSecret.
# Keeping the write-only payload out of OpenTofu state and Helm values avoids
# storing the Valkey credentials in either system's rendered configuration.
resource "kubernetes_secret_v1" "valkey_credentials" {
  metadata {
    name      = local.valkey_secret_name
    namespace = kubernetes_namespace_v1.argocd.metadata[0].name
    labels    = merge(local.labels, { "app.kubernetes.io/component" = "credentials" })
  }

  type = "Opaque"

  data_wo = {
    "redis-username" = "default"
    "redis-password" = var.valkey_password
  }
  data_wo_revision = var.credentials_revision

  depends_on = [kubernetes_namespace_v1.argocd]
}

resource "helm_release" "argocd" {
  name              = var.release_name
  chart             = "${path.module}/../helm"
  namespace         = kubernetes_namespace_v1.argocd.metadata[0].name
  create_namespace  = false
  dependency_update = true

  values = [yamlencode(local.release_values)]

  wait          = true
  wait_for_jobs = true
  timeout       = var.helm_timeout

  depends_on = [
    kubernetes_namespace_v1.argocd,
    kubernetes_secret_v1.valkey_credentials,
  ]
}

# Install ImageUpdater only after the upstream chart has installed and
# established the ImageUpdater CRD. This keeps the first apply deterministic.
resource "helm_release" "argocd_image_updater" {
  count = var.image_updater_enabled ? 1 : 0

  name              = "${var.release_name}-image-updater"
  chart             = "${path.module}/../helm"
  namespace         = kubernetes_namespace_v1.argocd.metadata[0].name
  create_namespace  = false
  dependency_update = true

  values = [yamlencode(local.image_updater_configuration_values)]

  wait    = true
  timeout = var.helm_timeout

  depends_on = [helm_release.argocd]
}

data "kubernetes_service_v1" "server" {
  metadata {
    name      = local.server_service_name
    namespace = var.namespace
  }

  depends_on = [helm_release.argocd]
}
