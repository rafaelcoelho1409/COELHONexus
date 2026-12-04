# =============================================================================
# Playwright module inputs
# =============================================================================

variable "namespace" {
  description = "Kubernetes namespace for the browser services."
  type        = string
  default     = "playwright"

  validation {
    condition     = length(var.namespace) <= 63 && can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.namespace))
    error_message = "namespace must be a lowercase RFC 1123 DNS label of at most 63 characters."
  }
}

variable "release_name" {
  description = "Helm release name and prefix for chart resources."
  type        = string
  default     = "playwright"

  validation {
    condition     = length(var.release_name) <= 40 && can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.release_name))
    error_message = "release_name must be a lowercase DNS label of at most 40 characters so derived resources fit Kubernetes limits."
  }
}

variable "image_registry_push" {
  description = "Registry endpoint reachable by the Docker daemon for image pushes."
  type        = string

  validation {
    condition     = trimspace(var.image_registry_push) != ""
    error_message = "image_registry_push must be a non-empty registry endpoint."
  }
}

variable "image_registry_pull" {
  description = "Registry endpoint reachable by Kubernetes nodes for image pulls."
  type        = string

  validation {
    condition     = trimspace(var.image_registry_pull) != ""
    error_message = "image_registry_pull must be a non-empty registry endpoint."
  }
}

variable "vnc_password" {
  description = "Local demo VNC password; the classic VNC authentication protocol uses at most eight characters."
  type        = string
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = length(var.vnc_password) >= 1 && length(var.vnc_password) <= 8
    error_message = "vnc_password must contain between 1 and 8 characters because classic VNC authentication uses at most eight."
  }
}

variable "vnc_password_revision" {
  description = "Increment this value when rotating the VNC password so Kubernetes rewrites the Secret."
  type        = number
  default     = 1

  validation {
    condition     = var.vnc_password_revision >= 1 && floor(var.vnc_password_revision) == var.vnc_password_revision
    error_message = "vnc_password_revision must be a positive integer."
  }
}

variable "tailscale_ingress_enabled" {
  description = "Create optional Tailscale Ingress resources. Keep false for ClusterIP-only access."
  type        = bool
  default     = false
}

variable "tailscale_hostname" {
  description = "Base hostname for optional Tailscale endpoints (suffixes -vnc, -cdp, and -cdp-headless are added)."
  type        = string
  default     = "playwright"

  validation {
    condition     = can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.tailscale_hostname)) && length(var.tailscale_hostname) <= 48
    error_message = "tailscale_hostname must be a DNS label of at most 48 characters."
  }
}

variable "tailscale_domain" {
  description = "Tailnet DNS domain for optional external endpoint outputs."
  type        = string
  default     = ""
}

variable "tailscale_ingress_class" {
  description = "Ingress class handled by the Tailscale operator."
  type        = string
  default     = "tailscale"
}

variable "helm_timeout" {
  description = "Timeout in seconds for installing or upgrading the local chart."
  type        = number
  default     = 900

  validation {
    condition     = var.helm_timeout >= 1 && floor(var.helm_timeout) == var.helm_timeout
    error_message = "helm_timeout must be a positive integer number of seconds."
  }
}
