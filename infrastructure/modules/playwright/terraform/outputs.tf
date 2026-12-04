# =============================================================================
# Playwright module outputs
# =============================================================================

output "namespace" {
  description = "Namespace where the browser services run."
  value       = var.namespace
}

output "release_name" {
  description = "Installed Helm release name."
  value       = helm_release.playwright.name
}

output "chart_version" {
  description = "Installed local chart version."
  value       = helm_release.playwright.version
}

output "playwright_version" {
  description = "Pinned Playwright Docker image release containing Chromium."
  value       = local.chart_metadata.appVersion
}

output "headed_image" {
  description = "Pinned Playwright image used by headed Chromium."
  value       = "${local.defaults.headed.browser.image.repository}:${local.defaults.headed.browser.image.tag}"
}

output "headless_image" {
  description = "Pinned Playwright image used by headless Chromium."
  value       = "${local.defaults.headless.browser.image.repository}:${local.defaults.headless.browser.image.tag}"
}

output "novnc_image" {
  description = "Custom noVNC image published to the cluster registry."
  value       = "${local.image_pull_registry}/${local.defaults.novnc.image.repository}:${local.novnc_image_tag}"
}

output "cdp_headed_url" {
  description = "In-cluster HTTP endpoint for Playwright Chromium.connectOverCDP()."
  value       = "http://${local.headed_service_name}.${var.namespace}.svc.cluster.local:${local.defaults.headed.service.port}"
}

output "cdp_headless_url" {
  description = "In-cluster HTTP endpoint for headless Chromium.connectOverCDP()."
  value       = "http://${local.headless_service_name}.${var.namespace}.svc.cluster.local:${local.defaults.headless.service.port}"
}

output "novnc_url_in_cluster" {
  description = "In-cluster noVNC viewer URL."
  value       = "http://${local.novnc_service_name}.${var.namespace}.svc.cluster.local:${local.defaults.novnc.service.port}/vnc.html?autoconnect=1&resize=scale"
}

output "tailscale_ingress_enabled" {
  description = "Whether optional Tailscale Ingress resources are enabled."
  value       = var.tailscale_ingress_enabled
}

output "novnc_url_external" {
  description = "Optional Tailscale noVNC URL; empty while Tailscale Ingress is disabled."
  value = var.tailscale_ingress_enabled && var.tailscale_domain != "" ? format(
    "https://%s.%s/vnc.html?autoconnect=1&resize=scale",
    local.tailscale_ingresses[0].hostname,
    var.tailscale_domain,
  ) : ""
}

output "cdp_headed_url_external" {
  description = "Optional Tailscale headed CDP URL; empty while Tailscale Ingress is disabled."
  value = var.tailscale_ingress_enabled && var.tailscale_domain != "" ? format(
    "https://%s.%s",
    local.tailscale_ingresses[1].hostname,
    var.tailscale_domain,
  ) : ""
}

output "cdp_headless_url_external" {
  description = "Optional Tailscale headless CDP URL; empty while Tailscale Ingress is disabled."
  value = var.tailscale_ingress_enabled && var.tailscale_domain != "" ? format(
    "https://%s.%s",
    local.tailscale_ingresses[2].hostname,
    var.tailscale_domain,
  ) : ""
}
