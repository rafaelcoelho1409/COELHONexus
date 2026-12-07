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
    """Stable Langfuse name for the checked-in skill role."""
    return "bd-" + folder_for(agent_name).replace("/", "-")
