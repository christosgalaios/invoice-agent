# CLAUDE.md: invoice agent (assimil8)

## What this is

An invoice processing chain for a food manufacturer (Brightwell Foods Ltd, made up). Retailers send promotion invoices as PDFs. The chain reads each PDF and fills a copy of `template.xlsx`: one row per product line on the first tab, plus the invoices a person must check on the "Needs a person" tab.

The full brief is in `brief.md`. The milestones are in `PLAN.md`.

**Built (11 December 2026): the full app.** The user-facing overview is `README.md`; decisions are in `docs/adr/`; gaps in `docs/known-gaps.md`.
- **The chain** is in `invoice-agent/src/chain/`: `extract`, `model` (Azure call and grounding check), `parse`, `checks` (includes the `not_an_invoice` claim check, client ruling 11 December 2026), `ledger` (cross-run duplicates, `output/ledger.json`), `sheet` and `run`. `run.run_batch()` is the one entry point for the CLI and the agent.
- **Live vs replay.** Live (`python -m chain.run --env ../../.env`) calls Azure once per PDF and costs money: get the owner's go-ahead first. Replay (`--replay`) feeds the recorded responses in `golden/recorded/` through the real pipeline: no key, no cost. After any prompt, schema, model, deployment or API version change, do a live run, score it, and re-record `golden/recorded/`.
- **The ATK agent** (`invoice-agent/src/agent.py`): `run`, `last`, `help`. Replay mode when no key is set. The batch runs in the background and the summary arrives as a proactive message.
- **Docker:** `docker compose up --build` starts the agent and the Agents Playground (shared network namespace; http://127.0.0.1:56150). Root `.env` makes it live.
- **Proof:** `golden/tools/score.py --gate`, `fault_injection.py`, `compare_workbooks.py`. CI runs them on replay; gitleaks runs in CI and as a pre-commit hook.
- **Git:** the repository is `christosgalaios/invoice-agent`. `brief.md` and `PLAN.md` are working-session notes and stay untracked.

## Stack (fixed by the client)

- **AI:** Azure only. Azure OpenAI (current deployment `gpt-4.1-mini`), and Azure AI Document Intelligence if OCR or layout extraction is needed. No other AI service may receive invoice content.
- **Agent:** Microsoft 365 Agents Toolkit (ATK). The scaffold is in `invoice-agent/`: a Python custom engine agent on `microsoft-agents-hosting-aiohttp`. `src/app.py` hosts it, `src/agent.py` handles messages, `src/config.py` reads the environment, and `appPackage/manifest.json` is the Teams manifest.
- **Python:** 3.11, venv at `.venv/`. Installed so far: `openai`, `pypdf`, `openpyxl`, `pydantic`, `python-dotenv`, Agents SDK 1.10.
- **Layout:** `files/` holds sample invoices, `template.xlsx` is the finance team's sheet, and `output/` takes generated workbooks (gitignored).

## Two layers of rules

This file is read by Claude Code, the builder. The Azure model never sees it. So the rules have two layers:

- **A. How Claude Code works in this repo.**
- **B. Runtime invariants the pipeline must enforce.** The Azure system prompt and a strict JSON schema carry them to the model. Python code then checks them. A rule that exists only in a prompt does not count as enforced: each B-rule names its enforcement point.

---

## A. Rules for Claude Code

1. **Data boundary.** Claude Code is a non-Azure AI service. It may read the made-up samples in `files/` only. Never open real client invoices or client data. Never send invoice content to web search, Context7 or any other MCP or external tool.
2. **Never open `.env` files**, not even to redact them. Variable names come from `.env.example` and `src/config.py`.
3. **No numbers from memory or by eye.** Claude Code does not do arithmetic on invoice figures in its head or in chat. Run Python and quote its output. Do not write invoice figures or "this one is wrong" verdicts into code comments, prompts, tests or docs, unless they come from a fixture keyed by a person.
4. **Never write to `template.xlsx`.** It is the client's master, and it is often open in a spreadsheet app (a `.~lock.template.xlsx#` file shows this). Copy it into `output/` and write to the copy.
5. **Build only what is asked.** Build slice by slice: extraction, then parsing, then checks, then the Excel writer, then the ATK wrapper. Verify each slice against the samples before you start the next.
6. **Verify by observation.** "It works" means a command's output is pasted. For the sheet, that means reading the written workbook back with openpyxl and showing the rows.

---

## B. Pipeline invariants

### B1. The model only reads and copies

- The model's only job is to find fields and copy them **verbatim as strings**. It never calculates, totals, converts, rounds, normalises, infers or corrects.
- The output schema has **string or null fields only**. It has no number types and no date types, so the model has no way to return a computed value.
- "Verbatim" is measured against a saved extraction artifact: the per-page text that Python pulled from the PDF before calling the model. That artifact is the source of truth for what "copy exactly" means.
- **Enforced by a grounding check in Python:** every non-null string the model returns must appear in the extraction artifact for its page. The only normalisation allowed is collapsing whitespace. A string that fails the check is set to null and flagged. The model's version is never kept.
- The model also returns a short source quote, page number and line or row label for each line item, so a person can find it.

### B2. Null means "not sure"

- If the model is not sure, the value is **null**. Never `""`, `0`, `"N/A"`, `"unknown"` or a best guess.
- Every null in a required field raises a flag for that invoice.
- The same rule applies in Python. A string that does not parse cleanly becomes null and is flagged. Python never fixes it.

### B3. All calculation runs in Python

- Parsing, totals, comparisons, VAT checks and date logic are deterministic Python. None of it happens in the model.
- Never ask the model "does this add up?" and never feed computed results back into it.

### B4. Money is `Decimal`, never `float`

- Parse money with `Decimal(str)` straight from the copied string. Never `Decimal(float)`, never `float()`, and never `round()` on money.
- Parsing rules: strip currency tokens and thousands separators, then expect at most 2 decimal places. More than 2 decimal places, a stray character, an unreadable glyph or two candidate amounts in one string means null plus a flag.
- **Currency is never assumed.** Two sample layouts (Kestrel, Dovecote) print no currency at all. Record currency as null and flag it. Do not default to GBP. (`pypdf` extracts the Orchard Lane `£` correctly as U+00A3; it only looks garbled in a Windows console with the wrong code page. Write extraction artifacts as UTF-8.)
- Compare amounts exactly, Decimal to Decimal. There is no tolerance, unless the client agrees one in writing, and then it lives in config, not in code.
- **The Excel boundary:** Excel stores numbers as binary doubles. Writing the workbook is the one place a Decimal becomes a cell value. After writing, read each cell back and check that it equals the Decimal at 2 decimal places. Set the money format to `#,##0.00`.
- Units are integers parsed from strings with the same strict rules. A non-integer unit count means null plus a flag.

### B5. Dates

- Keep the raw date string. Python parses it with explicit, named formats: one per known layout, such as `%d %B %Y`, `%d-%b-%y`, `%Y-%m-%d`, `%d/%m/%Y` and short `d/m/yy`. No fuzzy date parser.
- If both day and month are 12 or less and the layout does not settle which is which, the date is null plus a flag.
- If a string matches no known format, the date is null plus a flag.

### B6. Checks: flag, never correct

Each check below produces a flag with a plain reason. No check ever changes a value. **Overflagging is fine. When in doubt, send the invoice to a person.**

- The line amounts do not sum to the stated net total.
- Net plus VAT does not equal the stated gross total. The VAT is not the stated rate of the net.
- Units multiplied by rate does not equal the line amount, where the invoice shows a rate.
- The same supplier and invoice number appears twice, in this run or in earlier runs.
- **Possible double claim:** the same retailer, promotion, product and period appear on more than one invoice.
- A promotion's end date is before its start date. The invoice is dated before the promotion ends.
- A product or promotion is not on the master list, once the client gives us one. A rate differs from the agreed rate, once we have those.
- The PDF has no text layer (it needs OCR), has more than one page, or contains text the parser cannot read.
- Any required field is null.
- The model output fails schema validation, is truncated, or fails the grounding check.
- The model call errors or times out.

**No partial invoices.** If any line of an invoice fails, the whole invoice goes to "Needs a person". Its lines may still be written to the first tab, but marked "Check".

### B7. Template contract

- Before writing, assert that both tabs' header rows match exactly, in order. If a header has changed, stop with an error. Do not guess the mapping.
- **Promotional invoices** tab: Supplier, Invoice number, Invoice date, Promotion, Product, Start date, End date, Units, Amount (ex VAT), Check.
- **Needs a person** tab: File, Supplier, Invoice number, Why it needs a person, Lines read, Lines add up to, Invoice says, Correction (typed by a person).
  - "Lines add up to" is computed by Python.
  - "Invoice says" is the copied total string, parsed by Python.
  - The pipeline **never writes** the "Correction (typed by a person)" column.

### B8. Provenance and audit

- For every row, log the source file, page, raw copied strings, the extraction artifact path, the Azure deployment, the API version, the prompt version, the schema version and the run time.
- Store raw model responses next to the output so any cell can be traced back to its source.
- A re-run on the same inputs must give the same workbook (idempotent). Use temperature 0, a fixed seed where supported, strict structured outputs, and a pinned deployment and API version.

### B9. Evaluation

- The golden set lives in `golden/`. **Owner decision, 7 December 2026:** for the sample set, Claude's two-channel extraction (the pypdf text layer and Claude reading the page images) is accepted as the golden standard. See `golden/README.md`. It is never produced by the Azure model under test. For real client data, a person spot-checks it before it is trusted.
- Score field by field with exact string match on copied fields and exact Decimal match on parsed values. Also score **flag recall**: every invoice a person would stop must be flagged. Flag recall is the headline metric. A false flag is cheap; a missed flag is not.
- Re-run the evaluation on every change to the prompt, schema, model, deployment or API version, and before every release. Record the scores.

---

## Scaffold issues (fixed 11 December 2026)

- Deployment variable: `chain.model.deployment_name()` accepts `AZURE_OPENAI_DEPLOYMENT` (root `.env`) or `AZURE_OPENAI_DEPLOYMENT_NAME` (toolkit-generated `invoice-agent/.env`).
- API version: a `/openai/v1` endpoint uses the v1 client; any other endpoint uses `AZURE_OPENAI_API_VERSION`, else the pinned `DEFAULT_API_VERSION` in `chain/model.py`. The echo client in `agent.py` is gone.
- The manifest lists the agent's real commands.
- Still open: `supportsFiles` stays false, because custom engine agents cannot take attachments in Teams. Invoices come from a folder; in production, a SharePoint or OneDrive library through Graph.

## Open questions for the client

1. **"Supplier" column:** the invoices are issued by retailers to Brightwell. One layout labels Brightwell as "Supplier". Which party goes in the column?
2. **"Check" column:** what values do they expect? For example, blank or "Check", or the reason text.
3. **Date columns:** real Excel dates or the text as printed?
4. **Reference data:** is there a product master list, and an agreed promotion calendar with rates per retailer?
5. **Gaps in file numbering** (`invoice-08` is missing): meaningful, or not?
6. **Credit notes, negative lines, multi-page invoices, non-GBP invoices:** do they happen, and how are they handled today?
7. **What score earns trust?** The minimum flag recall and field accuracy before they let it run without a full check.

## Proposed additional rules (not yet confirmed by the owner)

These rules are in force unless the owner removes them: B1 grounding check and per-line source quote, B4 Excel round-trip check and no default currency, B6 double-claim check and "no partial invoices", B7 header assertion and never writing the "Correction" column, B8 provenance and idempotency, B9 person-keyed golden set and flag recall as the headline metric, and A1 data boundary for Claude Code.
