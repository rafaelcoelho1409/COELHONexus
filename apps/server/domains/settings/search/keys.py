"""Recognized argument names in external search and source-read tool schemas."""

from __future__ import annotations


QUERY_FIELDS: frozenset[str] = frozenset(
    {
        "search_queries",
        "searchqueries",
        "queries",
        "query",
        "search_query",
        "searchquery",
        "objective",
        "q",
        "question",
        "search_terms",
        "searchterms",
        "search_term",
        "searchterm",
        "search_text",
        "searchtext",
        "search_phrase",
        "searchphrase",
        "search_input",
        "searchinput",
        "search",
        "keywords",
        "term",
        "text",
    }
)
ARRAY_QUERY_FIELDS: frozenset[str] = frozenset(
    {
        "search_queries",
        "searchqueries",
        "queries",
        "search_terms",
        "searchterms",
        "terms",
    }
)
SESSION_FIELDS: frozenset[str] = frozenset(
    {
        "session_id",
        "sessionid",
        "session",
        "thread_id",
        "threadid",
        "conversation_id",
        "conversationid",
    }
)
LIMIT_FIELDS: frozenset[str] = frozenset(
    {
        "max_results",
        "maxresults",
        "limit",
        "count",
        "num_results",
        "numresults",
        "results",
    }
)
URL_FIELDS: frozenset[str] = frozenset(
    {
        "url",
        "source_url",
        "sourceurl",
        "link",
        "uri",
        "target_url",
        "targeturl",
        "page_url",
        "pageurl",
    }
)
MAX_CHAR_FIELDS: frozenset[str] = frozenset(
    {
        "max_chars",
        "maxchars",
        "max_length",
        "maxlength",
        "char_limit",
        "charlimit",
        "max_content_chars",
        "maxcontentchars",
        "limit",
    }
)
