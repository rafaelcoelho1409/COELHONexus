ROTATOR_TASK = "bd_ingestion_structure_repair"
EXCLUDED_TOOLS = frozenset(
    {
        "write_todos",
        "ls",
        "write_file",
        "edit_file",
        "glob",
        "grep",
        "execute",
        "task",
    }
)
