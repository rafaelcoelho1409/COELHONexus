# =============================================================================
# Valkey module — official chart with persistent, authenticated ClusterIP
# =============================================================================
# The local parent chart includes the upstream Valkey chart as a dependency and
# adds one optional Tailscale L3 Service template. OpenTofu owns the namespace
# and write-only ACL Secret.
# =============================================================================

locals {
  chart_metadata = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  chart_values   = yamldecode(file("${path.module}/../helm/values.yaml"))

  valkey_chart_version = local.chart_metadata.dependencies[0].version

  auth_secret_name = "${var.release_name}-auth"
  service_name     = var.release_name

  valkey_values = merge(local.chart_values.valkey, {
    fullnameOverride = local.service_name

    image = merge(local.chart_values.valkey.image, {
      tag = var.image_tag
    })

    service = merge(local.chart_values.valkey.service, {
      type = "ClusterIP"
      port = var.service_port
    })

    persistence = merge(local.chart_values.valkey.persistence, {
      enabled         = true
      storageClass    = var.storage_class
      size            = var.storage_size
      keepOnUninstall = true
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

    auth = merge(local.chart_values.valkey.auth, {
      enabled             = true
      usersExistingSecret = local.auth_secret_name
      aclUsers = {
        default = {
          permissions = "~* &* +@all"
          passwordKey = "default"
        }
      }
    })

    metrics = merge(local.chart_values.valkey.metrics, {
      enabled = true

      exporter = merge(local.chart_values.valkey.metrics.exporter, {
        image = merge(local.chart_values.valkey.metrics.exporter.image, {
          tag = var.exporter_image_tag
        })
      })

      serviceMonitor = merge(local.chart_values.valkey.metrics.serviceMonitor, {
        enabled = var.servicemonitor_enabled
        labels = merge(local.chart_values.valkey.metrics.serviceMonitor.labels, {
          release = var.prometheus_release
        })
      })
    })
  })

  helm_values = merge(local.chart_values, {
    valkey = local.valkey_values
    tailscale = merge(local.chart_values.tailscale, {
      enabled  = var.tailscale_service_enabled
      hostname = var.tailscale_hostname
    })
  })
}

# Keep the namespace independent from the Helm release. Preventing its removal
# protects the persistent data PVC from an accidental module destroy.
resource "kubernetes_namespace_v1" "valkey" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "valkey"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

# data_wo keeps the ACL password out of OpenTofu state and Helm values.
# Increment auth_password_revision when rotating the Kubernetes Secret.
resource "kubernetes_secret_v1" "auth" {
  metadata {
    name      = local.auth_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "valkey"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    default = var.auth_password
  }
  data_wo_revision = var.auth_password_revision

  depends_on = [kubernetes_namespace_v1.valkey]
}

resource "helm_release" "valkey" {
  name             = var.release_name
  chart            = "${path.module}/../helm"
  namespace        = var.namespace
  create_namespace = false

  values = [yamlencode(local.helm_values)]

  wait    = true
  timeout = 600

  depends_on = [
    kubernetes_namespace_v1.valkey,
    kubernetes_secret_v1.auth,
  ]
}

data "kubernetes_service_v1" "valkey" {
  metadata {
    name      = local.service_name
    namespace = var.namespace
  }

  depends_on = [helm_release.valkey]
}
