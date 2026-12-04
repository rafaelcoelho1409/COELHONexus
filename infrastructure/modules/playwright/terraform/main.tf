# =============================================================================
# Playwright-compatible Chrome CDP services
# =============================================================================
# The namespace support release creates the Namespace when it is absent.
# OpenTofu owns the write-only noVNC Secret and custom image; the workload
# release owns Deployments, ClusterIP Services, the CDP ConfigMap, and optional
# Ingresses.
# =============================================================================

locals {
  chart_metadata = yamldecode(file("${path.module}/../helm/Chart.yaml"))
  chart_values   = yamldecode(file("${path.module}/../helm/values.yaml"))
  defaults       = local.chart_values.playwright

  headed_service_name   = "${var.release_name}-headed"
  headless_service_name = "${var.release_name}-headless"
  novnc_service_name    = "${var.release_name}-novnc"
  novnc_secret_name     = "${var.release_name}-vnc"
  cdp_proxy_config_name = "${var.release_name}-cdp-proxy"

  novnc_image_fingerprint = substr(sha256(jsonencode({
    repository        = local.defaults.novnc.image.repository
    image_tag         = local.defaults.novnc.image.tag
    base_image        = local.defaults.novnc.image.base
    dockerfile_sha256 = filesha256("${path.module}/../docker/Dockerfile.novnc")
    entrypoint_sha256 = filesha256("${path.module}/../docker/entrypoint.sh")
  })), 0, 12)

  novnc_image_tag = "${local.defaults.novnc.image.tag}-${local.novnc_image_fingerprint}"
  novnc_image_push_name = format(
    "%s/%s:%s",
    trimsuffix(trimspace(var.image_registry_push), "/"),
    local.defaults.novnc.image.repository,
    local.novnc_image_tag,
  )

  image_pull_registry = trimsuffix(trimspace(var.image_registry_pull), "/")

  playwright_values = merge(local.defaults, {
    cdpProxy = merge(local.defaults.cdpProxy, {
      configMapName = local.cdp_proxy_config_name
    })
    headed = merge(local.defaults.headed, {
      name = local.headed_service_name
      service = merge(local.defaults.headed.service, {
        name = local.headed_service_name
      })
    })
    headless = merge(local.defaults.headless, {
      name = local.headless_service_name
      service = merge(local.defaults.headless.service, {
        name = local.headless_service_name
      })
    })
    novnc = merge(local.defaults.novnc, {
      image = merge(local.defaults.novnc.image, {
        registry = local.image_pull_registry
        tag      = local.novnc_image_tag
      })
      service = merge(local.defaults.novnc.service, {
        name = local.novnc_service_name
      })
      secret = merge(local.defaults.novnc.secret, {
        name = local.novnc_secret_name
      })
    })
    services = [
      {
        name              = local.headed_service_name
        component         = "headed"
        selectorComponent = "headed"
        portName          = local.defaults.headed.service.portName
        port              = local.defaults.headed.service.port
        targetPort        = local.defaults.headed.service.targetPort
      },
      {
        name              = local.headless_service_name
        component         = "headless"
        selectorComponent = "headless"
        portName          = local.defaults.headless.service.portName
        port              = local.defaults.headless.service.port
        targetPort        = local.defaults.headless.service.targetPort
      },
      {
        name              = local.novnc_service_name
        component         = "novnc"
        selectorComponent = "headed"
        portName          = local.defaults.novnc.service.portName
        port              = local.defaults.novnc.service.port
        targetPort        = local.defaults.novnc.service.targetPort
      },
    ]
  })

  tailscale_ingresses = [
    {
      name      = "${var.release_name}-novnc-tailscale"
      component = "novnc"
      hostname  = "${var.tailscale_hostname}-vnc"
      backend = {
        serviceName = local.novnc_service_name
        servicePort = local.defaults.novnc.service.port
      }
    },
    {
      name      = "${var.release_name}-cdp-headed-tailscale"
      component = "cdp-headed"
      hostname  = "${var.tailscale_hostname}-cdp"
      backend = {
        serviceName = local.headed_service_name
        servicePort = local.defaults.headed.service.port
      }
    },
    {
      name      = "${var.release_name}-cdp-headless-tailscale"
      component = "cdp-headless"
      hostname  = "${var.tailscale_hostname}-cdp-headless"
      backend = {
        serviceName = local.headless_service_name
        servicePort = local.defaults.headless.service.port
      }
    },
  ]

  tailscale_values = merge(local.chart_values.tailscaleIngress, {
    enabled          = var.tailscale_ingress_enabled
    ingressClassName = var.tailscale_ingress_class
    ingresses        = local.tailscale_ingresses
  })

  helm_values = merge(local.chart_values, {
    namespace        = { create = false }
    playwright       = local.playwright_values
    tailscaleIngress = local.tailscale_values
  })
}

# Retain the namespace release identity used by the existing homelab state.
# It ensures the namespace exists before Terraform writes the VNC Secret.
resource "helm_release" "playwright_namespace" {
  name      = "${var.release_name}-namespace"
  chart     = "${path.module}/../helm"
  version   = local.chart_metadata.version
  namespace = var.namespace
  # Helm creates the release namespace only when it is absent. Disable the
  # chart Namespace manifest here so the same install cannot create it twice.
  create_namespace = true
  take_ownership   = true

  values = [yamlencode({
    namespace = {
      create = false
    }
    playwright = {
      enabled = false
    }
    tailscaleIngress = {
      enabled = false
    }
  })]

  wait    = true
  timeout = 300
}

# VNC credentials use OpenTofu's ephemeral input path and are sent
# directly to Kubernetes' write-only Secret data field.
resource "kubernetes_secret_v1" "vnc_password" {
  metadata {
    name      = local.novnc_secret_name
    namespace = var.namespace
    labels = {
      "app.kubernetes.io/name"       = "playwright"
      "app.kubernetes.io/instance"   = var.release_name
      "app.kubernetes.io/component"  = "novnc"
      "app.kubernetes.io/managed-by" = "terraform"
    }
  }

  type = "Opaque"

  data_wo = {
    (local.defaults.novnc.secret.key) = var.vnc_password
  }
  data_wo_revision = var.vnc_password_revision

  depends_on = [helm_release.playwright_namespace]
}

resource "docker_image" "novnc" {
  name = local.novnc_image_push_name

  build {
    context     = "${path.module}/../docker"
    dockerfile  = "Dockerfile.novnc"
    pull_parent = true

    build_args = {
      BASE_IMAGE = local.defaults.novnc.image.base
    }
  }

  triggers = {
    content_fingerprint = local.novnc_image_fingerprint
  }
}

resource "docker_registry_image" "novnc" {
  name          = docker_image.novnc.name
  keep_remotely = true

  triggers = {
    image_id = docker_image.novnc.image_id
  }
}

resource "helm_release" "playwright" {
  name      = var.release_name
  chart     = "${path.module}/../helm"
  version   = local.chart_metadata.version
  namespace = var.namespace
  # Adopt the existing browser Deployments, Services, and CDP ConfigMap during
  # the first managed upgrade; these resources were previously created outside
  # this Helm release.
  take_ownership = true

  values = [yamlencode(local.helm_values)]

  wait    = true
  timeout = var.helm_timeout

  depends_on = [
    helm_release.playwright_namespace,
    kubernetes_secret_v1.vnc_password,
    docker_registry_image.novnc,
  ]
}
