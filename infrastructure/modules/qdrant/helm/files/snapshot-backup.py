#!/usr/bin/env python3
"""Create collection snapshots in Qdrant's configured RustFS bucket."""

import json
import os
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


BASE_URL = os.environ["QDRANT_URL"].rstrip("/")
API_KEY = os.environ["QDRANT_API_KEY"]
RETENTION_COUNT = int(os.environ["QDRANT_SNAPSHOT_RETENTION_COUNT"])
HEADERS = {"api-key": API_KEY, "accept": "application/json"}


def request(path: str, method: str = "GET") -> dict:
    request_object = Request(
        f"{BASE_URL}{path}",
        headers=HEADERS,
        method=method,
    )
    try:
        with urlopen(request_object, timeout=600) as response:
            payload = response.read()
    except (HTTPError, URLError, TimeoutError) as error:
        detail = getattr(error, "read", lambda: b"")().decode("utf-8", "replace")
        raise RuntimeError(f"Qdrant request {method} {path} failed: {error} {detail}") from error

    return json.loads(payload) if payload else {}


def snapshot_sort_key(snapshot: dict) -> tuple[int, object]:
    created = snapshot.get("creation_time")
    if isinstance(created, (int, float)):
        return (1, float(created))
    if isinstance(created, str):
        try:
            parsed = datetime.fromisoformat(created.replace("Z", "+00:00"))
            return (1, parsed.timestamp())
        except ValueError:
            pass
    return (0, str(snapshot.get("name", "")))


def main() -> None:
    result = request("/collections").get("result", {})
    collections = [item["name"] for item in result.get("collections", [])]
    if not collections:
        print("No Qdrant collections exist; snapshot run is complete.")
        return

    for collection in collections:
        encoded_collection = quote(collection, safe="")
        created = request(
            f"/collections/{encoded_collection}/snapshots?wait=true",
            method="POST",
        ).get("result", {})
        snapshot_name = created.get("name")
        if not snapshot_name:
            raise RuntimeError(f"Qdrant returned no snapshot name for collection {collection!r}.")
        print(f"Created Qdrant snapshot for {collection!r}: {snapshot_name}")

        snapshot_result = request(f"/collections/{encoded_collection}/snapshots").get("result", [])
        snapshots = sorted(snapshot_result, key=snapshot_sort_key, reverse=True)
        for expired in snapshots[RETENTION_COUNT:]:
            name = expired.get("name")
            if not name:
                continue
            request(
                f"/collections/{encoded_collection}/snapshots/{quote(name, safe='')}",
                method="DELETE",
            )
            print(f"Deleted expired Qdrant snapshot for {collection!r}: {name}")

    print("Qdrant snapshot cycle completed.")


if __name__ == "__main__":
    main()
