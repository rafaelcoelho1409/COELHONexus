# =============================================================================
# Grafana Tempo — monolithic trace backend for the dev cluster
# =============================================================================
# The local parent chart wraps the pinned Grafana Community Tempo chart with
# RustFS bucket bootstrap and a Grafana datasource ConfigMap. OpenTofu owns the
# namespace and write-only S3 credentials.
# =============================================================================

locals {
  chart_metadata = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  module_values  = yamldecode(file("${path.module}/../helm/values.yaml"))
  tempo_defaults = local.module_values.tempo

  service_name        = var.release_name
  s3_credentials_name = "${var.release_name}-s3-credentials"

  # Tempo's S3 client takes host:port plus `insecure`; the AWS CLI bootstrap
  # hook uses the full endpoint URL.
  s3_endpoint_host = trimsuffix(
    trimprefix(trimprefix(var.s3_endpoint, "https://"), "http://"),
    "/",
  )

  tempo_storage = merge(local.tempo_defaults.tempo.storage, {
    trace = merge(local.tempo_defaults.tempo.storage.trace, {
      backend = "s3"
      s3 = merge(try(local.tempo_defaults.tempo.storage.trace.s3, {}), {
        bucket         = var.traces_bucket
        endpoint       = local.s3_endpoint_host
        region         = var.s3_region
        insecure       = var.s3_insecure
        forcepathstyle = true
      })
    })
  })

  tempo_metrics_generator = merge(local.tempo_defaults.tempo.metricsGenerator, {
    enabled        = true
    remoteWriteUrl = var.mimir_remote_write_url
    processor = {
      service_graphs = {
        wait      = "10s"
        max_items = 10000
      }
      span_metrics = {}
    }
    registry = {
      collection_interval = "15s"
      external_labels = {
        cluster = "coelhonexus"
      }
    }
    storage = merge(local.tempo_defaults.tempo.metricsGenerator.storage, {
      path         = "/var/tempo/metrics"
      remote_write = []
    })
  })

  tempo_overrides = merge(local.tempo_defaults.tempo.overrides, {
    defaults = merge(try(local.tempo_defaults.tempo.overrides.defaults, {}), {
      metrics_generator = {
        processors = ["service-graphs", "span-metrics"]
      }
    })
  })

  tempo_app_values = merge(local.tempo_defaults.tempo, {
    tag              = var.image_tag
    reportingEnabled = false
    retention        = var.retention_period
    server = merge(local.tempo_defaults.tempo.server, {
      http_listen_port = 3200
    })
    storage          = local.tempo_storage
    metricsGenerator = local.tempo_metrics_generator
    overrides        = local.tempo_overrides
    receivers = merge(local.tempo_defaults.tempo.receivers, {
      jaeger = {
        protocols = {
          grpc           = { endpoint = "" }
          thrift_binary  = { endpoint = "" }
          thrift_compact = { endpoint = "" }
          thrift_http    = { endpoint = "" }
        }
      }
      otlp = {
        protocols = {
          grpc = { endpoint = "0.0.0.0:4317" }
          http = { endpoint = "0.0.0.0:4318" }
        }
      }
    })
    extraEnvFrom = concat(try(local.tempo_defaults.tempo.extraEnvFrom, []), [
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
    livenessProbe = merge(local.tempo_defaults.tempo.livenessProbe, {
      initialDelaySeconds = 30
      periodSeconds       = 10
      timeoutSeconds      = 10
      failureThreshold    = 6
    })
    readinessProbe = merge(local.tempo_defaults.tempo.readinessProbe, {
      initialDelaySeconds = 20
      periodSeconds       = 10
      timeoutSeconds      = 10
      failureThreshold    = 6
    })
  })

  tempo_values = merge(local.tempo_defaults, {
    fullnameOverride     = var.release_name
    replicas             = 1
    revisionHistoryLimit = 3
    tempo                = local.tempo_app_values
    service = merge(local.tempo_defaults.service, {
      type = "ClusterIP"
    })
    serviceAccount = merge(local.tempo_defaults.serviceAccount, {
      automountServiceAccountToken = false
    })
    securityContext = merge(local.tempo_defaults.securityContext, {
      runAsNonRoot        = true
      runAsUser           = 10001
      runAsGroup          = 10001
      fsGroup             = 10001
      fsGroupChangePolicy = "OnRootMismatch"
      seccompProfile = {
        type = "RuntimeDefault"
      }
    })
    persistence = merge(local.tempo_defaults.persistence, {
      enabled                        = true
      enableStatefulSetAutoDeletePVC = false
      storageClassName               = var.storage_class
      accessModes                    = ["ReadWriteOnce"]
      size                           = var.storage_size
    })
    serviceMonitor = merge(local.tempo_defaults.serviceMonitor, {
      enabled       = var.servicemonitor_enabled
      interval      = "30s"
      scrapeTimeout = "10s"
      additionalLabels = merge(local.tempo_defaults.serviceMonitor.additionalLabels, {
        release = var.prometheus_release
      })
    })
    tempoQuery = merge(local.tempo_defaults.tempoQuery, {
      enabled = false
    })
    route = merge(local.tempo_defaults.route, {
      main = merge(local.tempo_defaults.route.main, {
        enabled = false
      })
    })
    podAnnotations = merge(local.tempo_defaults.podAnnotations, {
      "coelhonexus.io/s3-credentials-revision" = tostring(var.s3_credentials_revision)
    })
  })

  coelhonexus_values = merge(local.module_values.coelhonexus, {
    storage = merge(local.module_values.coelhonexus.storage, {
      bootstrapEndpoint = var.s3_endpoint
      region            = var.s3_region
      tracesBucket      = var.traces_bucket
      existingSecret    = local.s3_credentials_name
    })
  })
}

# Protect Tempo's WAL and metrics-generator PVC from accidental namespace loss.
resource "kubernetes_namespace_v1" "tempo" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "tempo"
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
      "app.kubernetes.io/name"       = "tempo"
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

  depends_on = [kubernetes_namespace_v1.tempo]
}

resource "helm_release" "tempo" {
  name              = var.release_name
  chart             = "${path.module}/../helm"
  version           = local.chart_metadata.version
  namespace         = var.namespace
  create_namespace  = false
  dependency_update = true

  values = [yamlencode({
    coelhonexus = local.coelhonexus_values
    tempo       = local.tempo_values
  })]

  wait          = true
  wait_for_jobs = true
  timeout       = var.helm_timeout

  depends_on = [
    kubernetes_namespace_v1.tempo,
    kubernetes_secret_v1.s3_credentials,
  ]
}

data "kubernetes_service_v1" "tempo" {
  metadata {
    name      = local.service_name
    namespace = var.namespace
  }

  depends_on = [helm_release.tempo]
}
