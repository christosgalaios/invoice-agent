# 0002. Read the PDF text layer, not page images

**Status:** accepted, 4 December 2026

## Context
Options: pypdf text then the model; page images to a vision model; Azure AI Document Intelligence then the model.

## Decision
pypdf text layer, saved per PDF as `output/artifacts/<file>.txt`. That file is the source of truth the grounding check compares against.

## Consequences
- Cheap, local, deterministic, and it gives the grounding check something exact to compare against.
- A scanned PDF has no text layer. It is flagged, not guessed. Document Intelligence is the upgrade path, saving its output as the same artifact (see `docs/known-gaps.md`).
