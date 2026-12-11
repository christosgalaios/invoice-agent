# 0007. Claims go to a person

**Status:** accepted, 11 December 2026 (client ruling)

## Context
Orchard Lane sends "Claim for promotional support" letters, not invoices. The client said claims cannot be processed: it has to be an invoice.

## Decision
A deterministic Python check: any line of the PDF text that uses the word claim (claim, claims, claimed, claiming) flags the document `not_an_invoice` and quotes the line. The model is not asked to decide what a document is.

The golden set takes the ruling from `golden/client_rulings.json`, keyed by a person, not from the same regex, so the check is scored against the client's answer.

## Consequences
An invoice that mentions a claim reference is also sent to a person. That is an accepted overflag (ADR 0004).
