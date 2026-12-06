"""FastMCP server mounted into the COELHO Nexus ASGI process."""
from __future__ import annotations
import os

# The application emits its own curated OTel workflow spans. FastMCP should
# continue context propagation without adding a second set of server spans.
os.environ.setdefault("FASTMCP_TELEMETRY_MODE", "propagation_only")

from . import components

from fastmcp import FastMCP


mcp = FastMCP("COELHO Nexus", on_duplicate="error")
components.registry.register_tools(mcp)
components.registry.register_resources(mcp)
components.registry.register_prompts(mcp)
