variable "namespace" {
  description = "Kubernetes namespace for Rancher Manager."
  type        = string
  default     = "cattle-system"
}

variable "manage_namespace" {
  description = "Create and manage the Rancher namespace. Set false to use an existing namespace without importing it into state."
  type        = bool
  default     = true
}

variable "release_name" {
  description = "Helm release name and Rancher Service name."
  type        = string
  default     = "rancher"
}

variable "kubeconfig_path" {
  description = "Absolute kubeconfig path used to generate the local port-forward command."
  type        = string
}

variable "chart_repository" {
  description = "Official Rancher server chart repository. Use latest for current releases or stable for a pinned production line."
  type        = string
  default     = "https://releases.rancher.com/server-charts/latest"
}

variable "chart_version" {
  description = "Pinned Rancher Helm chart version."
  type        = string
  default     = "2.16.0"

  validation {
    condition     = can(regex("^[0-9]+\\.[0-9]+\\.[0-9]+$", var.chart_version))
    error_message = "chart_version must be a stable semantic version such as 2.16.0."
  }
}

variable "rancher_image_repository" {
  description = "Rancher server image repository. Rancher 2.16 production charts use rancher/rancher-server."
  type        = string
  default     = "rancher/rancher-server"
}

variable "rancher_image_tag" {
  description = "Optional Rancher image tag override. Leave empty to use the version matched to the Helm chart."
  type        = string
  default     = ""
}

variable "bootstrap_password" {
  description = "Optional first-login password. Leave empty to let Rancher generate a bootstrap password in its Kubernetes Secret."
  type        = string
  sensitive   = true
  default     = ""

  validation {
    condition     = var.bootstrap_password == "" || length(var.bootstrap_password) >= 12
    error_message = "bootstrap_password must be empty or at least 12 characters."
  }
}

variable "replicas" {
  description = "Number of Rancher server replicas. Use one replica for the single-node dev cluster."
  type        = number
  default     = 1

  validation {
    condition     = var.replicas >= 1 && floor(var.replicas) == var.replicas
    error_message = "replicas must be a positive integer."
  }
}

variable "cpu_request" {
  description = "CPU requested per Rancher server pod."
  type        = string
  default     = "500m"
}

variable "memory_request" {
  description = "Memory requested per Rancher server pod."
  type        = string
  default     = "1Gi"
}

variable "memory_limit" {
  description = "Memory limit per Rancher server pod."
  type        = string
  default     = "2Gi"
}

variable "gomemlimit" {
  description = "Go runtime soft memory limit, set below the container memory limit."
  type        = string
  default     = "1800MiB"
}

variable "gogc" {
  description = "Go garbage collector target percentage."
  type        = number
  default     = 75
}

variable "cattle_worker_count" {
  description = "Concurrent Rancher controller workers per controller."
  type        = number
  default     = 1
}

variable "cattle_resync_seconds" {
  description = "Rancher controller full resync interval in seconds."
  type        = number
  default     = 60
}

variable "rancher_features" {
  description = "Optional Rancher feature flags as a comma-separated key=value list. Empty uses upstream defaults."
  type        = string
  default     = ""
}

variable "audit_log_level" {
  description = "Rancher API audit log level, from 0 (metadata only) through 3 (full request and response bodies). Zero disables audit logging."
  type        = number
  default     = 0

  validation {
    condition     = contains([0, 1, 2, 3], var.audit_log_level)
    error_message = "audit_log_level must be 0, 1, 2, or 3."
  }
}

variable "enable_prometheus_metrics" {
  description = "Set CATTLE_PROMETHEUS_METRICS=true in Rancher."
  type        = bool
  default     = true
}

variable "servicemonitor_enabled" {
  description = "Create a ServiceMonitor for Alloy's Prometheus Operator discovery."
  type        = bool
  default     = false

  validation {
    condition     = !var.servicemonitor_enabled || var.enable_prometheus_metrics
    error_message = "servicemonitor_enabled requires enable_prometheus_metrics=true."
  }
}

variable "prometheus_release" {
  description = "Release label used by the monitoring stack's ServiceMonitor selector convention."
  type        = string
  default     = "kube-prometheus-stack"
}

variable "scrape_interval" {
  description = "ServiceMonitor scrape interval."
  type        = string
  default     = "30s"
}

variable "scrape_timeout" {
  description = "ServiceMonitor scrape timeout."
  type        = string
  default     = "10s"
}

variable "port_forward_local_port" {
  description = "Host TCP port used by the generated port-forward command; Rancher is forwarded from ClusterIP HTTP/80."
  type        = number
  default     = 23080

  validation {
    condition     = var.port_forward_local_port >= 1024 && var.port_forward_local_port <= 65535 && floor(var.port_forward_local_port) == var.port_forward_local_port
    error_message = "port_forward_local_port must be an integer between 1024 and 65535."
  }
}

variable "tailscale_ingress_enabled" {
  description = "Create the optional Tailscale Ingress. Keep false for ClusterIP-only access."
  type        = bool
  default     = false

  validation {
    condition     = !var.tailscale_ingress_enabled || (var.tailscale_hostname != "" && var.tailscale_domain != "")
    error_message = "tailscale_ingress_enabled requires a non-empty tailscale_hostname and tailscale_domain."
  }
}

variable "tailscale_hostname" {
  description = "Short DNS hostname used by the optional Tailscale Ingress."
  type        = string
  default     = "rancher"
}

variable "tailscale_domain" {
  description = "Tailnet DNS domain used by the optional Tailscale Ingress and Rancher's external URL."
  type        = string
  default     = ""
}

variable "tailscale_ingress_class" {
  description = "IngressClass handled by the Tailscale operator."
  type        = string
  default     = "tailscale"
}

variable "helm_timeout" {
  description = "Timeout in seconds for Rancher's upstream Helm release."
  type        = number
  default     = 900

  validation {
    condition     = var.helm_timeout >= 1 && floor(var.helm_timeout) == var.helm_timeout
    error_message = "helm_timeout must be a positive integer number of seconds."
  }
}
