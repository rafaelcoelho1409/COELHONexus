"""YCS Ask agent call limits."""

# Bound conversation history before passing it to Ask models.
HISTORY_MESSAGES_CAP = 8
HISTORY_MAX_TOKENS = 800
HISTORY_ANSWER_CHARS_CAP = 800

MAX_INPUT_CHARS = 18000
MAX_ATTEMPTS = 2
# The shared LLM gate can wait 180 seconds and the configured ChatOpenAI
# request timeout is 600 seconds. Leave room for both so this outer deadline
# does not cancel the gate at the same time it reports its own timeout.
AGENT_TIMEOUT_S = 810.0
# Planning is a short classification step, but it shares the distributed LLM
# admission gate with ingestion and Distill calls. Recent Ask traces waited
# 33-54s for admission before a 9-26s provider call, so 45s cancelled useful
# plans while they were still queued. Keep a finite bound with room for that
# observed queue delay and provider latency; deterministic planning remains
# the fallback when the deadline expires.
PLANNER_TIMEOUT_S = 90.0
CRITIC_TIMEOUT_S = 60.0
# Deep review has a larger claim set and was measured at just over 200s on a
# recent run. Keep that mode bounded while leaving room for the observed case.
DEEP_CRITIC_TIMEOUT_S = 240.0
