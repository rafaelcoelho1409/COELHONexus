from __future__ import annotations

ROTATOR_TASK = "bd_distill_visual_artifact_builder"
# The skill is part of the system prompt; reserve a second turn for structured-output repair.
MAX_MODEL_CALLS = 2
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
