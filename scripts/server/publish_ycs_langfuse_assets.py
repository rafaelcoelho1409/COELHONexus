"""Publish checked-in YCS prompts and skills to Langfuse.

Run with `uv run --frozen --project apps/server` and Langfuse credentials set.
`--check` verifies exact remote contents without writing. The default label is
`staging`; use `--label production` after reviewing the staging catalog.
"""

from __future__ import annotations

import argparse
import importlib
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_ROOT = REPO_ROOT / "apps" / "server"
sys.path.insert(0, str(SERVER_ROOT))

prompt_service = importlib.import_module("ai.ycs.prompts.service")
skill_keys = importlib.import_module("ai.ycs.skills.keys")
infra = importlib.import_module("infra")

SKILL_PATHS = {
    name: skill_keys.SKILL_PATHS[role]
    for role, name in skill_keys.LANGFUSE_NAMES.items()
}


def _skill_file_input_type():
    try:
        from langfuse.api.skills import SkillVersionFileInput
    except ImportError as error:
        raise RuntimeError(
            "Langfuse SDK skill publishing requires the locked Langfuse 5.x dependencies"
        ) from error
    return SkillVersionFileInput


def skill_files(name: str, file_input_type):

    path = SKILL_PATHS[name]
    if not path.is_file():
        raise FileNotFoundError(f"YCS skill file not found: {path}")
    content = path.read_text(encoding="utf-8")
    if not content.strip():
        raise ValueError(f"YCS skill file is empty: {path}")
    return [file_input_type(path="SKILL.md", content=content)]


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
            commit_message="Sync from checked-in COELHO Nexus YCS prompts",
        )
        results[name] = f"published v{getattr(prompt, 'version', '?')}"
    return results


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
    return (
        "verified"
        if current_files == {item.path: item.content for item in files}
        else "mismatch"
    )


def _is_not_found(error: Exception) -> bool:
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        status_code = getattr(getattr(error, "response", None), "status_code", None)
    return status_code == 404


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
            commit_message="Sync from checked-in COELHO Nexus YCS skill",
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
        parser.error(
            "Langfuse is unavailable; configure host and project credentials first"
        )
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
            {name: skill_files(name, file_input_type) for name in sorted(SKILL_PATHS)}
            if needs_skills
            else {}
        )
        if needs_prompts and not prompt_catalog:
            raise ValueError("The local YCS prompt catalog is empty")
        if needs_skills and not skill_packages:
            raise ValueError("The local YCS skill catalog is empty")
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
