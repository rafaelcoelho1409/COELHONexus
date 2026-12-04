#!/bin/sh

set -eu

: "${CLICKHOUSE_HOST:?CLICKHOUSE_HOST is required}"
: "${CLICKHOUSE_USER:?CLICKHOUSE_USER is required}"
: "${CLICKHOUSE_PASSWORD:?CLICKHOUSE_PASSWORD is required}"
CLICKHOUSE_MIGRATION_MIN_POOL_CAPACITY="${CLICKHOUSE_MIGRATION_MIN_POOL_CAPACITY:-25}"

query="
  SELECT toUInt8(
    toUInt64((SELECT value FROM system.server_settings WHERE name = 'background_pool_size'))
      * toUInt64((SELECT value FROM system.server_settings WHERE name = 'background_merges_mutations_concurrency_ratio'))
        >= ${CLICKHOUSE_MIGRATION_MIN_POOL_CAPACITY}
    AND toUInt64((SELECT value FROM system.merge_tree_settings WHERE name = 'number_of_free_entries_in_pool_to_execute_optimize_entire_partition'))
      <= toUInt64((SELECT value FROM system.server_settings WHERE name = 'background_pool_size'))
        * toUInt64((SELECT value FROM system.server_settings WHERE name = 'background_merges_mutations_concurrency_ratio'))
    AND toUInt64((SELECT value FROM system.merge_tree_settings WHERE name = 'number_of_free_entries_in_pool_to_execute_mutation'))
      <= toUInt64((SELECT value FROM system.server_settings WHERE name = 'background_pool_size'))
        * toUInt64((SELECT value FROM system.server_settings WHERE name = 'background_merges_mutations_concurrency_ratio'))
  )
"

attempt=0
while [ "$attempt" -lt 120 ]; do
  result="$(clickhouse-client \
    --host "$CLICKHOUSE_HOST" \
    --port 9000 \
    --user "$CLICKHOUSE_USER" \
    --password "$CLICKHOUSE_PASSWORD" \
    --format TabSeparatedRaw \
    --query "$query" 2>/dev/null || true)"

  if [ "$result" = "1" ]; then
    echo "ClickHouse background-pool capacity and MergeTree settings meet Langfuse migration requirements."
    exit 0
  fi

  attempt=$((attempt + 1))
  if [ $((attempt % 6)) -eq 0 ]; then
    echo "Waiting for ClickHouse to apply compatible MergeTree migration settings ($attempt/120)."
  fi
  sleep 10
done

echo "ClickHouse did not expose enough background-pool capacity and compatible MergeTree settings after 20 minutes." >&2
exit 1
