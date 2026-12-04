# =============================================================================
# PostgreSQL module — single-node database with internal service access
# =============================================================================
# The official PostgreSQL image runs in a persistent single-replica StatefulSet.
# Client traffic uses the ClusterIP Service on TCP/5432. The namespace and
# write-only credential Secrets are managed directly by Terraform.
# =============================================================================

locals {
  chart_metadata = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  module_values  = yamldecode(file("${path.module}/../helm/values.yaml"))
  defaults       = local.module_values.postgresql

  credentials_secret_name = "${var.release_name}-admin-credentials"
  backup_secret_name      = "${var.release_name}-backup-credentials"

  postgresql_values = merge(local.defaults, {
    name = var.release_name

    image = merge(local.defaults.image, {
      repository = var.postgres_image_repository
      tag        = var.postgres_image_tag
    })

    auth = merge(local.defaults.auth, {
      username       = var.admin_user
      database       = var.default_database
      existingSecret = local.credentials_secret_name
    })

    service = merge(local.defaults.service, {
      port = var.service_port
    })

    storage = merge(local.defaults.storage, {
      storageClassName = var.storage_class
      size             = var.storage_size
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

    exporter = merge(local.defaults.exporter, {
      arguments = [
        "--datasource.uri=127.0.0.1:${var.service_port}/${var.default_database}?sslmode=disable",
        "--datasource.user-file=/etc/postgresql-credentials/username",
        "--datasource.pass-file=/etc/postgresql-credentials/password",
      ]
    })

    serviceMonitor = merge(local.defaults.serviceMonitor, {
      enabled           = var.servicemonitor_enabled
      prometheusRelease = var.prometheus_release
    })

    backup = merge(local.defaults.backup, {
      enabled       = var.backup_enabled
      schedule      = var.backup_schedule
      retention     = var.backup_retention
      secretName    = local.backup_secret_name
      endpoint      = var.backup_endpoint
      s3Bucket      = var.backup_bucket
      s3Prefix      = var.backup_prefix
      region        = var.backup_region
      postgresImage = "${var.postgres_image_repository}:${var.postgres_image_tag}"
    })

    tailscaleService = merge(local.defaults.tailscaleService, {
      enabled  = var.tailscale_service_enabled
      hostname = var.tailscale_hostname
    })
  })
}

# Create the namespace before the Terraform-managed Secrets and Helm release.
# PostgreSQL is always installed when this module is applied; optional features
# such as backups and Tailscale access remain independently configurable.
resource "kubernetes_namespace_v1" "postgresql" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "postgresql"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  # Deleting a Namespace also deletes its PVCs. Require an explicit edit before
  # Terraform can remove the namespace and PostgreSQL data.
  lifecycle {
    prevent_destroy = true
  }
}

# data_wo keeps the database password out of OpenTofu state. Increment the
# revision when changing the input value; existing PostgreSQL roles still
# need their password changed inside the database.
resource "kubernetes_secret_v1" "admin_credentials" {
  metadata {
    name      = local.credentials_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "postgresql"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    username = var.admin_user
    password = var.admin_password
  }
  data_wo_revision = var.admin_password_revision

  depends_on = [kubernetes_namespace_v1.postgresql]
}

resource "kubernetes_secret_v1" "backup_credentials" {
  count = var.backup_enabled ? 1 : 0

  metadata {
    name      = local.backup_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "postgresql"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "backup-credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    "access-key" = var.backup_access_key
    "secret-key" = var.backup_secret_key
  }
  data_wo_revision = var.backup_credentials_revision

  depends_on = [kubernetes_namespace_v1.postgresql]
}

resource "helm_release" "postgresql" {
  name             = var.release_name
  chart            = "${path.module}/../helm"
  namespace        = var.namespace
  create_namespace = false

  values = [yamlencode({ postgresql = local.postgresql_values })]

  wait          = true
  wait_for_jobs = true
  timeout       = 600

  depends_on = [
    kubernetes_namespace_v1.postgresql,
    kubernetes_secret_v1.admin_credentials,
    kubernetes_secret_v1.backup_credentials,
  ]
}

data "kubernetes_service_v1" "postgresql" {
  metadata {
    name      = var.release_name
    namespace = var.namespace
  }

  depends_on = [helm_release.postgresql]
}
