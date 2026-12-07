from pathlib import Path

from deepagents import FilesystemPermission
from deepagents.backends.utils import create_file_data

import domains

from . import domain, params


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
        return content
    local_content = local_skill_path.read_text(encoding="utf-8")
    metadata = _frontmatter(local_content)
    if metadata is None:
        raise ValueError(f"local skill metadata is missing: {local_skill_path}")
    body = content
    if content.startswith("---\n") and (end := content.find("\n---\n", 4)) >= 0:
        body = content[end + 5 :].lstrip()
    return f"{metadata}\n\n{body.lstrip()}"


def files_for(agent_name: str) -> dict[str, dict[str, str]]:
    local_root = params.LOCAL_ROOT / domain.folder_for(agent_name)
    if not local_root.is_dir():
        raise FileNotFoundError(f"Book Distiller skill folder not found: {local_root}")
    local_skill_markdown = sorted(local_root.rglob("SKILL.md"))
    if not local_skill_markdown:
        raise FileNotFoundError(f"no SKILL.md found for Book Distiller role: {agent_name}")
    local_skill_path = local_skill_markdown[0]
    langfuse_name = domain.langfuse_name_for(agent_name)
    managed = domains.settings.observability.service.get_langfuse_skill_files(
        langfuse_name,
        app="bd",
    )
    if managed is not None:
        managed_files, _ = managed
        skill_root = f"{params.VIRTUAL_ROOT}/{domain.folder_for(agent_name)}/"
        files = {
            f"{skill_root}{relative_path}": create_file_data(
                _ensure_skill_metadata(content, local_skill_path)
                if relative_path == "SKILL.md"
                else content
            )
            for relative_path, content in managed_files.items()
        }
        if any(path.endswith("/SKILL.md") for path in files):
            return files

    skill_directory = local_skill_path.parent
    skill_root = f"{params.VIRTUAL_ROOT}/{domain.folder_for(agent_name)}/"
    files = {
        f"{skill_root}{path.relative_to(skill_directory).as_posix()}": create_file_data(
            path.read_text(encoding="utf-8"),
        )
        for path in sorted(skill_directory.rglob("*.md"))
    }

    return files


def permissions_for(agent_name: str) -> list[FilesystemPermission]:
    """Allow an agent to read only its own virtual skill files."""
    skill_path = f"{params.VIRTUAL_ROOT}/{domain.folder_for(agent_name)}/**"
    return [
        FilesystemPermission(
            operations=["read"],
            paths=[skill_path],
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
    """Return the role's checked-in skill text for a tool-free specialist."""
    files = files_for(agent_name)
    for path, data in files.items():
        content = data.get("content") if isinstance(data, dict) else None
        if path.endswith("/SKILL.md") and isinstance(content, str) and content.strip():
            content = content.strip()
            if content.startswith("---\n") and (end := content.find("\n---\n", 4)) >= 0:
                content = content[end + 5 :].strip()
            return content
    raise FileNotFoundError(
        f"no readable SKILL.md found for Book Distiller role: {agent_name}"
    )
