"""Bounds for YCS Ask MCP calls."""
from __future__ import annotations

import domains

MAX_QUESTION_CHARS = domains.ycs.ask.rag.adaptive.params.MAX_QUESTION_CHARS
MAX_CHANNEL_IDS = domains.ycs.ask.rag.adaptive.params.MAX_CHANNEL_IDS
MAX_CHANNEL_ID_CHARS = domains.ycs.ask.rag.adaptive.params.MAX_CHANNEL_ID_CHARS
MAX_SUB_QUESTIONS = domains.ycs.ask.rag.adaptive.params.MAX_SUB_QUESTIONS
MAX_SUB_QUESTION_CHARS = domains.ycs.ask.rag.adaptive.params.MAX_SUB_QUESTION_CHARS
ASK_TIMEOUT_S = 1_600.0
ASK_DEADLINE_S = {"fast": 300.0, "standard": 600.0, "deep": 1_500.0}
ASK_DEADLINE_DEFAULT_S = 900.0
