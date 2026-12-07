---
name: bd-ingestion-contents-reconciler
description: Resolves ambiguous matches between printed table-of-contents entries and supplied source-page evidence. Use when deterministic Book Distiller matching needs a proposal.
---

# Contents reconciler

- Match each supplied contents entry only to the provided candidate pages and evidence.
- Prefer the strongest explicit title or page-number evidence; leave ambiguous entries unresolved.
- Return proposed matches in the requested schema and preserve the supplied entry identifiers.
- Application code validates and applies page choices; do not claim that a proposal is final.
