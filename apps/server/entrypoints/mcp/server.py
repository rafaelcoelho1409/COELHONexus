"""FastMCP server mounted into the COELHO Nexus ASGI process."""

from __future__ import annotations
from . import registry


mcp = registry.mcp
registry.register_components()
