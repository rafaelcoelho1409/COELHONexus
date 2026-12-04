locals {
  chart_metadata = yamldecode(file(format("%s/../helm/Chart.yaml", path.module)))
  module_values  = yamldecode(file(format("%s/../helm/values.yaml", path.module)))

  secure_settings_secret_name    = format("%s-s3-secure-settings", var.release_name)
  backup_credentials_secret_name = format("%s-rustfs-credentials", var.release_name)
  monitoring_credentials_secret  = format("%s-alloy-monitoring-credentials", var.release_name)

  elasticsearch_values = merge(local.module_values.elasticsearch, {
    name                 = var.release_name
    version              = var.elasticsearch_version
    secureSettingsSecret = local.secure_settings_secret_name
    cpuRequest           = var.cpu_request
    memoryRequest        = var.memory_request
    memoryLimit          = var.memory_limit
    storageClass         = var.storage_class
    storageSize          = var.storage_size
  })

  snapshot_values = merge(local.module_values.snapshot, {
    credentialsSecret             = local.backup_credentials_secret_name
    monitoringCredentialsSecret   = local.monitoring_credentials_secret
    endpoint                      = var.rustfs_endpoint
    endpointHost                  = trimprefix(var.rustfs_endpoint, "http://")
    region                        = var.rustfs_region
    bucket                        = var.backup_bucket
    repository                    = var.snapshot_repository
    policy                        = var.snapshot_policy
    schedule                      = var.snapshot_schedule
    retention                     = var.snapshot_retention
    monitoringCredentialsRevision = var.alloy_monitoring_password_revision
  })

  tailscale_ingress = merge(local.module_values.coelhonexus.tailscaleIngress, {
    enabled          = var.tailscale_ingress_enabled
    hostname         = var.tailscale_hostname
    domain           = var.tailscale_domain
    ingressClassName = var.tailscale_ingress_class
    serviceName      = format("%s-es-http", var.release_name)
  })

  helm_values = merge(local.module_values, {
    elasticsearch = local.elasticsearch_values
    snapshot      = local.snapshot_values
    coelhonexus = merge(local.module_values.coelhonexus, {
      tailscaleIngress = local.tailscale_ingress
    })
  })

  operator_values = {
    managedNamespaces = [var.namespace]
    installCRDs       = true
    replicaCount      = 1
    telemetry = {
      disabled = true
    }
    config = {
      metrics = {
        port = "8080"
        secureMode = {
          enabled = true
        }
      }
    }
    serviceMonitor = {
      enabled            = true
      namespace          = var.operator_namespace
      labels             = { release = var.prometheus_release }
      interval           = "60s"
      scrapeTimeout      = "30s"
      insecureSkipVerify = true
    }
  }
}

resource "kubernetes_namespace_v1" "elasticsearch" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "elasticsearch"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "search-database"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "helm_release" "eck_operator" {
  name             = var.operator_release_name
  repository       = "https://helm.elastic.co"
  chart            = "eck-operator"
  version          = var.operator_chart_version
  namespace        = var.operator_namespace
  create_namespace = true

  values = [yamlencode(local.operator_values)]

  wait    = true
  timeout = var.helm_timeout

  depends_on = [kubernetes_namespace_v1.elasticsearch]

  lifecycle {
    prevent_destroy = true
  }
}

resource "kubernetes_secret_v1" "s3_secure_settings" {
  metadata {
    name      = local.secure_settings_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "elasticsearch"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "s3-secure-settings"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    "s3.client.default.access_key" = var.rustfs_access_key
    "s3.client.default.secret_key" = var.rustfs_secret_key
  }
  data_wo_revision = var.rustfs_credentials_revision

  depends_on = [kubernetes_namespace_v1.elasticsearch]
}

resource "kubernetes_secret_v1" "backup_credentials" {
  metadata {
    name      = local.backup_credentials_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "elasticsearch"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "snapshot-bootstrap"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    AWS_ACCESS_KEY_ID     = var.rustfs_access_key
    AWS_SECRET_ACCESS_KEY = var.rustfs_secret_key
  }
  data_wo_revision = var.rustfs_credentials_revision

  depends_on = [kubernetes_namespace_v1.elasticsearch]
}

resource "kubernetes_secret_v1" "alloy_monitoring_credentials" {
  metadata {
    name      = local.monitoring_credentials_secret
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "elasticsearch"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "alloy-monitoring-credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    password = var.alloy_monitoring_password
  }
  data_wo_revision = var.alloy_monitoring_password_revision

  depends_on = [kubernetes_namespace_v1.elasticsearch]
}

# ECK uses this secret for the built-in `elastic` user when it exists before
# the Elasticsearch resource is created. This makes the local application's
# public demo credential deterministic instead of generating a random value.
resource "kubernetes_secret_v1" "elastic_user" {
  metadata {
    name      = format("%s-es-elastic-user", var.release_name)
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "elasticsearch"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "admin-credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"
  data_wo = {
    elastic = var.elastic_password
  }
  data_wo_revision = var.elastic_password_revision

  depends_on = [kubernetes_namespace_v1.elasticsearch]
}

resource "helm_release" "elasticsearch" {
  name             = var.release_name
  chart            = format("%s/../helm", path.module)
  version          = local.chart_metadata.version
  namespace        = var.namespace
  create_namespace = false

  values = [yamlencode(local.helm_values)]

  wait          = true
  wait_for_jobs = true
  timeout       = var.helm_timeout

  depends_on = [
    helm_release.eck_operator,
    kubernetes_namespace_v1.elasticsearch,
    kubernetes_secret_v1.s3_secure_settings,
    kubernetes_secret_v1.backup_credentials,
    kubernetes_secret_v1.alloy_monitoring_credentials,
    kubernetes_secret_v1.elastic_user,
  ]

  lifecycle {
    prevent_destroy = true
  }
}
