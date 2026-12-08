"""ycs/ingestion/source/transcript — pure helpers (transcript parser + caption-track selection +
innertube payload builders/parsers).
py` module docstring for the 4-path cascade.

Pure side: no Playwright handle, no async I/O. CDP endpoint resolution lives in
`infra.playwright.service`."""

from __future__ import annotations
from . import params

import base64
import logging
import re
from dataclasses import dataclass
from typing import Any


logger = logging.getLogger(__name__)


@dataclass
class TranscriptSegment:
    timestamp: str
    text: str


@dataclass
class CaptionTrack:
    language_code: str
    name: str
    is_auto_generated: bool
    base_url: str


_LANGUAGE_MARKERS = {
    "en": frozenset(
        {
            "about",
            "after",
            "also",
            "and",
            "are",
            "because",
            "been",
            "being",
            "but",
            "can",
            "could",
            "did",
            "does",
            "for",
            "from",
            "had",
            "has",
            "have",
            "her",
            "him",
            "his",
            "how",
            "into",
            "its",
            "more",
            "not",
            "our",
            "should",
            "some",
            "than",
            "that",
            "the",
            "their",
            "them",
            "there",
            "these",
            "they",
            "this",
            "those",
            "through",
            "was",
            "were",
            "what",
            "when",
            "where",
            "which",
            "who",
            "will",
            "with",
            "would",
            "you",
            "your",
        }
    ),
    "pt": frozenset(
        {
            "ainda",
            "aí",
            "além",
            "ao",
            "aos",
            "aquela",
            "aquele",
            "as",
            "até",
            "bem",
            "com",
            "como",
            "da",
            "das",
            "de",
            "dela",
            "dele",
            "do",
            "e",
            "dos",
            "ela",
            "ele",
            "em",
            "então",
            "essa",
            "esse",
            "está",
            "estão",
            "eu",
            "foi",
            "foram",
            "isso",
            "já",
            "mais",
            "mas",
            "mesmo",
            "muito",
            "na",
            "nas",
            "não",
            "nem",
            "no",
            "nos",
            "nossa",
            "nosso",
            "ou",
            "para",
            "pela",
            "o",
            "pelo",
            "porque",
            "por",
            "qual",
            "quando",
            "que",
            "se",
            "sem",
            "ser",
            "são",
            "sobre",
            "sua",
            "seu",
            "também",
            "tem",
            "uma",
            "umas",
            "uns",
            "vai",
            "você",
            "vocês",
            "é",
        }
    ),
}


def detect_transcript_language(text: str) -> str | None:
    """Conservatively distinguish Portuguese from English transcript text.

    YouTube's caption track language can describe a translated track rather
    than the language actually returned by a transcript endpoint. This small
    stopword check only overrides that metadata when a long sample has a
    clear signal; otherwise callers should keep YouTube's language code.
    """
    words = re.findall(r"[^\W\d_]+", text.casefold(), flags=re.UNICODE)
    if len(words) < 40:
        return None

    scores = {
        language: sum(word in markers for word in words)
        for language, markers in _LANGUAGE_MARKERS.items()
    }
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    (best, best_score), (_, other_score) = ranked
    if best_score < 6 or best_score - other_score < 5 or best_score < other_score * 1.5:
        return None
    return best


def _select_best_track(
    tracks: list[CaptionTrack],
    prefer_manual: bool = True,
) -> CaptionTrack:
    """Pick the highest-priority track: manual > auto-generated, ties
    broken by YouTube's own listing order (typically the original/native
    track first, translations after).

    2026-09-26: dropped the old English > Portuguese > any hardcoded
    language tiebreak (ported from helpers.py:L880-891, presumably
    written when the corpus was English-only). Live-confirmed it
    mislabeled 3 videos from a Portuguese-language channel (Heni Ozi
    Cukier) as `transcript_langs: ["en-US"]` even though the actually-
    downloaded transcript content was still genuinely Portuguese —
    `language_code` just reported whichever track this function picked,
    which the old bias always pushed toward "en*" when an English track
    (e.g. an auto-translated one) existed at all, regardless of whether
    it matched the channel's real language. Confirmed-wrong metadata for
    any consumer that trusts `transcript_langs` (UI badges, language
    filters); entity-extraction quality itself is a separate question —
    that step runs on the raw text regardless of this tag, so it isn't
    provably affected by the mislabel. There is no principled reason to
    prefer English content for a non-English channel; `sorted` is
    stable, so among equal-tier tracks, YouTube's own returned order
    (`state.get("tracks")` in service.py) decides — no language bias."""

    def priority(t: CaptionTrack) -> bool:
        return t.is_auto_generated if prefer_manual else False

    return min(tracks, key=priority)


def _parse_transcript(raw_text: str) -> list[TranscriptSegment]:
    """Parse raw transcript text into timestamped segments.

    Strict port of helpers.py:L1148-1173. Handles the YouTube `Feb-Apr 2026`
    transcript-panel formats — timestamp line (`mm:ss`), optional duration
    line (`N seconds`), then text lines."""
    lines = [line.strip() for line in raw_text.split("\n") if line.strip()]
    segments: list[TranscriptSegment] = []
    i = 0
    while i < len(lines) and not re.match(r"^\d+:\d{2}$", lines[i]):
        i += 1
    while i < len(lines):
        line = lines[i]
        if re.match(r"^\d+:\d{2}$", line):
            timestamp = line
            i += 1
            if i < len(lines) and re.match(r"^\d+\s+(second|minute)", lines[i]):
                i += 1
            text_parts: list[str] = []
            while i < len(lines) and not re.match(r"^\d+:\d{2}$", lines[i]):
                text_parts.append(lines[i])
                i += 1
            if text_parts:
                segments.append(
                    TranscriptSegment(
                        timestamp=timestamp,
                        text=" ".join(text_parts),
                    ),
                )
        else:
            i += 1
    return segments


def build_get_panel_params(video_id: str) -> str:
    """Protobuf `params` for `/youtubei/v1/get_panel` with
    `panelId="PAmodern_transcript_view"` — the endpoint YouTube's
    modern transcript panel (Jun 2026 `PAmodern_transcript_view`
    experiment) loads its segments from.

    Layout (captured 2026-06-10 from the panel's own gzip POST body on
    a live watch page; empirically replayed 200 across videos):

        field 149 (length-delimited) {
            field 1 (string): video_id
            field 3 (varint): 1
        }

    `\\xaa\\x09` is the varint tag for (field=149, wire=2)."""
    inner = b"\x0a" + bytes([len(video_id)]) + video_id.encode("ascii") + b"\x18\x01"
    return base64.b64encode(
        b"\xaa\x09" + bytes([len(inner)]) + inner,
    ).decode("ascii")


def parse_get_panel_segments(data: Any) -> list[dict]:
    """Extract `[{timestamp, text}, ...]` from a `get_panel` response.

    The modern panel nests segments as
    `...macroMarkersPanelItemViewModel.item.timelineItemViewModel
    .contentItems[].transcriptSegmentViewModel{timestamp, simpleText}`.
    A recursive walk keeps this robust to the wrapper layers shifting
    (they already differ between videos with/without chapters). JSON
    document order == transcript order."""
    segments: list[dict] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            seg = node.get("transcriptSegmentViewModel")
            if isinstance(seg, dict):
                text = (seg.get("simpleText") or "").strip()
                if text:
                    segments.append(
                        {
                            "timestamp": seg.get("timestamp") or "",
                            "text": text,
                        }
                    )
                return
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    return segments


def parse_get_transcript_segments(data: Any) -> list[dict]:
    """Extract `[{timestamp, text}, ...]` from a legacy
    `/youtubei/v1/get_transcript` response
    (`transcriptSegmentRenderer{startMs, snippet.runs[].text}`).

    Kept for sessions NOT bucketed into the modern-panel experiment,
    where `get_transcript` still answers 200 (under the experiment it
    is server-disabled with HTTP 400 'Precondition check failed')."""
    segments: list[dict] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            seg = node.get("transcriptSegmentRenderer")
            if isinstance(seg, dict):
                snippet = seg.get("snippet") or {}
                runs = snippet.get("runs") or []
                text = "".join(r.get("text", "") for r in runs).strip()
                if not text:
                    text = (snippet.get("simpleText") or "").strip()
                if text:
                    try:
                        start_ms = int(seg.get("startMs") or 0)
                    except (TypeError, ValueError):
                        start_ms = 0
                    minutes = start_ms // 60000
                    seconds = (start_ms // 1000) % 60
                    segments.append(
                        {
                            "timestamp": f"{minutes}:{seconds:02d}",
                            "text": text,
                        }
                    )
                return
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    return segments


def _parse_timestamp_s(ts: str) -> float:
    """ "M:SS" or "H:MM:SS" -> seconds. Malformed/empty -> 0.0 (caller
    treats a run of zeros as "no real timing data available")."""
    try:
        parts = [int(p) for p in str(ts).strip().split(":")]
    except (ValueError, TypeError):
        return 0.0
    if len(parts) == 2:
        return float(parts[0] * 60 + parts[1])
    if len(parts) == 3:
        return float(parts[0] * 3600 + parts[1] * 60 + parts[2])
    return 0.0


def split_segments_by_gap(
    segments: list[dict],
    *,
    threshold_s: float,
    target_partition_s: float,
    search_window_ratio: float = 0.3,
) -> list[list[dict]]:
    """Split one video's `[{timestamp, text}]` segments into partitions
    for long-video Neo4j extraction, cutting at the largest caption-
    silence gap nearest each target boundary — not a blind fixed-clock
    chunk, which would routinely sever a sentence mid-stream.

    Returns `[segments]` unchanged (a single partition) when the
    transcript's total duration doesn't exceed `threshold_s`, or when
    there's too little segment data to find a sensible cut — callers
    must treat a 1-element result as "no split happened" and handle it
    identically to the pre-split code path.

    Pure: no Neo4j, no ES, no I/O — the caller decides what a
    partition becomes (an ES document, an id, an overlap prefix)."""
    if not segments:
        return [segments]
    times = [_parse_timestamp_s(s.get("timestamp", "")) for s in segments]
    total_s = times[-1]
    if total_s <= threshold_s or len(segments) < 8:
        return [segments]

    n_partitions = max(2, round(total_s / target_partition_s))
    window_s = target_partition_s * search_window_ratio
    cut_indices: list[int] = []
    for i in range(1, n_partitions):
        ideal_s = total_s * i / n_partitions
        lo, hi = ideal_s - window_s, ideal_s + window_s
        floor_idx = cut_indices[-1] if cut_indices else 0
        best_idx: int | None = None
        best_gap = -1.0
        for j in range(floor_idx + 1, len(times)):
            if times[j] < lo:
                continue
            if times[j] > hi:
                break
            gap = times[j] - times[j - 1]
            if gap > best_gap:
                best_gap, best_idx = gap, j
        if best_idx is None:
            # No candidate inside the window (unlikely with real
            # caption density, but a video with sparse/bursty captions
            # could hit this) — fall back to the nearest segment to the
            # ideal boundary, skipping this cut entirely if that lands
            # at or before the previous one (keeps partitions strictly
            # increasing rather than emitting an empty slice).
            nearest = min(
                range(floor_idx + 1, len(times)),
                key=lambda k: abs(times[k] - ideal_s),
                default=None,
            )
            if nearest is None or nearest <= floor_idx:
                continue
            best_idx = nearest
        cut_indices.append(best_idx)

    if not cut_indices:
        return [segments]
    partitions: list[list[dict]] = []
    start = 0
    for idx in cut_indices:
        partitions.append(segments[start:idx])
        start = idx
    partitions.append(segments[start:])
    return [p for p in partitions if p]


def build_partition_texts(
    partitions: list[list[dict]],
    overlap_words: int,
) -> list[str]:
    """Flatten each partition's segments to text (same `" ".join`
    LangChain-facing shape as the unsplit path), prefixing partitions
    after the first with a trailing-word overlap from the PREVIOUS
    partition — standard chunking-with-overlap, gives the LLM a few
    seconds of continuity across a cut instead of starting cold. The
    overlap is text-only: it does not change any partition's own
    `segments` list or duration."""
    texts = [" ".join(s.get("text", "") for s in part) for part in partitions]
    if overlap_words <= 0:
        return texts
    out = [texts[0]] if texts else []
    for i in range(1, len(texts)):
        prev_words = texts[i - 1].split()
        overlap = " ".join(prev_words[-overlap_words:])
        out.append(f"{overlap} {texts[i]}".strip() if overlap else texts[i])
    return out


def classify_error(error_msg: str) -> str:
    """Return one of `permanent`, `retryable`, or `unknown` from a fetch-
    failure message. Mirrors helpers.py:L1666-1670 (`is_retryable`).

    Centralized here so batch retry logic and unit tests use the same
    rules."""
    error_lower = error_msg.lower()
    if any(p in error_lower for p in params.PERMANENT_ERRORS):
        return "permanent"
    if any(r in error_lower for r in params.RETRYABLE_ERRORS):
        return "retryable"
    return "unknown"
