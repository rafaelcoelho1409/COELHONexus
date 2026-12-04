variable "namespace" {
  description = "Kubernetes namespace where Argo CD and Image Updater are installed."
  type        = string
  default     = "argocd"
}

variable "kubeconfig_path" {
  description = "Absolute path to the coelhonexus dev kubeconfig used by generated kubectl commands."
  type        = string
}

variable "release_name" {
  description = "Parent Helm release and stable Argo CD resource name prefix."
  type        = string
  default     = "argocd"
}

variable "image_updater_release_name" {
  description = "Stable name used by the optional ImageUpdater resource."
  type        = string
  default     = "argocd-image-updater"
}

variable "image_updater_enabled" {
  description = "Install Argo CD Image Updater and its opt-in ImageUpdater configuration."
  type        = bool
  default     = true
}

variable "image_updater_image_tag" {
  description = "Argo CD Image Updater application image tag."
  type        = string
  default     = "v1.5.1"
}

variable "image_updater_check_interval" {
  description = "Image Updater reconciliation interval."
  type        = string
  default     = "2m"
}

variable "k3d_registry_endpoint" {
  description = "In-cluster k3d registry hostname and port."
  type        = string
  default     = "coelhonexus-registry:5000"
}

variable "k3d_host_registry_endpoint" {
  description = "Host-side registry alias present in image references, mapped to the in-cluster registry API."
  type        = string
  default     = "localhost:5002"
}

variable "valkey_host" {
  description = "Valkey ClusterIP Service DNS hostname used as Argo CD's external Redis endpoint."
  type        = string
  default     = "valkey.valkey.svc.cluster.local"
}

variable "valkey_port" {
  description = "Valkey RESP service port."
  type        = number
  default     = 6379
}

variable "valkey_password" {
  description = "Redis-compatible default-user password from the local demo environment."
  type        = string
  sensitive   = true
}

variable "credentials_revision" {
  description = "Increment when changing or rotating the Valkey credential Secret payload."
  type        = number
  default     = 1

  validation {
    condition     = floor(var.credentials_revision) == var.credentials_revision && var.credentials_revision >= 1
    error_message = "credentials_revision must be a positive integer."
  }
}

variable "alloy_otlp_grpc_endpoint" {
  description = "Alloy OTLP gRPC ClusterIP DNS endpoint receiving Argo CD traces."
  type        = string
  default     = "alloy.alloy.svc.cluster.local:4317"
}

variable "http_service_port" {
  description = "Argo CD server HTTP ClusterIP port."
  type        = number
  default     = 80
}

variable "https_service_port" {
  description = "Argo CD server HTTPS/gRPC ClusterIP port."
  type        = number
  default     = 443
}

variable "port_forward_local_port" {
  description = "Local port used by the generated kubectl port-forward command."
  type        = number
  default     = 8080
}

variable "service_monitor_enabled" {
  description = "Create upstream ServiceMonitors for Argo CD components and Image Updater."
  type        = bool
  default     = true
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

variable "applicationset_enabled" {
  description = "Enable the ApplicationSet controller for declarative multi-application GitOps."
  type        = bool
  default     = true
}

variable "rbac_default_policy" {
  description = "Default Argo CD RBAC role assigned to users without an explicit mapping."
  type        = string
  default     = "role:readonly"
}

variable "tailscale_ingress_enabled" {
  description = "Create the optional Tailscale Ingress for the Argo CD web UI."
  type        = bool
  default     = false
}

variable "tailscale_hostname" {
  description = "Tailscale hostname for the optional Argo CD Ingress."
  type        = string
  default     = "argocd"
}

variable "tailscale_domain" {
  description = "Tailnet DNS domain."
  type        = string
  default     = ""
}

variable "tailscale_ingress_class" {
  description = "IngressClass provided by the Tailscale operator."
  type        = string
  default     = "tailscale"
}

variable "helm_timeout" {
  description = "Timeout in seconds to wait for the Helm release."
  type        = number
  default     = 900
}
