"""Local-first managed skills used by YCS agents."""

from __future__ import annotations
import domains
from . import keys, params

from pathlib import Path

from deepagents import FilesystemPermission
from deepagents.backends.utils import create_file_data


def _frontmatter(content: str) -> str | None:
    if not content.startswith("---\n"):
        return None
    end = content.find("\n---\n", 4)
    if end < 0:
        return None
    header = content[: end + 5]
    fields = {
        line.split(":", maxsplit=1)[0].strip()
        for line in header.splitlines()[1:-1]
        if ":" in line
    }
    return header if {"name", "description"} <= fields else None


def _ensure_skill_metadata(content: str, local_skill_path: Path) -> str:
    if _frontmatter(content) is not None:
        # A managed Langfuse copy may predate the directory-matching skill
        # names. Keep its body and description, but normalize valid names so
        # DeepAgents doesn't silently warn on every Ask run.
        expected_name = local_skill_path.parent.name
        if not all(
            character.isalnum() or character == "-" for character in expected_name
        ):
            return content
        closing = content.find("\n---\n", 4)
        metadata = content[4:closing].splitlines()
        name_index = next(
            (index for index, line in enumerate(metadata) if line.startswith("name:")),
            None,
        )
        if (
            name_index is None
            or metadata[name_index].partition(":")[2].strip() == expected_name
        ):
            return content
        metadata[name_index] = f"name: {expected_name}"
        return "---\n" + "\n".join(metadata) + "\n---\n" + content[closing + 5 :]
    local_content = local_skill_path.read_text(encoding="utf-8")
    metadata = _frontmatter(local_content)
    if metadata is None:
        raise ValueError(f"local skill metadata is missing: {local_skill_path}")
    body = content
    if content.startswith("---\n") and (end := content.find("\n---\n", 4)) >= 0:
        body = content[end + 5 :].lstrip()
    return f"{metadata}\n\n{body.lstrip()}"


def source_for(agent_name: str) -> str:
    """Return the parent directory DeepAgents scans for the role's skill."""
    folder = keys.SKILL_FOLDERS.get(agent_name)
    if folder is None:
        raise KeyError(f"Unknown YCS skill role: {agent_name}")
    category = folder.rsplit("/", maxsplit=1)[0] if "/" in folder else ""
    source = f"{params.VIRTUAL_ROOT}/ycs"
    return f"{source}/{category}/" if category else f"{source}/"


def files_for(agent_name: str) -> dict[str, dict[str, str]]:
    """Return managed skill files, falling back to the checked-in role directory."""
    path = keys.SKILL_PATHS.get(agent_name)
    langfuse_name = keys.LANGFUSE_NAMES.get(agent_name)
    folder = keys.SKILL_FOLDERS.get(agent_name)
    if path is None or langfuse_name is None or folder is None:
        raise KeyError(f"Unknown YCS skill role: {agent_name}")

    managed = domains.settings.observability.service.get_langfuse_skill_files(
        langfuse_name,
        app="ycs",
    )
    if managed is not None:
        managed_files, _ = managed
        skill_root = f"{params.VIRTUAL_ROOT}/ycs/{folder}/"
        files = {
            f"{skill_root}{relative_path}": create_file_data(
                _ensure_skill_metadata(content, path)
                if relative_path == "SKILL.md"
                else content
            )
            for relative_path, content in managed_files.items()
        }
        if any(virtual_path.endswith("/SKILL.md") for virtual_path in files):
            return files

    local_root = keys.SKILL_ROOT / folder
    if not local_root.is_dir():
        raise FileNotFoundError(f"YCS skill folder not found: {local_root}")
    skill_markdown = sorted(local_root.rglob("SKILL.md"))
    if not skill_markdown:
        raise FileNotFoundError(f"no SKILL.md found for YCS role: {agent_name}")
    skill_directory = skill_markdown[0].parent
    skill_root = f"{params.VIRTUAL_ROOT}/ycs/{folder}/"
    files = {
        f"{skill_root}{skill_file.relative_to(skill_directory).as_posix()}": create_file_data(
            skill_file.read_text(encoding="utf-8"),
        )
        for skill_file in sorted(skill_directory.rglob("*.md"))
    }
    if not any(virtual_path.endswith("/SKILL.md") for virtual_path in files):
        raise FileNotFoundError(f"no SKILL.md found for YCS role: {agent_name}")
    return files


def local_langfuse_catalog(file_input_type) -> dict[str, list]:
    """Build the checked-in YCS skills for Langfuse publishing."""
    catalog: dict[str, list] = {}
    for role, name in sorted(keys.LANGFUSE_NAMES.items()):
        path = keys.SKILL_PATHS[role]
        if not path.is_file():
            raise FileNotFoundError(f"YCS skill file not found: {path}")
        content = path.read_text(encoding="utf-8")
        if not content.strip():
            raise ValueError(f"YCS skill file is empty: {path}")
        catalog[name] = [file_input_type(path="SKILL.md", content=content)]
    return catalog


def permissions_for(agent_name: str) -> list[FilesystemPermission]:
    """Allow an agent to read only its own virtual skill files."""
    return [
        FilesystemPermission(
            operations=["read"],
            paths=[f"{params.VIRTUAL_ROOT}/ycs/{keys.SKILL_FOLDERS[agent_name]}/**"],
            mode="allow",
        ),
        FilesystemPermission(
            operations=["read"],
            paths=["/**"],
            mode="deny",
        ),
        FilesystemPermission(
            operations=["write"],
            paths=["/**"],
            mode="deny",
        ),
    ]


def prompt_for(agent_name: str) -> str:
    """Return the role's SKILL.md text for callers that need prompt content."""
    files = files_for(agent_name)
    for virtual_path, data in files.items():
        content = data.get("content") if isinstance(data, dict) else None
        if (
            virtual_path.endswith("/SKILL.md")
            and isinstance(content, str)
            and content.strip()
        ):
            content = content.strip()
            if content.startswith("---\n") and (end := content.find("\n---\n", 4)) >= 0:
                content = content[end + 5 :].strip()
            return content
    raise FileNotFoundError(f"no readable SKILL.md found for YCS role: {agent_name}")
