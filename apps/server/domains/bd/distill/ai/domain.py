"""Pure transformations and validation rules for Book Distiller's Distill feature."""

from __future__ import annotations
from . import entities, params, patterns, schemas

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping
from json import JSONDecodeError, JSONDecoder, loads
from typing import Any

from json_repair import loads as json_repair_loads
from pydantic import BaseModel, ValidationError


def learning_extraction_from_agent_result(
    result: Any,
) -> schemas.LearningExtraction | None:
    """Read a typed extraction, recovering valid JSON when the agent omitted its structured field."""
    if not isinstance(result, dict):
        return None

    for candidate in (result.get("structured_response"), result.get("parsed")):
        extraction = _validate_learning_extraction(candidate)
        if extraction is not None:
            return extraction

    raw = result.get("raw")
    for message in [
        *(result.get("messages") or []),
        *([raw] if raw is not None else []),
    ]:
        for candidate in _tool_call_arguments(message):
            extraction = _validate_learning_extraction(candidate)
            if extraction is not None:
                return extraction
        content = _assistant_content(message)
        for candidate in _json_objects(content):
            extraction = _validate_learning_extraction(candidate)
            if extraction is not None:
                return extraction
    return None


def structured_model_from_agent_result(
    result: Any, response_model: type[BaseModel]
) -> BaseModel | None:
    """Validate a typed DeepAgent response, recovering a JSON object from assistant text if needed."""
    if isinstance(result, response_model):
        return result
    if isinstance(result, BaseModel):
        result = {"structured_response": result}
    if not isinstance(result, Mapping):
        return None
    candidates = [result.get("structured_response"), result.get("parsed")]
    if any(field in result for field in response_model.model_fields):
        candidates.append(result)
    raw = result.get("raw")
    for message in [
        *(result.get("messages") or []),
        *([raw] if raw is not None else []),
    ]:
        candidates.extend(_tool_call_arguments(message))
        candidates.extend(_json_objects(_assistant_content(message)))
    for candidate in candidates:
        if candidate is None:
            continue
        if isinstance(candidate, response_model):
            return candidate
        if isinstance(candidate, BaseModel):
            candidate = candidate.model_dump(mode="python")
        try:
            return response_model.model_validate(candidate)
        except ValidationError:
            continue
    return None


def report_review_from_agent_result(result: Any) -> schemas.ReportReviewOutput | None:
    """Recover a report review while validating every finding against the public schema.

    Some OpenAI-compatible providers include extra wrapper or metadata fields around
    structured output. Those fields are irrelevant to editorial findings, so retain
    only the schema fields while still rejecting malformed findings.
    """
    if isinstance(result, schemas.ReportReviewOutput):
        return result
    if isinstance(result, BaseModel):
        result = {"structured_response": result}
    if not isinstance(result, Mapping):
        return None

    candidates: list[Any] = [result.get("structured_response"), result.get("parsed")]
    if "findings" in result:
        candidates.append(result)
    raw = result.get("raw")
    for message in [
        *(result.get("messages") or []),
        *([raw] if raw is not None else []),
    ]:
        candidates.extend(_tool_call_arguments(message))
        candidates.extend(_json_objects(_assistant_content(message)))

    review_fields = ("severity", "area", "issue", "recommendation")
    for candidate in candidates:
        if isinstance(candidate, schemas.ReportReviewOutput):
            return candidate
        if isinstance(candidate, BaseModel):
            candidate = candidate.model_dump(mode="python")
        for _ in range(3):
            if not isinstance(candidate, Mapping) or "findings" in candidate:
                break
            nested = next(
                (
                    candidate.get(key)
                    for key in ("report_review", "review", "output", "result")
                    if isinstance(candidate.get(key), (Mapping, BaseModel))
                ),
                None,
            )
            if nested is None:
                break
            candidate = (
                nested.model_dump(mode="python")
                if isinstance(nested, BaseModel)
                else nested
            )
        if not isinstance(candidate, Mapping):
            continue

        findings = candidate.get("findings")
        if isinstance(findings, str):
            try:
                findings = loads(findings)
            except JSONDecodeError:
                continue
        if isinstance(findings, Mapping):
            findings = [findings]
        if not isinstance(findings, list):
            continue

        parsed_findings: list[schemas.ReportReviewFinding] = []
        for finding in findings:
            if isinstance(finding, str):
                try:
                    finding = loads(finding)
                except JSONDecodeError:
                    break
            if isinstance(finding, BaseModel):
                finding = finding.model_dump(mode="python")
            if not isinstance(finding, Mapping):
                break
            try:
                parsed_findings.append(
                    schemas.ReportReviewFinding.model_validate(
                        {key: finding.get(key) for key in review_fields}
                    ),
                )
            except ValidationError:
                break
        else:
            return schemas.ReportReviewOutput(findings=parsed_findings)
    return None


def chapter_synthesis_from_agent_result(result: Any) -> schemas.ChapterSynthesis | None:
    """Parse a chapter guide from provider output, including a single known wrapper object."""
    if isinstance(result, schemas.ChapterSynthesis):
        return result
    if isinstance(result, BaseModel):
        result = {"structured_response": result}
    if not isinstance(result, dict):
        return None

    for candidate in (result.get("structured_response"), result.get("parsed")):
        synthesis = _validate_chapter_synthesis(candidate)
        if synthesis is not None:
            return synthesis

    raw = result.get("raw")
    for message in [
        *(result.get("messages") or []),
        *([raw] if raw is not None else []),
    ]:
        for candidate in _tool_call_arguments(message):
            synthesis = _validate_chapter_synthesis(candidate)
            if synthesis is not None:
                return synthesis
        content = _assistant_content(message)
        for candidate in _json_objects(content):
            synthesis = _validate_chapter_synthesis(candidate)
            if synthesis is not None:
                return synthesis
    return None


def chapter_synthesis_validation_issues(result: Any) -> list[str]:
    """Return safe schema paths and error types for an invalid chapter response."""
    if isinstance(result, schemas.ChapterSynthesis):
        return []
    if isinstance(result, BaseModel):
        candidates: list[Any] = [result]
    elif isinstance(result, dict):
        candidates = [result.get("structured_response"), result.get("parsed")]
        raw = result.get("raw")
        for message in [
            *(result.get("messages") or []),
            *([raw] if raw is not None else []),
        ]:
            candidates.extend(_tool_call_arguments(message))
            candidates.extend(_json_objects(_assistant_content(message)))
    else:
        return ["no_valid_agent_response"]

    issues: list[str] = []
    for value in candidates:
        for candidate in _chapter_synthesis_candidates(value):
            try:
                schemas.ChapterGuideOutput.model_validate(candidate)
            except ValidationError as error:
                if _has_chapter_visual_fields(candidate):
                    try:
                        schemas.ChapterSynthesis.model_validate(candidate)
                    except ValidationError:
                        pass
                    else:
                        return []
                issues.extend(
                    f"{'.'.join(str(part) for part in item['loc']) or '$'}:{item['type']}"
                    for item in error.errors(include_input=False)
                )
            else:
                return []
    return list(dict.fromkeys(issues))[:20] or ["no_valid_json_object"]


def book_synthesis_from_agent_result(result: Any) -> schemas.BookSynthesis | None:
    """Parse a whole-book guide from provider output, including a known wrapper object."""
    if isinstance(result, schemas.BookSynthesis):
        return result
    if isinstance(result, BaseModel):
        result = {"structured_response": result}
    for candidate in _book_synthesis_output_candidates(result):
        synthesis = _validate_book_synthesis(candidate)
        if synthesis is not None:
            return synthesis
    return None


def book_synthesis_validation_issues(result: Any) -> list[str]:
    """Return safe schema paths/types for invalid model output without logging its content."""
    issues = []
    for value in _book_synthesis_output_candidates(result):
        for candidate in _book_synthesis_candidates(value):
            try:
                schemas.BookSynthesisOutput.model_validate(
                    _normalize_book_synthesis_output(candidate),
                )
            except ValidationError as error:
                issues.extend(
                    f"{'.'.join(str(part) for part in item['loc'])}:{item['type']}"
                    for item in error.errors(include_input=False)
                )
            else:
                return []
    return list(dict.fromkeys(issues)) or ["no_valid_json_object"]


def book_synthesis_output_from_agent_result(
    result: Any,
) -> schemas.BookSynthesisOutput | None:
    """Parse a bounded whole-book synthesis response from provider output."""
    for candidate in _book_synthesis_output_candidates(result):
        for unwrapped in _book_synthesis_candidates(candidate):
            try:
                return schemas.BookSynthesisOutput.model_validate(
                    _normalize_book_synthesis_output(unwrapped),
                )
            except ValidationError:
                continue
    return None


def _normalize_book_synthesis_output(value: Any) -> Any:
    """Normalize known provider shape drift while retaining strict schema validation."""
    if not isinstance(value, dict):
        return value

    normalized = dict(value)
    for alias, canonical in params.BOOK_SYNTHESIS_OUTPUT_ALIASES.items():
        if canonical not in normalized and alias in normalized:
            normalized[canonical] = normalized[alias]
        normalized.pop(alias, None)

    for field, label in params.BOOK_SYNTHESIS_OUTPUT_ITEMS.items():
        items = normalized.get(field)
        if not isinstance(items, list):
            continue
        normalized_items = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                normalized_items.append(item)
                continue
            normalized_item = dict(item)
            title = normalized_item.get("title")
            if not isinstance(title, str) or not title.strip():
                explanation = normalized_item.get("explanation")
                normalized_item["title"] = (
                    _book_synthesis_title(explanation)
                    if isinstance(explanation, str) and explanation.strip()
                    else f"{label} {index + 1}"
                )
            normalized_items.append(normalized_item)
        normalized[field] = normalized_items
    return normalized


def _book_synthesis_title(explanation: str) -> str:
    """Derive a readable short title from an explanation omitted by the model."""
    first_sentence = re.split(r"(?<=[.!?])\s+", explanation.strip(), maxsplit=1)[0]
    title = patterns._WHITESPACE_RE.sub(" ", first_sentence).strip(" -*\t\r\n")
    if len(title) > 100:
        title = title[:97].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return title or "Book insight"


def _validate_chapter_synthesis(value: Any) -> schemas.ChapterSynthesis | None:
    for candidate in _chapter_synthesis_candidates(value):
        try:
            guide = schemas.ChapterGuideOutput.model_validate(candidate)
        except ValidationError:
            if not _has_chapter_visual_fields(candidate):
                continue
            try:
                return schemas.ChapterSynthesis.model_validate(candidate)
            except ValidationError:
                continue
        return schemas.ChapterSynthesis.model_validate(guide.model_dump(mode="python"))
    return None


def _has_chapter_visual_fields(candidate: Mapping[str, Any]) -> bool:
    """Recognize legacy full-synthesis responses while enforcing the compact current contract."""
    return bool(
        {
            "source_figures",
            "diagrams",
            "equations",
            "charts",
            "timelines",
            "maps",
        }
        & candidate.keys()
    )


def _validate_book_synthesis(value: Any) -> schemas.BookSynthesis | None:
    for candidate in _book_synthesis_candidates(value):
        try:
            return schemas.BookSynthesis.model_validate(candidate)
        except ValidationError:
            continue
    return None


def _book_synthesis_output_candidates(result: Any) -> Iterator[Any]:
    if isinstance(result, BaseModel):
        yield result.model_dump(mode="python")
        return
    if not isinstance(result, Mapping):
        return

    yield result.get("structured_response")
    yield result.get("parsed")
    output_fields = set(schemas.BookSynthesisOutput.model_fields)
    accepted_root_fields = output_fields | set(params.BOOK_SYNTHESIS_OUTPUT_ALIASES)
    required_root_fields = output_fields - {"cross_chapter_connections"}
    has_connections = "cross_chapter_connections" in result or "connections" in result
    if (
        required_root_fields.issubset(result)
        and has_connections
        and set(result).issubset(accepted_root_fields)
    ):
        yield dict(result)
    raw = result.get("raw")
    for message in [
        *(result.get("messages") or []),
        *([raw] if raw is not None else []),
    ]:
        yield from _tool_call_arguments(message)
        yield from _json_objects(_assistant_content(message))


def _chapter_synthesis_candidates(value: Any) -> Iterator[dict[str, Any]]:
    """Yield the root response and unwrap only a single recognized provider envelope."""
    candidate = value
    for _ in range(4):
        if isinstance(candidate, BaseModel):
            candidate = candidate.model_dump(mode="python")
        if not isinstance(candidate, dict):
            return
        yield candidate
        if len(candidate) != 1:
            return
        key, nested = next(iter(candidate.items()))
        if key not in {
            "chapter",
            "data",
            "output",
            "response",
            "result",
            "section",
            "synthesis",
        }:
            return
        if isinstance(nested, BaseModel):
            nested = nested.model_dump(mode="python")
        if not isinstance(nested, dict):
            return
        candidate = nested


def _book_synthesis_candidates(value: Any) -> Iterator[dict[str, Any]]:
    """Yield the root response and unwrap one recognized whole-book response envelope."""
    candidate = value
    for _ in range(4):
        if isinstance(candidate, BaseModel):
            candidate = candidate.model_dump(mode="python")
        if not isinstance(candidate, dict):
            return
        yield candidate
        if len(candidate) != 1:
            return
        key, nested = next(iter(candidate.items()))
        if key not in {"book", "output", "result", "synthesis"}:
            return
        if isinstance(nested, BaseModel):
            nested = nested.model_dump(mode="python")
        if not isinstance(nested, dict):
            return
        candidate = nested


def _validate_learning_extraction(value: Any) -> schemas.LearningExtraction | None:
    if value is None:
        return None
    try:
        return schemas.LearningExtraction.model_validate(value)
    except ValidationError:
        return None


def _assistant_content(message: Any) -> str | None:
    if isinstance(message, dict):
        role = message.get("role") or message.get("type")
        content = message.get("content")
    else:
        role = getattr(message, "type", None)
        content = getattr(message, "content", None)
    if role not in {"assistant", "ai", "AIMessage"}:
        return None
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            item["text"]
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        ]
        return "\n".join(parts) if parts else None
    return None


def _tool_call_arguments(message: Any) -> Iterator[dict[str, Any]]:
    tool_calls = (
        message.get("tool_calls")
        if isinstance(message, dict)
        else getattr(message, "tool_calls", None)
    )
    for call in tool_calls or []:
        if not isinstance(call, dict):
            continue
        arguments = call.get("args")
        if isinstance(arguments, dict):
            yield arguments
            continue
        function = call.get("function")
        arguments = function.get("arguments") if isinstance(function, dict) else None
        if isinstance(arguments, dict):
            yield arguments
        elif isinstance(arguments, str):
            try:
                value = loads(arguments)
            except JSONDecodeError:
                continue
            if isinstance(value, dict):
                yield value

    additional = (
        message.get("additional_kwargs")
        if isinstance(message, dict)
        else getattr(message, "additional_kwargs", None)
    ) or {}
    calls = additional.get("tool_calls") if isinstance(additional, dict) else None
    for call in calls or []:
        function = call.get("function") if isinstance(call, dict) else None
        arguments = function.get("arguments") if isinstance(function, dict) else None
        if isinstance(arguments, dict):
            yield arguments
        elif isinstance(arguments, str):
            try:
                value = loads(arguments)
            except JSONDecodeError:
                continue
            if isinstance(value, dict):
                yield value


def _json_objects(content: str | None) -> Iterator[dict[str, Any]]:
    if not content:
        return
    try:
        repaired = json_repair_loads(content)
    except Exception:  # noqa: BLE001 — strict parsing below can still recover a later JSON object.
        repaired = None
    if isinstance(repaired, dict):
        yield repaired
    decoder = JSONDecoder()
    for start, character in enumerate(content):
        if character != "{":
            continue
        try:
            value, _ = decoder.raw_decode(content[start:])
        except JSONDecodeError:
            continue
        if isinstance(value, dict):
            yield value


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def canonical_sha256(value: dict[str, Any]) -> str:
    """Hash a JSON-compatible mapping using the stable Distill serialization format."""
    body = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return sha256_text(body)


def json_body(value: Any) -> str:
    """Serialize a Distill artifact using stable, compact JSON."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def graph_identity(state: Mapping[str, Any]) -> dict[str, Any]:
    """Project run identity fields into LangGraph fan-out payloads."""
    return {
        key: state[key]
        for key in (
            "book_id",
            "run_id",
            "extraction_run_id",
            "ingestion_ai_run_id",
            "source_manifest_key",
            "source_manifest_sha256",
            "ingestion_ai_manifest_key",
            "ingestion_ai_manifest_sha256",
            "content_selection_key",
            "content_selection_sha256",
            "content_selection_revision",
            "expected_page_count",
            "selected_page_count",
            "run_created_at",
        )
        if key in state
    }


def failure_context(
    error: Exception,
    progress: Mapping[str, Any],
    *,
    provider_kind: str,
    failed_at: float,
) -> dict[str, Any]:
    """Capture safe node/provider diagnostics without persisting exception bodies."""
    node_status = progress.get("node_status")
    node_status = node_status if isinstance(node_status, Mapping) else {}
    node = progress.get("current_node")
    failed_nodes = [name for name, status in node_status.items() if status == "failed"]
    if failed_nodes:
        node = node if node in failed_nodes else failed_nodes[-1]
    else:
        for note in getattr(error, "__notes__", ()):
            match = re.search(r"During task with name ['\"]([^'\"]+)['\"]", note)
            if match:
                node = match.group(1)
                break
    task = (
        progress.get("current_task") if progress.get("current_node") == node else None
    )
    active_tasks = progress.get("active_tasks")
    if (
        not isinstance(task, str)
        and isinstance(active_tasks, Mapping)
        and isinstance(node, str)
    ):
        task = active_tasks.get(node)
    status_code = getattr(error, "status_code", None)
    if type(status_code) is not int or not 100 <= status_code <= 599:
        status_code = None
    return {
        "node": node[:100] if isinstance(node, str) else None,
        "task": task[:240] if isinstance(task, str) else None,
        "error_type": type(error).__name__[:120],
        "provider_kind": provider_kind,
        "status_code": status_code,
        "failed_at": failed_at,
    }


def stable_id(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:24]


def clean_numbered_chapter_title(value: str) -> str:
    """Trim a prose sentence accidentally appended to a long numbered heading.

    This intentionally handles only long, numbered chapter headings with a clear
    sentence boundary, a short heading phrase, and a substantial prose tail.
    Ordinary long titles and unnumbered headings are preserved verbatim.
    """
    normalized = " ".join(value.split())
    if len(normalized) <= 120:
        return value
    match = patterns._NUMBERED_CHAPTER_PREFIX.match(normalized)
    if match is None:
        return value
    heading_text = match.group("title")
    for boundary in patterns._HEADING_SENTENCE_END.finditer(heading_text):
        title_end = boundary.end()
        candidate = heading_text[:title_end].strip()
        body = heading_text[title_end:].strip()
        title_words = candidate.rstrip(".!?\"'”’)]").split()
        body_words = body.split()
        if (
            len(candidate) <= 100
            and 2 <= len(title_words) <= 14
            and len(body_words) >= 8
        ):
            return f"{match.group('prefix').strip()} {candidate}"
    return value


def chapter_structure_id(
    title: str,
    section_path: Iterable[str],
    first_page: int,
    last_page: int,
    *,
    source_entry_id: str | None = None,
    chapter_order: int | None = None,
) -> str:
    """Return one stable identity for a source chapter, independent of its display title."""
    normalized_title = _normalize_source_quote(title).casefold()
    normalized_path = tuple(
        _normalize_source_quote(item).casefold() for item in section_path
    )
    identity = ["source-chapter"]
    if source_entry_id:
        identity.extend(("contents-entry", source_entry_id))
    else:
        identity.extend(("heading", normalized_title))
        if chapter_order is not None:
            identity.extend(("order", str(chapter_order)))
    identity.extend((*normalized_path, str(first_page), str(last_page)))
    return stable_id(*identity)


def source_heading_offsets(
    markdown: str,
    title: str,
    *,
    allow_prefix: bool = False,
) -> list[int]:
    """Find exact headings or a cleaned title at the start of a run-on heading."""
    normalized_title = _normalize_source_quote(title).casefold()
    if not normalized_title:
        return []

    offsets = []
    line_offset = 0
    lines = markdown.splitlines(keepends=True)
    for start_index, raw_line in enumerate(lines):
        line = raw_line.rstrip("\r\n")
        stripped = line.strip()
        if not stripped:
            line_offset += len(raw_line)
            continue

        heading_offset = line_offset + len(line) - len(line.lstrip())
        candidate_lines = []
        for end_index in range(start_index, min(start_index + 4, len(lines))):
            candidate_line = lines[end_index].rstrip("\r\n").strip()
            if not candidate_line:
                break
            candidate_line = re.sub(r"^#{1,6}\s+", "", candidate_line)
            candidate_lines.append(candidate_line)
            candidate = _normalize_source_quote(" ".join(candidate_lines)).casefold()
            if candidate == normalized_title:
                offsets.append(heading_offset)
                break
            if (
                allow_prefix
                and candidate.startswith(normalized_title)
                and len(candidate) > len(normalized_title)
                and candidate[len(normalized_title)] in " \t:—–-"
            ):
                offsets.append(heading_offset)
                break
            if len(candidate) > len(
                normalized_title
            ) or not normalized_title.startswith(candidate):
                break
        line_offset += len(raw_line)
    return offsets


def split_source_page(
    markdown: str,
    *,
    page_number: int,
    source_key: str,
    source_sha256: str,
    section_path: list[str],
    section_changes: list[tuple[int, list[str]]] | None = None,
    max_chars: int = params.MAX_SOURCE_UNIT_CHARS,
) -> list[tuple[entities.UnitRef, str]]:
    """Split one page at whitespace boundaries, retaining physical-page offsets and provenance."""
    if max_chars < 100:
        raise ValueError("max_chars must be at least 100")
    pieces: list[tuple[entities.UnitRef, str]] = []
    part = 0
    changes = sorted(section_changes or [], key=lambda item: item[0])
    segments = []
    segment_start = 0
    active_path = list(section_path)
    for change_offset, change_path in changes:
        if change_offset < segment_start or change_offset > len(markdown):
            continue
        if change_offset > segment_start:
            segments.append((segment_start, change_offset, active_path))
        segment_start = change_offset
        active_path = list(change_path)
    if segment_start < len(markdown):
        segments.append((segment_start, len(markdown), active_path))

    for segment_start, segment_end, segment_path in segments:
        start = segment_start
        while start < segment_end:
            while start < segment_end and markdown[start].isspace():
                start += 1
            if start >= segment_end:
                break
            end = min(start + max_chars, segment_end)
            if end < segment_end:
                boundary = max(
                    markdown.rfind("\n\n", start, end),
                    markdown.rfind(" ", start, end),
                    markdown.rfind("\n", start, end),
                )
                if boundary > start + max_chars // 2:
                    end = boundary
            text = markdown[start:end].strip()
            if not text:
                start = max(end, start + 1)
                continue
            actual_start = markdown.find(text, start, end)
            actual_end = actual_start + len(text)
            unit_id = stable_id(
                str(page_number), str(part), source_sha256, sha256_text(text)
            )
            ref: entities.UnitRef = {
                "unit_id": unit_id,
                "input_key": "",
                "page_number": page_number,
                "section_path": list(segment_path),
                "source_sha256": source_sha256,
                "text_sha256": sha256_text(text),
                "char_start": actual_start,
                "char_end": actual_end,
            }
            pieces.append((ref, text))
            start = actual_end
            part += 1
    return pieces


def _normalize_source_quote(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).translate(
        patterns._QUOTE_TRANSLATION
    )
    normalized = patterns._SOFT_HYPHEN_RE.sub("", normalized)
    normalized = patterns._LINE_HYPHEN_RE.sub("", normalized)
    return patterns._WHITESPACE_RE.sub(" ", normalized).strip()


def quote_is_supported(quote: str, source_text: str) -> bool:
    """Match citations across PDF line wraps and equivalent Unicode punctuation."""
    normalized_quote = _normalize_source_quote(quote)
    normalized_source = _normalize_source_quote(source_text)
    return bool(normalized_quote) and normalized_quote in normalized_source


def _all_source_refs(report: schemas.StudyGuideDocument):
    yield from report.central_thesis_source_refs
    for lesson in [
        *report.key_takeaways,
        *report.cross_chapter_connections,
        *report.limitation_notes,
    ]:
        yield from lesson.source_refs
    for chapter in report.chapters:
        yield from chapter.overview_source_refs
        for lesson in [*chapter.lessons, *chapter.open_questions]:
            yield from lesson.source_refs
        for objective in chapter.learning_objectives:
            yield from objective.source_refs
        for item in chapter.practice_items:
            yield from item.source_refs
        for figure in chapter.source_figures:
            yield from figure.source_refs
        for timeline in chapter.timelines:
            for event in timeline.events:
                yield from event.source_refs
    if report.decision_brief is not None:
        yield from report.decision_brief.recommendation.source_refs
        for option in report.decision_brief.options:
            yield from option.source_refs
        for action in report.decision_brief.action_plan:
            yield from action.source_refs


def _all_evidence_quotes(report: schemas.StudyGuideDocument):
    for reference in _all_source_refs(report):
        yield reference.page_number, reference.quote
    for diagram in report.diagrams:
        for node in diagram.nodes:
            yield from ((quote.page_number, quote.quote) for quote in node.evidence)
        for edge in diagram.edges:
            yield from ((quote.page_number, quote.quote) for quote in edge.evidence)
    for equation in report.equations:
        yield from ((quote.page_number, quote.quote) for quote in equation.evidence)
    charts = [
        *report.charts,
        *(chart for chapter in report.chapters for chart in chapter.charts),
    ]
    for chart in charts:
        for row in chart.dataset.rows:
            yield from ((quote.page_number, quote.quote) for quote in row.evidence)
    maps = [
        *report.maps,
        *(map_spec for chapter in report.chapters for map_spec in chapter.maps),
    ]
    for map_spec in maps:
        for feature in map_spec.geojson.features:
            yield from (
                (quote.page_number, quote.quote)
                for quote in feature.properties.evidence
            )


def assess_report_structure(
    report: schemas.StudyGuideDocument,
    *,
    expected_page_count: int,
    expected_page_numbers: list[int] | None = None,
    source_pages: list[dict],
    source_text_by_page: dict[int, str],
) -> schemas.StructuralQuality:
    """Check report coverage and each citation against the pinned normalized source pages."""
    if expected_page_count < 1:
        raise ValueError("expected_page_count must be positive")
    errors: list[str] = []
    expected_pages = set(expected_page_numbers or range(1, expected_page_count + 1))
    if not expected_pages or any(
        type(number) is not int or number < 1 or number > expected_page_count
        for number in expected_pages
    ):
        raise ValueError(
            "expected_page_numbers must be non-empty physical page numbers in range"
        )
    pages = {
        page["page_number"]: page
        for page in source_pages
        if type(page.get("page_number")) is int
    }
    if len(pages) != len(source_pages):
        errors.append("source_page_manifest_has_invalid_or_duplicate_page_numbers")
    if set(pages) != expected_pages:
        errors.append("source_page_manifest_does_not_cover_expected_page_range")
    for chapter in report.chapters:
        for figure in chapter.source_figures:
            source_page = pages.get(figure.page_number)
            source_text = source_text_by_page.get(figure.page_number)
            if (
                source_page is None
                or figure.figure_name not in source_page.get("figures", [])
                or source_text is None
                or not quote_is_supported(figure.caption, source_text)
            ):
                errors.append("report_source_figure_has_unverified_identity_or_caption")

    research = report.research_context
    research_ids = [source.source_id for source in research.sources]
    research_urls = [source.url for source in research.sources]
    if len(research_ids) != len(set(research_ids)):
        errors.append("research_source_ids_are_not_unique")
    if len(research_urls) != len(set(research_urls)):
        errors.append("research_source_urls_are_not_unique")
    if research.status == "complete" and not research.sources:
        errors.append("complete_research_context_has_no_sources")
    # A partial external-search failure is marked unavailable while preserving
    # sources collected successfully from the other chapters.
    if (
        research.status in {"disabled", "no_results", "unsupported_provider"}
        and research.sources
    ):
        errors.append("research_sources_have_an_inconsistent_status")
    research_source_ids = set(research_ids)
    research_sources_by_id = {source.source_id: source for source in research.sources}
    if any(
        not finding.source_ids or set(finding.source_ids) - research_source_ids
        for finding in research.findings
    ):
        errors.append("research_finding_references_an_unknown_external_source")
    verified_external_ids = set()
    for finding in research.findings:
        quote_source_ids = {item.source_id for item in finding.evidence_quotes}
        if (
            not finding.evidence_quotes
            or quote_source_ids != set(finding.source_ids)
            or any(
                item.source_id not in research_sources_by_id
                or research_sources_by_id[item.source_id].full_text_sha256 is None
                for item in finding.evidence_quotes
            )
        ):
            errors.append("research_finding_lacks_verified_full_source_evidence")
        else:
            verified_external_ids.update(quote_source_ids)
    if research.findings and research.status not in {"complete", "unavailable"}:
        errors.append("research_findings_have_an_inconsistent_status")
    if report.decision_brief is not None:
        decision_external_ids = set(
            report.decision_brief.recommendation.external_source_ids
        )
        for item in [
            *report.decision_brief.options,
            *report.decision_brief.action_plan,
        ]:
            decision_external_ids.update(item.external_source_ids)
        if decision_external_ids - verified_external_ids:
            errors.append(
                "decision_brief_references_external_sources_without_verified_findings"
            )

    substantive_pages = {
        number
        for number, page in pages.items()
        if page.get("disposition") != "discarded_blank"
    }
    covered_pages = set(report.covered_pages)
    covered_substantive = substantive_pages & covered_pages
    uncovered = sorted(substantive_pages - covered_pages)
    coverage_rate = (
        len(covered_substantive) / len(substantive_pages) if substantive_pages else 1.0
    )
    accounted_pages = covered_pages | set(report.uncovered_pages)
    if covered_pages & set(report.uncovered_pages):
        errors.append("report_page_coverage_sets_overlap")
    if accounted_pages != expected_pages:
        errors.append("report_page_coverage_does_not_account_for_every_page")
    if set(report.covered_pages) - expected_pages:
        errors.append("report_contains_out_of_range_covered_pages")

    references = list(_all_source_refs(report))
    citation_errors: list[str] = []
    for ref in references:
        source_page = pages.get(ref.page_number)
        if (
            ref.book_id != report.book_id
            or ref.extraction_run_id != report.extraction_run_id
            or ref.ingestion_ai_run_id != report.ingestion_ai_run_id
            or source_page is None
            or ref.source_key != source_page.get("source_key")
            or ref.source_sha256 != source_page.get("source_sha256")
        ):
            citation_errors.append("source_reference_does_not_match_pinned_page")
    if citation_errors:
        errors.extend(sorted(set(citation_errors)))

    quotes = list(_all_evidence_quotes(report))
    supported_quotes = 0
    for page_number, quote in quotes:
        source_text = source_text_by_page.get(page_number)
        if source_text is not None and quote_is_supported(quote, source_text):
            supported_quotes += 1
    if supported_quotes != len(quotes):
        errors.append("one_or_more_evidence_quotes_do_not_resolve_to_source_text")

    unverified_count = sum(
        lesson.verification_status != "verified"
        for lesson in [
            *report.key_takeaways,
            *report.cross_chapter_connections,
            *report.limitation_notes,
            *(
                lesson
                for chapter in report.chapters
                for lesson in [*chapter.lessons, *chapter.open_questions]
            ),
        ]
    )
    return schemas.StructuralQuality(
        expected_page_count=expected_page_count,
        selected_page_count=len(expected_pages),
        excluded_page_count=expected_page_count - len(expected_pages),
        substantive_page_count=len(substantive_pages),
        covered_substantive_pages=len(covered_substantive),
        page_coverage_rate=coverage_rate,
        source_reference_count=len(references),
        valid_source_reference_count=len(references) - len(citation_errors),
        evidence_quote_count=len(quotes),
        supported_evidence_quote_count=supported_quotes,
        unverified_lesson_count=unverified_count,
        uncovered_substantive_pages=uncovered,
        citation_integrity_passed=not citation_errors and set(pages) == expected_pages,
        quote_support_passed=supported_quotes == len(quotes),
        errors=sorted(set(errors)),
    )


def evidence_page_numbers(report: schemas.StudyGuideDocument) -> list[int]:
    """Return sorted unique pages needed to validate all report evidence."""
    pages = {page_number for page_number, _ in _all_evidence_quotes(report)}
    pages.update(
        figure.page_number
        for chapter in report.chapters
        for figure in chapter.source_figures
    )
    return sorted(pages)


def _mean(values: Iterable[float]) -> float | None:
    samples = list(values)
    return round(sum(samples) / len(samples), 2) if samples else None


def aggregate_human_reviews(reviews: list[schemas.HumanLearningReview]) -> dict:
    """Summarize paired reviews and apply the initial small-beta gate."""
    reviews_by_book: dict[str, list[schemas.HumanLearningReview]] = {}
    for review in reviews:
        reviews_by_book.setdefault(review.book_id, []).append(review)

    per_book = {}
    for book_id, book_reviews in sorted(reviews_by_book.items()):
        source_comprehension = _mean(
            review.source_comprehension_score for review in book_reviews
        )
        guide_comprehension = _mean(
            review.guide_comprehension_score for review in book_reviews
        )
        source_recall = _mean(
            review.source_delayed_recall_score for review in book_reviews
        )
        guide_recall = _mean(
            review.guide_delayed_recall_score for review in book_reviews
        )
        per_book[book_id] = {
            "review_count": len(book_reviews),
            "coverage_rating": _mean(review.coverage_rating for review in book_reviews),
            "citation_accuracy_rating": _mean(
                review.citation_accuracy_rating for review in book_reviews
            ),
            "clarity_rating": _mean(review.clarity_rating for review in book_reviews),
            "usefulness_rating": _mean(
                review.usefulness_rating for review in book_reviews
            ),
            "comprehension_delta": None
            if source_comprehension is None or guide_comprehension is None
            else round(
                guide_comprehension - source_comprehension,
                2,
            ),
            "delayed_recall_delta": None
            if source_recall is None or guide_recall is None
            else round(
                guide_recall - source_recall,
                2,
            ),
            "time_saved_rate": _mean(
                (review.source_reading_minutes - review.guide_reading_minutes)
                / review.source_reading_minutes
                for review in book_reviews
            ),
            "unsupported_claim_count": sum(
                len(review.unsupported_claims) for review in book_reviews
            ),
            "missed_topic_count": sum(
                len(review.missed_topics) for review in book_reviews
            ),
        }

    # Weight books equally so a large number of reviews for one title cannot
    # dominate the results for the rest of the pilot set.
    source_comprehension = _mean(
        _mean(review.source_comprehension_score for review in group)
        for group in reviews_by_book.values()
    )
    guide_comprehension = _mean(
        _mean(review.guide_comprehension_score for review in group)
        for group in reviews_by_book.values()
    )
    source_recall = _mean(
        _mean(review.source_delayed_recall_score for review in group)
        for group in reviews_by_book.values()
    )
    guide_recall = _mean(
        _mean(review.guide_delayed_recall_score for review in group)
        for group in reviews_by_book.values()
    )
    saved = _mean(book["time_saved_rate"] for book in per_book.values())
    rating_means = {
        field: _mean(book[field] for book in per_book.values())
        for field in (
            "coverage_rating",
            "citation_accuracy_rating",
            "clarity_rating",
            "usefulness_rating",
        )
    }
    means = {
        **rating_means,
        "source_comprehension_score": source_comprehension,
        "guide_comprehension_score": guide_comprehension,
        "source_delayed_recall_score": source_recall,
        "guide_delayed_recall_score": guide_recall,
        "guide_transfer_score": _mean(
            review.guide_transfer_score for review in reviews
        ),
        "time_saved_rate": saved,
        "comprehension_delta": None
        if source_comprehension is None or guide_comprehension is None
        else round(
            guide_comprehension - source_comprehension,
            2,
        ),
        "delayed_recall_delta": None
        if source_recall is None or guide_recall is None
        else round(
            guide_recall - source_recall,
            2,
        ),
    }
    no_critical_review_findings = all(
        book["unsupported_claim_count"] == 0 for book in per_book.values()
    )
    each_book_meets_quality_floor = all(
        book["coverage_rating"] is not None
        and book["coverage_rating"] >= params.MIN_COVERAGE_RATING
        and book["citation_accuracy_rating"] is not None
        and book["citation_accuracy_rating"] >= params.MIN_CITATION_RATING
        and book["clarity_rating"] is not None
        and book["clarity_rating"] >= params.MIN_CLARITY_RATING
        and book["usefulness_rating"] is not None
        and book["usefulness_rating"] >= params.MIN_USEFULNESS_RATING
        and book["comprehension_delta"] is not None
        and book["comprehension_delta"] >= -params.MAX_LEARNING_SCORE_REGRESSION
        and book["delayed_recall_delta"] is not None
        and book["delayed_recall_delta"] >= -params.MAX_LEARNING_SCORE_REGRESSION
        and book["time_saved_rate"] is not None
        and book["time_saved_rate"] > 0
        and book["unsupported_claim_count"] == 0
        for book in per_book.values()
    )
    eligible = (
        len(reviews_by_book) >= params.MIN_REVIEWED_BOOKS
        and means["coverage_rating"] is not None
        and means["coverage_rating"] >= params.MIN_COVERAGE_RATING
        and means["citation_accuracy_rating"] is not None
        and means["citation_accuracy_rating"] >= params.MIN_CITATION_RATING
        and means["clarity_rating"] is not None
        and means["clarity_rating"] >= params.MIN_CLARITY_RATING
        and means["usefulness_rating"] is not None
        and means["usefulness_rating"] >= params.MIN_USEFULNESS_RATING
        and means["comprehension_delta"] is not None
        and means["comprehension_delta"] >= -params.MAX_LEARNING_SCORE_REGRESSION
        and means["delayed_recall_delta"] is not None
        and means["delayed_recall_delta"] >= -params.MAX_LEARNING_SCORE_REGRESSION
        and means["time_saved_rate"] is not None
        and means["time_saved_rate"] > 0
        and no_critical_review_findings
        and each_book_meets_quality_floor
    )
    return {
        "review_count": len(reviews),
        "reviewed_book_count": len(reviews_by_book),
        "per_book": per_book,
        "means": means,
        "unsupported_claim_count": sum(
            len(review.unsupported_claims) for review in reviews
        ),
        "missed_topic_count": sum(len(review.missed_topics) for review in reviews),
        "small_beta_gate_passed": eligible,
    }


def external_quote_is_supported(quote: str, source_text: str) -> bool:
    """Require an external evidence quote to occur verbatim, allowing only whitespace changes."""
    normalized_quote = patterns._WHITESPACE_RE.sub(" ", quote).strip()
    normalized_source = patterns._WHITESPACE_RE.sub(" ", source_text).strip()
    return bool(normalized_quote) and normalized_quote in normalized_source


def group_by_section(
    refs: Iterable[entities.UnitRef],
) -> list[tuple[tuple[str, ...], list[entities.UnitRef]]]:
    groups: dict[tuple[str, ...], list[entities.UnitRef]] = {}
    for ref in refs:
        path = tuple(part.strip() for part in ref["section_path"] if part.strip()) or (
            "Unassigned material",
        )
        groups.setdefault(path, []).append(ref)
    return sorted(
        groups.items(), key=lambda item: min(ref["page_number"] for ref in item[1])
    )


def _repeated_parent_chapter_entries(
    entries: list[tuple[int, dict[str, Any]]],
    book_title: str,
) -> tuple[set[str], set[str]]:
    """Recognize repeated parent headings above distinct chapter headings.

    Format backends can repeat one top-level title for each source unit. When that repeated title
    owns multiple distinct child headings, the children are the useful chapter boundaries even
    when their labels do not use words such as "Chapter" or a number prefix.
    """
    by_level: dict[int, list[dict[str, Any]]] = {}
    for _index, entry in entries:
        level = entry.get("level")
        if type(level) is int:
            by_level.setdefault(level, []).append(entry)

    title_key = _structure_title_key(book_title)
    for level, parent_rows in sorted(by_level.items()):
        if level >= 8 or len(parent_rows) < 3:
            continue
        title_counts: dict[str, list[dict[str, Any]]] = {}
        for entry in parent_rows:
            key = _structure_title_key(str(entry.get("title") or ""))
            if key:
                title_counts.setdefault(key, []).append(entry)

        preferred = title_counts.get(title_key, []) if title_key else []
        dominant = max(title_counts.values(), key=len, default=[])
        parent_group = preferred if len(preferred) >= len(dominant) * 0.6 else dominant
        parent_ids = {
            entry.get("entry_id")
            for entry in parent_group
            if isinstance(entry.get("entry_id"), str) and entry.get("entry_id")
        }
        parent_pages = {
            entry.get("source_page_number")
            for entry in parent_group
            if type(entry.get("source_page_number")) is int
        }
        if (
            len(parent_group) < 3
            or len(parent_pages) < 3
            or len(parent_group) * 5 < len(parent_rows) * 3
        ):
            continue

        children = [
            entry
            for entry in by_level.get(level + 1, [])
            if entry.get("parent_entry_id") in parent_ids
        ]
        distinct_child_titles = {
            _structure_title_key(str(entry.get("title") or ""))
            for entry in children
            if _structure_title_key(str(entry.get("title") or ""))
        }
        distinct_child_pages = {
            entry.get("source_page_number")
            for entry in children
            if type(entry.get("source_page_number")) is int
        }
        if (
            len(children) * 2 < len(parent_group)
            or len(distinct_child_titles) < 3
            or len(distinct_child_pages) < 3
        ):
            continue
        child_ids = {
            entry.get("entry_id")
            for entry in children
            if isinstance(entry.get("entry_id"), str) and entry.get("entry_id")
        }
        if parent_ids and child_ids:
            return parent_ids, child_ids
    return set(), set()


def _sequential_numbered_content_entry_ids(
    entries: list[tuple[int, dict[str, Any]]],
    excluded_entry_ids: set[str] | None = None,
    book_title: str = "",
) -> set[str]:
    """Keep unpunctuated numeric headings only when several entries establish a sequence."""
    excluded_entry_ids = excluded_entry_ids or set()
    title_key = _structure_title_key(book_title)
    by_level: dict[int, dict[int, str]] = {}
    for _index, entry in entries:
        level = entry.get("level")
        entry_id = entry.get("entry_id")
        title = entry.get("title")
        if (
            type(level) is not int
            or not isinstance(entry_id, str)
            or entry_id in excluded_entry_ids
            or not isinstance(title, str)
            or (title_key and _structure_title_key(title) == title_key)
        ):
            continue
        match = patterns._DISTILL_NUMBERED_TITLE.match(title.strip())
        if match is None or patterns._DISTILL_NUMBERED_CHAPTER_TITLE.match(
            title.strip()
        ):
            continue
        by_level.setdefault(level, {}).setdefault(int(match.group(1)), entry_id)

    selected: set[str] = set()
    for numbered_by_value in by_level.values():
        sequence = []
        for expected in range(1, max(numbered_by_value, default=0) + 1):
            entry_id = numbered_by_value.get(expected)
            if entry_id is None:
                break
            sequence.append(entry_id)
        if len(sequence) >= 3:
            selected.update(sequence)
    return selected


def processed_contents_structure(
    contents: list[dict[str, Any]],
    pages: list[dict[str, Any]],
    book_title: str = "",
) -> tuple[dict[int, list[str]], list[dict[str, Any]], list[str]]:
    """Derive Distill section paths and chapter ranges from the displayed processed-book contents."""
    page_rows = sorted(
        (
            page
            for page in pages
            if type(page.get("source_page_number")) is int
            and type(page.get("processed_page_number")) is int
        ),
        key=lambda page: page["processed_page_number"],
    )
    if not page_rows:
        return {}, [], []

    page_by_source_number = {page["source_page_number"]: page for page in page_rows}

    entries = [
        (index, entry)
        for index, entry in enumerate(contents)
        if isinstance(entry.get("title"), str)
        and entry["title"].strip()
        and type(entry.get("processed_page_number")) is int
        and type(entry.get("source_page_number")) is int
    ]
    entries.sort(key=lambda row: (row[1]["processed_page_number"], row[0]))

    repeated_parent_ids, promoted_child_ids = _repeated_parent_chapter_entries(
        entries, book_title
    )
    sequential_numbered_ids = _sequential_numbered_content_entry_ids(
        entries,
        repeated_parent_ids,
        book_title,
    )
    stack: list[tuple[int, list[str]]] = []
    events: list[tuple[int, list[str], dict[str, Any]]] = []
    chapter_candidates: list[tuple[int, dict[str, Any], list[str]]] = []
    mapping_notes: list[str] = []
    if repeated_parent_ids:
        mapping_notes.append(
            "Repeated parent headings were treated as document titles; their child headings were "
            "evaluated as chapter boundaries."
        )
    for _, entry in entries:
        requested_level = entry.get("level", 1)
        level = max(1, min(requested_level if type(requested_level) is int else 1, 8))
        while stack and stack[-1][0] >= level:
            stack.pop()
        path = (
            [*stack[-1][1], entry["title"].strip()]
            if stack
            else [entry["title"].strip()]
        )
        stack.append((level, path))
        processed_page_number = entry["processed_page_number"]
        entry_id = entry.get("entry_id")
        is_chapter_heading = (
            (level == 1 and entry_id not in repeated_parent_ids)
            or patterns._DISTILL_CHAPTER_HEADING.match(entry["title"].strip())
            or patterns._DISTILL_NUMBERED_CHAPTER_TITLE.match(entry["title"].strip())
            or entry_id in promoted_child_ids
            or entry_id in sequential_numbered_ids
        )
        if is_chapter_heading:
            page = page_by_source_number.get(entry["source_page_number"], {})
            role = page.get("role")
            is_appendix = (
                re.match(r"^appendix(?:\s|$)", entry["title"].strip(), re.IGNORECASE)
                is not None
            )
            ignored_role = role in {"preface", "navigation", "legal", "noise"} or (
                role == "reference" and not is_appendix
            )
            if ignored_role:
                mapping_notes.append(
                    f"Contents heading '{entry['title'].strip()}' points to page "
                    f"{entry['source_page_number']} marked as {role}; it was ignored as a chapter boundary."
                )
                continue
            if entry.get("review_required"):
                mapping_notes.append(
                    f"Contents mapping for '{entry['title'].strip()}' on page "
                    f"{entry['source_page_number']} was marked for review by Ingestion."
                )
            chapter_candidates.append((entry["source_page_number"], entry, path))
        events.append((processed_page_number, path, entry))

    reviewed_titles = {
        " ".join(entry["title"].casefold().split())
        for _, entry, _ in chapter_candidates
        if not entry.get("review_required")
    }
    uncertain_duplicate_entries = {
        id(entry)
        for _, entry, _ in chapter_candidates
        if entry.get("review_required")
        and " ".join(entry["title"].casefold().split()) in reviewed_titles
    }
    if uncertain_duplicate_entries:
        for _, entry, _ in chapter_candidates:
            if id(entry) in uncertain_duplicate_entries:
                mapping_notes.append(
                    f"The review-required contents mapping for '{entry['title'].strip()}' on page "
                    f"{entry['source_page_number']} was ignored in favor of a reviewed chapter boundary."
                )
        chapter_candidates = [
            item
            for item in chapter_candidates
            if id(item[1]) not in uncertain_duplicate_entries
        ]
        events = [
            event for event in events if id(event[2]) not in uncertain_duplicate_entries
        ]

    section_paths: dict[int, list[str]] = {}
    event_index = 0
    active_path: list[str] = []
    for page in page_rows:
        while (
            event_index < len(events)
            and events[event_index][0] <= page["processed_page_number"]
        ):
            active_path = events[event_index][1]
            event_index += 1
        section_paths[page["source_page_number"]] = list(active_path)

    titled_chapters = [
        row
        for row in chapter_candidates
        if row[1].get("entry_id") not in repeated_parent_ids
        and (
            patterns._DISTILL_CHAPTER_HEADING.match(row[1]["title"].strip())
            or patterns._DISTILL_NUMBERED_CHAPTER_TITLE.match(row[1]["title"].strip())
            or row[1].get("entry_id") in promoted_child_ids
            or row[1].get("entry_id") in sequential_numbered_ids
        )
    ]
    selected_chapters = titled_chapters or [
        row
        for row in chapter_candidates
        if row[1].get("level") == 1
        and row[1].get("entry_id") not in repeated_parent_ids
    ]
    chapter_starts = sorted(
        selected_chapters,
        key=lambda row: (
            row[0],
            0 if type(row[1].get("source_outline_index")) is int else 1,
            row[1].get("source_outline_index")
            if type(row[1].get("source_outline_index")) is int
            else str(row[1].get("entry_id", "")),
        ),
    )
    last_source_page = max(page["source_page_number"] for page in page_rows)
    chapters = []
    for index, (first_page, entry, path) in enumerate(chapter_starts):
        next_first_page = (
            chapter_starts[index + 1][0] if index + 1 < len(chapter_starts) else None
        )
        last_page = (
            first_page
            if next_first_page == first_page
            else next_first_page - 1
            if next_first_page is not None
            else last_source_page
        )
        if last_page < first_page:
            continue
        chapters.append(
            {
                "title": entry["title"].strip(),
                "section_path": path,
                "first_page": first_page,
                "last_page": min(last_page, last_source_page),
                "source_entry_id": entry.get("entry_id") or None,
                "parent_entry_id": entry.get("parent_entry_id"),
                "source_outline_index": entry.get("source_outline_index"),
                "chapter_order": index,
            }
        )
    return section_paths, chapters, sorted(set(mapping_notes))


def infer_numbered_chapter_structure(
    headings_by_page: Mapping[int, list[str]],
    roles_by_page: Mapping[int, str],
    book_title: str = "",
) -> list[dict[str, Any]]:
    """Recover sequential chapter boundaries when the extracted outline collapsed."""
    title_key = _structure_title_key(book_title)
    pages = sorted(headings_by_page)
    part_markers: list[dict[str, Any]] = []
    for page_number in pages:
        if roles_by_page.get(page_number) in {
            "preface",
            "navigation",
            "legal",
            "noise",
            "reference",
        }:
            continue
        for heading in headings_by_page[page_number]:
            match = patterns._DISTILL_PART_HEADING.match(heading.strip())
            if match is None:
                continue
            label = " ".join(heading.split())
            remainder = patterns._DISTILL_PART_PREFIX.sub("", label).strip()
            if not remainder:
                for candidate_page in pages:
                    if page_number < candidate_page <= page_number + 2:
                        candidate_headings = headings_by_page[candidate_page]
                        candidate = next(
                            (
                                value.strip()
                                for value in candidate_headings
                                if value.strip()
                                and patterns._DISTILL_NUMBER_ONLY.fullmatch(
                                    value.strip()
                                )
                                is None
                                and patterns._DISTILL_NUMBERED_TITLE.match(
                                    value.strip()
                                )
                                is None
                                and patterns._DISTILL_PART_HEADING.match(value.strip())
                                is None
                                and _structure_title_key(value) != title_key
                                and _structure_title_key(value)
                                not in {"contents", "table of contents"}
                            ),
                            None,
                        )
                        if candidate:
                            remainder = candidate
                            break
            part_markers.append(
                {
                    "page": page_number,
                    "title": (
                        f"{label}: {remainder}"
                        if remainder and remainder.casefold() not in label.casefold()
                        else label
                    ),
                }
            )

    numbered: dict[int, dict[str, Any]] = {}
    for page_number in pages:
        if roles_by_page.get(page_number) in {
            "preface",
            "navigation",
            "legal",
            "noise",
            "reference",
        }:
            continue
        page_headings = headings_by_page[page_number]
        for heading_index, raw_heading in enumerate(page_headings):
            heading = " ".join(raw_heading.split())
            if title_key and _structure_title_key(heading) == title_key:
                continue
            direct = patterns._DISTILL_NUMBERED_TITLE.match(heading)
            if direct is not None:
                number = int(direct.group(1))
                chapter_title = direct.group(2).strip()
                title_page = page_number
            else:
                marker = patterns._DISTILL_NUMBER_ONLY.fullmatch(heading)
                if marker is None:
                    continue
                number = int(marker.group(1))
                chapter_title = ""
                title_page = page_number
                for candidate_page in pages:
                    if candidate_page < page_number or candidate_page > page_number + 2:
                        continue
                    if candidate_page > page_number and any(
                        patterns._DISTILL_NUMBER_ONLY.fullmatch(value.strip())
                        or patterns._DISTILL_NUMBERED_TITLE.match(value.strip())
                        for value in headings_by_page[candidate_page]
                    ):
                        break
                    start_index = (
                        heading_index + 1 if candidate_page == page_number else 0
                    )
                    chapter_title = next(
                        (
                            value.strip()
                            for value in headings_by_page[candidate_page][start_index:]
                            if value.strip()
                            and patterns._DISTILL_NUMBER_ONLY.fullmatch(value.strip())
                            is None
                            and patterns._DISTILL_NUMBERED_TITLE.match(value.strip())
                            is None
                            and patterns._DISTILL_PART_HEADING.match(value.strip())
                            is None
                            and _structure_title_key(value) != title_key
                            and _structure_title_key(value)
                            not in {"contents", "table of contents"}
                        ),
                        "",
                    )
                    if chapter_title:
                        title_page = candidate_page
                        break
                if not chapter_title:
                    continue
            if (
                not chapter_title
                or len(chapter_title) < 4
                or _structure_title_key(chapter_title) == title_key
                or patterns._DISTILL_PART_HEADING.match(chapter_title)
            ):
                continue
            candidate = {
                "number": number,
                "marker_page": page_number,
                "title_page": title_page,
                "title": chapter_title,
                "heading_index": heading_index,
            }
            previous = numbered.get(number)
            if previous is None or (
                roles_by_page.get(page_number) == "core"
                and roles_by_page.get(previous["marker_page"]) != "core"
            ):
                numbered[number] = candidate

    ordered = sorted(
        numbered.values(), key=lambda item: (item["marker_page"], item["heading_index"])
    )
    sequence = []
    expected_number = 1
    for item in ordered:
        if item["number"] != expected_number:
            if sequence:
                break
            continue
        sequence.append(item)
        expected_number += 1
    if len(sequence) < 3:
        return []

    chapter_starts = []
    for item in sequence:
        active_part = next(
            (
                part
                for part in reversed(part_markers)
                if part["page"] <= item["marker_page"]
            ),
            None,
        )
        first_page = item["marker_page"]
        if active_part is not None and not any(
            earlier["marker_page"] > active_part["page"]
            and earlier["marker_page"] < item["marker_page"]
            for earlier in sequence
        ):
            first_page = active_part["page"]
        chapter_starts.append(
            {
                **item,
                "first_page": first_page,
                "part": active_part,
            }
        )

    last_page = max(
        (
            page
            for page in pages
            if roles_by_page.get(page)
            not in {"preface", "navigation", "legal", "noise", "reference"}
        ),
        default=max(pages),
    )
    chapters = []
    for index, item in enumerate(chapter_starts):
        next_page = (
            chapter_starts[index + 1]["first_page"]
            if index + 1 < len(chapter_starts)
            else None
        )
        end_page = next_page - 1 if next_page is not None else last_page
        if end_page < item["first_page"]:
            continue
        section_path = [item["title"]]
        if item["part"] is not None:
            section_path.insert(0, item["part"]["title"])
        chapters.append(
            {
                "title": item["title"],
                "section_path": section_path,
                "first_page": item["first_page"],
                "last_page": end_page,
                "source_entry_id": stable_id(
                    "inferred-numbered-chapter",
                    str(item["number"]),
                    str(item["marker_page"]),
                    item["title"],
                ),
                "parent_entry_id": None,
                "chapter_order": index,
                "structure_inference": "sequential_numbered_page_headings",
            }
        )
    return chapters


def infer_heading_chapter_structure(
    headings_by_page: Mapping[int, list[str]],
    roles_by_page: Mapping[int, str],
    book_title: str = "",
    levels_by_page: Mapping[int, list[int]] | None = None,
) -> list[dict[str, Any]]:
    """Use repeated top-level source headings as conservative page-backed boundaries.

    This is only a fallback for a missing or collapsed publisher outline. The
    headings must be actual extracted Markdown headings, appear on at least
    three distinct pages, and not come from navigation, reference or front
    matter pages.
    """
    title_key = _structure_title_key(book_title)
    excluded_roles = {"preface", "navigation", "legal", "noise", "reference"}
    eligible = []
    for page_number in sorted(headings_by_page):
        if roles_by_page.get(page_number) in excluded_roles:
            continue
        levels = (levels_by_page or {}).get(page_number, [])
        for index, raw_title in enumerate(headings_by_page[page_number]):
            title = " ".join(raw_title.split())
            key = _structure_title_key(title)
            if (
                len(title) < 4
                or len(key.split()) > 20
                or not key
                or key == title_key
                or key
                in {
                    "contents",
                    "table of contents",
                    "brief contents",
                    "references",
                    "index",
                }
                or patterns._DISTILL_NUMBERED_TITLE.match(title)
                or patterns._DISTILL_NUMBER_ONLY.fullmatch(title)
                or patterns._DISTILL_PART_HEADING.match(title)
            ):
                continue
            level = (
                levels[index]
                if index < len(levels) and type(levels[index]) is int
                else 1
            )
            eligible.append(
                {
                    "title": title,
                    "key": key,
                    "page": page_number,
                    "index": index,
                    "level": level,
                }
            )
    level_pages: dict[int, set[int]] = {}
    for item in eligible:
        level_pages.setdefault(item["level"], set()).add(item["page"])
    plausible_levels = [
        level for level, pages in level_pages.items() if len(pages) >= 3
    ]
    chapter_level = min(plausible_levels or level_pages, default=1)
    candidates = []
    seen_titles: set[str] = set()
    for item in eligible:
        if item["level"] != chapter_level or item["key"] in seen_titles:
            continue
        seen_titles.add(item["key"])
        candidates.append(
            {
                "title": item["title"],
                "page": item["page"],
                "heading_index": item["index"],
            }
        )

    if len(candidates) < 3:
        return []
    distinct_pages = {item["page"] for item in candidates}
    if len(distinct_pages) < 3:
        return []
    chapters = []
    for index, item in enumerate(candidates):
        next_page = (
            candidates[index + 1]["page"] if index + 1 < len(candidates) else None
        )
        last_page = next_page - 1 if next_page is not None else max(headings_by_page)
        chapters.append(
            {
                "title": item["title"],
                "section_path": [item["title"]],
                "first_page": item["page"],
                "last_page": max(item["page"], last_page),
                "source_entry_id": stable_id(
                    "inferred-heading-chapter",
                    str(item["page"]),
                    item["title"],
                ),
                "parent_entry_id": None,
                "chapter_order": index,
                "structure_inference": "top_level_source_page_headings",
            }
        )
    return chapters


def arbitrate_chapter_structure(
    source_chapters: list[dict[str, Any]],
    inferred_chapters: list[dict[str, Any]],
    outline_provenance: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Select a stronger source-backed candidate while retaining both candidates for audit."""
    status = (
        outline_provenance.get("status")
        if isinstance(outline_provenance, Mapping)
        else None
    )
    use_inferred = (
        status != "usable"
        and len(inferred_chapters) >= 3
        and len(inferred_chapters) > len(source_chapters)
    )
    return {
        "chapters": [dict(item) for item in inferred_chapters if use_inferred]
        or [dict(item) for item in source_chapters],
        "selected_structure": "page_heading_inference" if use_inferred else "ingestion",
        "source_chapter_count": len(source_chapters),
        "inferred_chapter_count": len(inferred_chapters),
        "source_outline_status": status or "legacy_unassessed",
        "reason": (
            "page-backed heading evidence is sequential, sufficiently numerous, and richer than the untrusted source outline"
            if use_inferred
            else "source structure retained because the outline is usable or heading evidence is insufficient"
        ),
        "source_chapters_candidate": [dict(item) for item in source_chapters],
        "inferred_chapters_candidate": [dict(item) for item in inferred_chapters],
    }


def _structure_title_key(value: str) -> str:
    return " ".join(
        re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", value).casefold())
    )


def validate_synthesis_unit_ids(
    unit_ids: Iterable[str], available_ids: set[str]
) -> list[str]:
    selected = list(dict.fromkeys(unit_ids))
    if not selected:
        raise ValueError("synthesis must cite at least one extracted learning unit")
    missing = set(selected) - available_ids
    if missing:
        raise ValueError("synthesis referenced unknown learning unit IDs")
    return selected
