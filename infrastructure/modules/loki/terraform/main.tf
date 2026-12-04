# =============================================================================
# Grafana Loki — single-process log backend for the dev cluster
# =============================================================================
# The local parent chart wraps the pinned upstream Loki chart with the RustFS
# bucket bootstrap Job and Grafana datasource ConfigMap. OpenTofu owns the
# namespace and write-only RustFS credentials.
# =============================================================================

locals {
  chart_metadata = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  module_values  = yamldecode(file("${path.module}/../helm/values.yaml"))
  loki_defaults  = local.module_values.loki

  service_name        = var.release_name
  s3_credentials_name = "${var.release_name}-s3-credentials"

  # Loki's Thanos S3 client takes host:port and an explicit insecure flag;
  # the AWS CLI bootstrap hook needs the full URL.
  s3_endpoint_host = trimsuffix(
    trimprefix(trimprefix(var.s3_endpoint, "https://"), "http://"),
    "/",
  )

  loki_app_values = merge(local.loki_defaults.loki, {
    image = merge(local.loki_defaults.loki.image, {
      tag = var.image_tag
    })

    server = merge(local.loki_defaults.loki.server, {
      http_listen_port = var.service_port
    })

    commonConfig = merge(local.loki_defaults.loki.commonConfig, {
      replication_factor = 1
    })

    storage = merge(local.loki_defaults.loki.storage, {
      type                = "s3"
      use_thanos_objstore = true
      bucketNames = {
        chunks = var.chunks_bucket
        ruler  = var.ruler_bucket
      }
      object_store = merge(local.loki_defaults.loki.storage.object_store, {
        type           = "s3"
        storage_prefix = ""
        s3 = merge(local.loki_defaults.loki.storage.object_store.s3, {
          endpoint           = local.s3_endpoint_host
          region             = var.s3_region
          access_key_id      = "$${AWS_ACCESS_KEY_ID}"
          secret_access_key  = "$${AWS_SECRET_ACCESS_KEY}"
          insecure           = var.s3_insecure
          bucket_lookup_type = "path"
        })
      })
    })

    limits_config = merge(local.loki_defaults.loki.limits_config, {
      retention_period          = var.retention_period
      allow_structured_metadata = true
    })

    compactor = merge(try(local.loki_defaults.loki.compactor, {}), {
      retention_enabled    = true
      delete_request_store = "s3"
    })
  })

  single_binary_values = merge(local.loki_defaults.singleBinary, {
    enabled  = true
    replicas = 1
    service = merge(local.loki_defaults.singleBinary.service, {
      type = "ClusterIP"
    })
    extraEnvFrom = concat(local.loki_defaults.singleBinary.extraEnvFrom, [
      {
        secretRef = {
          name = local.s3_credentials_name
        }
      },
    ])
    resources = {
      requests = {
        cpu    = var.cpu_request
        memory = var.memory_request
      }
      limits = {
        memory = var.memory_limit
      }
    }
    persistence = merge(local.loki_defaults.singleBinary.persistence, {
      enabled      = true
      storageClass = var.storage_class
      size         = var.storage_size
    })
  })

  loki_values = merge(local.loki_defaults, {
    fullnameOverride = var.release_name
    deploymentMode   = "Monolithic"
    loki             = local.loki_app_values
    singleBinary     = local.single_binary_values
    gateway          = merge(local.loki_defaults.gateway, { enabled = false })
    lokiCanary       = merge(local.loki_defaults.lokiCanary, { enabled = false })
    chunksCache      = merge(local.loki_defaults.chunksCache, { enabled = false })
    resultsCache     = merge(local.loki_defaults.resultsCache, { enabled = false })
    test             = merge(local.loki_defaults.test, { enabled = false })
    monitoring = merge(local.loki_defaults.monitoring, {
      serviceMonitor = merge(local.loki_defaults.monitoring.serviceMonitor, {
        enabled  = var.servicemonitor_enabled
        interval = "30s"
        labels = merge(local.loki_defaults.monitoring.serviceMonitor.labels, {
          release = var.prometheus_release
        })
      })
    })
  })

  coelhonexus_values = merge(local.module_values.coelhonexus, {
    storage = merge(local.module_values.coelhonexus.storage, {
      bootstrapEndpoint = var.s3_endpoint
      region            = var.s3_region
      chunksBucket      = var.chunks_bucket
      rulerBucket       = var.ruler_bucket
      existingSecret    = local.s3_credentials_name
    })
  })
}

# Protect Loki's local WAL/PVC from accidental namespace deletion.
resource "kubernetes_namespace_v1" "loki" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "loki"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

# data_wo keeps RustFS credentials out of OpenTofu state and Helm values.
# Increment s3_credentials_revision when rotating this write-only Secret.
resource "kubernetes_secret_v1" "s3_credentials" {
  metadata {
    name      = local.s3_credentials_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "loki"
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

  depends_on = [kubernetes_namespace_v1.loki]
}

resource "helm_release" "loki" {
  name              = var.release_name
  chart             = "${path.module}/../helm"
  version           = local.chart_metadata.version
  namespace         = var.namespace
  create_namespace  = false
  dependency_update = true

  values = [yamlencode({
    coelhonexus = local.coelhonexus_values
    loki        = local.loki_values
  })]

  wait          = true
  wait_for_jobs = true
  timeout       = var.helm_timeout

  depends_on = [
    kubernetes_namespace_v1.loki,
    kubernetes_secret_v1.s3_credentials,
  ]
}

data "kubernetes_service_v1" "loki" {
  metadata {
    name      = local.service_name
    namespace = var.namespace
  }

  depends_on = [helm_release.loki]
}
