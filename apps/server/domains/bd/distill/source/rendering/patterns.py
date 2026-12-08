"""Regular expressions used by the Learning Guide renderer."""

from __future__ import annotations

import re


_BOOK_PAGE_LOCATOR_BULLET_START = re.compile(
    r"^\s*(?:(?:[-*+•‣▪◦]|\d+[.)])\s*)?Book\s+page\s+\d+\s*(?:[·:–—-]|$)",
    re.IGNORECASE,
)
_DUPLICATE_CHAPTER_OVERVIEW = re.compile(
    r"^(?:verified lessons in this section\s*:|this section is summarized by the verified lessons below\.?\s*$)",
    re.IGNORECASE,
)
