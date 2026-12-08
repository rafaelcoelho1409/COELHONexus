"""YCS Ask critic model task."""

ROTATOR_TASK = "ycs_ask_evidence_critic"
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
