"""Cached, fail-soft retrieval of versioned Langfuse skills."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import PurePosixPath

from . import context, params, service

logger = logging.getLogger(__name__)
_cache: dict[tuple[str, str], tuple[float, object]] = {}
_lock = threading.Lock()
_MISS = object()


def get_skill_files(
    name: str,
    *,
    label: str = params.BD_SKILL_LABEL,
    ttl_s: int = params.SKILL_CACHE_TTL_S,
) -> tuple[dict[str, str], int] | None:
    """Fetch one labeled skill and its files; return None for local fallback."""
    client = service.get_client()
    if client is None:
        context.set_skill_reference(name, None)
        return None

    key = (name, label)
    now = time.monotonic()
    with _lock:
        cached = _cache.get(key)
        result = cached[1] if cached and cached[0] > now else None
    if result is _MISS:
        context.set_skill_reference(name, None)
        return None

    if result is None:
        try:
            result = client.api.skills.get(name, label=label, include_content=True)
        except Exception as error:  # noqa: BLE001 — remote Langfuse access must fail soft.
            logger.debug(
                "[langfuse] skill fetch failed for %s (%s): %s",
                name,
                type(error).__name__,
                error,
            )
            result = _MISS
        with _lock:
            _cache[key] = (now + ttl_s, result)

    if result is _MISS:
        context.set_skill_reference(name, None)
        return None

    try:
        version = getattr(result, "version", None)
        files: dict[str, str] = {}
        for item in getattr(result, "files", ()) or ():
            path = getattr(item, "path", None)
            content = getattr(item, "content", None)
            if not isinstance(path, str) or not isinstance(content, str):
                continue
            relative = PurePosixPath(path)
            if relative.is_absolute() or any(
                part in {"", ".", ".."} for part in relative.parts
            ):
                continue
            files[relative.as_posix()] = content
        if "SKILL.md" not in files or type(version) is not int:
            raise ValueError(
                "Langfuse skill version is missing SKILL.md or a numeric version"
            )
        context.set_skill_reference(name, version)
        return files, version
    except Exception as error:  # noqa: BLE001 — malformed remote assets use local files.
        logger.debug(
            "[langfuse] skill response invalid for %s (%s): %s",
            name,
            type(error).__name__,
            error,
        )
        context.set_skill_reference(name, None)
        return None


def invalidate_cache(name: str | None = None) -> None:
    """Clear the process-local skill cache after publishing or promoting assets."""
    with _lock:
        if name is None:
            _cache.clear()
        else:
            for key in list(_cache):
                if key[0] == name:
                    del _cache[key]
