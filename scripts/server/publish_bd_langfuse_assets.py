"""Publish checked-in BD prompts and Agent Skills to Langfuse.

Run with `uv run --frozen --project apps/server` and Langfuse credentials set.
`--check` verifies exact remote contents without writing. The default label is
`staging`; use `--label production` after reviewing the staging catalog.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = REPO_ROOT / "apps" / "server"
sys.path.insert(0, str(SERVER_ROOT))

prompt_service = importlib.import_module("ai.bd.prompts.service")
skill_keys = importlib.import_module("ai.bd.skills.keys")
skill_domain = importlib.import_module("ai.bd.skills.domain")
infra = importlib.import_module("infra")

SKILLS_ROOT = SERVER_ROOT / "ai" / "bd" / "skills"


def skill_name(agent_name: str) -> str:
    return skill_domain.langfuse_name_for(agent_name)


def _description(skill_path: Path) -> str:
    for line in skill_path.read_text(encoding="utf-8").splitlines():
        heading = line.strip().lstrip("#").strip()
        if heading:
            return heading[:1024]
    return f"COELHO Nexus BD skill for {skill_path.parent.name}"[:1024]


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
            1, f"description: {json.dumps(description, ensure_ascii=False)}"
        )
    metadata_text = "\n".join(metadata)
    return f"---\n{metadata_text}\n---{content[closing + 4 :]}"


def _skill_file_input_type():
    try:
        from langfuse.api.skills import SkillVersionFileInput
    except ImportError as error:
        raise RuntimeError(
            "Langfuse SDK skill publishing requires the locked Langfuse 5.x dependencies"
        ) from error
    return SkillVersionFileInput


def _skill_file_inputs(agent_name: str, file_input_type):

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
        if path == skill_path:
            content = _with_langfuse_metadata(
                content,
                name=skill_domain.skill_metadata_name(
                    content,
                    skill_path.parent.name,
                ),
                description=description,
            )
        files.append(file_input_type(path=relative_posix.as_posix(), content=content))
    if not any(item.path == "SKILL.md" for item in files):
        raise ValueError(f"Skill package for {agent_name} must publish a root SKILL.md")
    return files


def _is_not_found(error: Exception) -> bool:
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        status_code = getattr(getattr(error, "response", None), "status_code", None)
    return status_code == 404


def _skill_label_status(client, name: str, label: str, files) -> str:
    try:
        current = client.api.skills.get(name, label=label, include_content=True)
    except Exception as error:
        if _is_not_found(error):
            return "missing"
        raise RuntimeError(
            f"Could not read Langfuse skill {name}/{label} ({type(error).__name__})"
        ) from error
    current_files = {
        item.path: item.content
        for item in (getattr(current, "files", ()) or ())
        if isinstance(getattr(item, "path", None), str)
        and isinstance(getattr(item, "content", None), str)
    }
    expected_files = {item.path: item.content for item in files}
    return "verified" if current_files == expected_files else "mismatch"


def publish_prompts(client, label: str, catalog: dict[str, str]) -> dict[str, str]:
    results: dict[str, str] = {}
    for name, text in catalog.items():
        try:
            current = client.get_prompt(name, label=label)
            if getattr(current, "prompt", None) == text:
                results[name] = "unchanged"
                continue
        except Exception as error:
            if not _is_not_found(error):
                raise RuntimeError(
                    f"Could not read Langfuse prompt {name}/{label} ({type(error).__name__})"
                ) from error
        prompt = client.create_prompt(
            name=name,
            prompt=text,
            type="text",
            labels=[label],
            commit_message="Sync from the COELHO Nexus checked-in BD prompt",
        )
        results[name] = f"published v{getattr(prompt, 'version', '?')}"
    return results


def publish_skills(
    client, label: str, skill_packages: dict[str, list]
) -> dict[str, str]:
    results: dict[str, str] = {}
    for name, files in skill_packages.items():
        if _skill_label_status(client, name, label, files) == "verified":
            results[name] = "unchanged"
            continue
        version = client.api.skills.create_version(
            files=files,
            commit_message="Sync from the COELHO Nexus checked-in BD skill",
        )
        client.api.skills.set_labels(version.name, version.version, labels=[label])
        results[name] = f"published v{version.version}"
    return results


def check_assets(
    client,
    label: str,
    prompt_catalog: dict[str, str],
    skill_packages: dict[str, list],
) -> dict[str, str]:
    results: dict[str, str] = {}
    for name, expected in prompt_catalog.items():
        try:
            current = client.get_prompt(name, label=label)
        except Exception as error:
            if _is_not_found(error):
                results[f"prompt:{name}"] = "missing"
                continue
            raise RuntimeError(
                f"Could not verify Langfuse prompt {name}/{label} ({type(error).__name__})"
            ) from error
        results[f"prompt:{name}"] = (
            "verified" if getattr(current, "prompt", None) == expected else "mismatch"
        )
    for name, files in skill_packages.items():
        results[f"skill:{name}"] = _skill_label_status(client, name, label, files)
    return results


def _validate_sdk(parser, *, needs_skills: bool):
    try:
        installed = version("langfuse")
    except PackageNotFoundError:
        parser.error("Langfuse SDK is not installed in this Python environment")
    try:
        major = int(installed.split(".", maxsplit=1)[0])
    except ValueError:
        parser.error(f"Could not determine Langfuse SDK version: {installed}")
    if major != 5:
        parser.error(
            f"This project requires Langfuse SDK 5.x (installed: {installed}); "
            "run with apps/server/uv.lock"
        )
    return _skill_file_input_type() if needs_skills else None


def _validate_client(parser, client, *, needs_skills: bool) -> None:
    if client is None:
        parser.error("Langfuse is unavailable; set host and project credentials first")
    if not needs_skills:
        return
    skills_api = getattr(getattr(client, "api", None), "skills", None)
    required_methods = ("get", "create_version", "set_labels")
    if not all(callable(getattr(skills_api, name, None)) for name in required_methods):
        parser.error(
            "Installed Langfuse client does not expose the required skills API"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", choices=("all", "prompts", "skills"), default="all")
    parser.add_argument("--label", choices=("staging", "production"), default="staging")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify remote names and contents without publishing",
    )
    args = parser.parse_args()
    if args.check and args.dry_run:
        parser.error("--check and --dry-run cannot be combined")

    needs_prompts = args.assets in {"all", "prompts"}
    needs_skills = args.assets in {"all", "skills"}
    file_input_type = _validate_sdk(parser, needs_skills=needs_skills)
    try:
        prompt_catalog = prompt_service.local_prompt_catalog() if needs_prompts else {}
        skill_packages = (
            {
                skill_name(agent_name): _skill_file_inputs(agent_name, file_input_type)
                for agent_name in sorted(skill_keys.AGENT_SKILL_FOLDERS)
            }
            if needs_skills
            else {}
        )
        if needs_prompts and not prompt_catalog:
            raise ValueError("The local BD prompt catalog is empty")
        if needs_skills and not skill_packages:
            raise ValueError("The local BD skill catalog is empty")
    except Exception as error:  # noqa: BLE001 — turn any local preflight error into a CLI diagnostic.
        parser.error(
            f"Local Langfuse asset preflight failed ({type(error).__name__}): {error}"
        )

    client = None
    if not args.dry_run:
        client = infra.langfuse.service.get_client()
        _validate_client(parser, client, needs_skills=needs_skills)

    if args.dry_run:
        results = {
            **{f"prompt:{name}": "dry-run" for name in prompt_catalog},
            **{
                f"skill:{name}": f"dry-run ({len(files)} files)"
                for name, files in skill_packages.items()
            },
        }
    elif args.check:
        results = check_assets(client, args.label, prompt_catalog, skill_packages)
    else:
        results = {}
        if needs_prompts:
            results.update(publish_prompts(client, args.label, prompt_catalog))
        if needs_skills:
            results.update(publish_skills(client, args.label, skill_packages))

    failed = False
    for name, result in results.items():
        print(f"{result:20} {name}")
        failed = failed or (args.check and result != "verified")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
