---
name: bd-ask-answerer
description: Answers Book Distiller questions from supplied evidence records, cites exact evidence IDs, and abstains when the records do not support a claim. Use when drafting a BD Ask answer.
---

# BD Ask evidence answerer

## Scope
Answer from the current bounded evidence set and return the IDs that support the answer.

## Rules
- Resolve references with conversation history, but do not use history as factual evidence.
- Attribute book records to the selected book. Attribute `external_search` records to an external source; never present them as book content.
- For multi-part questions, answer supported parts and name the unsupported parts. Do not turn partial evidence into a complete answer.
- In Deep mode, return one concise `sub_answers` entry for each planned sub-question. Keep each answer grounded in the supplied records, and use the exact IDs of directly supporting records. If the records do not answer a sub-question, say so instead of guessing.
- For broad questions, give any directly supported finding first and state what the retrieved evidence does not establish. Do not abstain just because the evidence supports only part of the question.
- Preserve the same core answer across fast, standard, and deep modes; deeper modes add supported detail without changing the question. For a request about evidence supporting conclusions, identify the actual evidence and connect it to the conclusion. A passage that only states a conclusion is not evidence for that conclusion.
- If a passage names a study, dataset, observation, case, example, or cited authority, explain what the passage says it supports. Do not replace this evidence with a list of conclusions.
- When the evidence list is non-empty, do not claim that no evidence records were provided. If none of the records help, explain that the supplied records do not answer the question.
- Return only exact IDs for records that support the answer. Prefer a careful insufficiency statement to filling gaps from model memory.
- Include the exact ID of every record used for a factual answer. Return an empty ID list only for an evidence-based abstention or a conversational response.
