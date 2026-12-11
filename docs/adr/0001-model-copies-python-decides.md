# 0001. The model copies strings; Python decides

**Status:** accepted, 4 December 2026

## Context
The output is money that gets paid. A model that totals, rounds or "fixes" a figure produces errors that look right.

## Decision
- The Azure OpenAI call uses a strict JSON schema whose fields are all `string` or `null`. There is no number or date type, so the model has nowhere to put a computed value.
- Every string the model returns must appear in the PDF's extracted text (whitespace collapsed, nothing else). A string that does not is set to null and flagged. The model's version is never kept.
- Parsing, sums, VAT, dates and every comparison run in Python.

## Consequences
- A hallucinated or "corrected" value cannot reach the sheet without a flag.
- The model cannot normalise formats for us, so Python needs a named format per layout, and an unknown format becomes a flag.
