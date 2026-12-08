"""Regular expressions and text-normalization tables for BD Distill."""

from __future__ import annotations

import re


_WHITESPACE_RE = re.compile(r"\s+")
_SOFT_HYPHEN_RE = re.compile(r"[\u00ad\u200b\u200c\u200d\ufeff]")
_LINE_HYPHEN_RE = re.compile(r"(?<=\w)-\s*\n\s*(?=\w)")
_QUOTE_TRANSLATION = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‛": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
    }
)
_DISTILL_CHAPTER_HEADING = re.compile(r"^(?:chapter|appendix)\s+", re.IGNORECASE)
_DISTILL_NUMBERED_CHAPTER_TITLE = re.compile(
    r"^(?:(?:chapter|strategy)\s+0*\d{1,3}(?:[.)]\s*|\s*[:—–-]\s*|\s+)"
    r"|0*\d{1,3}(?:[.)]\s*|\s*[:—–-]\s*))[^\W\d_]",
    re.IGNORECASE,
)
_DISTILL_NUMBER_ONLY = re.compile(r"^(?:chapter\s+)?0*(\d{1,3})[.)]?$", re.IGNORECASE)
_DISTILL_NUMBERED_TITLE = re.compile(
    r"^(?:(?:chapter|strategy)\s+)?0*(\d{1,3})(?:[.)]\s*|\s*[:—–-]\s*|\s+)([^\W\d_].{2,})$",
    re.IGNORECASE,
)
_DISTILL_PART_HEADING = re.compile(
    r"^part\s+(?:[ivxlcdm]+|\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b",
    re.IGNORECASE,
)
_DISTILL_PART_PREFIX = re.compile(
    r"^part\s+(?:[ivxlcdm]+|\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s*[:.)—–-]*\s*",
    re.IGNORECASE,
)
_NUMBERED_CHAPTER_PREFIX = re.compile(
    r"^(?P<prefix>\s*(?:(?:chapter|strategy)\s+)?\d{1,3}(?:[.)]\s*|[:—–-]\s*|\s+))(?P<title>.+)$",
    re.IGNORECASE,
)
_HEADING_SENTENCE_END = re.compile(r"[.!?][\"'”’)]*\s+(?=[A-Z])")
