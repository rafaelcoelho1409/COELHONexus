"""Shared source identity helpers for YCS ingestion."""

from __future__ import annotations


def parent_video_id(vid: str) -> str:
    """Return the canonical video id for a transcript partition id."""
    base, sep, rest = vid.partition("#p")
    return base if base and sep and rest.isdigit() else vid
