"""ycs/agents params — streaming/timeout/deadline tunables (no behavior)."""

from __future__ import annotations


# Min gap between incremental Postgres writes; smaller = more live, larger = fewer PG round-trips.
STREAM_PERSIST_INTERVAL_S = 2.5

# Keep the original graph stream alive during slow first-node/model calls. A
# second `ainvoke()` would rerun the full graph and duplicate provider load.

# 15 min ≈ 3× the slowest DEEP sub-agent (recursion_limit=12, cap=3).
LANGGRAPH_WATCHDOG_S = 15 * 60.0

# Global per-request deadlines by requested mode (2026-09-15): bounds
# the total grind during provider outages. Auto gets the roomy default
# since it may classify deep;
# forced modes get exact budgets. On expiry the request serves ONE
# bounded `fallback_answer` pass (general knowledge + whatever was
# asked) instead of spinning until the client gives up.
ASK_DEADLINE_S = {
    "fast": 300.0,
    "standard": 600.0,
    "deep": 1500.0,
}
ASK_DEADLINE_DEFAULT_S = 900.0

# Hung PG connection blocks the heartbeat.
PERSIST_TIMEOUT_S = 3.0

# Distributed Ask cancellation flag bounds.
CANCEL_FLAG_TTL_S = 1_800
ACTIVE_TURN_LOCK_TTL_S = 1_800
CANCEL_VALKEY_TIMEOUT_S = 1.0
