# =============================================================================
# Neo4j — official Helm chart with a persistent ClusterIP deployment
# =============================================================================
# The local parent chart pins Neo4j's official standalone chart and provides an
# optional, disabled Tailscale Browser Ingress. OpenTofu owns the namespace and
# writes initial authentication to a Kubernetes Secret without storing the
# password in state or Helm release values.
# =============================================================================

locals {
  chart_metadata = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  module_values  = yamldecode(file("${path.module}/../helm/values.yaml"))
  defaults       = local.module_values.neo4j

  service_name     = var.release_name
  http_port        = 7474
  bolt_port        = 7687
  auth_secret_name = "${var.release_name}-auth"

  neo4j_child_values = merge(local.defaults, {
    image = merge(local.defaults.image, {
      customImage = "neo4j:${var.image_tag}"
    })

    neo4j = merge(local.defaults.neo4j, {
      name               = var.release_name
      edition            = "community"
      password           = ""
      passwordFromSecret = local.auth_secret_name
      resources = {
        requests = {
          cpu    = var.cpu_request
          memory = var.memory_request
        }
        limits = {
          cpu    = var.cpu_limit
          memory = var.memory_limit
        }
      }
    })
    logInitialPassword = false

    config = merge(local.defaults.config, {
      "server.memory.heap.initial_size" = var.heap_initial_size
      "server.memory.heap.max_size"     = var.heap_max_size
      "server.memory.pagecache.size"    = var.pagecache_size

      # APOC Core is shipped in the official image. Load only the procedures
      # needed for schema inspection and Nexus entity resolution.
      "server.directories.plugins"         = "/var/lib/neo4j/labs"
      "dbms.security.procedures.allowlist" = "apoc.meta.*,apoc.refactor.mergeNodes"
    })

    logging = merge(local.defaults.logging, {
      # Keep Neo4j's file logs on the data PVC and mirror them to stdout so
      # the existing Alloy pod-log pipeline can ship them to Loki.
      serverLogsXml = file("${path.module}/../helm/files/server-logs.xml")
    })

    volumes = merge(local.defaults.volumes, {
      data = merge(local.defaults.volumes.data, {
        mode = "dynamic"
        dynamic = merge(local.defaults.volumes.data.dynamic, {
          storageClassName = var.storage_class
          accessModes      = ["ReadWriteOnce"]
          requests = {
            storage = var.storage_size
          }
        })
      })
    })

    services = merge(local.defaults.services, {
      # The upstream release-named default Service is always ClusterIP and
      # exposes the configured HTTP and Bolt connectors to in-cluster clients.
      # Disable the separate `neo4j` Service, whose upstream default is a
      # LoadBalancer. The admin Service is unnecessary for this CE deployment.
      neo4j = merge(local.defaults.services.neo4j, {
        enabled = false
      })
      admin = merge(local.defaults.services.admin, {
        enabled = false
      })
      internals = merge(local.defaults.services.internals, {
        enabled = false
      })
    })

    podSpec = merge(local.defaults.podSpec, {
      loadbalancer = "exclude"
    })
  })

  tailscale_ingress = merge(local.module_values.coelhonexus.tailscaleIngress, {
    enabled          = var.tailscale_ingress_enabled
    hostname         = var.tailscale_hostname
    domain           = var.tailscale_domain
    ingressClassName = var.tailscale_ingress_class
    serviceName      = local.service_name
    servicePort      = local.http_port
  })

  helm_values = merge(local.module_values, {
    neo4j = local.neo4j_child_values
    coelhonexus = merge(local.module_values.coelhonexus, {
      tailscaleIngress = local.tailscale_ingress
    })
  })
}

# Keep persistent data independent of the Helm release. Deleting the namespace
# would also delete the data PVC, so Terraform requires an explicit code change.
resource "kubernetes_namespace_v1" "neo4j" {
  metadata {
    name = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "neo4j"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "graph-database"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  lifecycle {
    prevent_destroy = true
  }
}

# The official chart reads NEO4J_AUTH as `neo4j/<password>` from this Secret.
# data_wo and the ephemeral input keep the password out of OpenTofu state and
# Helm values. Increment the revision when rotating the Secret.
resource "kubernetes_secret_v1" "auth" {
  metadata {
    name      = local.auth_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "neo4j"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "credentials"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    NEO4J_AUTH = "neo4j/${var.neo4j_password}"
  }
  data_wo_revision = var.neo4j_password_revision

  depends_on = [kubernetes_namespace_v1.neo4j]
}

resource "helm_release" "neo4j" {
  name              = var.release_name
  chart             = "${path.module}/../helm"
  version           = local.chart_metadata.version
  namespace         = var.namespace
  create_namespace  = false
  dependency_update = true

  values = [yamlencode(local.helm_values)]

  wait          = true
  wait_for_jobs = true
  timeout       = var.helm_timeout

  depends_on = [
    kubernetes_namespace_v1.neo4j,
    kubernetes_secret_v1.auth,
  ]
}

data "kubernetes_service_v1" "neo4j" {
  metadata {
    name      = local.service_name
    namespace = var.namespace
  }

  depends_on = [helm_release.neo4j]
}
