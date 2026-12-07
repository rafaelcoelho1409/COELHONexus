"""Seed missing checked-in prompts and skills into Langfuse at app startup.

Local files remain the runtime fallback. Existing Langfuse versions are left
alone so intentional UI-managed edits aren't overwritten on a server restart.
"""

from __future__ import annotations

import importlib
import json
import logging
import threading
from pathlib import Path, PurePosixPath

from . import params


logger = logging.getLogger(__name__)
SERVER_ROOT = Path(__file__).resolve().parents[2]
_sync_lock = threading.Lock()
_sync_complete = False
_pending_skill_labels: dict[tuple[str, str], int] = {}


def _skill_file_input_type():
    try:
        from langfuse.api.skills import SkillVersionFileInput
    except ImportError as error:
        raise RuntimeError(
            "Langfuse SDK does not expose its skills publishing API"
        ) from error
    return SkillVersionFileInput


def _bd_skill_name(folder: str) -> str:
    return "bd-" + folder.replace("/", "-")


def _skill_description(skill_path: Path) -> str:
    in_frontmatter = False
    for line in skill_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped == "---":
            in_frontmatter = not in_frontmatter
            continue
        if in_frontmatter or not stripped:
            continue
        heading = stripped.lstrip("#").strip()
        if heading:
            return heading[:1024]
    return f"COELHO Nexus skill for {skill_path.parent.name}"[:1024]


def _with_langfuse_metadata(content: str, *, name: str, description: str) -> str:
    content = content.lstrip()
    if not content.startswith("---\n"):
        return (
            f"---\nname: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}"
            f"\n---\n\n{content}"
        )

    closing = content.find("\n---", 4)
    if closing < 0:
        raise ValueError("Skill frontmatter is missing its closing delimiter")
    metadata = content[4:closing].splitlines()
    name_index = next(
        (index for index, line in enumerate(metadata) if line.startswith("name:")),
        None,
    )
    if name_index is None:
        metadata.insert(0, f"name: {name}")
    else:
        metadata[name_index] = f"name: {name}"
    if not any(line.startswith("description:") for line in metadata):
        metadata.insert(
            1,
            f"description: {json.dumps(description, ensure_ascii=False)}",
        )
    metadata_text = "\n".join(metadata)
    return f"---\n{metadata_text}\n---{content[closing + 4 :]}"


def _bd_skill_catalog(file_input_type) -> dict[str, list]:
    skill_keys = importlib.import_module("ai.bd.skills.keys")
    skills_root = SERVER_ROOT / "ai" / "bd" / "skills"
    catalog: dict[str, list] = {}
    for agent_name, folder in sorted(skill_keys.AGENT_SKILL_FOLDERS.items()):
        role_root = skills_root / folder
        skill_path = next(iter(sorted(role_root.rglob("SKILL.md"))), None)
        if skill_path is None:
            raise FileNotFoundError(f"No SKILL.md found for {agent_name}: {role_root}")

        skill_root = skill_path.parent
        name = _bd_skill_name(folder)
        description = _skill_description(skill_path)
        files = []
        for path in sorted(role_root.rglob("*.md")):
            relative = path.relative_to(role_root)
            nested_root = skill_root.relative_to(role_root)
            if (
                nested_root.parts
                and relative.parts[: len(nested_root.parts)] == nested_root.parts
            ):
                relative = Path(*relative.parts[len(nested_root.parts) :])
            relative_posix = PurePosixPath(relative.as_posix())
            if relative_posix.is_absolute() or any(
                part in {"", ".", ".."} for part in relative_posix.parts
            ):
                raise ValueError(f"Invalid skill file path: {relative_posix}")
            content = path.read_text(encoding="utf-8")
            if path == skill_path:
                content = _with_langfuse_metadata(
                    content,
                    name=name,
                    description=description,
                )
            files.append(
                file_input_type(path=relative_posix.as_posix(), content=content)
            )
        if not any(item.path == "SKILL.md" for item in files):
            raise ValueError(f"Skill package for {agent_name} must have a root SKILL.md")
        catalog[name] = files
    return catalog


def _ycs_skill_catalog(file_input_type) -> dict[str, list]:
    skills = importlib.import_module("ai.ycs.skills.keys")
    catalog: dict[str, list] = {}
    for role, name in sorted(skills.LANGFUSE_NAMES.items()):
        path = skills.SKILL_PATHS[role]
        if not path.is_file():
            raise FileNotFoundError(f"YCS skill file not found: {path}")
        content = path.read_text(encoding="utf-8")
        if not content.strip():
            raise ValueError(f"YCS skill file is empty: {path}")
        catalog[name] = [file_input_type(path="SKILL.md", content=content)]
    return catalog


def _is_not_found(error: Exception) -> bool:
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        status_code = getattr(getattr(error, "response", None), "status_code", None)
    return status_code == 404


def _safe_error_message(error: Exception) -> str:
    message = str(error)
    for secret in (params.PUBLIC_KEY, params.SECRET_KEY):
        if secret:
            message = message.replace(secret, "[redacted]")
    return message[:300]


def _seed_prompts(
    client,
    *,
    label: str,
    catalog: dict[str, str],
    feature: str,
) -> int:
    changed = 0
    for name, content in catalog.items():
        try:
            client.get_prompt(name, label=label)
            continue
        except Exception as error:
            if not _is_not_found(error):
                raise RuntimeError(
                    f"Could not read Langfuse prompt {name}/{label} "
                    f"({type(error).__name__})"
                ) from error
        client.create_prompt(
            name=name,
            prompt=content,
            type="text",
            labels=[label],
            commit_message=f"Sync from checked-in COELHO Nexus {feature} prompt",
        )
        changed += 1
    return changed


def _skill_exists(client, *, name: str, label: str) -> bool:
    try:
        client.api.skills.get(name, label=label)
    except Exception as error:
        if _is_not_found(error):
            return False
        raise RuntimeError(
            f"Could not read Langfuse skill {name}/{label} ({type(error).__name__})"
        ) from error
    return True


def _seed_skills(client, *, label: str, catalog: dict[str, list]) -> int:
    changed = 0
    for name, files in catalog.items():
        pending_version = _pending_skill_labels.get((name, label))
        if pending_version is not None:
            client.api.skills.set_labels(name, pending_version, labels=[label])
            del _pending_skill_labels[(name, label)]
            changed += 1
            continue
        if _skill_exists(client, name=name, label=label):
            continue
        version = client.api.skills.create_version(
            files=files,
            commit_message="Sync from checked-in COELHO Nexus skill",
        )
        _pending_skill_labels[(name, label)] = version.version
        client.api.skills.set_labels(version.name, version.version, labels=[label])
        del _pending_skill_labels[(name, label)]
        changed += 1
    return changed


def seed_missing_assets() -> bool:
    """Create missing BD/YCS prompt and skill assets; return success status."""
    global _sync_complete
    if _sync_complete:
        return True

    with _sync_lock:
        if _sync_complete:
            return True
        try:
            from . import service

            if not service.is_available():
                logger.info(
                    "[langfuse] Startup asset seeding skipped; configure a host and "
                    "project API keys to publish managed prompts and skills."
                )
                return True

            bd_prompts = importlib.import_module(
                "ai.bd.prompts.service"
            ).local_prompt_catalog()
            ycs_prompts = importlib.import_module(
                "ai.ycs.prompts.service"
            ).local_prompt_catalog()
            file_input_type = _skill_file_input_type()
            bd_skills = _bd_skill_catalog(file_input_type)
            ycs_skills = _ycs_skill_catalog(file_input_type)
            if not all((bd_prompts, ycs_prompts, bd_skills, ycs_skills)):
                raise ValueError("A checked-in Langfuse prompt or skill catalog is empty")

            client = service.get_client()
            if client is None:
                raise RuntimeError("Langfuse SDK client could not be initialized")
            skills_api = getattr(getattr(client, "api", None), "skills", None)
            if not all(
                callable(getattr(skills_api, method, None))
                for method in ("get", "create_version", "set_labels")
            ):
                raise RuntimeError("Langfuse SDK skills API is unavailable")

            counts = {
                "BD prompts": _seed_prompts(
                    client,
                    label=params.BD_PROMPT_LABEL,
                    catalog=bd_prompts,
                    feature="BD",
                ),
                "BD skills": _seed_skills(
                    client, label=params.BD_SKILL_LABEL, catalog=bd_skills
                ),
                "YCS prompts": _seed_prompts(
                    client,
                    label=params.YCS_PROMPT_LABEL,
                    catalog=ycs_prompts,
                    feature="YCS",
                ),
                "YCS skills": _seed_skills(
                    client, label=params.YCS_SKILL_LABEL, catalog=ycs_skills
                ),
            }
            # Requests may have cached a fallback while this background sync
            # was running. Drop both SDK and app-level entries after seeding.
            clear_sdk_prompt_cache = getattr(client, "clear_prompt_cache", None)
            if callable(clear_sdk_prompt_cache):
                clear_sdk_prompt_cache()
            from . import prompts as prompt_cache, skills as skill_cache

            prompt_cache.invalidate_cache()
            skill_cache.invalidate_cache()
            _sync_complete = True
            logger.info(
                "[langfuse] Startup asset seeding complete; created missing assets: %s",
                ", ".join(f"{name}={count}" for name, count in counts.items()),
            )
            return True
        except Exception as error:  # noqa: BLE001 — Langfuse must not block app startup.
            logger.warning(
                "[langfuse] Startup asset seeding failed (%s: %s); local prompts "
                "and skills remain active.",
                type(error).__name__,
                _safe_error_message(error),
            )
            return False
