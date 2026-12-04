# Langfuse installs from a local wrapper chart. The wrapper pins the upstream
# chart, configures optional Tailscale routing, and owns bootstrap hooks.
locals {
  chart_metadata  = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  chart_values    = yamldecode(file("${path.module}/../helm/values.yaml"))
  upstream_values = local.chart_values.upstream

  labels = {
    "app.kubernetes.io/name"       = "langfuse"
    "app.kubernetes.io/instance"   = var.release_name
    "app.kubernetes.io/component"  = "llm-observability"
    "app.kubernetes.io/managed-by" = "terraform"
  }

  app_secret_name                 = "${var.release_name}-application-credentials"
  postgres_secret_name            = "${var.release_name}-postgresql-credentials"
  postgres_admin_secret           = "${var.release_name}-postgresql-admin"
  valkey_secret_name              = "${var.release_name}-valkey-credentials"
  s3_secret_name                  = "${var.release_name}-s3-credentials"
  clickhouse_secret_name          = "${var.release_name}-clickhouse-credentials"
  clickhouse_operator_secret_name = "${var.release_name}-clickhouse-operator-credentials"
  web_service_name                = "${var.release_name}-web"
  credential_revisions = {
    application      = var.app_credentials_revision
    postgresql       = var.postgres_credentials_revision
    postgresql_admin = var.postgres_admin_credentials_revision
    valkey           = var.valkey_credentials_revision
    s3               = var.s3_credentials_revision
    clickhouse       = var.clickhouse_credentials_revision
  }

  credential_revision_annotation = sha256(jsonencode(local.credential_revisions))

  # Langfuse 4.91's ClickHouse migration uses an optimize threshold of 25.
  clickhouse_migration_min_pool_capacity = 25

  clickhouse_migration_settings_guard = {
    name            = "wait-for-clickhouse-migration-settings"
    image           = "clickhouse/clickhouse-server:${var.clickhouse_image_tag}"
    imagePullPolicy = "IfNotPresent"
    command         = ["/bin/sh", "-ec"]
    args            = [file("${path.module}/scripts/wait-for-clickhouse-migration-settings.sh")]
    env = [
      {
        name  = "CLICKHOUSE_HOST"
        value = "${var.release_name}-clickhouse-headless"
      },
      {
        name  = "CLICKHOUSE_USER"
        value = "default"
      },
      {
        name  = "CLICKHOUSE_MIGRATION_MIN_POOL_CAPACITY"
        value = tostring(local.clickhouse_migration_min_pool_capacity)
      },
      {
        name = "CLICKHOUSE_PASSWORD"
        valueFrom = {
          secretKeyRef = {
            name = local.clickhouse_secret_name
            key  = "password"
          }
        }
      },
    ]
    resources = {
      requests = {
        cpu    = "10m"
        memory = "32Mi"
      }
      limits = {
        memory = "128Mi"
      }
    }
  }

  langfuse_values = merge(local.upstream_values.langfuse, {
    image = merge(local.upstream_values.langfuse.image, {
      tag        = var.image_tag
      pullPolicy = "IfNotPresent"
    })
    nextauth = merge(local.upstream_values.langfuse.nextauth, {
      url = var.nextauth_url
    })
    additionalEnv = concat(local.upstream_values.langfuse.additionalEnv, [
      {
        name  = "OTEL_EXPORTER_OTLP_ENDPOINT"
        value = var.alloy_otlp_http_endpoint
      },
      {
        name  = "OTEL_EXPORTER_OTLP_PROTOCOL"
        value = "http/protobuf"
      },
      {
        name  = "OTEL_TRACE_SAMPLING_RATIO"
        value = "1"
      },
    ])
    extraInitContainers = concat(
      try(local.upstream_values.langfuse.extraInitContainers, []),
      [local.clickhouse_migration_settings_guard],
    )
    web = merge(local.upstream_values.langfuse.web, {
      service = merge(local.upstream_values.langfuse.web.service, {
        type = "ClusterIP"
        port = var.service_port
      })
      pod = merge(local.upstream_values.langfuse.web.pod, {
        annotations = merge(local.upstream_values.langfuse.web.pod.annotations, {
          "coelhonexus.io/credential-revision" = local.credential_revision_annotation
        })
        additionalEnv = local.upstream_values.langfuse.web.pod.additionalEnv
      })
    })
    worker = merge(local.upstream_values.langfuse.worker, {
      pod = merge(local.upstream_values.langfuse.worker.pod, {
        annotations = merge(local.upstream_values.langfuse.worker.pod.annotations, {
          "coelhonexus.io/credential-revision" = local.credential_revision_annotation
        })
      })
    })
  })

  postgresql_values = merge(local.upstream_values.postgresql, {
    deploy    = false
    host      = var.postgres_host
    port      = var.postgres_port
    directUrl = ""
    auth = merge(local.upstream_values.postgresql.auth, {
      username       = var.postgres_user
      database       = var.postgres_database
      existingSecret = local.postgres_secret_name
      secretKeys = merge(local.upstream_values.postgresql.auth.secretKeys, {
        userPasswordKey = "password"
      })
    })
  })

  redis_values = merge(local.upstream_values.redis, {
    deploy = false
    host   = var.valkey_host
    port   = var.valkey_port
    tls    = merge(local.upstream_values.redis.tls, { enabled = false })
    auth = merge(local.upstream_values.redis.auth, {
      enabled                   = true
      username                  = "default"
      existingSecret            = local.valkey_secret_name
      existingSecretPasswordKey = "password"
      database                  = var.valkey_database
    })
  })

  s3_values = merge(local.upstream_values.s3, {
    deploy          = false
    storageProvider = "s3"
    endpoint        = var.s3_endpoint
    bucket          = var.s3_bucket
    region          = var.s3_region
    forcePathStyle  = true
    accessKeyId = {
      secretKeyRef = {
        name = local.s3_secret_name
        key  = "accessKey"
      }
    }
    secretAccessKey = {
      secretKeyRef = {
        name = local.s3_secret_name
        key  = "secretKey"
      }
    }
    eventUpload = merge(local.upstream_values.s3.eventUpload, {
      bucket   = var.s3_bucket
      endpoint = var.s3_endpoint
      region   = var.s3_region
    })
    mediaUpload = merge(local.upstream_values.s3.mediaUpload, {
      bucket   = var.s3_bucket
      endpoint = var.s3_endpoint
      region   = var.s3_region
    })
    batchExport = merge(local.upstream_values.s3.batchExport, {
      bucket   = var.s3_bucket
      endpoint = var.s3_endpoint
      region   = var.s3_region
    })
  })

  clickhouse_settings = merge(local.upstream_values.clickhouse.cluster.settings, {
    max_concurrent_queries = var.clickhouse_max_concurrent_queries
  })

  clickhouse_values = merge(local.upstream_values.clickhouse, {
    migration = merge(local.upstream_values.clickhouse.migration, {
      autoMigrate = var.clickhouse_auto_migrate
    })
    auth = merge(local.upstream_values.clickhouse.auth, {
      username          = "default"
      existingSecret    = local.clickhouse_secret_name
      existingSecretKey = "password"
    })
    cluster = merge(local.upstream_values.clickhouse.cluster, {
      externalSecret = var.clickhouse_operator_external_secret_enabled ? {
        name   = local.clickhouse_operator_secret_name
        policy = "Manage"
      } : {}
      image = merge(local.upstream_values.clickhouse.cluster.image, {
        tag = var.clickhouse_image_tag
      })
      storage = merge(local.upstream_values.clickhouse.cluster.storage, {
        className = var.storage_class
        size      = var.clickhouse_storage_size
      })
      resources = {
        requests = {
          cpu    = var.clickhouse_cpu_request
          memory = var.clickhouse_memory_request
        }
        limits = {
          cpu    = var.clickhouse_cpu_limit
          memory = var.clickhouse_memory_limit
        }
      }
      settings = local.clickhouse_settings
    })
    keeper = merge(local.upstream_values.clickhouse.keeper, {
      image = merge(local.upstream_values.clickhouse.keeper.image, {
        tag = var.clickhouse_image_tag
      })
      storage = merge(local.upstream_values.clickhouse.keeper.storage, {
        className = var.storage_class
      })
    })
  })

  bootstrap_values = merge(local.chart_values.bootstrap, {
    credentialRevisions = local.credential_revisions
    postgresql = merge(local.chart_values.bootstrap.postgresql, {
      host                  = var.postgres_host
      port                  = var.postgres_port
      adminUser             = var.postgres_admin_user
      database              = var.postgres_database
      user                  = var.postgres_user
      adminSecretName       = local.postgres_admin_secret
      applicationSecretName = local.postgres_secret_name
    })
    s3 = merge(local.chart_values.bootstrap.s3, {
      endpoint            = var.s3_endpoint
      bucket              = var.s3_bucket
      region              = var.s3_region
      accessKeySecretName = local.s3_secret_name
      secretKeySecretName = local.s3_secret_name
    })
  })

  helm_values = merge(local.chart_values, {
    upstream = merge(local.upstream_values, {
      fullnameOverride = var.release_name
      langfuse         = local.langfuse_values
      postgresql       = local.postgresql_values
      redis            = local.redis_values
      s3               = local.s3_values
      clickhouse       = local.clickhouse_values
    })
    bootstrap = local.bootstrap_values
    tailscaleIngress = merge(local.chart_values.tailscaleIngress, {
      enabled          = var.tailscale_ingress_enabled
      hostname         = var.tailscale_hostname
      domain           = var.tailscale_domain
      ingressClassName = var.tailscale_ingress_class
      serviceName      = local.web_service_name
      servicePort      = var.service_port
    })
  })
}

resource "kubernetes_namespace_v1" "langfuse" {
  metadata {
    name   = var.namespace
    labels = local.labels
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "kubernetes_namespace_v1" "clickhouse_operator" {
  metadata {
    name = "clickhouse-operator"
    labels = {
      "app.kubernetes.io/name"       = "clickhouse-operator"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }
}

# These write-only Secrets keep credentials out of OpenTofu state and Helm
# values. Increment the matching revision when rotating each credential group.
resource "kubernetes_secret_v1" "application" {
  metadata {
    name      = local.app_secret_name
    namespace = var.namespace
    labels    = merge(local.labels, { "app.kubernetes.io/component" = "credentials" })
  }

  type = "Opaque"
  data_wo = {
    salt                 = var.salt
    encryptionKey        = var.encryption_key
    nextauthSecret       = var.nextauth_secret
    initOrgId            = var.init_org_id
    initProjectId        = var.init_project_id
    initProjectPublicKey = var.init_project_public_key
    initProjectSecretKey = var.init_project_secret_key
    initUserEmail        = var.init_user_email
    initUserPassword     = var.init_user_password
  }
  data_wo_revision = var.app_credentials_revision

  depends_on = [kubernetes_namespace_v1.langfuse]
}

resource "kubernetes_secret_v1" "postgresql" {
  metadata {
    name      = local.postgres_secret_name
    namespace = var.namespace
    labels    = merge(local.labels, { "app.kubernetes.io/component" = "database-credentials" })
  }

  type = "Opaque"
  data_wo = {
    password = var.postgres_password
  }
  data_wo_revision = var.postgres_credentials_revision

  depends_on = [kubernetes_namespace_v1.langfuse]
}

resource "kubernetes_secret_v1" "postgresql_admin" {
  metadata {
    name      = local.postgres_admin_secret
    namespace = var.namespace
    labels    = merge(local.labels, { "app.kubernetes.io/component" = "database-bootstrap-credentials" })
  }

  type = "Opaque"
  data_wo = {
    password = var.postgres_admin_password
  }
  data_wo_revision = var.postgres_admin_credentials_revision

  depends_on = [kubernetes_namespace_v1.langfuse]
}

resource "kubernetes_secret_v1" "valkey" {
  metadata {
    name      = local.valkey_secret_name
    namespace = var.namespace
    labels    = merge(local.labels, { "app.kubernetes.io/component" = "cache-credentials" })
  }

  type = "Opaque"
  # Langfuse constructs a Redis URI from REDIS_PASSWORD. Store the URL-encoded
  # form so special characters survive URI parsing and Redis AUTH receives the
  # original password after the client decodes the URI.
  data_wo = {
    password = urlencode(var.valkey_password)
  }
  data_wo_revision = var.valkey_credentials_revision

  depends_on = [kubernetes_namespace_v1.langfuse]
}

resource "kubernetes_secret_v1" "s3" {
  metadata {
    name      = local.s3_secret_name
    namespace = var.namespace
    labels    = merge(local.labels, { "app.kubernetes.io/component" = "object-storage-credentials" })
  }

  type = "Opaque"
  data_wo = {
    accessKey = var.s3_access_key
    secretKey = var.s3_secret_key
  }
  data_wo_revision = var.s3_credentials_revision

  depends_on = [kubernetes_namespace_v1.langfuse]
}

resource "kubernetes_secret_v1" "clickhouse" {
  metadata {
    name      = local.clickhouse_secret_name
    namespace = var.namespace
    labels    = merge(local.labels, { "app.kubernetes.io/component" = "analytics-database-credentials" })
  }

  type = "Opaque"
  data_wo = {
    password = var.clickhouse_password
  }
  data_wo_revision = var.clickhouse_credentials_revision

  depends_on = [kubernetes_namespace_v1.langfuse]
}

resource "helm_release" "clickhouse_operator" {
  name       = "clickhouse-operator"
  repository = "oci://ghcr.io/clickhouse"
  chart      = "clickhouse-operator-helm"
  version    = var.clickhouse_operator_chart_version
  namespace  = kubernetes_namespace_v1.clickhouse_operator.metadata[0].name

  create_namespace = false
  upgrade_install  = true
  atomic           = true
  wait             = true
  timeout          = var.prerequisite_helm_timeout

  depends_on = [kubernetes_namespace_v1.clickhouse_operator]
}

# The upstream chart renders ClickHouse custom resources and checks for their
# CRDs. Wait explicitly after installing the operator so the API server has
# established the CRDs before Helm renders the Langfuse release.
resource "terraform_data" "wait_for_prerequisite_crds" {
  triggers_replace = {
    clickhouse_operator_chart_version = var.clickhouse_operator_chart_version
    kubeconfig_path                   = var.kubeconfig_path
  }

  provisioner "local-exec" {
    command = "${path.module}/scripts/wait-for-prerequisite-crds.sh"

    environment = {
      KUBECONFIG = var.kubeconfig_path
    }
  }

  depends_on = [
    helm_release.clickhouse_operator,
  ]
}

resource "helm_release" "langfuse" {
  name              = var.release_name
  chart             = "${path.module}/../helm"
  namespace         = kubernetes_namespace_v1.langfuse.metadata[0].name
  create_namespace  = false
  dependency_update = true
  upgrade_install   = true
  atomic            = true

  values = [yamlencode(local.helm_values)]

  wait          = true
  wait_for_jobs = true
  timeout       = var.helm_timeout

  depends_on = [
    kubernetes_namespace_v1.langfuse,
    kubernetes_secret_v1.application,
    kubernetes_secret_v1.postgresql,
    kubernetes_secret_v1.postgresql_admin,
    kubernetes_secret_v1.valkey,
    kubernetes_secret_v1.s3,
    kubernetes_secret_v1.clickhouse,
    helm_release.clickhouse_operator,
    terraform_data.wait_for_prerequisite_crds,
  ]
}

data "kubernetes_service_v1" "langfuse_web" {
  metadata {
    name      = local.web_service_name
    namespace = var.namespace
  }

  depends_on = [helm_release.langfuse]
}
