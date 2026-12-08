"""LangFuse prompt management — versioned, label-deployed prompts with
in-process caching and a bulletproof local fallback.

Pattern (in an agent or graph node):
    import infra

    rendered = infra.langfuse.prompts.get_prompt(
        "feature.agent.operation",
        label     = "production",
        variables = {"framework": "...", "target_chapters": 7, ...},
        fallback  = _local_build(framework, ...),
    )
    if rendered is None:
        rendered = _local_build(framework, ...)
    return rendered

The local builder remains the source of truth — `get_prompt` is an
override layer. When LangFuse is unavailable, the prompt isn't published,
or any step in fetch+compile fails, `fallback` is returned (or None when
the caller didn't supply one). The pipeline never breaks because of
LangFuse.

Cache stores the PROMPT OBJECT (template + version), keyed by (name, label),
TTL-bounded so live updates show up within `ttl_s` seconds. Substitution
happens per call (variables can change per invocation).
"""

from __future__ import annotations
import infra
from . import domain, params

import functools
import logging
import time
from threading import Lock


logger = logging.getLogger(__name__)


_cache: dict[str, tuple[float, object]] = {}
_cache_lock = Lock()

# Sentinel stored in the cache on 404/fetch-failure so the next call
# within the TTL sees "miss already attempted" and skips the API hit.
_MISS = object()


def get_prompt(
    name: str,
    *,
    label: str = params.BD_PROMPT_LABEL,
    variables: dict | None = None,
    fallback: str | None = None,
    ttl_s: int = params.PROMPT_CACHE_TTL_S,
) -> str | None:
    """Fetch a label-deployed prompt template from LangFuse, compile with
    variables, return the rendered string. Returns `fallback` on any
    failure — caller may pass None to indicate it has its own local
    rendering path."""
    client = infra.langfuse.service.get_client()
    if client is None:
        infra.langfuse.service.set_prompt_reference(None)
        return fallback

    cache_key = f"{name}::{label}"
    now = time.monotonic()
    prompt = None
    with _cache_lock:
        cached = _cache.get(cache_key)
        if cached and cached[0] > now:
            prompt = cached[1]

    if prompt is _MISS:
        infra.langfuse.service.set_prompt_reference(None)
        return fallback

    if prompt is None:
        try:
            prompt = client.get_prompt(name, label=label)
        except Exception as e:
            logger.debug(
                f"[langfuse] get_prompt({name!r}, label={label!r}) failed: "
                f"{type(e).__name__}: {e}"
            )
            with _cache_lock:
                _cache[cache_key] = (now + ttl_s, _MISS)
            infra.langfuse.service.set_prompt_reference(None)
            return fallback
        with _cache_lock:
            _cache[cache_key] = (now + ttl_s, prompt)

    try:
        infra.langfuse.service.set_prompt_reference(
            {
                "name": getattr(prompt, "name", name),
                "version": getattr(prompt, "version", None),
            }
        )
        if variables:
            return prompt.compile(**variables)
        return getattr(prompt, "prompt", None) or fallback
    except Exception as e:
        infra.langfuse.service.set_prompt_reference(None)
        logger.debug(f"[langfuse] compile({name!r}) failed: {type(e).__name__}: {e}")
        return fallback


def seed_missing_prompts(
    client,
    *,
    label: str,
    catalog: dict[str, str],
    feature: str,
) -> int:
    """Create checked-in prompts that do not yet have the target label."""
    changed = 0
    for name, content in catalog.items():
        try:
            client.get_prompt(name, label=label)
            continue
        except Exception as error:
            if not domain.is_not_found(error):
                raise RuntimeError(
                    f"Could not read Langfuse prompt {name}/{label} "
                    f"({type(error).__name__})"
                ) from error
        client.create_prompt(
            name=name,
            prompt=content,
            type="text",
            labels=[label],
            commit_message=f"Sync from checked-in COELHO Nexus {feature} prompt",
        )
        changed += 1
    return changed


def ensure_prompts(
    mapping: dict[str, str],
    *,
    label: str = params.BD_PROMPT_LABEL,
) -> dict[str, str]:
    """Idempotent bootstrap for a feature's LangFuse-managed prompts —
    same "create if missing" role as `bootstrap_neo4j()`'s `IF NOT
    EXISTS` constraints, applied to prompt rows instead of graph schema.

    2026-09-27: `get_prompt()`'s fallback design means a feature can ship
    fully wired to LangFuse prompt management and still never actually
    USE it, because nothing ever created the prompt rows — every call
    404s and silently falls back forever (live-confirmed: 3 prompt names
    404ing repeatedly across a single run, always resolved via
    `fallback`, `error.status_code=404` polluting trace error rates).
    Callers own their own {name: current_fallback_text} mapping — seeding
    with the text already live via `fallback` means zero behavior change the
    moment this runs; it only makes the LangFuse-managed copy live and
    editable going forward.

    Returns {name: "created" | "exists" | "error: ..."}."""
    client = infra.langfuse.service.get_client()
    if client is None:
        return {name: "error: no langfuse client" for name in mapping}
    results: dict[str, str] = {}
    for name, text in mapping.items():
        try:
            client.get_prompt(name, label=label)
            results[name] = "exists"
        except Exception:
            try:
                client.create_prompt(
                    name=name,
                    prompt=text,
                    type="text",
                    labels=[label],
                )
                results[name] = "created"
                logger.info(f"[langfuse] prompt created: {name!r} (label={label!r})")
            except Exception as e:
                results[name] = f"error: {type(e).__name__}: {e}"
                logger.warning(
                    f"[langfuse] prompt create failed for {name!r}: "
                    f"{type(e).__name__}: {e}"
                )
    invalidate_cache()
    return results


def invalidate_cache(name: str | None = None) -> None:
    """Drop cached prompts. Useful in tests or when promoting a new label."""
    with _cache_lock:
        if name is None:
            _cache.clear()
        else:
            for k in list(_cache):
                if k.startswith(f"{name}::"):
                    del _cache[k]


def with_langfuse_override(
    prompt_name: str,
    *,
    label: str = "production",
):
    """Decorator that adds a LangFuse-managed-override layer to any prompt
    builder. The local body remains the source of truth; LangFuse is the
    additive layer that wins when a template is published under the given
    name + label.

    Variable substitution uses the decorated function's `kwargs` directly.
    Non-primitive values are coerced via `repr(...)` so complex types
    (lists of dicts, nested dicts) at least produce a deterministic
    string in the rendered prompt.

    Usage (anywhere with a builder fn):
        @with_langfuse_override("feature.agent.writer")
        def build_writer_prompt(*, framework, chapter_id, ...) -> str:
            return f"... long static body ..."

    When no template is published, this is a no-op (local body runs).
    When a template IS published under `feature.agent.writer / production`,
    every call uses it with the kwargs substituted in.
    """

    def _coerce(v):
        if isinstance(v, (str, int, float, bool)) or v is None:
            return v
        try:
            return repr(v)
        except Exception:
            return str(v)

    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                vars_only = {k: _coerce(v) for k, v in kwargs.items()}
                rendered = get_prompt(
                    prompt_name,
                    label=label,
                    variables=vars_only,
                )
                if rendered:
                    return rendered
            except Exception:
                pass
            return fn(*args, **kwargs)

        return wrapper

    return deco
