from __future__ import annotations


# Keep the API, MCP tool, and prompt bounds aligned so YCS Ask has one
# predictable request budget regardless of which entrypoint is used.
MAX_QUESTION_CHARS = 8_000
MAX_CHANNEL_IDS = 50
MAX_CHANNEL_ID_CHARS = 256
MAX_SUB_QUESTIONS = 5
MAX_SUB_QUESTION_CHARS = 1_000
MAX_THREAD_ID_CHARS = 128
MAX_RETRIES = 3
