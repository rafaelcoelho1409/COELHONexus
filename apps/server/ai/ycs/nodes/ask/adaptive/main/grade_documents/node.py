"""LangGraph node and route selection for YCS transcript evidence grading."""
from __future__ import annotations

from . import service


async def grade_evidence(state: dict, grader, structured_grader=None) -> dict:
    return await service.grade_evidence(state, grader, structured_grader)


def after_grade(state: dict, config) -> str:
    return service.after_grade(state, config)
