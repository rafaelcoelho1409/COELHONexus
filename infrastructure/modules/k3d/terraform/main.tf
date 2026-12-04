# =============================================================================
# k3d module — local Kubernetes cluster lifecycle
# =============================================================================
#
# The k3d CLI owns the Docker containers. OpenTofu owns the lifecycle boundary
# and invokes k3d because the module has no k3d provider resource.
#
# Agent management:
#   - agents > 0: bootstrap mode; those agents are created with the cluster.
#     This keeps the existing homelab interface and storage mounts compatible.
#   - agents = 0 and agent_names != null: scalable mode; each named agent is a
#     separate terraform_data resource. The default empty set starts server-only;
#     adding a name adds a worker without replacing the cluster.
#   - agent_names = null: explicit legacy mode, retained for existing callers.
# =============================================================================

locals {
  scalable_agent_mode   = var.agents == 0 && var.agent_names != null
  managed_agent_names   = local.scalable_agent_mode ? var.agent_names : toset([])
  bootstrap_agent_count = local.scalable_agent_mode ? 0 : var.agents

  # Keep the existing environment's kubeconfig behavior unless the caller
  # explicitly sets it. Parallel clusters default to an isolated kubeconfig.
  effective_kubeconfig_update_default = var.kubeconfig_update_default != null ? (
    var.kubeconfig_update_default
  ) : !local.scalable_agent_mode

  # Keep the existing homelab's all-interface registry binding when this
  # module is used in legacy mode. New parallel/scalable clusters default to
  # loopback, where the unauthenticated HTTP registry is only host-local.
  effective_registry_bind_address = var.registry_bind_address != null ? var.registry_bind_address : (
    local.scalable_agent_mode ? "127.0.0.1" : "0.0.0.0"
  )

  server_memory_limit = var.server_memory_limit == null ? "" : var.server_memory_limit
  agent_memory_limit  = var.agent_memory_limit == null ? "" : var.agent_memory_limit

  # Preserve the exact old trigger set in legacy mode. This matters because
  # changing a null_resource trigger replaces the resource and runs its
  # destroy provisioner, which deletes the live cluster.
  cluster_triggers = merge(
    {
      cluster_name  = var.cluster_name
      k3s_version   = var.k3s_version
      servers       = tostring(var.servers)
      agents        = tostring(var.agents)
      registry_port = tostring(var.registry_port)
      data_path     = var.data_path
    },
    !local.scalable_agent_mode && var.server_memory_limit != null ? {
      server_memory_limit = var.server_memory_limit
    } : {},
    !local.scalable_agent_mode && var.agent_memory_limit != null ? {
      agent_memory_limit = var.agent_memory_limit
    } : {},
    var.k3s_image_repository == "rancher/k3s" ? {} : {
      k3s_image_repository = var.k3s_image_repository
    },
    var.disable_traefik ? {} : {
      disable_traefik = "false"
    },
    local.effective_registry_bind_address == "0.0.0.0" ? {} : {
      registry_bind_address = local.effective_registry_bind_address
    },
    local.scalable_agent_mode ? {
      agent_management_mode = "separate"
      registry_bind_address = local.effective_registry_bind_address
      disable_traefik       = tostring(var.disable_traefik)
      server_memory_limit   = local.server_memory_limit
    } : {}
  )
}

# Render the containerd mirror configuration. Dynamic k3d nodes inherit this
# registry configuration from the existing cluster when they join.
resource "local_file" "registries_yaml" {
  filename = "${path.module}/.generated/registries.yaml"
  content = templatefile("${path.module}/files/registries.yaml.tpl", {
    cluster_name  = var.cluster_name
    registry_port = var.registry_port
  })
}

resource "null_resource" "cluster" {
  triggers   = local.cluster_triggers
  depends_on = [local_file.registries_yaml]

  provisioner "local-exec" {
    interpreter = ["bash", "-c"]
    environment = {
      CLUSTER_NAME           = var.cluster_name
      SERVERS                = tostring(var.servers)
      AGENTS                 = tostring(local.bootstrap_agent_count)
      K3S_IMAGE              = "${var.k3s_image_repository}:${var.k3s_version}"
      REGISTRY_NAME          = "${var.cluster_name}-registry"
      REGISTRY_BIND_ADDRESS  = local.effective_registry_bind_address
      REGISTRY_PORT          = tostring(var.registry_port)
      DATA_PATH              = var.data_path
      DISABLE_TRAEFIK        = tostring(var.disable_traefik)
      SERVER_MEMORY_LIMIT    = local.server_memory_limit
      AGENT_MEMORY_LIMIT     = local.agent_memory_limit
      CREATE_TIMEOUT         = var.cluster_create_timeout
      REGISTRIES_CONFIG_PATH = local_file.registries_yaml.filename
    }
    command = "bash \"${path.module}/scripts/create-cluster.sh\""
  }

  # Cluster replacement is intentionally explicit in the plan. This destroy
  # provisioner is retained for deliberate cluster teardown/replacement.
  provisioner "local-exec" {
    when        = destroy
    interpreter = ["bash", "-c"]
    environment = {
      CLUSTER_NAME = self.triggers.cluster_name
    }
    command = "bash \"${path.module}/scripts/delete-cluster.sh\""
  }
}

# Write one private kubeconfig per cluster, independently from cluster
# lifecycle. This also allows changing the output path without replacing k3d.
resource "terraform_data" "kubeconfig" {
  input = {
    cluster_name    = var.cluster_name
    kubeconfig_path = var.kubeconfig_path
  }

  triggers_replace = [
    null_resource.cluster.id,
    var.kubeconfig_path,
    tostring(local.effective_kubeconfig_update_default),
  ]

  depends_on = [null_resource.cluster]

  provisioner "local-exec" {
    interpreter = ["bash", "-c"]
    environment = {
      CLUSTER_NAME              = var.cluster_name
      KUBECONFIG_PATH           = var.kubeconfig_path
      UPDATE_DEFAULT_KUBECONFIG = tostring(local.effective_kubeconfig_update_default)
    }
    command = "bash \"${path.module}/scripts/write-kubeconfig.sh\""
  }

  provisioner "local-exec" {
    when        = destroy
    interpreter = ["bash", "-c"]
    environment = {
      KUBECONFIG_PATH = self.input.kubeconfig_path
    }
    command = "bash \"${path.module}/scripts/remove-kubeconfig.sh\""
  }
}

# Wait for the API, initial nodes, and essential system deployments before
# downstream resources run.
resource "null_resource" "wait_for_cluster" {
  depends_on = [terraform_data.kubeconfig]

  triggers = {
    cluster_id       = null_resource.cluster.id
    readiness_script = filesha256("${path.module}/scripts/wait-for-cluster.sh")
  }

  provisioner "local-exec" {
    interpreter = ["bash", "-c"]
    environment = {
      KUBECONFIG_PATH           = var.kubeconfig_path
      SYSTEM_COMPONENTS_TIMEOUT = var.system_components_timeout
    }
    command = "bash \"${path.module}/scripts/wait-for-cluster.sh\""
  }
}

# Set restart policy for the initial k3d containers after the cluster is ready.
resource "null_resource" "auto_restart" {
  depends_on = [null_resource.wait_for_cluster]

  triggers = {
    cluster_id = null_resource.cluster.id
  }

  provisioner "local-exec" {
    interpreter = ["bash", "-c"]
    environment = {
      CLUSTER_NAME = var.cluster_name
    }
    command = "bash \"${path.module}/scripts/set-container-restart-policy.sh\""
  }
}

# K3s reads registry configuration at startup. When it changes, synchronize
# the file and restart affected nodes one at a time, agents before servers,
# waiting for a fresh Ready heartbeat before restarting the next node. A
# single-server cluster has a brief API interruption when its server restarts.
# Newly created agents inherit the current config.
resource "null_resource" "configure_registry_mirrors" {
  depends_on = [null_resource.wait_for_cluster, local_file.registries_yaml]

  triggers = {
    registries_yaml_content = local_file.registries_yaml.content
    cluster_id              = null_resource.cluster.id
  }

  provisioner "local-exec" {
    interpreter = ["bash", "-c"]
    environment = {
      CLUSTER_NAME           = var.cluster_name
      KUBECONFIG_PATH        = var.kubeconfig_path
      REGISTRIES_CONFIG_PATH = local_file.registries_yaml.filename
    }
    command = "bash \"${path.module}/scripts/configure-registry-mirrors.sh\""
  }
}

# Separate resources make agent scale-up an additive operation. They are only
# instantiated in scalable mode (agents = 0 and agent_names is non-null).
#
# IMPORTANT: k3d node create inherits registry settings but does not support
# mounting the host storage path used by the initial cluster nodes. Persistent
# volumes created on these additional nodes therefore live in the node
# container. The destroy provisioner refuses to remove an agent while a PV is
# node-affined to it or a workload uses hostPath there; back up/migrate that
# data before removing the agent.
resource "terraform_data" "agent" {
  for_each = local.managed_agent_names

  input = {
    cluster_name    = var.cluster_name
    node_name       = each.key
    kubeconfig_path = var.kubeconfig_path
  }

  triggers_replace = [null_resource.cluster.id, local.agent_memory_limit]
  depends_on       = [null_resource.wait_for_cluster, null_resource.configure_registry_mirrors]

  provisioner "local-exec" {
    interpreter = ["bash", "-c"]
    environment = {
      AGENT_NAME          = each.key
      AGENT_IDENTITY      = "${var.cluster_name}-${each.key}"
      CLUSTER_NAME        = var.cluster_name
      K3S_IMAGE           = "${var.k3s_image_repository}:${var.k3s_version}"
      NODE_CREATE_TIMEOUT = var.node_create_timeout
      AGENT_MEMORY_LIMIT  = local.agent_memory_limit
    }
    command = "bash \"${path.module}/scripts/create-agent.sh\""
  }

  provisioner "local-exec" {
    when        = destroy
    interpreter = ["bash", "-c"]
    environment = {
      AGENT_NAME      = self.input.node_name
      AGENT_IDENTITY  = "${self.input.cluster_name}-${self.input.node_name}"
      KUBECONFIG_PATH = self.input.kubeconfig_path
    }
    command = "bash \"${path.module}/scripts/delete-agent.sh\""
  }
}

# Read the generated kubeconfig for downstream outputs.
data "local_file" "kubeconfig" {
  filename   = var.kubeconfig_path
  depends_on = [null_resource.wait_for_cluster, terraform_data.kubeconfig]
}
