"""Embedding endpoint adapter — independent connection from chat.

Thin OpenAI-compatible client over the user-configured external embedding
endpoint (Settings page "Embedding" card → `embedding_endpoint`
{url, model} + managed key `COELHO_EMBEDDING_API_KEY`). Same flexibility
as chat, kept as its own independent connection rather than tied to
chat's — embeddings can point at a different endpoint than chat.
"""

from __future__ import annotations
import domains
from . import domain, entities, errors, keys, params

import asyncio
import logging
import os
import time
import weakref

import openai
import tiktoken


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Endpoint resolution — same shape as chat's, separate settings key +
# credential so chat and embeddings can point at different endpoints.
# ---------------------------------------------------------------------------


def _env_first(*names: str, default: str = "") -> str:
    for name in names:
        v = (os.getenv(name) or "").strip()
        if v:
            return v
    return default


_ENV_URL = _env_first(*params.URL_ENVS)
_ENV_MODEL = (
    _env_first(*params.MODEL_ENVS, default=params.DEFAULT_MODEL) or params.DEFAULT_MODEL
)

ENDPOINT = entities.EndpointConfig(
    base_url=domain.normalize_base_url(_ENV_URL),
    model=_ENV_MODEL,
    api_key="dummy",
)

_endpoint_resolved_at = 0.0


def _resolve_endpoint(*, force_store: bool = False) -> entities.EndpointConfig:
    """Settings-page override applied over env (never raises)."""
    url, model = _ENV_URL, _ENV_MODEL
    key = ""
    try:
        store = domains.settings.credentials.service.get_store()
        ep = (store.read_settings(force=force_store) or {}).get(keys.SETTINGS_KEY)
        if isinstance(ep, dict):
            url = (ep.get("url") or "").strip() or url
            model = (ep.get("model") or "").strip() or model
        k = (
            domains.settings.credentials.service.resolve_key(keys.KEY_ENV) or ""
        ).strip()
        if k:
            key = k
    except Exception as e:
        logger.debug(f"[embedding-endpoint] endpoint resolve store miss: {e}")
    return entities.EndpointConfig(
        base_url=domain.normalize_base_url(url),
        model=model or params.DEFAULT_MODEL,
        api_key=key or "dummy",
    )


def _apply_endpoint(*, force: bool = False) -> bool:
    """Re-resolve + reassign the module global. Returns True if it changed."""
    global ENDPOINT
    global _endpoint_resolved_at
    now = time.monotonic()
    if not force and (now - _endpoint_resolved_at) < params.ENDPOINT_RESOLVE_TTL_S:
        return False
    _endpoint_resolved_at = now
    resolved = _resolve_endpoint(force_store=force)
    if resolved == ENDPOINT:
        return False
    ENDPOINT = resolved
    logger.info(
        f"[embedding-endpoint] endpoint updated → {resolved.base_url} model={resolved.model} "
        f"key={'set' if resolved.api_key != 'dummy' else 'none'}"
    )
    return True


def get_configured_model() -> str:
    """The currently-configured model pin — re-resolves the Settings store
    first (same TTL as every other read here) so a just-saved Settings-page
    change is picked up without waiting for the next embed call. Used by
    the YCS migration gate and Book Distiller's collection-profile checks."""
    _apply_endpoint()
    return ENDPOINT.model


def _embedding_input_token_limit() -> int | None:
    raw_limit = _env_first(*params.MAX_INPUT_TOKENS_ENVS)
    if not raw_limit:
        return None
    try:
        limit = int(raw_limit)
    except ValueError as error:
        raise ValueError(
            "EMBEDDING_MAX_INPUT_TOKENS must be a positive integer"
        ) from error
    if limit < 1:
        raise ValueError("EMBEDDING_MAX_INPUT_TOKENS must be a positive integer")
    return limit


def _embedding_tokenizer():
    configured_encoding = _env_first(*params.TOKENIZER_ENCODING_ENVS)
    if configured_encoding:
        try:
            return tiktoken.get_encoding(configured_encoding)
        except ValueError as error:
            raise ValueError(
                "EMBEDDING_TOKENIZER_ENCODING is not a supported tiktoken encoding"
            ) from error
    try:
        return tiktoken.encoding_for_model(ENDPOINT.model)
    except KeyError as error:
        raise ValueError(
            "the embedding model has no known tokenizer; configure EMBEDDING_TOKENIZER_ENCODING "
            "before setting EMBEDDING_MAX_INPUT_TOKENS"
        ) from error


def validate_embedding_input_tokens(texts: list[str]) -> None:
    """Enforce a configured provider input-token ceiling before sending text.

    The endpoint is OpenAI-compatible but can target arbitrary models, so the
    limit is opt-in and the tokenizer must be known or explicitly configured.
    """
    limit = _embedding_input_token_limit()
    if limit is None or not texts:
        return
    encoding = _embedding_tokenizer()
    for index, text in enumerate(texts):
        token_count = len(encoding.encode_ordinary(text))
        if token_count > limit:
            raise ValueError(
                f"embedding input {index + 1} has {token_count} tokens; configured maximum is {limit}"
            )


_apply_endpoint(force=True)


# ---------------------------------------------------------------------------
# Pooled AsyncOpenAI client — separate from chat's pooled client
# ---------------------------------------------------------------------------

# Per-event-loop cache, same pattern as `infra.neo4j.service.get_driver()` /
# `infra.qdrant.service.get_qdrant()`. A single module-level client would
# bind its internal httpx connection pool to whichever event loop was
# running at construction; reusing it from a LATER `asyncio.run()` call in
# the same worker process (e.g. a second Celery task embedding through this
# same endpoint) raises `RuntimeError: Event loop is closed`.
# Live-confirmed 2026-09-27 on an embed call — entries auto-evict once
# their loop is garbage-collected.
_clients: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, object] = (
    weakref.WeakKeyDictionary()
)
_clients_lock = asyncio.Lock()


async def _get_async_openai():
    loop = asyncio.get_running_loop()
    if _apply_endpoint():
        # Endpoint changed (Settings-page save) — every cached client,
        # regardless of loop, now points at the wrong URL/key/model.
        stale = list(_clients.items())
        _clients.clear()
        for _, client in stale:
            try:
                await client.close()
            except Exception:
                pass
    client = _clients.get(loop)
    if client is not None:
        return client
    async with _clients_lock:
        client = _clients.get(loop)
        if client is not None:
            return client
        client = openai.AsyncOpenAI(
            base_url=ENDPOINT.base_url,
            api_key=ENDPOINT.api_key,
            max_retries=params.REQUEST_MAX_RETRIES,
        )
        _clients[loop] = client
        logger.info(
            f"[embedding-endpoint] AsyncOpenAI client → {ENDPOINT.base_url} "
            f"model={ENDPOINT.model} (loop={id(loop):x})"
        )
        return client


def reset_embedding_client(*args, **kwargs) -> None:
    """Called after the Settings page saves a new embedding endpoint —
    re-resolves + drops every pooled client so the next call per loop
    rebuilds against the new URL/key/model."""
    try:
        _apply_endpoint(force=True)
    except Exception:
        pass
    stale = list(_clients.items())
    _clients.clear()
    for loop, client in stale:
        try:
            if loop.is_running():
                loop.create_task(client.close())
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Probe — powers the Settings page's "Test" button
# ---------------------------------------------------------------------------


async def embed_probe_async(
    text: str = params.PROBE_TEXT,
    *,
    timeout_s: float = params.PROBE_TIMEOUT_S,
) -> tuple[list[float], dict]:
    """One real embeddings call against the configured embedding endpoint."""
    client = await _get_async_openai()
    kwargs: dict = {"model": ENDPOINT.model, "input": [text]}
    t0 = time.monotonic()
    try:
        with domains.settings.observability.service.embedding_span(
            model=ENDPOINT.model,
            input_count=1,
        ) as span:
            try:
                resp = await asyncio.wait_for(
                    client.embeddings.create(**kwargs),
                    timeout=timeout_s,
                )
            except TimeoutError as e:
                raise errors.EmbeddingTimeoutError(
                    f"embed_probe_async timed out after {timeout_s:.0f}s"
                ) from e
            latency_s = time.monotonic() - t0
            vector = list(resp.data[0].embedding) if resp.data else []
            model = getattr(resp, "model", None) or ENDPOINT.model
            domains.settings.observability.service.record_embedding_response(
                span,
                model=model,
                vector_count=len(resp.data or []),
            )
    except errors.EmbeddingTimeoutError:
        domains.settings.observability.service.record_gen_ai_call(
            operation="embedding",
            model=ENDPOINT.model,
            outcome="timeout",
            duration_s=time.monotonic() - t0,
        )
        raise
    except Exception:
        domains.settings.observability.service.record_gen_ai_call(
            operation="embedding",
            model=ENDPOINT.model,
            outcome="error",
            duration_s=time.monotonic() - t0,
        )
        raise

    domains.settings.observability.service.record_gen_ai_call(
        operation="embedding",
        model=model,
        outcome="ok",
        duration_s=latency_s,
    )

    meta = {
        "model": model,
        "deployment": model,  # compat alias — YCS records `deployment`
        "dimensions": len(vector),
        "latency_s": round(latency_s, 3),
    }
    return vector, meta


async def embed_texts_async(
    texts: list[str],
) -> tuple[list[list[float]], str]:
    """Real batch embeddings call for actual callers (YCS). Raises on
    failure; callers decide how to react.

    Returns `(vectors, model)` — `model` is the model that ACTUALLY served
    this call (from the response), which callers that persist vectors
    (YCS's Qdrant payloads) need to detect a model change."""
    if not texts:
        return [], ENDPOINT.model
    validate_embedding_input_tokens(texts)
    client = await _get_async_openai()
    kwargs: dict = {"model": ENDPOINT.model, "input": texts}
    t0 = time.monotonic()
    try:
        with domains.settings.observability.service.embedding_span(
            model=ENDPOINT.model,
            input_count=len(texts),
        ) as span:
            try:
                resp = await client.embeddings.create(**kwargs)
            except Exception as e:
                raise errors.EmbeddingError(f"{type(e).__name__}: {e}") from e
            data = sorted(resp.data, key=lambda d: d.index)
            model = getattr(resp, "model", None) or ENDPOINT.model
            domains.settings.observability.service.record_embedding_response(
                span,
                model=model,
                vector_count=len(data),
            )
    except Exception:
        domains.settings.observability.service.record_gen_ai_call(
            operation="embedding",
            model=ENDPOINT.model,
            outcome="error",
            duration_s=time.monotonic() - t0,
        )
        raise

    domains.settings.observability.service.record_gen_ai_call(
        operation="embedding",
        model=model,
        outcome="ok",
        duration_s=time.monotonic() - t0,
    )
    return [list(d.embedding) for d in data], model
