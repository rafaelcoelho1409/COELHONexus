# =============================================================================
# COELHO Nexus standalone — Terragrunt root configuration
# =============================================================================
# Included by every leaf:
#     include "root" { path = find_in_parent_folders("root.hcl") }
#
# Differences from COELHO Cloud's root.hcl:
#   - LOCAL state backend (vs. S3-compatible remote storage) — no chicken-and-egg
#   - NO SOPS — demo credentials live plaintext in env.hcl
#   - OpenTofu as the engine, with version requirements declared by modules
#
# To migrate this cluster to production-grade secret management later:
#   1. Install sops + age (`pacman -S sops age` / `brew install sops age`)
#   2. Move env.hcl `demo` map into `secrets/coelhonexus.enc.yaml`
#   3. Encrypt: `sops -e -i secrets/coelhonexus.enc.yaml`
#   4. Uncomment the `local.secrets` block below
#   5. Each leaf swaps `include.root.locals.env.demo.<x>` → `include.root.locals.secrets.<x>`
# =============================================================================

terraform_binary = "tofu"

# -----------------------------------------------------------------------------
# Locals — computed at parse time, available below.
# -----------------------------------------------------------------------------
locals {
  # Env name extracted from the leaf's relative path:
  #   live/coelhonexus/00-bootstrap/k3d → env_name = "coelhonexus"
  env_name = split("/", path_relative_to_include())[0]

  # env.hcl lives one directory up from the layer.
  env_hcl = find_in_parent_folders("env.hcl")
  env     = read_terragrunt_config(local.env_hcl).inputs

  # ---------------------------------------------------------------------------
  # SOPS migration hook (commented out — demo path uses env.hcl plaintext).
  # ---------------------------------------------------------------------------
  # secrets_file = "${get_repo_root()}/secrets/${local.env_name}.enc.yaml"
  # secrets      = yamldecode(sops_decrypt_file(local.secrets_file))
}

# -----------------------------------------------------------------------------
# Remote state — LOCAL file backend.
# -----------------------------------------------------------------------------
# State lives under infrastructure/.tfstate/<leaf path>/terraform.tfstate.
# Gitignored. No external dependencies, no chicken-and-egg.
#
# Migration to remote S3-compatible state (production): swap `backend = "local"`
# for `backend = "s3"` with config pointing at the in-cluster RustFS. Requires
# bootstrapping RustFS BEFORE first apply (chicken-and-egg). The standalone path
# avoids this complexity entirely.
# -----------------------------------------------------------------------------
remote_state {
  backend = "local"

  generate = {
    path      = "backend.tf"
    if_exists = "overwrite_terragrunt"
  }

  config = {
    path = "${get_repo_root()}/infrastructure/.tfstate/${path_relative_to_include()}/terraform.tfstate"
  }
}

# -----------------------------------------------------------------------------
# Root inputs.
# -----------------------------------------------------------------------------
# env.hcl remains available through `include.root.locals.env` for leaf-specific
# credentials and settings. Passing its whole map to every Terraform module
# creates undeclared-variable warnings and can leak irrelevant settings into
# modules, so each leaf declares only the inputs it consumes.
# -----------------------------------------------------------------------------
inputs = {}
