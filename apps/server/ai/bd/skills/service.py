from deepagents.backends.utils import create_file_data

import domains

from . import domain, params


def files_for(agent_name: str) -> dict[str, dict[str, str]]:
    langfuse_name = domain.langfuse_name_for(agent_name)
    managed = domains.settings.observability.service.get_langfuse_skill_files(
        langfuse_name,
        app="bd",
    )
    if managed is not None:
        managed_files, _ = managed
        source = domain.source_for(agent_name)
        return {
            f"{source}{relative_path}": create_file_data(content)
            for relative_path, content in managed_files.items()
        }

    local_root = params.LOCAL_ROOT / domain.folder_for(agent_name)
    source = domain.source_for(agent_name)
    if not local_root.is_dir():
        raise FileNotFoundError(f"Book Distiller skill folder not found: {local_root}")

    files = {}
    for path in sorted(local_root.rglob("*.md")):
        relative_path = path.relative_to(local_root).as_posix()
        files[f"{source}{relative_path}"] = create_file_data(
            path.read_text(encoding="utf-8"),
        )

    if not any(path.endswith("/SKILL.md") for path in files):
        raise FileNotFoundError(
            f"no SKILL.md found for Book Distiller role: {agent_name}",
        )
    return files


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
