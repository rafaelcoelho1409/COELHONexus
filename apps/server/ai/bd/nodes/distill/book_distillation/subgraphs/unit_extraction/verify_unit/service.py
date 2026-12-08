"""Assess whether exact source passages support extracted lesson candidates."""

from __future__ import annotations
import domains
from . import errors
from ....... import agents, graphs, skills

import json
import logging
from typing import Any


logger = logging.getLogger(__name__)


async def _repair_unverified_candidates(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    run_id: str,
    unit_id: str,
    page_number: int,
    source_text: str,
    candidates: list[dict[str, Any]],
    candidate_indexes: list[int],
) -> tuple[dict[int, dict[str, Any]], dict[int, Any]]:
    """Repair flagged lessons against their exact source chunk, then independently re-verify them."""
    selected = [candidates[index] for index in candidate_indexes]
    repair_payload = {
        "task": "Repair every lesson the evidence verifier could not support.",
        "physical_page": page_number,
        "markdown": source_text,
        "lesson_candidates": [
            {
                "candidate_index": index,
                **{
                    key: value
                    for key, value in candidate.items()
                    if key != "learning_unit_id"
                },
            }
            for index, candidate in zip(candidate_indexes, selected, strict=True)
        ],
        "response_retry": (
            "Return exactly one corrected lesson for each supplied candidate, in the same order. Preserve the original "
            "learning point when the source supports it; correct the claim, explanation, and exact evidence quotation "
            "to match the supplied page. Omit a lesson only if the page cannot support any corrected version. "
            "Do not add facts from outside this source chunk."
        ),
    }
    repair = None
    for attempt in range(
        agents.distill.learning_extractor.params.MAX_STRUCTURED_RESPONSE_ATTEMPTS
    ):
        payload = dict(repair_payload)
        if attempt:
            payload["response_retry"] += (
                " Return the valid LearningExtraction schema now."
            )
        with domains.settings.llm_counter.service.llm_context(
            ns="bd",
            run_id=run_id,
            node_id="learning_extractor",
            stage="quality_repair",
        ):
            result = await domains.settings.chat.service.resilient_ainvoke(
                lambda payload=payload: dependencies.learning_extractor.ainvoke(
                    {
                        "messages": [
                            {
                                "role": "user",
                                "content": json.dumps(payload, ensure_ascii=False),
                            }
                        ],
                        "files": skills.service.files_for("distill_learning_extractor"),
                    },
                    config={
                        "callbacks": [
                            domains.settings.llm_counter.service.LLMCounterCallback()
                        ],
                    },
                ),
                attempts=domains.bd.distill.ai.params.QUALITY_REPAIR_PROVIDER_ATTEMPTS,
                wait_base_s=domains.bd.distill.ai.params.AGENT_CALL_RETRY_WAIT_BASE_S,
            )
        repair = domains.bd.distill.ai.domain.learning_extraction_from_agent_result(
            result
        )
        if repair is not None and len(repair.lessons) == len(candidate_indexes):
            break
        repair = None
    if repair is None:
        return {}, {}

    repaired_candidates: dict[int, dict[str, Any]] = {}
    verifiable: list[tuple[int, dict[str, Any]]] = []
    for index, original, lesson in zip(
        candidate_indexes, selected, repair.lessons, strict=True
    ):
        repaired = {
            "learning_unit_id": original.get("learning_unit_id")
            or domains.bd.distill.ai.domain.stable_id(
                unit_id,
                str(index),
                str(original.get("claim") or ""),
            ),
            **lesson.model_dump(mode="json"),
        }
        if not all(
            quote.page_number == page_number
            and domains.bd.distill.ai.domain.quote_is_supported(
                quote.quote, source_text
            )
            for quote in lesson.evidence
        ):
            continue
        repaired_candidates[index] = repaired
        verifiable.append((index, repaired))
    if not verifiable:
        return {}, {}

    verification_payload = {
        "page_number": page_number,
        "lessons": [
            {
                key: value
                for key, value in candidate.items()
                if key != "learning_unit_id"
            }
            for _, candidate in verifiable
        ],
    }
    repaired_verdicts: dict[int, Any] = {}
    try:
        with domains.settings.llm_counter.service.llm_context(
            ns="bd",
            run_id=run_id,
            node_id="evidence_verifier",
            stage="quality_repair",
        ):
            result = await domains.settings.chat.service.resilient_ainvoke(
                lambda: dependencies.evidence_verifier.ainvoke(
                    {
                        "messages": [
                            {
                                "role": "user",
                                "content": json.dumps(
                                    verification_payload, ensure_ascii=False
                                ),
                            }
                        ],
                        "files": skills.service.files_for("distill_evidence_verifier"),
                    },
                    config={
                        "callbacks": [
                            domains.settings.llm_counter.service.LLMCounterCallback()
                        ],
                    },
                ),
                attempts=domains.bd.distill.ai.params.QUALITY_REPAIR_PROVIDER_ATTEMPTS,
                wait_base_s=domains.bd.distill.ai.params.AGENT_CALL_RETRY_WAIT_BASE_S,
            )
        review = domains.bd.distill.ai.domain.structured_model_from_agent_result(
            result,
            domains.bd.distill.ai.schemas.EvidenceReview,
        )
        if isinstance(review, domains.bd.distill.ai.schemas.EvidenceReview):
            repaired_verdicts = {
                verifiable[item.lesson_index][0]: item
                for item in review.verdicts
                if item.lesson_index < len(verifiable)
            }
    except Exception as error:  # noqa: BLE001 — keep source-checked repairs if optional re-verification fails.
        logger.warning(
            "[bd-distill] automatic lesson repair could not be re-verified run=%s page=%s error_type=%s",
            run_id,
            page_number,
            type(error).__name__,
        )
    return repaired_candidates, repaired_verdicts


async def verify_unit(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict[str, Any],
) -> dict[str, Any]:
    ref = state["unit_ref"]
    storage = dependencies.storage
    output_key = domains.bd.distill.ai.keys.learning_unit_key(
        state["book_id"], state["run_id"], ref["unit_id"]
    )
    if await storage.exists(output_key):
        artifact = json.loads(await storage.read_text(output_key))
        if (
            artifact.get("unit_id") != ref["unit_id"]
            or artifact.get("source_sha256") != ref["source_sha256"]
            or artifact.get("text_sha256") != ref["text_sha256"]
        ):
            raise ValueError(
                "an immutable learning-unit artifact has conflicting source content"
            )
        ref["learning_unit_ids"] = [
            item["learning_unit_id"] for item in artifact.get("lessons", [])
        ]
        ref["existing_artifact"] = True
        await graphs.service.report(
            dependencies.progress_callback,
            kind="unit_verification",
            status="done",
            unit_id=ref["unit_id"],
        )
        await graphs.service.report(
            dependencies.progress_callback,
            kind="unit",
            status="done",
            unit_id=ref["unit_id"],
            lesson_count=len(ref["learning_unit_ids"]),
        )
        return {"completed_units": [ref]}

    candidate_key = domains.bd.distill.ai.keys.extraction_candidate_key(
        state["book_id"],
        state["run_id"],
        ref["unit_id"],
    )
    candidate_artifact = json.loads(await storage.read_text(candidate_key))
    if (
        candidate_artifact.get("unit_id") != ref["unit_id"]
        or candidate_artifact.get("source_sha256") != ref["source_sha256"]
        or candidate_artifact.get("text_sha256") != ref["text_sha256"]
    ):
        raise ValueError(
            "an immutable extraction-candidate artifact has conflicting source content"
        )
    candidates = candidate_artifact.get("candidates", [])
    if not isinstance(candidates, list) or any(
        not isinstance(candidate, dict) for candidate in candidates
    ):
        raise ValueError(
            "the persisted extraction-candidate artifact has an invalid candidate list"
        )
    verdicts: dict[int, Any] = {}
    await graphs.service.report(
        dependencies.progress_callback,
        kind="activity",
        node="verify_unit",
        current_task=f"Checking lesson evidence on page {ref['page_number']}",
    )

    if candidates:
        verifier_files = skills.service.files_for("distill_evidence_verifier")
        try:
            payload = {
                "page_number": ref["page_number"],
                "lessons": [
                    {
                        key: value
                        for key, value in candidate.items()
                        if key != "learning_unit_id"
                    }
                    for candidate in candidates
                ],
            }
            with domains.settings.llm_counter.service.llm_context(
                ns="bd",
                run_id=state["run_id"],
                node_id="evidence_verifier",
                stage="distill",
            ):
                result = await domains.settings.chat.service.resilient_ainvoke(
                    lambda: dependencies.evidence_verifier.ainvoke(
                        {
                            "messages": [
                                {
                                    "role": "user",
                                    "content": json.dumps(payload, ensure_ascii=False),
                                }
                            ],
                            "files": verifier_files,
                        },
                        config={
                            "callbacks": [
                                domains.settings.llm_counter.service.LLMCounterCallback()
                            ],
                        },
                    ),
                    attempts=domains.bd.distill.ai.params.AGENT_CALL_ATTEMPTS,
                    wait_base_s=domains.bd.distill.ai.params.AGENT_CALL_RETRY_WAIT_BASE_S,
                )
            review = domains.bd.distill.ai.domain.structured_model_from_agent_result(
                result,
                domains.bd.distill.ai.schemas.EvidenceReview,
            )
            if not isinstance(review, domains.bd.distill.ai.schemas.EvidenceReview):
                raise errors.EvidenceReviewOutputError(
                    "the evidence verifier returned no valid EvidenceReview",
                )
            verdicts = {item.lesson_index: item for item in review.verdicts}
        except Exception as error:
            if domains.settings.chat.domain.is_provider_error(error):
                logger.warning(
                    "[bd-distill] evidence verifier provider failure stage=evidence_verifier "
                    "unit=%s page=%s kind=%s error_type=%s",
                    ref["unit_id"],
                    ref.get("page_number"),
                    domains.settings.chat.domain.classify_error(error),
                    type(error).__name__,
                )
                raise
            if not isinstance(error, errors.EvidenceReviewOutputError):
                logger.exception(
                    "[bd-distill] unexpected evidence verifier failure unit=%s page=%s error_type=%s",
                    ref.get("unit_id"),
                    ref.get("page_number"),
                    type(error).__name__,
                )
                raise
            logger.warning(
                "[bd-distill] evidence verifier returned invalid structured output; "
                "retaining cited lessons for review unit=%s page=%s error_type=%s",
                ref["unit_id"],
                ref.get("page_number"),
                type(error).__name__,
            )
            review_error = error
        else:
            review_error = None
    else:
        review_error = None

    repaired_candidates: dict[int, dict[str, Any]] = {}
    repaired_verdicts: dict[int, Any] = {}
    repair_error: str | None = None
    if candidates:
        unsupported_indexes = [
            index
            for index in range(len(candidates))
            if verdicts.get(index) is None or not verdicts[index].supported
        ]
        if unsupported_indexes:
            try:
                input_record = json.loads(await storage.read_text(ref["input_key"]))
                source_text = input_record.get("text")
                if (
                    not isinstance(source_text, str)
                    or domains.bd.distill.ai.domain.sha256_text(source_text)
                    != ref["text_sha256"]
                ):
                    raise ValueError(
                        "the source chunk failed its integrity check during automatic repair"
                    )
                (
                    repaired_candidates,
                    repaired_verdicts,
                ) = await _repair_unverified_candidates(
                    dependencies,
                    state["run_id"],
                    ref["unit_id"],
                    ref["page_number"],
                    source_text,
                    candidates,
                    unsupported_indexes,
                )
            except Exception as error:  # noqa: BLE001 — preserve originals as unverified when repair fails.
                repair_error = type(error).__name__
                logger.warning(
                    "[bd-distill] automatic source-grounded lesson repair failed unit=%s page=%s error_type=%s",
                    ref["unit_id"],
                    ref["page_number"],
                    repair_error,
                )

    review_flags = list(candidate_artifact.get("review_flags", []))
    if repaired_candidates:
        review_flags.append(
            f"Automatically repaired {len(repaired_candidates)} source-grounded lesson(s); exact quotations were "
            "checked and evidence review was retried."
        )
    if repair_error is not None:
        review_flags.append(
            f"Automatic source-grounded repair was unavailable ({repair_error})."
        )

    persisted_lessons = []
    unverified_count = 0
    for index, candidate in enumerate(candidates):
        is_repaired = index in repaired_candidates
        if is_repaired:
            candidate = repaired_candidates[index]
            verdicts.pop(index, None)
        verdict = repaired_verdicts.get(index) if is_repaired else verdicts.get(index)
        lesson_id = candidate.get("learning_unit_id")
        if not isinstance(lesson_id, str):
            lesson_id = domains.bd.distill.ai.domain.stable_id(
                ref["unit_id"], str(index), candidate["claim"]
            )
        persisted_lessons.append(
            {
                "learning_unit_id": lesson_id,
                **{
                    key: value
                    for key, value in candidate.items()
                    if key != "learning_unit_id"
                },
                "verification_status": "verified"
                if verdict is not None and verdict.supported
                else "unverified",
                "verification_note": (verdict.reason if verdict is not None else None),
            }
        )
        if verdict is None or not verdict.supported:
            unverified_count += 1
        if verdict is not None and not verdict.supported:
            review_flags.append(
                "An evidence reviewer could not confirm a source-grounded lesson; it was retained as unverified."
            )
        if verdict is None:
            review_flags.append(
                "A lesson has a source quote but no independent semantic evidence verdict."
            )

    if review_error is not None and unverified_count:
        review_flags.append(
            f"Evidence review was unavailable ({type(review_error).__name__}); "
            f"{unverified_count} lesson(s) remain unverified after automatic repair."
        )
    elif unverified_count:
        review_flags.append(
            f"{unverified_count} lesson(s) remain unverified after automatic repair and exact-quotation checks."
        )

    artifact = {
        key: candidate_artifact[key]
        for key in (
            "unit_id",
            "page_number",
            "processed_page_number",
            "source_key",
            "section_path",
            "source_sha256",
            "text_sha256",
            "source_char_range",
            "extraction_status",
            "omitted_material",
        )
        if key in candidate_artifact
    }
    artifact.update(
        {
            "lessons": persisted_lessons,
            "review_flags": sorted(set(review_flags)),
        }
    )
    await storage.write(
        output_key,
        domains.bd.distill.ai.domain.json_body(artifact),
        content_type=domains.bd.distill.ai.params.JSON_TYPE,
    )
    ref["learning_unit_ids"] = [item["learning_unit_id"] for item in persisted_lessons]
    await graphs.service.report(
        dependencies.progress_callback,
        kind="unit_verification",
        status="done",
        unit_id=ref["unit_id"],
    )
    await graphs.service.report(
        dependencies.progress_callback,
        kind="unit",
        status="done",
        unit_id=ref["unit_id"],
        lesson_count=len(persisted_lessons),
    )
    return {"completed_units": [ref]}
