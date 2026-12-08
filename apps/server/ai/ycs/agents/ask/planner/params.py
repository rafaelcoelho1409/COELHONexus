"""YCS Ask planner model task."""

ROTATOR_TASK = "ycs_ask_planner"
MAX_MODEL_CALLS = 1
DEFAULT_TOOL_NAMES = frozenset(
    {
        "write_todos",
        "ls",
        "read_file",
        "write_file",
        "edit_file",
        "glob",
        "grep",
        "execute",
        "task",
    }
)
