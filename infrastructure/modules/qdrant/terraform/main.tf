# =============================================================================
# Qdrant — persistent vector database with RustFS-backed snapshots
# =============================================================================
# The local parent chart pins the official Qdrant chart and adds snapshot
# bootstrap/retention resources, a ServiceMonitor, and an optional Tailscale
# Ingress. OpenTofu owns the protected namespace and write-only credentials.
# =============================================================================

locals {
  chart_metadata = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  module_values  = yamldecode(file("${path.module}/../helm/values.yaml"))
  defaults       = local.module_values.qdrant

  service_name            = var.release_name
  credentials_secret_name = "${var.release_name}-credentials"

  qdrant_values = merge(local.defaults, {
    fullnameOverride = local.service_name
    replicaCount     = 1

    image = merge(local.defaults.image, {
      tag = var.image_tag
    })

    service = merge(local.defaults.service, {
      type = "ClusterIP"
      ports = [
        {
          name          = "http"
          port          = var.http_port
          targetPort    = 6333
          protocol      = "TCP"
          checksEnabled = true
        },
        {
          name          = "grpc"
          port          = var.grpc_port
          targetPort    = 6334
          protocol      = "TCP"
          checksEnabled = false
        },
      ]
    })

    persistence = merge(local.defaults.persistence, {
      storageClassName = var.storage_class
      size             = var.storage_size
      accessModes      = ["ReadWriteOnce"]
    })

    snapshotPersistence = merge(local.defaults.snapshotPersistence, {
      enabled          = true
      storageClassName = var.storage_class
      size             = var.snapshot_storage_size
      accessModes      = ["ReadWriteOnce"]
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

    config = {
      cluster = {
        enabled = false
      }
      service = {
        enable_tls = false
      }
      storage = {
        on_disk_payload = true
        snapshots_config = {
          snapshots_storage = "s3"
          s3_config = {
            bucket              = var.snapshot_bucket
            prefix              = var.snapshot_prefix
            region              = var.s3_region
            endpoint_url        = var.s3_endpoint
            timeout_sec         = 30
            connect_timeout_sec = 5
            max_retries         = 10
            retry_timeout_sec   = 180
          }
        }
      }
    }

    # Environment valueFrom keeps API and S3 credentials out of Helm values.
    env = [
      {
        name = "QDRANT__SERVICE__API_KEY"
        valueFrom = {
          secretKeyRef = {
            name = local.credentials_secret_name
            key  = "api-key"
          }
        }
      },
      {
        name = "QDRANT__SERVICE__READ_ONLY_API_KEY"
        valueFrom = {
          secretKeyRef = {
            name = local.credentials_secret_name
            key  = "read-only-api-key"
          }
        }
      },
      {
        name = "QDRANT__STORAGE__SNAPSHOTS_CONFIG__S3_CONFIG__ACCESS_KEY"
        valueFrom = {
          secretKeyRef = {
            name = local.credentials_secret_name
            key  = "s3-access-key"
          }
        }
      },
      {
        name = "QDRANT__STORAGE__SNAPSHOTS_CONFIG__S3_CONFIG__SECRET_KEY"
        valueFrom = {
          secretKeyRef = {
            name = local.credentials_secret_name
            key  = "s3-secret-key"
          }
        }
      },
    ]

    # Do not let the upstream chart copy secret values into its Helm-managed
    # Secret. Authentication is supplied through the pod's Secret references.
    apiKey         = false
    readOnlyApiKey = false

    ingress = merge(local.defaults.ingress, {
      enabled = false
    })

    metrics = merge(local.defaults.metrics, {
      serviceMonitor = merge(local.defaults.metrics.serviceMonitor, {
        enabled = false
      })
    })

    startupProbe = merge(local.defaults.startupProbe, {
      enabled             = true
      initialDelaySeconds = 0
      periodSeconds       = 10
      timeoutSeconds      = 5
      failureThreshold    = 60
    })

    readinessProbe = merge(local.defaults.readinessProbe, {
      enabled             = true
      initialDelaySeconds = 5
      periodSeconds       = 10
      timeoutSeconds      = 5
      failureThreshold    = 6
    })

    livenessProbe = merge(local.defaults.livenessProbe, {
      enabled             = true
      initialDelaySeconds = 15
      periodSeconds       = 10
      timeoutSeconds      = 5
      failureThreshold    = 6
    })

    podAnnotations = merge(local.defaults.podAnnotations, {
      "coelhonexus.io/credentials-revision" = tostring(var.credentials_revision)
    })

    serviceAccount = merge(local.defaults.serviceAccount, {
      create = true
      name   = var.release_name
    })
  })

  coelhonexus_values = merge(local.module_values.coelhonexus, {
    snapshotStorage = merge(local.module_values.coelhonexus.snapshotStorage, {
      bucket                = var.snapshot_bucket
      prefix                = var.snapshot_prefix
      region                = var.s3_region
      endpoint              = var.s3_endpoint
      credentialsSecretName = local.credentials_secret_name
    })

    snapshotBackup = merge(local.module_values.coelhonexus.snapshotBackup, {
      enabled               = var.snapshot_backup_enabled
      schedule              = var.backup_schedule
      retentionCount        = var.snapshot_retention_count
      credentialsSecretName = local.credentials_secret_name
      serviceName           = local.service_name
      servicePort           = var.http_port
      credentialsRevision   = var.credentials_revision
    })

    serviceMonitor = merge(local.module_values.coelhonexus.serviceMonitor, {
      enabled               = var.servicemonitor_enabled
      interval              = var.scrape_interval
      scrapeTimeout         = var.scrape_timeout
      prometheusRelease     = var.prometheus_release
      credentialsSecretName = local.credentials_secret_name
    })

    tailscaleIngress = merge(local.module_values.coelhonexus.tailscaleIngress, {
      enabled          = var.tailscale_ingress_enabled
      hostname         = var.tailscale_hostname
      domain           = var.tailscale_domain
      ingressClassName = var.tailscale_ingress_class
      serviceName      = local.service_name
      servicePort      = var.http_port
    })
  })
}

# Protect the local Qdrant data and snapshot PVCs from accidental namespace
# deletion. The objects can still be deliberately removed after data migration.
resource "kubernetes_namespace_v1" "qdrant" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "qdrant"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

# Write-only Secret fields prevent Qdrant, RustFS, and read-only monitor keys
# from being retained in OpenTofu state or rendered into Helm release values.
resource "kubernetes_secret_v1" "credentials" {
  metadata {
    name      = local.credentials_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "qdrant"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    "api-key"           = var.api_credentials.api_key
    "read-only-api-key" = var.api_credentials.read_only_api_key
    "s3-access-key"     = var.s3_access_key
    "s3-secret-key"     = var.s3_secret_key
  }
  data_wo_revision = var.credentials_revision

  depends_on = [kubernetes_namespace_v1.qdrant]
}

resource "helm_release" "qdrant" {
  name              = var.release_name
  chart             = "${path.module}/../helm"
  version           = local.chart_metadata.version
  namespace         = var.namespace
  create_namespace  = false
  dependency_update = true

  values = [yamlencode({
    qdrant      = local.qdrant_values
    coelhonexus = local.coelhonexus_values
  })]

  wait          = true
  wait_for_jobs = true
  timeout       = var.helm_timeout

  depends_on = [
    kubernetes_namespace_v1.qdrant,
    kubernetes_secret_v1.credentials,
  ]
}

data "kubernetes_service_v1" "qdrant" {
  metadata {
    name      = local.service_name
    namespace = var.namespace
  }

  depends_on = [helm_release.qdrant]
}
