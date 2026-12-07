"""YCS Ask Elasticsearch transcript retrieval prompt."""
from ... import service

from pathlib import Path


SYSTEM_PROMPT = (
    (Path(__file__).parent / "SYSTEM.md").read_text(encoding="utf-8").strip()
)


def get_system_prompt() -> str:
    return service.get_system_prompt(
        "ycs.ask.elasticsearch_retriever", SYSTEM_PROMPT
    )
