"""Publish checked-in YCS prompts and skills to Langfuse.

Run with the `apps/server` Python environment after exporting LANGFUSE_HOST,
LANGFUSE_PUBLIC_KEY, and LANGFUSE_SECRET_KEY. The default label is `staging`;
use `--label production` only after reviewing the published assets.
"""

from __future__ import annotations

import argparse
import importlib
import logging
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = REPO_ROOT / "apps" / "server"
sys.path.insert(0, str(SERVER_ROOT))

prompt_service = importlib.import_module("ai.ycs.prompts.service")
infra = importlib.import_module("infra")

RAG_PROMPTS = {
    "ycs.rag.classify": (
        "domains.ycs.ask.rag.adaptive.nodes.classify.prompts",
        "CLASSIFY_PROMPT",
    ),
    "ycs.rag.contextualize": (
        "domains.ycs.ask.rag.adaptive.nodes.contextualize.prompts",
        "CONTEXTUALIZE_PROMPT",
    ),
    "ycs.rag.critic": (
        "domains.ycs.ask.rag.adaptive.nodes.critic.prompts",
        "CRITIC_PROMPT",
    ),
    "ycs.rag.direct_answer": (
        "domains.ycs.ask.rag.adaptive.nodes.direct_answer.prompts",
        "DIRECT_ANSWER_PROMPT",
    ),
    "ycs.rag.plan": (
        "domains.ycs.ask.rag.adaptive.nodes.plan.prompts",
        "PLAN_FALLBACK_PROMPT",
    ),
    "ycs.rag.subagent": (
        "domains.ycs.ask.rag.adaptive.nodes.subagent.prompts",
        "REPHRASE_PROMPT",
    ),
    "ycs.rag.synthesize": (
        "domains.ycs.ask.rag.adaptive.nodes.synthesize.prompts",
        "SYNTHESIZE_PROMPT",
    ),
    "ycs.rag.corroborate": (
        "domains.ycs.ask.rag.standard.nodes.corroborate.prompts",
        "CORROBORATION_PROMPT",
    ),
    "ycs.rag.fallback_answer": (
        "domains.ycs.ask.rag.standard.nodes.fallback_answer.prompts",
        "FALLBACK_PROMPT",
    ),
    "ycs.rag.external_search": (
        "domains.ycs.ask.rag.standard.nodes.fallback_answer.prompts",
        "EXTERNAL_SEARCH_PROMPT",
    ),
    "ycs.rag.generate": (
        "domains.ycs.ask.rag.standard.nodes.generate.prompts",
        "GENERATE_PROMPT",
    ),
    "ycs.rag.hallucination": (
        "domains.ycs.ask.rag.standard.nodes.hallucination.prompts",
        "HALLUCINATION_PROMPT",
    ),
    "ycs.rag.rewrite": (
        "domains.ycs.ask.rag.standard.nodes.rewrite.prompts",
        "REWRITE_PROMPT",
    ),
}
SKILL_PATHS = {
    "ycs-query-safety": SERVER_ROOT / "ai" / "ycs" / "skills" / "query_safety" / "SKILL.md",
    "ycs-ask-planner": SERVER_ROOT / "ai" / "ycs" / "skills" / "ask" / "planner" / "SKILL.md",
    "ycs-ask-answerer": SERVER_ROOT / "ai" / "ycs" / "skills" / "ask" / "answerer" / "SKILL.md",
    "ycs-ask-grader": SERVER_ROOT / "ai" / "ycs" / "skills" / "ask" / "grader" / "SKILL.md",
    "ycs-ask-critic": SERVER_ROOT / "ai" / "ycs" / "skills" / "ask" / "critic" / "SKILL.md",
}
logger = logging.getLogger(__name__)


def local_prompt_catalog() -> dict[str, str]:
    """Combine file-backed YCS prompts with Ask RAG's checked-in templates."""
    from langchain_core.prompts import SystemMessagePromptTemplate

    catalog = prompt_service.local_prompt_catalog()
    for name, (module_name, constant_name) in RAG_PROMPTS.items():
        module = importlib.import_module(module_name)
        template = getattr(module, constant_name)
        system_message = next(
            (
                message
                for message in template.messages
                if isinstance(message, SystemMessagePromptTemplate)
            ),
            None,
        )
        system_text = getattr(getattr(system_message, "prompt", None), "template", None)
        if not isinstance(system_text, str) or not system_text.strip():
            raise ValueError(f"YCS prompt {name!r} has no static system message")
        catalog[name] = system_text.strip()
    return catalog


def skill_files(name: str):
    from langfuse.api.skills import SkillVersionFileInput

    path = SKILL_PATHS[name]
    if not path.is_file():
        raise FileNotFoundError(f"YCS skill file not found: {path}")
    return [SkillVersionFileInput(path="SKILL.md", content=path.read_text(encoding="utf-8"))]


def publish_prompts(client, label: str, *, dry_run: bool) -> dict[str, str]:
    results: dict[str, str] = {}
    for name, text in local_prompt_catalog().items():
        if dry_run:
            results[name] = "dry-run"
            continue
        try:
            current = client.get_prompt(name, label=label)
            if getattr(current, "prompt", None) == text:
                results[name] = "unchanged"
                continue
        except Exception as error:  # noqa: BLE001 — create a first labeled version.
            logger.debug("[langfuse] YCS prompt %s/%s is not published: %s", name, label, error)
        prompt = client.create_prompt(
            name=name,
            prompt=text,
            type="text",
            labels=[label],
            commit_message="Sync from checked-in COELHO Nexus YCS prompts",
        )
        results[name] = f"published v{getattr(prompt, 'version', '?')}"
    return results


def _skill_matches_label(client, name: str, label: str, files) -> bool:
    try:
        current = client.api.skills.get(name, label=label, include_content=True)
    except Exception as error:  # noqa: BLE001 — first publish has no labeled version.
        logger.debug("[langfuse] YCS skill %s/%s is not published: %s", name, label, error)
        return False
    current_files = {
        item.path: item.content
        for item in (getattr(current, "files", ()) or ())
        if isinstance(getattr(item, "path", None), str)
        and isinstance(getattr(item, "content", None), str)
    }
    return current_files == {item.path: item.content for item in files}


def publish_skills(client, label: str, *, dry_run: bool) -> dict[str, str]:
    results: dict[str, str] = {}
    for name in sorted(SKILL_PATHS):
        files = skill_files(name)
        if dry_run:
            results[name] = f"dry-run ({len(files)} files)"
            continue
        if _skill_matches_label(client, name, label, files):
            results[name] = "unchanged"
            continue
        version = client.api.skills.create_version(
            files=files,
            commit_message="Sync from checked-in COELHO Nexus YCS skill",
        )
        client.api.skills.set_labels(version.name, version.version, labels=[label])
        results[name] = f"published v{version.version}"
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", choices=("all", "prompts", "skills"), default="all")
    parser.add_argument("--label", choices=("staging", "production"), default="staging")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    client = None
    if not args.dry_run:
        client = infra.langfuse.service.get_client()
        if client is None:
            parser.error("Langfuse is unavailable; configure host and project credentials first")

    results: dict[str, str] = {}
    if args.assets in {"all", "prompts"}:
        results.update(publish_prompts(client, args.label, dry_run=args.dry_run))
    if args.assets in {"all", "skills"}:
        results.update(publish_skills(client, args.label, dry_run=args.dry_run))
    for name, result in results.items():
        print(f"{result:20} {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
