variable "namespace" {
  description = "Kubernetes namespace for both Alloy Helm releases."
  type        = string
  default     = "alloy"
}

variable "kubeconfig_path" {
  description = "Kubeconfig path for the cluster that owns this Alloy installation."
  type        = string
  default     = ""
}

variable "release_name" {
  description = "Helm release and ClusterIP Service name for the metrics and OTLP collector."
  type        = string
  default     = "alloy"
}

variable "logs_release_name" {
  description = "Helm release name for the file-based pod log DaemonSet."
  type        = string
  default     = "alloy-logs"
}

variable "cluster_label" {
  description = "Cluster label attached to collected metrics and pod logs."
  type        = string
  default     = "coelhonexus"
}

variable "mimir_remote_write_url" {
  description = "Mimir Prometheus remote-write endpoint, including /api/v1/push."
  type        = string
  default     = "http://mimir.mimir.svc.cluster.local:8080/api/v1/push"

  validation {
    condition     = can(regex("^https?://", var.mimir_remote_write_url))
    error_message = "mimir_remote_write_url must be an HTTP or HTTPS URL."
  }
}

variable "loki_push_url" {
  description = "Loki push endpoint, including /loki/api/v1/push."
  type        = string
  default     = "http://loki.loki.svc.cluster.local:3100/loki/api/v1/push"

  validation {
    condition     = can(regex("^https?://", var.loki_push_url))
    error_message = "loki_push_url must be an HTTP or HTTPS URL."
  }
}

variable "loki_otlp_http_endpoint" {
  description = "Loki native OTLP/HTTP endpoint, ending in /otlp."
  type        = string
  default     = "http://loki.loki.svc.cluster.local:3100/otlp"

  validation {
    condition     = can(regex("^https?://", var.loki_otlp_http_endpoint))
    error_message = "loki_otlp_http_endpoint must be an HTTP or HTTPS URL."
  }
}

variable "tempo_otlp_grpc_endpoint" {
  description = "Tempo OTLP gRPC endpoint in host:port form."
  type        = string
  default     = "tempo.tempo.svc.cluster.local:4317"
}

variable "storage_class" {
  description = "StorageClass for Alloy's StatefulSet volume that stores its remote-write WAL."
  type        = string
  default     = "local-path"
}

variable "storage_size" {
  description = "Persistent volume size for Alloy's metrics and OTLP StatefulSet."
  type        = string
  default     = "2Gi"
}

variable "service_port" {
  description = "Alloy built-in HTTP/UI and metrics port."
  type        = number
  default     = 12345
}

variable "otlp_grpc_port" {
  description = "OTLP gRPC receiver ClusterIP and container port."
  type        = number
  default     = 4317
}

variable "otlp_http_port" {
  description = "OTLP HTTP receiver ClusterIP and container port."
  type        = number
  default     = 4318
}

variable "servicemonitor_enabled" {
  description = "Create the upstream chart's ServiceMonitor for Alloy's own metrics."
  type        = bool
  default     = true
}

variable "prometheus_release" {
  description = "Release label used by the Prometheus Operator to select Alloy's ServiceMonitor."
  type        = string
  default     = "kube-prometheus-stack"
}

variable "tailscale_ingress_enabled" {
  description = "Create an optional Tailscale Ingress for OTLP/HTTP. Disabled by default; the Alloy Service remains ClusterIP."
  type        = bool
  default     = false

  validation {
    condition = !var.tailscale_ingress_enabled || (
      trimspace(var.tailscale_hostname) != "" &&
      trimspace(var.tailscale_domain) != ""
    )
    error_message = "tailscale_hostname and tailscale_domain must be set when tailscale_ingress_enabled is true."
  }
}

variable "tailscale_hostname" {
  description = "Short tailnet hostname for the optional OTLP/HTTP Ingress."
  type        = string
  default     = "alloy"
}

variable "tailscale_domain" {
  description = "Tailnet DNS domain for the optional OTLP/HTTP Ingress."
  type        = string
  default     = ""
}

variable "tailscale_ingress_class" {
  description = "IngressClass used by the optional Tailscale operator."
  type        = string
  default     = "tailscale"
}

variable "logs_excluded_namespaces" {
  description = "Kubernetes namespaces excluded from file-based pod log collection."
  type        = list(string)
  default     = ["alloy"]

  validation {
    condition = alltrue([
      for namespace in var.logs_excluded_namespaces :
      can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", namespace))
    ])
    error_message = "Each logs_excluded_namespaces value must be a valid Kubernetes namespace name."
  }
}

variable "metrics_cpu_request" {
  description = "CPU request for the cluster-wide metrics and OTLP Deployment."
  type        = string
  default     = "100m"
}

variable "metrics_memory_request" {
  description = "Memory request for the cluster-wide metrics and OTLP Deployment."
  type        = string
  default     = "256Mi"
}

variable "metrics_memory_limit" {
  description = "Memory limit for the cluster-wide metrics and OTLP Deployment."
  type        = string
  default     = "768Mi"
}

variable "logs_cpu_request" {
  description = "CPU request for each node log-collection DaemonSet pod."
  type        = string
  default     = "20m"
}

variable "logs_memory_request" {
  description = "Memory request for each node log-collection DaemonSet pod."
  type        = string
  default     = "48Mi"
}

variable "logs_memory_limit" {
  description = "Memory limit for each node log-collection DaemonSet pod."
  type        = string
  default     = "256Mi"
}

variable "helm_timeout" {
  description = "Helm operation timeout in seconds for each Alloy release."
  type        = number
  default     = 600
}
