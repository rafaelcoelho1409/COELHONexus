# =============================================================================
# k3d module — inputs
# =============================================================================

variable "cluster_name" {
  description = "Unique k3d cluster name. Use coelhonexus for the parallel COELHONexus cluster; it is included in Docker node and registry names."
  type        = string

  validation {
    condition     = length(var.cluster_name) <= 63 && can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", var.cluster_name))
    error_message = "cluster_name must be a DNS label: lowercase letters, numbers, and internal hyphens; maximum 63 characters."
  }
}

variable "k3s_version" {
  description = "Pinned K3s container image tag used by the cluster and separately managed agents."
  type        = string
  default     = "v1.37.2-k3s1"

  validation {
    condition     = can(regex("^v[0-9]+\\.[0-9]+\\.[0-9]+-k3s[0-9]+$", var.k3s_version))
    error_message = "k3s_version must use the rancher/k3s image tag format, such as v1.37.2-k3s1."
  }
}

variable "k3s_image_repository" {
  description = "Container image repository for K3s nodes."
  type        = string
  default     = "rancher/k3s"
}

variable "servers" {
  description = "Number of K3s server nodes. For embedded etcd, use an odd number; one server is appropriate for this single-host cluster."
  type        = number
  default     = 1

  validation {
    condition     = var.servers >= 1 && floor(var.servers) == var.servers && var.servers % 2 == 1
    error_message = "servers must be a positive odd integer (1, 3, 5, ...)."
  }
}

variable "agents" {
  description = "Number of bootstrap agents created with the cluster. Defaults to 0 for a server-only scalable cluster; set to a positive count to create initial agents with the cluster."
  type        = number
  default     = 0

  validation {
    condition     = var.agents >= 0 && floor(var.agents) == var.agents
    error_message = "agents must be a non-negative integer."
  }
}

variable "agent_names" {
  description = "Stable names for agents managed independently without replacing the cluster. Defaults to an empty set for a server-only scalable cluster when agents = 0. Set null to force legacy behavior; bootstrap agents receive the initial host storage bind mount. Separately added agents do not."
  type        = set(string)
  default     = []
  nullable    = true

  validation {
    condition = var.agent_names == null ? true : alltrue([
      for name in var.agent_names : length(name) <= 63 && can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", name))
    ])
    error_message = "Every agent_names entry must be a DNS label: lowercase letters, numbers, and internal hyphens; maximum 63 characters."
  }

  validation {
    condition = var.agent_names == null ? true : (
      length(var.agent_names) == 0 || var.agents == 0
    )
    error_message = "Set agents = 0 when agent_names contains workers; named agents are managed separately from the cluster."
  }
}

variable "registry_port" {
  description = "Host-side port for the k3d-managed registry. Use a unique port while coelhonexus and the homelab cluster coexist."
  type        = number
  default     = 5002

  validation {
    condition     = floor(var.registry_port) == var.registry_port && var.registry_port >= 1 && var.registry_port <= 65535
    error_message = "registry_port must be an integer between 1 and 65535."
  }
}

variable "registry_bind_address" {
  description = "Host interface for publishing the local registry. Null preserves the legacy all-interface binding in bootstrap mode and selects loopback for scalable/parallel clusters."
  type        = string
  default     = null
  nullable    = true

  validation {
    condition = var.registry_bind_address == null ? true : contains(
      ["127.0.0.1", "0.0.0.0"],
      var.registry_bind_address
    )
    error_message = "registry_bind_address must be null, 127.0.0.1 (recommended), or 0.0.0.0 (explicitly exposed on all interfaces)."
  }
}

variable "data_path" {
  description = "Absolute host directory mounted at the K3s local-path storage directory on nodes created with the cluster. Give coelhonexus its own path, outside the repository."
  type        = string

  validation {
    condition     = startswith(var.data_path, "/") && var.data_path != "/" && !strcontains(var.data_path, ":")
    error_message = "data_path must be an absolute non-root path without colon characters. Terraform does not expand ~, and k3d uses colons to separate volume fields."
  }
}

variable "kubeconfig_path" {
  description = "Absolute path for this cluster's private kubeconfig. Use a unique file for parallel clusters."
  type        = string

  validation {
    condition     = startswith(var.kubeconfig_path, "/") && var.kubeconfig_path != "/" && !endswith(var.kubeconfig_path, "/")
    error_message = "kubeconfig_path must be an absolute file path, not / or a directory path ending with /."
  }
}

variable "kubeconfig_update_default" {
  description = "Whether k3d should merge this cluster into the default kubeconfig. Null defaults to true for legacy mode and false for scalable/parallel mode."
  type        = bool
  default     = null
  nullable    = true
}

variable "disable_traefik" {
  description = "Disable the bundled Traefik ingress controller. Keep enabled only when workloads explicitly depend on it."
  type        = bool
  default     = true
}

variable "server_memory_limit" {
  description = "Optional Docker memory limit for each server node, for example 4g. Null leaves Docker's default limit."
  type        = string
  default     = null
  nullable    = true

  validation {
    condition     = var.server_memory_limit == null || can(regex("^[1-9][0-9]*(b|k|m|g|t)$", lower(var.server_memory_limit)))
    error_message = "server_memory_limit must be null or a positive Docker memory quantity such as 4g or 512m."
  }
}

variable "agent_memory_limit" {
  description = "Optional Docker memory limit per agent node, for example 6g. Null leaves Docker's default limit."
  type        = string
  default     = null
  nullable    = true

  validation {
    condition     = var.agent_memory_limit == null || can(regex("^[1-9][0-9]*(b|k|m|g|t)$", lower(var.agent_memory_limit)))
    error_message = "agent_memory_limit must be null or a positive Docker memory quantity such as 6g or 512m."
  }
}

variable "cluster_create_timeout" {
  description = "Maximum time k3d waits for cluster creation."
  type        = string
  default     = "10m"

  validation {
    condition     = can(regex("^[1-9][0-9]*(ms|s|m|h)$", var.cluster_create_timeout))
    error_message = "cluster_create_timeout must be a positive duration such as 30s, 10m, or 1h."
  }
}

variable "system_components_timeout" {
  description = "Maximum time to wait for essential Kubernetes system deployments after the API and nodes are ready."
  type        = string
  default     = "10m"

  validation {
    condition     = can(regex("^[1-9][0-9]*(ms|s|m|h)$", var.system_components_timeout))
    error_message = "system_components_timeout must be a positive duration such as 30s, 10m, or 1h."
  }
}

variable "node_create_timeout" {
  description = "Maximum time k3d waits for a separately managed agent to become ready."
  type        = string
  default     = "10m"

  validation {
    condition     = can(regex("^[1-9][0-9]*(ms|s|m|h)$", var.node_create_timeout))
    error_message = "node_create_timeout must be a positive duration such as 30s, 10m, or 1h."
  }
}
