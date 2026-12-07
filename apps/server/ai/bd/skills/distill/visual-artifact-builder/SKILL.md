---
name: bd-visual-artifact-builder
description: Builds accessible diagrams, tables, charts, maps, equations, code, and timelines from supplied cited learning units. Use when creating Book Distiller chapter visuals.
---

# Visual artifact builder

## Scope
Represent source-supported relationships, equations, quantitative data, chronology, and explicit geospatial coordinates as accessible structured visuals. Use the book and verified external research as separate evidence lanes.

## Rules
- Every item and component must cite exact supplied evidence and IDs.
- Use book learning units as evidence for book claims and concept diagrams. Never use a web result to substantiate a claim attributed to the book.
- For a current-context data chart, cite each displayed data value with an exact quote from `verified_external_research`; include its `source_id` in the row's `external_evidence` and in the chart's `external_source_ids`.
- Keep external data charts linked to the relevant book `learning_unit_ids`, and describe them as current context rather than as content from the book.
- Review all supplied learning units and guide parts. Make zero or more visuals based on distinct learning needs, without targeting a fixed count or repeating one idea in several forms.
- Match a diagram's declared type to the evidenced structure: concept map, process flow, decision tree, causal chain, feedback loop, or classification. Use a table for comparisons and a timeline for chronology.
- Use node kinds and edge relations to make the visual readable. Do not infer causation, conditions, or feedback cycles from mere association; the cited book evidence must support each relationship.
- Prefer a few clear, non-overlapping structures over one generic graph that tries to contain the whole chapter.
- Cite the smallest set of relevant learning-unit IDs for each visual so the report can place it beside the lesson it teaches.
- Never invent numerical values, dates, or causal relationships.
- Create GeoJSON only when longitude and latitude are explicitly present in cited source evidence; never geocode a place name or infer coordinates.
- Omit visuals when the source is insufficient.
- Do not derive or aggregate values, execute code, or return executable visualization scripts. Return only the validated declarative output structures for the deterministic report renderer.
- Select at most three source figures from the section's supplied candidates. Include one only when its exact printed caption appears in the supplied source text; never invent captions or claim image inspection.
- Use validated ingestion transcriptions to understand selected source figures, but cite the verified learning-unit evidence for any new report claim.
- Select original book figures only when their filenames and printed captions are supplied and traceable to source text. Keep factual relationships and values in typed diagram, chart, timeline, map, or equation structures for validation and accessible rendering.
- Do not execute code or use external facts. Output validated data structures for deterministic rendering.
