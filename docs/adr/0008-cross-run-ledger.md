# 0008. A ledger for duplicates across runs

**Status:** accepted, 11 December 2026

## Context
A charge billed in November and again in December sits in two different batches. In-batch checks cannot see it.

## Decision
`output/ledger.json` records, for every document read: file name, SHA-256 of the bytes, the invoice-number key and the claim keys (retailer, promotion, product, start, end).
- The same file name with the same bytes is a re-run and is not flagged, so re-running a batch gives the same workbook.
- Any other match is flagged, including the same bytes under a new name.

## Consequences
The ledger is local state. In production it would be a table next to the finance team's records, and deleting it resets history.
