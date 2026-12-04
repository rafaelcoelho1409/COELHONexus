# =============================================================================
# Grafana Mimir — single-process metrics backend for the dev cluster
# =============================================================================
# The local Helm chart installs one Mimir StatefulSet in monolithic mode.
# Terraform owns the namespace and write-only RustFS credentials. The chart
# owns the Mimir resources and runs an S3 bucket bootstrap hook before install
# or upgrade.
# =============================================================================

locals {
  chart_metadata = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  module_values  = yamldecode(file("${path.module}/../helm/values.yaml"))
  defaults       = local.module_values.mimir

  service_name        = var.release_name
  s3_credentials_name = "${var.release_name}-s3-credentials"

  # Mimir's S3 client takes host:port and an explicit insecure flag; the AWS
  # CLI bootstrap hook needs the full URL. The input stays one RustFS endpoint.
  s3_endpoint_host = trimsuffix(
    trimprefix(trimprefix(var.s3_endpoint, "https://"), "http://"),
    "/",
  )

  mimir_values = merge(local.defaults, {
    image = merge(local.defaults.image, {
      tag = var.image_tag
    })

    service = merge(local.defaults.service, {
      port = var.service_port
    })

    storage = merge(local.defaults.storage, {
      endpoint          = local.s3_endpoint_host
      bootstrapEndpoint = var.s3_endpoint
      region            = var.s3_region
      insecure          = var.s3_insecure
      existingSecret    = local.s3_credentials_name
      buckets = {
        blocks       = var.blocks_bucket
        ruler        = var.ruler_bucket
        alertmanager = var.alertmanager_bucket
      }
    })

    persistence = merge(local.defaults.persistence, {
      storageClassName = var.storage_class
      size             = var.storage_size
    })

    retention = var.retention_period

    resources = {
      requests = {
        cpu    = var.cpu_request
        memory = var.memory_request
      }
      limits = {
        memory = var.memory_limit
      }
    }

    serviceMonitor = merge(local.defaults.serviceMonitor, {
      enabled           = var.servicemonitor_enabled
      prometheusRelease = var.prometheus_release
    })

    podAnnotations = merge(local.defaults.podAnnotations, {
      "coelhonexus.io/s3-credentials-revision" = tostring(var.s3_credentials_revision)
    })
  })
}

# The local WAL and working PVC live in this namespace. Protect it from an
# accidental destroy because deleting a namespace also deletes Mimir's PVC.
resource "kubernetes_namespace_v1" "mimir" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "mimir"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

# data_wo keeps RustFS credentials out of OpenTofu state and Helm values.
# These credentials currently create the buckets and are used by Mimir itself.
resource "kubernetes_secret_v1" "s3_credentials" {
  metadata {
    name      = local.s3_credentials_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "mimir"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    AWS_ACCESS_KEY_ID     = var.s3_access_key
    AWS_SECRET_ACCESS_KEY = var.s3_secret_key
  }
  data_wo_revision = var.s3_credentials_revision

  depends_on = [kubernetes_namespace_v1.mimir]
}

resource "helm_release" "mimir" {
  name             = var.release_name
  chart            = "${path.module}/../helm"
  version          = local.chart_metadata.version
  namespace        = var.namespace
  create_namespace = false

  values = [yamlencode({ mimir = local.mimir_values })]

  wait          = true
  wait_for_jobs = true
  timeout       = var.helm_timeout

  depends_on = [
    kubernetes_namespace_v1.mimir,
    kubernetes_secret_v1.s3_credentials,
  ]
}

data "kubernetes_service_v1" "mimir" {
  metadata {
    name      = local.service_name
    namespace = var.namespace
  }

  depends_on = [helm_release.mimir]
}
