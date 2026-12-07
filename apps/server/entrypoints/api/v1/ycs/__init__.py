"""YCS API router, grouped by public capability."""
from fastapi import APIRouter

from . import ask, ingestion, query, source

router = APIRouter()
router.include_router(source.router, prefix = "/source", tags = ["YCS Source"])
router.include_router(ingestion.router, prefix = "/ingestion", tags = ["YCS Ingestion"])
router.include_router(ask.router, prefix = "/ask", tags = ["YCS Ask"])
router.include_router(query.router, prefix = "/query", tags = ["YCS Query"])
