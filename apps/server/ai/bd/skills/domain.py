from . import keys, params


def folder_for(agent_name: str) -> str:
    try:
        return keys.AGENT_SKILL_FOLDERS[agent_name]
    except KeyError as error:
        raise ValueError(f"unknown Book Distiller skill role: {agent_name}") from error


def source_for(agent_name: str) -> str:
    return f"{params.VIRTUAL_ROOT}/{folder_for(agent_name)}/"


def langfuse_name_for(agent_name: str) -> str:
    """Stable Langfuse name for the checked-in skill role."""
    return "bd-" + folder_for(agent_name).replace("/", "-")
