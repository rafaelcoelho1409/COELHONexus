"""BD Ask agent call limits."""

MAX_INPUT_CHARS = 18000
MAX_ATTEMPTS = 2
# The shared LLM gate can wait 180 seconds and the configured ChatOpenAI
# request timeout is 600 seconds. Leave room for both so this outer deadline
# does not cancel the gate at the same time it reports its own timeout.
AGENT_TIMEOUT_S = 810.0
