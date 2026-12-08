"""Shared FastMCP instance and lazy feature registration."""

from __future__ import annotations

import os

# Native mode emits FastMCP server spans. The Langfuse span gate keeps only
# named COELHO Nexus tool and prompt observations; deployment config can opt out.
os.environ.setdefault("FASTMCP_TELEMETRY_MODE", "native")

from fastmcp import FastMCP

from . import components


mcp = FastMCP("COELHO Nexus", on_duplicate="error")
_components_registered = False


def register_components() -> None:
    """Register MCP components once, after the server instance exists."""
    global _components_registered
    if _components_registered:
        return

    components.registry.register_tools(mcp)
    components.registry.register_resources(mcp)
    components.registry.register_prompts(mcp)
    _components_registered = True
