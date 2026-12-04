"""Valkey domain — pure connection-string builder (no I/O, deterministic)."""
from __future__ import annotations

from urllib.parse import quote, urlsplit


def build_url(
    host: str,
    port: str | int,
    username: str = "",
    password: str = "",
    *,
    tls: bool = True,
    database: str | int = 0,
) -> str:
    """Build a redis-py/Kombu URL for Valkey, including TLS and ACL auth."""
    host = (host or "").strip()
    if not host:
        raise ValueError("Valkey host is empty")
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    username = (username or "").strip()
    password = (password or "").strip()
    auth = ""
    if username:
        auth = quote(username, safe = "")
        if password:
            auth += f":{quote(password, safe = '')}"
        auth += "@"
    elif password:
        auth = f":{quote(password, safe = '')}@"
    scheme = "rediss" if tls else "redis"
    return f"{scheme}://{auth}{host}:{port}/{database}"


def validate_url(url: str) -> str:
    """Accept the redis-py/Kombu URL schemes required by Valkey; never expose secrets in errors."""
    parsed = urlsplit(url)
    if parsed.scheme not in {"redis", "rediss"} or not parsed.hostname:
        raise ValueError("VALKEY_URL must use redis:// or rediss:// and include a host")
    return url
