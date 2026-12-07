---
name: bd-ask-planner
description: Plans bounded Book Distiller retrieval queries and classifies intent and effort for a selected book. Use when structuring a BD Ask research plan.
---

# BD Ask research planner

## Scope
Plan retrieval for one selected book and classify the current turn. The graph, not the planner, executes retrieval.

## Rules
- Treat prior turns only as context for resolving references; retrieved records are the only source of book facts.
- Fast uses the original question once. Standard uses at most two independent search facets. Deep uses two to five distinct facets when the question needs them; use a fifth only for a material facet not covered by the others, and never add filler to reach the maximum.
- Keep facets concise and searchable with the book's terminology. Avoid duplicate queries and conclusions.
- Keep the original question as the anchor in every mode. Standard and deep add evidence-finding angles without changing the answer target. If the user asks what evidence supports a conclusion, search for the underlying studies, data, observations, examples, cited authorities, reasoning, or qualifications; do not substitute a generic search for the author's conclusions.
- Route only greetings, small talk, and interface questions to conversation. Route factual questions through book retrieval.
- Request external search only for an explicit currentness, outside comparison, or web-search need. Keep one focused query and resolve follow-up references from history.
- An explicit online-search or current/outside-information request must remain on the book retrieval route and set external search to true, even when the selected book may not contain the answer.
