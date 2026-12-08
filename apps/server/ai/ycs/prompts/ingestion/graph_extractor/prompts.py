"""Prompt text for YCS transcript graph extraction and schema discovery."""

from __future__ import annotations

from pathlib import Path

SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)
