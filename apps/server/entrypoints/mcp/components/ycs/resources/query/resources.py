"""Read-only YCS Query backend and schema resources."""

from __future__ import annotations
from ... import tools


class YCSQueryResources:
    def backends(self) -> tools.query.schemas.QueryBackendCatalog:
        return tools.query.service.backend_catalog()

    async def schema(self, backend: str) -> tools.query.schemas.QuerySchemaSnapshot:
        return await tools.query.service.read_schema(backend)
