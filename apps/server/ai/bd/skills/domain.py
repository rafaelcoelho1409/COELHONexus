import json

from . import keys, params


def folder_for(agent_name: str) -> str:
    try:
        return keys.AGENT_SKILL_FOLDERS[agent_name]
    except KeyError as error:
        raise ValueError(f"unknown Book Distiller skill role: {agent_name}") from error


def source_for(agent_name: str) -> str:
    """Return the parent directory DeepAgents scans for role-specific skills."""
    category = folder_for(agent_name).split("/", maxsplit=1)[0]
    return f"{params.VIRTUAL_ROOT}/{category}/"


def langfuse_name_for(agent_name: str) -> str:
    """Return the feature-scoped Langfuse name for a checked-in skill."""
    parts = folder_for(agent_name).split("/")
    feature = parts[0]
    skill = ".".join(part.replace("-", "_") for part in parts[1:])
    return f"coelhonexus.bd.{feature}.skill.{skill}"


def skill_metadata_name(content: str, fallback_name: str) -> str:
    """Keep the DeepAgents skill identifier independent from its Langfuse asset name."""
    if content.startswith("---\n"):
        end = content.find("\n---\n", 4)
        if end >= 0:
            for line in content[4:end].splitlines():
                if line.startswith("name:"):
                    return line.partition(":")[2].strip().strip("\"'")
    return fallback_name


def description_from_skill(content: str, fallback_name: str) -> str:
    """Use the first heading outside frontmatter as the published description."""
    in_frontmatter = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped == "---":
            in_frontmatter = not in_frontmatter
            continue
        if in_frontmatter or not stripped:
            continue
        heading = stripped.lstrip("#").strip()
        if heading:
            return heading[:1024]
    return f"COELHO Nexus skill for {fallback_name}"[:1024]


def with_langfuse_metadata(
    content: str,
    *,
    name: str,
    description: str,
) -> str:
    """Add or update skill frontmatter without coupling its name to Langfuse."""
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
