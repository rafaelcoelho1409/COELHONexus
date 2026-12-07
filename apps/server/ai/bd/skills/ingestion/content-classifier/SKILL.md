---
name: bd-ingestion-content-classifier
description: Classifies a normalized book page's role and inclusion disposition from its supplied text and book context. Use during Book Distiller content selection.
---

# Content classifier

- Classify only the supplied page excerpt and book context.
- Distinguish substantive content from navigation, index material, front matter, references, and other supplied roles.
- Keep confidence proportional to the evidence and explain the decision briefly.
- Do not infer missing page content or override the graph's deterministic content policies.
