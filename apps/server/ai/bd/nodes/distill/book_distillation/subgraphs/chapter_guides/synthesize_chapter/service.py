"""Synthesize source-grounded chapter learning guides."""

from __future__ import annotations
import domains
from . import errors, keys
from ....... import graphs, skills

import asyncio
import json
import logging
from typing import Any


logger = logging.getLogger(__name__)


def _chapter_prompt_section(chapter_input: dict[str, Any]) -> dict[str, Any]:
    """Keep only section context needed to interpret its verified learning units."""
    return {
        field: chapter_input[field]
        for field in keys.CHAPTER_PROMPT_SECTION_FIELDS
        if field in chapter_input
    }


def _chapter_prompt_learning_units(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop storage and bookkeeping metadata while retaining every source-grounding field."""
    return [
        {
            field: unit[field]
            for field in keys.CHAPTER_PROMPT_UNIT_FIELDS
            if field in unit
        }
        for unit in units
    ]


async def _synthesize_chapter_with_agent(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    run_id: str,
    chapter_id: str,
    request: dict[str, Any],
    *,
    counter_node_id: str = "chapter_synthesizer",
    response_attempts: int | None = None,
) -> domains.bd.distill.ai.schemas.ChapterSynthesis:
    """Run the chapter DeepAgent with bounded retries and a wall-clock budget."""
    controls = dependencies.controls
    response_attempts = (
        response_attempts
        if response_attempts is not None
        else domains.bd.distill.ai.params.CHAPTER_STRUCTURED_OUTPUT_ATTEMPTS
    )
    last_error: Exception | None = None

    async def run_agent_call(payload: dict[str, Any]) -> Any:
        with domains.settings.llm_counter.service.llm_context(
            ns="bd",
            run_id=run_id,
            node_id=counter_node_id,
            stage="distill",
        ):
            return await domains.settings.chat.service.resilient_ainvoke(
                lambda: dependencies.chapter_synthesizer.ainvoke(
                    {
                        "messages": [
                            {
                                "role": "user",
                                "content": json.dumps(payload, ensure_ascii=False),
                            }
                        ],
                        "files": skills.service.files_for(
                            "distill_chapter_synthesizer"
                        ),
                    },
                    config={
                        "callbacks": [
                            domains.settings.llm_counter.service.LLMCounterCallback()
                        ],
                    },
                ),
                attempts=(
                    domains.bd.distill.ai.params.CHAPTER_SYNTHESIS_PROVIDER_ATTEMPTS
                    + domains.bd.distill.ai.params.CHAPTER_SYNTHESIS_AGENT_RETRY_ATTEMPTS
                ),
                wait_base_s=domains.bd.distill.ai.params.AGENT_CALL_RETRY_WAIT_BASE_S,
            )

    try:
        async with controls.chapter_synthesis_semaphore:
            async with asyncio.timeout(
                domains.bd.distill.ai.params.CHAPTER_SYNTHESIS_TIMEOUT_S
            ):
                for attempt in range(response_attempts):
                    payload = dict(request)
                    if attempt:
                        issues = (
                            str(last_error).split(": ", maxsplit=1)[-1]
                            if last_error is not None
                            else "no_valid_agent_response"
                        )
                        payload["response_retry"] = (
                            "The previous answer was empty or did not validate as ChapterGuideOutput. Return the complete "
                            "structured response again, correct the listed schema issues, preserve source-grounded content, "
                            "and cite only supplied learning-unit IDs."
                        )
                        payload["validation_issue"] = issues[:500]
                    result = await run_agent_call(payload)
                    synthesis = domains.bd.distill.ai.domain.chapter_synthesis_from_agent_result(
                        result
                    )
                    if synthesis is not None:
                        return synthesis
                    issues = domains.bd.distill.ai.domain.chapter_synthesis_validation_issues(
                        result
                    )
                    last_error = errors.ChapterSynthesisOutputError(
                        "chapter DeepAgent returned invalid ChapterSynthesis: "
                        + ", ".join(issues),
                    )
                    logger.warning(
                        "[bd-distill] chapter DeepAgent returned invalid structured output "
                        "run=%s chapter=%s attempt=%s/%s error_type=%s",
                        run_id,
                        chapter_id,
                        attempt + 1,
                        response_attempts,
                        type(last_error).__name__
                        if last_error
                        else "InvalidAgentResponse",
                    )
    except TimeoutError as error:
        raise errors.ChapterSynthesisProviderError(
            "chapter synthesizer exceeded its bounded wall-clock budget",
        ) from error
    except domains.settings.chat.errors.ChatAdmissionTimeoutError as error:
        logger.warning(
            "[bd-distill] chapter synthesis could not acquire shared LLM capacity "
            "run=%s chapter=%s error_type=%s",
            run_id,
            chapter_id,
            type(error).__name__,
        )
        raise errors.ChapterSynthesisProviderError(
            "chapter synthesizer could not acquire shared LLM admission capacity",
        ) from error
    except Exception as error:
        if not domains.settings.chat.domain.is_transient_provider_error(error):
            raise
        cause = error.__cause__ or error
        logger.warning(
            "[bd-distill] chapter provider retry budget exhausted "
            "run=%s chapter=%s attempts=%s error_type=%s provider_kind=%s status_code=%s",
            run_id,
            chapter_id,
            domains.bd.distill.ai.params.CHAPTER_SYNTHESIS_PROVIDER_ATTEMPTS
            + domains.bd.distill.ai.params.CHAPTER_SYNTHESIS_AGENT_RETRY_ATTEMPTS,
            type(cause).__name__,
            domains.settings.chat.domain.classify_error(cause),
            getattr(cause, "status_code", None),
        )
        raise errors.ChapterSynthesisProviderError(
            "chapter synthesizer could not complete after bounded provider retries",
        ) from error

    if last_error is not None:
        raise errors.ChapterSynthesisOutputError(
            f"chapter synthesizer returned invalid structured output after {response_attempts} attempt(s): "
            f"{type(last_error).__name__}"
        ) from last_error
    raise errors.ChapterSynthesisOutputError(
        f"chapter synthesizer returned no valid ChapterSynthesis after {response_attempts} attempt(s)"
    )


def _ensure_chapter_citations(
    chapter_id: str,
    synthesis: domains.bd.distill.ai.schemas.ChapterSynthesis,
    allowed_ids: set[str],
) -> tuple[domains.bd.distill.ai.schemas.ChapterSynthesis, list[str]]:
    """Deterministically retain only source-resolvable prose citations."""
    issues = domains.bd.distill.ai.synthesize.domain.chapter_citation_issues(
        synthesis, allowed_ids
    )
    if not issues:
        return synthesis, []

    repaired, review_flags = (
        domains.bd.distill.ai.synthesize.domain.repair_chapter_citations(
            synthesis,
            allowed_ids,
        )
    )
    logger.warning(
        "[bd-distill] normalized unresolved chapter citations chapter=%s repair=%s issues=%s flags=%s",
        chapter_id,
        "deterministic",
        issues,
        review_flags,
    )
    return repaired, review_flags


async def synthesize_chapter(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict[str, Any],
    learning_units_by_id: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    storage = dependencies.storage
    ref = state["chapter_ref"]
    if await storage.exists(ref["artifact_key"]):
        artifact = json.loads(await storage.read_text(ref["artifact_key"]))
        if artifact.get("unit_ids") != ref["unit_ids"]:
            raise ValueError(
                "an immutable chapter report key has conflicting learning-unit IDs"
            )
        artifact.update(
            {
                "structure_id": ref.get("structure_id", artifact.get("structure_id")),
                "part_index": ref["part_index"],
                "part_count": ref.get("part_count", artifact.get("part_count", 1)),
                "first_page": ref["first_page"],
                "last_page": ref["last_page"],
            }
        )
        await storage.write(
            ref["artifact_key"],
            domains.bd.distill.ai.domain.json_body(artifact),
            content_type=domains.bd.distill.ai.params.JSON_TYPE,
        )
        return {"synthesized_chapters": [ref]}

    chapter_input = json.loads(await storage.read_text(ref["input_key"]))
    await graphs.service.report(
        dependencies.progress_callback,
        kind="activity",
        node="synthesize_chapter",
        current_task=f"Writing guide: {chapter_input['title']}",
    )
    if learning_units_by_id is None:
        units = await domains.bd.distill.ai.synthesize.service.read_learning_units(
            storage,
            state["book_id"],
            state["run_id"],
            ref["unit_ids"],
            ref.get("unit_sources") or chapter_input.get("unit_sources"),
        )
    else:
        missing_ids = set(ref["unit_ids"]) - learning_units_by_id.keys()
        if missing_ids:
            raise ValueError(
                "chapter synthesis did not receive all of its persisted learning units"
            )
        units = [learning_units_by_id[unit_id] for unit_id in ref["unit_ids"]]
    synthesis_review_flags: list[str] = []
    try:
        synthesis = await _synthesize_chapter_with_agent(
            dependencies,
            state["run_id"],
            ref["chapter_id"],
            {
                "instruction": (
                    "Write this section's learning guide. Every generated lesson, overview, question, "
                    "objective, and practice item must use only the available learning_unit_ids. "
                    "Do not add external facts; current external context belongs in the separately attributed research section."
                ),
                "section": _chapter_prompt_section(chapter_input),
                "learning_units": _chapter_prompt_learning_units(units),
            },
        )
    except errors.ChapterSynthesisProviderError as error:
        synthesis = domains.bd.distill.ai.synthesize.domain.fallback_chapter_synthesis(
            units
        )
        synthesis_review_flags.append(
            "The chapter synthesizer could not complete within its provider, shared LLM admission, or time budget. "
            "This guide uses verified source-cited learning units and needs editorial review."
        )
        logger.warning(
            "[bd-distill] using verified-source chapter fallback after provider failure "
            "run=%s chapter=%s error_type=%s",
            state["run_id"],
            ref["chapter_id"],
            type(error.__cause__).__name__
            if error.__cause__ is not None
            else type(error).__name__,
        )
    except errors.ChapterSynthesisOutputError as error:
        synthesis = domains.bd.distill.ai.synthesize.domain.fallback_chapter_synthesis(
            units
        )
        synthesis_review_flags.append(
            "The structured chapter response remained invalid after bounded schema repair. "
            "This guide uses the source-cited "
            "learning units; learning objectives and practice items were omitted and this section needs review."
        )
        logger.warning(
            "[bd-distill] using verified-source chapter fallback run=%s chapter=%s issue=%s",
            state["run_id"],
            ref["chapter_id"],
            type(error).__name__,
        )
    allowed_ids = set(ref["unit_ids"])
    citation_review_flags: list[str] = []
    synthesis, citation_flags = _ensure_chapter_citations(
        ref["chapter_id"],
        synthesis,
        allowed_ids,
    )
    citation_review_flags.extend(citation_flags)

    synthesis = synthesis.model_copy(
        update={
            "source_figures": [],
            "diagrams": [],
            "equations": [],
            "charts": [],
            "timelines": [],
            "maps": [],
        }
    )
    artifact = {
        "chapter_id": ref["chapter_id"],
        "title": chapter_input["title"],
        "structure_id": ref.get("structure_id", chapter_input.get("structure_id")),
        "part_index": ref["part_index"],
        "part_count": ref.get("part_count", 1),
        "first_page": ref["first_page"],
        "last_page": ref["last_page"],
        "section_path": ref["section_path"],
        "unit_ids": ref["unit_ids"],
        "synthesis": synthesis.model_dump(mode="json"),
        "citation_review_flags": list(dict.fromkeys(citation_review_flags)),
        "synthesis_review_flags": list(dict.fromkeys(synthesis_review_flags)),
        "visual_review_flags": [],
        "visuals_status": "pending",
    }
    await storage.write(
        ref["artifact_key"],
        domains.bd.distill.ai.domain.json_body(artifact),
        content_type=domains.bd.distill.ai.params.JSON_TYPE,
    )
    return {"synthesized_chapters": [ref]}
