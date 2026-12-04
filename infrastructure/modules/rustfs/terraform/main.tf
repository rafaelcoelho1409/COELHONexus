# =============================================================================
# RustFS module — S3-compatible object storage for the parallel dev cluster
# =============================================================================
#
# The upstream RustFS chart owns the server, persistence, and ClusterIP
# Services. This module's local chart owns optional Tailscale Ingresses; Helm
# creates the Namespace for that release. Both routes are disabled by default.
#
# RustFS root credentials are stored in a Terraform-managed write-only
# Kubernetes Secret and passed to the chart by name, not through Helm values.
# =============================================================================

locals {
  chart_metadata  = yamldecode(file(format("%s/../helm/Chart.yaml", path.module)))
  module_values   = yamldecode(file(format("%s/../helm/values.yaml", path.module)))
  rustfs_defaults = local.module_values.rustfs

  service_name                 = format("%s-svc", var.release_name)
  root_credentials_secret_name = format("%s-root-credentials", var.release_name)

  rustfs_values = merge(local.rustfs_defaults, {
    fullnameOverride = var.release_name

    image = merge(local.rustfs_defaults.image, {
      rustfs = merge(local.rustfs_defaults.image.rustfs, {
        repository = var.image_repository
        tag        = var.image_tag
        pullPolicy = var.image_pull_policy
      })
    })

    mode = merge(local.rustfs_defaults.mode, {
      standalone = merge(local.rustfs_defaults.mode.standalone, {
        enabled = true
      })
      distributed = merge(local.rustfs_defaults.mode.distributed, {
        enabled = false
      })
    })

    secret = merge(local.rustfs_defaults.secret, {
      existingSecret = local.root_credentials_secret_name
    })

    service = merge(local.rustfs_defaults.service, {
      type = "ClusterIP"
      endpoint = merge(local.rustfs_defaults.service.endpoint, {
        port = var.api_port
      })
      console = merge(local.rustfs_defaults.service.console, {
        port = var.console_port
      })
    })

    # The upstream chart enables a generic Ingress by default. This module
    # owns the optional Tailscale routes in its local chart instead.
    ingress = merge(local.rustfs_defaults.ingress, {
      enabled = false
    })
    gatewayApi = merge(local.rustfs_defaults.gatewayApi, {
      enabled = false
    })

    storageclass = merge(local.rustfs_defaults.storageclass, {
      name            = var.storage_class
      dataStorageSize = var.storage_size
      logStorageSize  = var.log_storage_size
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

    serviceAccount = merge(local.rustfs_defaults.serviceAccount, {
      automount = false
    })
    enableServiceLinks = false

    config = merge(local.rustfs_defaults.config, {
      rustfs = merge(local.rustfs_defaults.config.rustfs, {
        region          = var.region
        address         = format(":%d", var.api_port)
        console_address = format(":%d", var.console_port)
        obs_endpoint = merge(local.rustfs_defaults.config.rustfs.obs_endpoint, {
          enabled       = var.otlp_endpoint != ""
          base_endpoint = var.otlp_endpoint
          metrics = merge(local.rustfs_defaults.config.rustfs.obs_endpoint.metrics, {
            enabled = var.otlp_endpoint != ""
          })
        })
      })
    })
  })

  ingress_values = {
    tailscaleIngress = merge(local.module_values.tailscaleIngress, {
      enabled = var.tailscale_ingress_enabled
      ingress = {
        api = merge(local.module_values.tailscaleIngress.ingress.api, {
          name             = substr(format("%s-api-tailscale", var.release_name), 0, 63)
          hostname         = var.tailscale_hostname_api
          ingressClassName = var.tailscale_ingress_class
          backend = merge(local.module_values.tailscaleIngress.ingress.api.backend, {
            serviceName = local.service_name
            servicePort = var.api_port
          })
        })
        console = merge(local.module_values.tailscaleIngress.ingress.console, {
          name             = substr(format("%s-console-tailscale", var.release_name), 0, 63)
          hostname         = var.tailscale_hostname_console
          ingressClassName = var.tailscale_ingress_class
          backend = merge(local.module_values.tailscaleIngress.ingress.console.backend, {
            serviceName = local.service_name
            servicePort = var.console_port
          })
        })
      }
    })
  }
}

# Let the Helm provider create the Namespace. The local chart contains only
# optional Ingress resources and deliberately does not render a Namespace too.
resource "helm_release" "rustfs_ingress" {
  name             = format("%s-ingress", var.release_name)
  chart            = format("%s/../helm", path.module)
  version          = local.chart_metadata.version
  namespace        = var.namespace
  create_namespace = true
  take_ownership   = true
  upgrade_install  = true

  values = [yamlencode(local.ingress_values)]

  wait    = true
  timeout = 600
}

# data_wo keeps both root keys out of Terraform state. Increment the revision
# input when rotating the key pair so Kubernetes updates the write-only data.
resource "kubernetes_secret_v1" "root_credentials" {
  metadata {
    name      = local.root_credentials_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "rustfs"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    RUSTFS_ACCESS_KEY = var.root_access_key
    RUSTFS_SECRET_KEY = var.root_secret_key
  }
  data_wo_revision = var.root_credentials_revision

  depends_on = [helm_release.rustfs_ingress]
}

# The official chart owns RustFS and its single ClusterIP Service. The chart's
# fullname is pinned to the release name so outputs and future Tailscale
# Ingress backends resolve to the same predictable Service name.
resource "helm_release" "rustfs" {
  name       = var.release_name
  repository = "https://charts.rustfs.com"
  chart      = "rustfs"
  version    = var.chart_version
  namespace  = var.namespace

  values = [yamlencode(local.rustfs_values)]

  wait          = true
  wait_for_jobs = true
  timeout       = 600

  depends_on = [
    helm_release.rustfs_ingress,
    kubernetes_secret_v1.root_credentials,
  ]
}

# The Service ClusterIP is dynamic. Read it after Helm has created the Service
# so callers can use the literal http://<cluster-ip>:<port> form when needed.
data "kubernetes_service_v1" "rustfs" {
  metadata {
    name      = local.service_name
    namespace = var.namespace
  }

  depends_on = [helm_release.rustfs]
}
