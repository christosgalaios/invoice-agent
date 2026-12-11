# 0003. Money is Decimal; the workbook is read back

**Status:** accepted, 4 December 2026

## Decision
- Money is parsed with `Decimal(str)` from the copied string: no `float`, no `round`. More than 2 decimal places, a stray character or two candidate amounts means null plus a flag.
- Amounts are compared exactly. There is no tolerance unless the client agrees one in writing, and then it lives in config.
- Excel stores doubles. After writing, every money cell is read back with openpyxl and must equal its Decimal to the penny, or the run stops.

## Consequences
A rounding slip at the Excel boundary fails the run instead of reaching the finance team.
