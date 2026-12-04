"""Valkey connection env + client timeouts.

Set `VALKEY_URL` to the provider's `redis://` or `rediss://` URL, or set
`VALKEY_HOST` and the optional connection fields below. TLS is enabled by
default for host-based settings; set `VALKEY_TLS=false` only for a trusted
non-TLS endpoint. `service.url()` reports a clear error when neither URL nor
host is configured."""
from __future__ import annotations

import os


URL      = os.environ.get("VALKEY_URL", "").strip()
HOST     = os.environ.get("VALKEY_HOST", "").strip()
PORT     = os.environ.get("VALKEY_PORT", "6379").strip()
USERNAME = os.environ.get("VALKEY_USERNAME", "").strip()
PASSWORD = os.environ.get("VALKEY_PASSWORD", "").strip()
DATABASE = os.environ.get("VALKEY_DATABASE", "0").strip()
TLS      = os.environ.get("VALKEY_TLS", "true").strip().lower() not in {"0", "false", "no", "off"}
CA_CERTS = os.environ.get("VALKEY_CA_CERTS", "").strip()

CONNECT_TIMEOUT_S = 3.0
OP_TIMEOUT_S      = 5.0

# Compare-and-expire — renew a lock's lease only if it still holds OUR owner id (a lock that lapsed and was taken by another run is not
# ours to extend). Returns 1 when the lease was renewed, 0 otherwise.
EXTEND_IF_OWNER_LUA = (
    "if redis.call('GET', KEYS[1]) == ARGV[1] then "
    "return redis.call('EXPIRE', KEYS[1], ARGV[2]) end return 0"
)

# Compare-and-delete — release a lock only if it still holds OUR owner id. Stops a slow
# `finally` from clearing a lock that a racing later start has taken.
RELEASE_IF_OWNER_LUA = (
    "if redis.call('GET', KEYS[1]) == ARGV[1] then "
    "return redis.call('DEL', KEYS[1]) end return 0"
)
