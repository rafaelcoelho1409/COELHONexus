"""judges service — shared LLM-judge invocation (I/O shell).

Single choke point for every rubric judge: one prompt in, one 1-5 float
out, None on any failure. `label` tags the log line per judge.
"""

from __future__ import annotations
from . import domain, params, prompts

import logging
from collections.abc import Awaitable, Callable


logger = logging.getLogger(__name__)


async def run_rubric_judge(
    prompt: str,
    label: str,
    *,
    chat_fn: Callable[[str, int, float], Awaitable[str]],
) -> float | None:
    """Single-shot deterministic judge call + parse. Never raises.

    `chat_fn` is the injectable LLM edge — `await chat_fn(prompt,
    max_tokens, temperature) -> str`. Callers provide the product's chat
    endpoint so this shared infrastructure package remains domain-agnostic.
    """
    try:
        raw = await chat_fn(
            prompt,
            params.JUDGE_MAX_TOKENS,
            params.JUDGE_TEMPERATURE,
        )
    except Exception as e:
        logger.warning(f"[{label}] judge call failed ({type(e).__name__})")
        return None
    score = domain.parse_rubric_score(raw)
    if score is None:
        logger.debug(f"[{label}] judge response did not contain a valid score")
    return score


async def faithfulness(
    input_: dict,
    expected: dict,
    actual: dict,
    *,
    chat_fn: Callable[[str, int, float], Awaitable[str]],
) -> float | None:
    """Score an actual chapter outline against the expected outline on a
    1-5 rubric. Returns 1.0-5.0 on success, None when the judge call fails
    or its response isn't parseable."""
    prompt = domain.render_outline_prompt(
        prompts.FAITHFULNESS_PROMPT, input_, expected, actual
    )
    return await run_rubric_judge(prompt, "faithfulness", chat_fn=chat_fn)


async def citation_accuracy(
    input_: dict,
    expected: dict,
    actual: dict,
    *,
    chat_fn: Callable[[str, int, float], Awaitable[str]],
) -> float | None:
    """For a chapter outline, does each chapter's `key_concepts` list
    overlap meaningfully with the expected one? LLM judge, 1-5 rubric."""
    prompt = domain.render_outline_prompt(
        prompts.CITATION_ACCURACY_PROMPT, input_, expected, actual
    )
    return await run_rubric_judge(prompt, "citation_accuracy", chat_fn=chat_fn)


async def ragas_relevance(
    input_: dict,
    expected: dict,
    actual: dict,
    *,
    chat_fn: Callable[[str, int, float], Awaitable[str]],
) -> float | None:
    """RAGAS-style answer relevance for YCS Ask outputs — given (question,
    answer), score 1-5 for how well the answer addresses the question.

    Inputs:
      input_   {"question": "..."}
      expected {"answer": "...", "ground_truth": "..."} (optional)
      actual   {"answer": "..."}
    """
    prompt = domain.render_answer_prompt(
        prompts.RAGAS_RELEVANCE_PROMPT, input_, expected, actual
    )
    return await run_rubric_judge(prompt, "ragas_relevance", chat_fn=chat_fn)
