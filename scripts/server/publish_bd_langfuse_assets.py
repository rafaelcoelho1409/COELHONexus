"""Publish checked-in BD prompts and Agent Skills to Langfuse.

Run with the `apps/server` Python environment after exporting LANGFUSE_HOST,
LANGFUSE_PUBLIC_KEY, and LANGFUSE_SECRET_KEY. The default label is `staging`;
use `--label production` only when promoting a reviewed asset set.
"""

from __future__ import annotations

import argparse
import importlib
import logging
import sys
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = REPO_ROOT / "apps" / "server"
sys.path.insert(0, str(SERVER_ROOT))

prompt_service = importlib.import_module("ai.bd.prompts.service")
skill_keys = importlib.import_module("ai.bd.skills.keys")
infra = importlib.import_module("infra")

SKILLS_ROOT = SERVER_ROOT / "ai" / "bd" / "skills"
logger = logging.getLogger(__name__)


def skill_name(agent_name: str) -> str:
    folder = skill_keys.AGENT_SKILL_FOLDERS[agent_name]
    return "bd-" + folder.replace("/", "-")


def _description(skill_path: Path) -> str:
    for line in skill_path.read_text(encoding="utf-8").splitlines():
        heading = line.strip().lstrip("#").strip()
        if heading:
            return heading[:1024]
    return f"COELHO Nexus BD skill for {skill_path.parent.name}"[:1024]


def _skill_file_inputs(agent_name: str):
    from langfuse.api.skills import SkillVersionFileInput

    role_root = SKILLS_ROOT / skill_keys.AGENT_SKILL_FOLDERS[agent_name]
    skill_path = next(iter(sorted(role_root.rglob("SKILL.md"))), None)
    if skill_path is None:
        raise FileNotFoundError(f"No SKILL.md found for {agent_name}: {role_root}")

    files = []
    skill_root = skill_path.parent
    name = skill_name(agent_name)
    description = _description(skill_path)
    for path in sorted(role_root.rglob("*.md")):
        relative = path.relative_to(role_root)
        if (
            skill_root != role_root
            and relative.parts[: len(skill_root.relative_to(role_root).parts)]
            == skill_root.relative_to(role_root).parts
        ):
            relative = Path(
                *relative.parts[len(skill_root.relative_to(role_root).parts) :]
            )
        relative_posix = PurePosixPath(relative.as_posix())
        if relative_posix.is_absolute() or any(
            part in {"", ".", ".."} for part in relative_posix.parts
        ):
            raise ValueError(f"Invalid skill file path: {relative_posix}")
        content = path.read_text(encoding="utf-8")
        if path == skill_path and not content.lstrip().startswith("---\n"):
            content = f"---\nname: {name}\ndescription: {description}\n---\n\n{content.lstrip()}"
        files.append(
            SkillVersionFileInput(path=relative_posix.as_posix(), content=content)
        )
    if not any(item.path == "SKILL.md" for item in files):
        raise ValueError(f"Skill package for {agent_name} must publish a root SKILL.md")
    return files


def _skill_matches_label(client, name: str, label: str, files) -> bool:
    try:
        current = client.api.skills.get(name, label=label, include_content=True)
    except Exception as error:  # noqa: BLE001 — a missing remote skill is a first publish.
        logger.debug(
            "[langfuse] skill %s label %s is not published: %s",
            name,
            label,
            error,
        )
        return False
    current_files = {
        item.path: item.content
        for item in (getattr(current, "files", ()) or ())
        if isinstance(getattr(item, "path", None), str)
        and isinstance(getattr(item, "content", None), str)
    }
    expected_files = {item.path: item.content for item in files}
    return current_files == expected_files


def publish_prompts(client, label: str, *, dry_run: bool) -> dict[str, str]:
    results: dict[str, str] = {}
    for name, text in prompt_service.local_prompt_catalog().items():
        if dry_run:
            results[name] = "dry-run"
            continue
        try:
            current = client.get_prompt(name, label=label)
            if getattr(current, "prompt", None) == text:
                results[name] = "unchanged"
                continue
        except Exception as error:  # noqa: BLE001 — create the prompt when no labeled version exists.
            logger.debug(
                "[langfuse] prompt %s label %s is not published: %s",
                name,
                label,
                error,
            )
        prompt = client.create_prompt(
            name=name,
            prompt=text,
            type="text",
            labels=[label],
            commit_message="Sync from the COELHO Nexus checked-in BD prompt",
        )
        results[name] = f"published v{getattr(prompt, 'version', '?')}"
    return results


def publish_skills(client, label: str, *, dry_run: bool) -> dict[str, str]:
    results: dict[str, str] = {}
    for agent_name in sorted(skill_keys.AGENT_SKILL_FOLDERS):
        name = skill_name(agent_name)
        files = _skill_file_inputs(agent_name)
        if dry_run:
            results[name] = f"dry-run ({len(files)} files)"
            continue
        if _skill_matches_label(client, name, label, files):
            results[name] = "unchanged"
            continue
        version = client.api.skills.create_version(
            files=files,
            commit_message="Sync from the COELHO Nexus checked-in BD skill",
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
            parser.error(
                "Langfuse is unavailable; set host and project credentials first"
            )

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
