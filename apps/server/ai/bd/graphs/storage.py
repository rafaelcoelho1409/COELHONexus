"""Storage port injected into Book Distiller graph runs."""

from __future__ import annotations

from typing import Protocol


class ObjectStorage(Protocol):
    async def exists(self, key: str) -> bool: ...

    async def read_text(self, key: str, encoding: str = "utf-8") -> str: ...

    async def read_bytes(self, key: str) -> bytes: ...

    async def write(
        self,
        key: str,
        content: str | bytes,
        content_type: str = "text/markdown",
    ) -> int: ...

    async def delete(self, key: str) -> None: ...

    async def list(self, prefix: str) -> list[str]: ...
