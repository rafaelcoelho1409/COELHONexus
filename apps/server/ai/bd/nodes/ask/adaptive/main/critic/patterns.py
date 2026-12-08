"""Regular expressions used by BD Ask answer verification."""

from __future__ import annotations

import re


PROTOCOL_LEAK_RE = re.compile(r"<\s*(?:tool_call|function_call)\s*>", re.IGNORECASE)
