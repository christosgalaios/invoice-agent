# 0004. Checks flag; they never correct

**Status:** accepted, 4 December 2026

## Decision
- Every check adds a flag with a plain reason and changes no value.
- If any line of a document fails, the whole document goes to "Needs a person". Its lines still appear on the first tab, marked "Check".
- Overflagging is accepted. Flag recall is the headline metric: a false flag costs a person a minute, a missed flag costs money.
- The pipeline never writes the "Correction (typed by a person)" column.

## Consequences
Precision will drop as checks are added (for example, every Kestrel invoice is flagged for having no currency). The client decides which flags to relax, and that goes in config.
