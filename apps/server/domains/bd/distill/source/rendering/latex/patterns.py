"""Regular expressions used by the LaTeX renderer."""

from __future__ import annotations

import re


_MATH_COMMAND_RE = re.compile(r"\\([A-Za-z]+|.)")
_MATH_ENVIRONMENT_RE = re.compile(r"\\(begin|end)\s*\{([^{}]+)\}")
_ASSET_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+\.(?:svg|png)$")
