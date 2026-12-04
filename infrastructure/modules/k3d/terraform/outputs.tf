# =============================================================================
# k3d module — outputs
# =============================================================================
#
# Outputs are the module's PUBLIC API. Downstream Terragrunt units consume
# them via `dependency` blocks:
#
#   dependency "k3d" {
#     config_path = "../../00-bootstrap/k3d"
#   }
#
#   inputs = {
#     kubeconfig_path = dependency.k3d.outputs.kubeconfig_path
#   }
#
# So: anything a downstream unit might reasonably need from us, expose here.
# =============================================================================

output "cluster_name" {
  description = "Name of the k3d cluster (e.g. for kubectl context names, log labels)."
  value       = var.cluster_name
}

output "kubeconfig_path" {
  description = "Absolute path to the kubeconfig file on the host. Used by downstream units' kubernetes/helm providers."
  value       = var.kubeconfig_path
}

output "kubeconfig_context" {
  description = "kubectl context name contained in this cluster's kubeconfig. Format: k3d-<cluster_name>."
  value       = "k3d-${var.cluster_name}"
}

output "kubeconfig_content" {
  description = "Raw content of the kubeconfig file (sensitive). Useful when a downstream unit needs the kubeconfig content rather than a path (e.g., embedding into a Secret)."
  value       = data.local_file.kubeconfig.content
  sensitive   = true # marks output as sensitive — TG/TF won't print it in plan output or logs
}

output "registry_host" {
  description = "Container registry endpoint reachable from the local host. Use for docker pushes; the host port is bound to the configured interface."
  value = format(
    "%s:%s",
    local.effective_registry_bind_address == "127.0.0.1" ? "127.0.0.1" : "localhost",
    tostring(var.registry_port)
  )
}

output "registry_in_cluster" {
  description = "Container registry endpoint reachable from inside the cluster (for image references in K8s manifests). Format: <cluster-name>-registry:5000."
  value       = "${var.cluster_name}-registry:5000"
}

output "agent_management_mode" {
  description = "Whether agents are created with the cluster (legacy-bootstrap) or managed individually (scalable)."
  value       = local.scalable_agent_mode ? "scalable" : "legacy-bootstrap"
}

output "managed_agent_names" {
  description = "Names of separately managed agent nodes. An empty list means no extra agents are currently requested."
  value       = sort(tolist(local.managed_agent_names))
}

output "dynamic_agent_storage_note" {
  description = "Storage behavior for separately created agents."
  value       = local.scalable_agent_mode ? "Separately added agents lack the host storage mount; local-path data on them resides in their node containers." : "All nodes created with the cluster receive the configured host storage mount."
}

output "registry_bind_address" {
  description = "Host interface used to publish the local registry."
  value       = local.effective_registry_bind_address
}
