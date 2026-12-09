"""Safe persistence and bounded connection checks for configured Search services."""

from __future__ import annotations
import domains
from . import params

import asyncio
import hashlib
import ipaddress
import os
import time
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx


_CUSTOM_MCP_PROVIDER_ID = "custom_mcp"
_LEGACY_CUSTOM_MCP_PROVIDER_ID = "coelho_search"
_MCP_PROVIDER_IDS = params.MCP_PROVIDER_IDS | frozenset(
    {_LEGACY_CUSTOM_MCP_PROVIDER_ID}
)


def _canonical_provider_id(provider_id: str | None) -> str | None:
    if provider_id == _LEGACY_CUSTOM_MCP_PROVIDER_ID:
        return _CUSTOM_MCP_PROVIDER_ID
    return provider_id


def _provider(provider_id: str) -> params.SearchProvider:
    canonical_provider_id = _canonical_provider_id(provider_id)
    for provider in params.PROVIDERS:
        if provider.provider_id == canonical_provider_id:
            return provider
    raise ValueError("unsupported search connection")


def _mcp_transport_provider_id(provider_id: str) -> str:
    """Use the generic Streamable HTTP transport for user-configured MCPs."""
    if _canonical_provider_id(provider_id) == _CUSTOM_MCP_PROVIDER_ID:
        return "mcp"
    return provider_id


def _validate_endpoint(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if not value or any(character.isspace() for character in value):
        return None
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        trusted_internal_http = host.casefold() == "localhost"
        if host:
            try:
                trusted_internal_http = (
                    trusted_internal_http or ipaddress.ip_address(host).is_loopback
                )
            except ValueError:
                trusted_internal_http = (
                    trusted_internal_http
                    or host.casefold().endswith((".svc", ".svc.cluster.local"))
                )
        secure = parsed.scheme == "https" or (
            parsed.scheme == "http" and trusted_internal_http
        )
        if (
            not secure
            or not parsed.netloc
            or not host
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            return None
        _ = parsed.port  # Validate malformed ports before returning the URL.
    except ValueError:
        return None
    return value.rstrip("/")


def _endpoint(
    provider: params.SearchProvider, settings: dict[str, Any] | None = None
) -> str | None:
    if provider.provider_id == _CUSTOM_MCP_PROVIDER_ID:
        if settings is None:
            settings = (
                domains.settings.credentials.service.get_store().read_settings() or {}
            )
        record = _provider_record(settings, provider.provider_id)
        saved_endpoint = record.get("endpoint") if isinstance(record, dict) else None
        if isinstance(saved_endpoint, str) and saved_endpoint.strip():
            return _validate_endpoint(saved_endpoint)
        return _validate_endpoint(os.environ.get("COELHO_SEARCH_MCP_URL"))
    return provider.endpoint


def _safe_endpoint(value: str | None) -> str | None:
    if value is None:
        return None
    parsed = urlsplit(value)
    if not parsed.scheme or not parsed.netloc:
        return "Configured endpoint"
    # Never return query parameters or embedded credentials from a
    # deployment-configured endpoint to the browser.
    hostname = parsed.hostname or ""
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    host = f"{hostname}:{parsed.port}" if parsed.port is not None else hostname
    return urlunsplit((parsed.scheme, host, parsed.path, "", ""))


def endpoint_fingerprint(
    provider_id: str, settings: dict[str, Any] | None = None
) -> str | None:
    provider_id = _canonical_provider_id(provider_id) or provider_id
    endpoint = _endpoint(_provider(provider_id), settings)
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest() if endpoint else None


def credential_fingerprint(provider_id: str) -> str | None:
    provider_id = _canonical_provider_id(provider_id) or provider_id
    definition = _provider(provider_id)
    credential = domains.settings.credentials.service.resolve_key(definition.key_env)
    if not credential:
        return None
    fingerprint_provider_id = (
        _LEGACY_CUSTOM_MCP_PROVIDER_ID
        if provider_id == _CUSTOM_MCP_PROVIDER_ID
        else provider_id
    )
    return hashlib.sha256(
        f"{fingerprint_provider_id}\0{credential}".encode()
    ).hexdigest()


def resolve_default_mcp_connection() -> (
    domains.settings.mcp.entities.MCPConnection | None
):
    """Return a tested, selected MCP connection for internal search callers only."""
    store = domains.settings.credentials.service.get_store()
    settings = store.read_settings() or {}
    provider_id = _canonical_provider_id(_records(settings).get("default_provider"))
    if not isinstance(provider_id, str) or provider_id not in _MCP_PROVIDER_IDS:
        return None
    definition = _provider(provider_id)
    endpoint = _endpoint(definition, settings)
    credential = domains.settings.credentials.service.resolve_key(definition.key_env)
    record = _provider_record(settings, provider_id)
    if not isinstance(record, dict) or endpoint is None:
        return None
    if (
        not record.get("last_test_ok")
        or not _provider_check_is_current(provider_id, record)
        or record.get("endpoint_fingerprint")
        != endpoint_fingerprint(provider_id, settings)
        or record.get("credential_fingerprint") != credential_fingerprint(provider_id)
        or (definition.key_required and not credential)
    ):
        return None
    headers = {"Authorization": f"Bearer {credential}"} if credential else {}
    return domains.settings.mcp.entities.MCPConnection(
        provider_id=_mcp_transport_provider_id(definition.provider_id),
        endpoint=endpoint,
        headers=headers,
    )


async def resolve_default_mcp_connection_async() -> (
    domains.settings.mcp.entities.MCPConnection | None
):
    """Resolve the selected MCP connection, upgrading only stale schema checks.

    Schema-aware checks were introduced after earlier connection records had
    already been saved. When the selected provider's endpoint and credentials
    are unchanged, recheck its tools once and persist the result instead of
    silently disabling WebSearch until the user visits Settings.
    """
    connection = resolve_default_mcp_connection()
    if connection is not None:
        return connection

    store = domains.settings.credentials.service.get_store()
    settings = store.read_settings() or {}
    provider_id = _canonical_provider_id(_records(settings).get("default_provider"))
    if not isinstance(provider_id, str) or provider_id not in _MCP_PROVIDER_IDS:
        return None

    definition = _provider(provider_id)
    record = _provider_record(settings, provider_id)
    if not isinstance(record, dict) or not record.get("last_test_ok"):
        return None

    fingerprint = endpoint_fingerprint(provider_id, settings)
    credential_hash = credential_fingerprint(provider_id)
    if (
        _provider_check_is_current(provider_id, record)
        or fingerprint is None
        or record.get("endpoint_fingerprint") != fingerprint
        or record.get("credential_fingerprint") != credential_hash
        or (definition.key_required and credential_hash is None)
    ):
        return None

    result = await test_provider(provider_id)

    # Do not let a delayed connection check overwrite a newer user selection
    # or provider configuration saved while the remote check was in flight.
    latest_settings = store.read_settings() or {}
    latest_record = _provider_record(latest_settings, provider_id)
    if (
        _canonical_provider_id(_records(latest_settings).get("default_provider"))
        != provider_id
        or endpoint_fingerprint(provider_id, latest_settings) != fingerprint
        or credential_fingerprint(provider_id) != credential_hash
        or not isinstance(latest_record, dict)
        or latest_record.get("endpoint_fingerprint") != fingerprint
        or latest_record.get("credential_fingerprint") != credential_hash
        or not latest_record.get("last_test_ok")
    ):
        return None

    await asyncio.to_thread(
        record_test,
        provider_id,
        result,
        fingerprint,
        credential_hash,
    )
    return resolve_default_mcp_connection()


def _records(settings: dict[str, Any]) -> dict[str, Any]:
    value = settings.get("search_mcp")
    return value if isinstance(value, dict) else {}


def _provider_records(settings: dict[str, Any]) -> dict[str, Any]:
    value = _records(settings).get("providers")
    return value if isinstance(value, dict) else {}


def _provider_record(settings: dict[str, Any], provider_id: str) -> dict[str, Any]:
    records = _provider_records(settings)
    canonical_provider_id = _canonical_provider_id(provider_id) or provider_id
    record = records.get(canonical_provider_id)
    if isinstance(record, dict):
        return record
    if canonical_provider_id == _CUSTOM_MCP_PROVIDER_ID:
        legacy_record = records.get(_LEGACY_CUSTOM_MCP_PROVIDER_ID)
        return legacy_record if isinstance(legacy_record, dict) else {}
    return {}


def _provider_check_is_current(provider_id: str, record: dict[str, Any]) -> bool:
    """Invalidate old MCP checks that verified names but not input schemas."""
    provider_id = _canonical_provider_id(provider_id) or provider_id
    return (
        provider_id not in _MCP_PROVIDER_IDS
        or record.get("mcp_schema_check_version") == params.MCP_SCHEMA_CHECK_VERSION
    )


def read_settings_view() -> dict[str, Any]:
    store = domains.settings.credentials.service.get_store()
    settings = store.read_settings() or {}
    providers = []
    for definition in params.PROVIDERS:
        record = _provider_record(settings, definition.provider_id)
        status = store.key_status(definition.key_env)
        endpoint = _endpoint(definition, settings)
        tools = record.get("tools") if isinstance(record.get("tools"), list) else []
        expected_fingerprint = endpoint_fingerprint(definition.provider_id, settings)
        expected_credential_fingerprint = credential_fingerprint(definition.provider_id)
        checked_at = record.get("last_checked_at")
        if type(checked_at) not in {int, float}:
            checked_at = None
        last_error = record.get("last_test_error")
        if (
            not isinstance(last_error, str)
            and record.get("last_test_ok")
            and not _provider_check_is_current(definition.provider_id, record)
        ):
            last_error = (
                "Retest this MCP connection to validate its search tool schema."
            )
        providers.append(
            {
                "provider_id": definition.provider_id,
                "name": definition.name,
                "endpoint": _safe_endpoint(endpoint),
                "account_url": definition.account_url,
                "available": endpoint is not None,
                "key_required": definition.key_required,
                "has_key": status.has_key,
                "key_source": status.source,
                "key_last4": status.last4,
                "connected": (
                    bool(record.get("last_test_ok"))
                    and _provider_check_is_current(definition.provider_id, record)
                    and endpoint is not None
                    and record.get("endpoint_fingerprint") == expected_fingerprint
                    and record.get("credential_fingerprint")
                    == expected_credential_fingerprint
                    and (not definition.key_required or status.has_key)
                ),
                "last_checked_at": checked_at,
                "tools": [tool for tool in tools if isinstance(tool, str)][
                    : params.MAX_DISCOVERED_TOOLS
                ],
                "last_test_error": last_error[:200]
                if isinstance(last_error, str)
                else None,
            }
        )
    default_provider = _canonical_provider_id(_records(settings).get("default_provider"))
    connected_ids = {
        provider["provider_id"] for provider in providers if provider["connected"]
    }
    if default_provider not in connected_ids:
        default_provider = None
    return {"default_provider": default_provider, "providers": providers}


def save_provider_connection(
    provider_id: str,
    api_key: str | None,
    endpoint: str | None = None,
) -> dict[str, Any]:
    provider_id = _canonical_provider_id(provider_id) or provider_id
    definition = _provider(provider_id)

    store = domains.settings.credentials.service.get_store()
    settings = store.read_settings() or {}
    search_settings = _records(settings)
    provider_records = _provider_records(settings)
    provider_record = dict(_provider_record(settings, provider_id))

    if endpoint is not None:
        if provider_id != _CUSTOM_MCP_PROVIDER_ID:
            raise ValueError("only a custom MCP connection can set an endpoint")
        endpoint = endpoint.strip()
        if endpoint:
            validated_endpoint = _validate_endpoint(endpoint)
            if validated_endpoint is None:
                raise ValueError(
                    "enter a valid HTTPS endpoint; HTTP is allowed only for local "
                    "or cluster services"
                )
            provider_record["endpoint"] = validated_endpoint
        else:
            provider_record.pop("endpoint", None)

    if api_key is not None:
        if api_key.strip():
            store.set_key(definition.key_env, api_key.strip())
        else:
            store.delete_key(definition.key_env)
    provider_records[provider_id] = {
        **provider_record,
        "last_test_ok": False,
        "last_checked_at": None,
        "tools": [],
        "last_test_error": None,
    }
    search_settings["providers"] = provider_records
    search_settings.setdefault("default_provider", None)
    settings["search_mcp"] = search_settings
    store.write_settings(settings)
    return read_settings_view()


def set_default_provider(provider_id: str | None) -> dict[str, Any]:
    if provider_id is not None:
        provider_id = _canonical_provider_id(provider_id) or provider_id
        _provider(provider_id)
    store = domains.settings.credentials.service.get_store()
    settings = store.read_settings() or {}
    search_settings = _records(settings)
    if provider_id is not None:
        record = _provider_record(settings, provider_id)
        if (
            not isinstance(record, dict)
            or not record.get("last_test_ok")
            or not _provider_check_is_current(provider_id, record)
            or _endpoint(_provider(provider_id), settings) is None
            or record.get("endpoint_fingerprint")
            != endpoint_fingerprint(provider_id, settings)
            or record.get("credential_fingerprint")
            != credential_fingerprint(provider_id)
        ):
            raise ValueError(
                "test this available search connection successfully before selecting it"
            )
    search_settings["default_provider"] = provider_id
    settings["search_mcp"] = search_settings
    store.write_settings(settings)
    return read_settings_view()


def record_test(
    provider_id: str,
    result: dict[str, Any],
    fingerprint: str | None,
    credential_hash: str | None,
) -> None:
    provider_id = _canonical_provider_id(provider_id) or provider_id
    store = domains.settings.credentials.service.get_store()
    settings = store.read_settings() or {}
    search_settings = _records(settings)
    provider_records = _provider_records(settings)
    prior = _provider_record(settings, provider_id)
    provider_record = {
        **(prior if isinstance(prior, dict) else {}),
        "last_test_ok": bool(result.get("ok")),
        "last_checked_at": time.time(),
        "endpoint_fingerprint": fingerprint,
        "credential_fingerprint": credential_hash,
        "tools": result.get("tools", []),
        "last_test_error": result.get("error"),
    }
    if provider_id in _MCP_PROVIDER_IDS:
        provider_record["mcp_schema_check_version"] = params.MCP_SCHEMA_CHECK_VERSION
    provider_records[provider_id] = provider_record
    search_settings["providers"] = provider_records
    search_settings.setdefault("default_provider", None)
    settings["search_mcp"] = search_settings
    store.write_settings(settings)


async def test_provider(provider_id: str) -> dict[str, Any]:
    provider_id = _canonical_provider_id(provider_id) or provider_id
    definition = _provider(provider_id)
    endpoint = _endpoint(definition)
    started_at = time.monotonic()
    if endpoint is None:
        return {
            "ok": False,
            "provider_id": provider_id,
            "latency_ms": 0,
            "tools": [],
            "error": "Set an endpoint before testing this connection.",
        }

    api_key = domains.settings.credentials.service.resolve_key(definition.key_env)
    if definition.key_required and not api_key:
        return {
            "ok": False,
            "provider_id": provider_id,
            "latency_ms": 0,
            "tools": [],
            "error": "Save an API key before testing this service.",
        }

    if provider_id in params.MCP_PROVIDER_IDS:
        return await _test_mcp_provider(
            provider_id,
            endpoint,
            api_key,
            started_at,
        )

    try:
        request = _provider_probe(provider_id, endpoint, api_key)
        async with httpx.AsyncClient(timeout=params.SEARCH_REQUEST_TIMEOUT_S) as client:
            response = await client.request(**request)
        ok, error = _provider_probe_result(provider_id, response)
        return {
            "ok": ok,
            "provider_id": provider_id,
            "latency_ms": int((time.monotonic() - started_at) * 1000),
            "tools": [],
            "error": error,
        }
    except Exception as error:  # noqa: BLE001 — report only the failure class; never expose request headers.
        return {
            "ok": False,
            "provider_id": provider_id,
            "latency_ms": int((time.monotonic() - started_at) * 1000),
            "tools": [],
            "error": f"Connection failed ({type(error).__name__}).",
        }


async def _test_mcp_provider(
    provider_id: str,
    endpoint: str,
    api_key: str,
    started_at: float,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        connection = domains.settings.mcp.entities.MCPConnection(
            provider_id=_mcp_transport_provider_id(provider_id),
            endpoint=endpoint,
            headers=headers,
        )
        discovered = await domains.settings.mcp.service.list_tools(
            connection,
            timeout_s=domains.settings.mcp.params.CLIENT_TIMEOUT_S,
        )
        tool_names = sorted(
            {tool.name for tool in discovered if isinstance(tool.name, str)}
        )
        definition = _provider(provider_id)
        search_tools = [
            tool
            for tool in discovered
            if isinstance(getattr(tool, "name", None), str)
            and (
                "search" in tool.name.casefold()
                if provider_id == _CUSTOM_MCP_PROVIDER_ID
                else tool.name in definition.required_search_tools
            )
        ]
        search_tools.sort(
            key=lambda tool: (
                not tool.name.casefold().endswith("web_search"),
                tool.name.casefold(),
            )
        )
        if not tool_names or not search_tools:
            return {
                "ok": False,
                "provider_id": provider_id,
                "latency_ms": int((time.monotonic() - started_at) * 1000),
                "tools": tool_names[: params.MAX_DISCOVERED_TOOLS],
                "error": "The connection responded, but no supported search tool was found.",
            }
        selected_tool = next(
            (
                tool
                for tool in search_tools
                if domains.settings.search.domain.search_arguments(
                    tool,
                    "COELHO Nexus connection check",
                    "settings-test",
                )
                is not None
            ),
            None,
        )
        if selected_tool is None:
            return {
                "ok": False,
                "provider_id": provider_id,
                "latency_ms": int((time.monotonic() - started_at) * 1000),
                "tools": tool_names[: params.MAX_DISCOVERED_TOOLS],
                "error": "The search tool is available, but its input schema is not supported.",
            }
        return {
            "ok": True,
            "provider_id": provider_id,
            "latency_ms": int((time.monotonic() - started_at) * 1000),
            "tools": tool_names[: params.MAX_DISCOVERED_TOOLS],
            "error": None,
        }
    except Exception as error:  # noqa: BLE001 — report only the failure class; never expose request headers.
        return {
            "ok": False,
            "provider_id": provider_id,
            "latency_ms": int((time.monotonic() - started_at) * 1000),
            "tools": [],
            "error": f"Connection failed ({type(error).__name__}).",
        }


def _provider_probe(provider_id: str, endpoint: str, api_key: str) -> dict[str, Any]:
    headers: dict[str, str] = {"Accept": "application/json"}
    request: dict[str, Any] = {"method": "GET", "url": endpoint, "headers": headers}

    if provider_id == "linkup":
        request["url"] = "https://api.linkup.so/v1/credits/balance"
        headers["Authorization"] = f"Bearer {api_key}"
    elif provider_id == "you":
        if api_key:
            request["url"] = "https://api.you.com/v1/billing/account_balance"
            headers["X-API-Key"] = api_key
        else:
            request.update(
                {
                    "method": "POST",
                    "json": {"query": "COELHO Nexus connection check", "count": 1},
                }
            )
            headers["Content-Type"] = "application/json"
    elif provider_id == "exa":
        request.update(
            {
                "method": "POST",
                "json": {
                    "query": "COELHO Nexus connection check",
                    "type": "auto",
                    "numResults": 1,
                },
            }
        )
        headers["Authorization"] = f"Bearer {api_key}"
        headers["Content-Type"] = "application/json"
    elif provider_id == "geekflare":
        request.update(
            {
                "method": "POST",
                "json": {
                    "query": "COELHO Nexus connection check",
                    "limit": 1,
                    "source": "web",
                    "format": "json",
                },
            }
        )
        headers["x-api-key"] = api_key
        headers["Content-Type"] = "application/json"
    elif provider_id == "tavily":
        if api_key:
            request["url"] = "https://api.tavily.com/usage"
            headers["Authorization"] = f"Bearer {api_key}"
        else:
            request.update(
                {
                    "method": "POST",
                    "json": {
                        "query": "COELHO Nexus connection check",
                        "search_depth": "basic",
                        "max_results": 1,
                        "include_answer": False,
                    },
                }
            )
            headers["X-Tavily-Access-Mode"] = "keyless"
            headers["Content-Type"] = "application/json"
    elif provider_id == "tinyfish":
        request.update(
            {
                "params": {"query": "COELHO Nexus connection check", "results": 1},
            }
        )
        headers["X-API-Key"] = api_key
    elif provider_id == "firecrawl":
        request["url"] = "https://api.firecrawl.dev/v1/team/credit-usage"
        headers["Authorization"] = f"Bearer {api_key}"
    elif provider_id == "serper":
        request["url"] = "https://google.serper.dev/account"
        headers["X-API-KEY"] = api_key
    elif provider_id == "jina":
        request["url"] = "https://embeddings-dashboard-api.jina.ai/api/v1/api_key/user"
        request["params"] = {"api_key": api_key}
    elif provider_id == "serpapi":
        request["url"] = "https://serpapi.com/account.json"
        request["params"] = {"api_key": api_key}
    else:
        raise ValueError("unsupported search connection")

    return request


def _provider_probe_result(
    provider_id: str, response: httpx.Response
) -> tuple[bool, str | None]:
    if not response.is_success:
        return False, f"Connection failed (HTTP {response.status_code})."
    try:
        payload = response.json()
    except ValueError:
        return False, "The service returned an unreadable response."
    if not isinstance(payload, dict):
        return False, "The service returned an unreadable response."
    if payload.get("error"):
        return False, "The service rejected the connection check."
    if (
        provider_id == "geekflare"
        and str(payload.get("apiStatus", "")).casefold() != "success"
    ):
        return False, "The service rejected the connection check."
    if provider_id == "firecrawl" and payload.get("success") is False:
        return False, "The service rejected the connection check."
    return True, None
