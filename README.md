# Invoice Agent

[![ci](https://github.com/christosgalaios/invoice-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/christosgalaios/invoice-agent/actions/workflows/ci.yml)
[![secret-scan](https://github.com/christosgalaios/invoice-agent/actions/workflows/secret-scan.yml/badge.svg)](https://github.com/christosgalaios/invoice-agent/actions/workflows/secret-scan.yml)
![Python 3.11](https://img.shields.io/badge/python-3.11-3776AB)
![Azure OpenAI](https://img.shields.io/badge/Azure%20OpenAI-gpt--4.1--mini-0078D4)
![Microsoft 365 Agents Toolkit](https://img.shields.io/badge/Microsoft%20365-Agents%20Toolkit-6264A7)

A Microsoft 365 agent that reads retailer promotion invoices with Azure OpenAI, fills the finance team's spreadsheet, and says which documents a person must check before anything is paid.

Built for a working session with assimil8. The client is a made-up food manufacturer, Brightwell Foods Ltd. Retailers send it PDF invoices for the promotions they ran, and today someone types every line into `template.xlsx` by hand. The stack is fixed by the client: Azure for the AI, and the Microsoft 365 Agents Toolkit for the agent. All names and figures in `files/` are made up.

## Demo

https://github.com/user-attachments/assets/42122caa-df52-4e2d-8d9a-2d81bff66508

About two minutes, captioned, no sound, recorded from the running Docker stack. It shows a live run on Azure OpenAI in the Agents Playground, the workbook read back from disk, the audit trail for one line, the evals, and the no-key replay mode. The wait for the live run is shown at 4x speed. If the player does not load, the file is [`docs/demo/invoice-agent-demo.mp4`](docs/demo/invoice-agent-demo.mp4). The captions are also in [`invoice-agent-demo.srt`](docs/demo/invoice-agent-demo.srt).

![The Agents Playground showing the agent's summary of a live run: 12 invoices, 49 product lines, 10 documents that need a person, each with its reason](docs/screenshots/01-summary.png)

**The summary in the Agents Playground.** Each document that needs a person is listed with a plain reason. Every amount was read back from the written workbook and matched to the penny.

![The Needs a person tab of the written workbook: file, supplier, invoice number, the reason, lines read, what the lines add up to, what the invoice says, and an empty Correction column](docs/screenshots/03-needs-a-person.png)

**The "Needs a person" tab,** read back from the written workbook. The pipeline never writes the Correction column.

More screenshots are in [`docs/screenshots/`](docs/screenshots).

## Quick start

You need Docker with Compose v2.

```
git clone https://github.com/christosgalaios/invoice-agent.git
cd invoice-agent
docker compose up --build
```

Open <http://127.0.0.1:56150> and type `run`.

- **No key needed.** Without a key the agent runs in **replay mode**: recorded Azure responses for the 12 sample PDFs stand in for the model. The grounding check, the parser, every check and the workbook are real. It costs nothing (ADR 0005).
- **With your own Azure OpenAI resource,** copy `.env.example` to `.env`, then set the endpoint, the key and a deployment that supports strict JSON schema output (built and tested on `gpt-4.1-mini`). Run the same command. The key stays in the agent container. Each `run` makes one Azure call per PDF.
- **Your own PDFs:** put them in `files/`. Workbooks and audit records appear in `output/`.
- The agent has three commands: `run`, `last` (show the last summary) and `help`. It tells you which mode it is in.
- `docker compose down` stops it.

Two containers start: the agent, and the Microsoft 365 Agents Playground. The Playground is the Teams-like test client from the Agents Toolkit, and it needs no tenant and no sign-in (ADR 0006). Both are bound to 127.0.0.1 only.

**Without Docker** (Python 3.11):

```
python -m venv .venv && .venv/Scripts/activate        # or: source .venv/bin/activate
pip install -r invoice-agent/src/requirements.txt
cd invoice-agent/src
python -m chain.run --replay                           # no key: recorded responses
python -m chain.run --env ../../.env                   # your key: live
```

**In Teams:** open `invoice-agent/` in VS Code with the Agents Toolkit and press F5 ("Debug in Microsoft 365 Agents Playground"), or provision it to your own tenant with the toolkit. `m365agents.yml` and `infra/` are the toolkit's standard bot registration. Before you deploy, set `ALLOWED_TENANT_IDS` and `ALLOWED_USER_IDS`. The agent then answers only the client's tenant and the named finance users, and a registered bot with either list empty answers nobody. Each conversation sees only its own results.

## How it works

```mermaid
flowchart LR
  P["PDF"] -->|"pypdf"| T["text artifact"]
  T --> M["Azure OpenAI: copy fields as strings, strict JSON schema"]
  M --> G["grounding: every string must be in the text"]
  G --> X["Python: Decimal, named date formats"]
  X --> C["checks: flag, never correct"]
  C --> W["openpyxl: copy the template, write, read every amount back"]
  W --> S["summary in Teams / Playground"]
```

1. **Extract.** pypdf pulls the text layer and saves it as `output/artifacts/<file>.txt`. That file is the source of truth for what "copy exactly" means (ADR 0002).
2. **Copy.** Azure OpenAI returns JSON against a strict schema whose fields are all string or null. It has no number or date type, so the model cannot return a computed value. If it is not sure, it returns null (ADR 0001).
3. **Ground.** Every string must appear in the text artifact. A string that does not is set to null and flagged. The model's version is never kept.
4. **Parse.** Money becomes `Decimal` from the string, with no floats and no rounding. Dates are parsed with one named format per layout. A day and month that could be either way round become null plus a flag. Currency is never assumed (ADR 0003).
5. **Check.** Each check adds a flag with a plain reason and never changes a value. If one line of a document fails, the whole document goes to a person (ADR 0004):
   - the lines do not sum to the net, net plus VAT is not the gross, or the VAT is not at the stated rate;
   - units times rate is not the line amount;
   - an amount printed in the PDF was not read, or was read twice;
   - a required field is empty, or a string failed grounding;
   - the document is a claim, not an invoice (client ruling, ADR 0007);
   - the same invoice number appears twice, or the same retailer, promotion, product and dates are billed twice, in this run or an earlier one (ADR 0008);
   - the same retailer, promotion and product are billed at two rates;
   - no currency is printed, or the PDF has no text layer or more than one page.
6. **Write.** A copy of `template.xlsx` is filled after asserting that both tabs' headers match exactly. Every money cell is read back and must equal its Decimal to the penny. The template itself is never opened for writing.
7. **Audit.** `output/run-*.json` holds every value, flag and file hash, the text artifact and raw response paths, the deployment, the API version and the prompt version. Raw model responses are saved in `output/raw/`.

The agent (`invoice-agent/src/agent.py`) runs the batch as a background task. It answers at once and posts the summary as a proactive message, so the channel never waits on a minute-long request.

## Evals

The golden set in `golden/` holds the expected strings, parsed values and flags for all 12 sample documents (`golden/README.md`).

| Measure | Result (live run, 11 December 2026, `gpt-4.1-mini`, prompt 2026-12-11.1) |
|---|---|
| Field accuracy: exact string match on copied fields, exact Decimal match on amounts | 427 / 427 |
| **Flag recall** (headline): of the documents a person must see, how many were flagged | **10 / 10** |
| Flag precision: of the documents flagged, how many should be | 10 / 10 |
| Same inputs, same workbook, compared cell by cell | 0 differences across 3 live runs on 11 December, and between the latest live run and a replay run |
| Fault injection: correct answers broken on purpose, each fault must raise a flag | 89 faults, 0 missed |

```
python golden/tools/score.py golden output/run-<stamp>.json --gate   # fails unless 100% fields and 100% recall
python golden/tools/fault_injection.py                               # offline, no key
python golden/tools/compare_workbooks.py <a.xlsx> <b.xlsx>           # determinism
```

**CI** (`.github/workflows/ci.yml`) runs on every push, without a key. It runs fault injection, then a replay run scored against the golden set with the gate, then a second replay run compared cell by cell with the first. It also builds both Docker images. A separate workflow runs gitleaks.

**Bar for trust next month:** 100% flag recall and 100% exact match on amounts that pass without a flag. Re-run the live eval on every change to the prompt, schema, model, deployment or API version, and record a new replay set. Treat each new retailer layout as a new golden case. Have a person spot-check a sample of the invoices that passed.

**What the numbers do not prove.** The set is small, and the prompt was tuned on the same 12 documents. The golden set was built by Claude, and the client accepted it for this demo. Replay tests the Python half, not the model. Details are in [`docs/known-gaps.md`](docs/known-gaps.md).

## Known gaps

The full list is in [`docs/known-gaps.md`](docs/known-gaps.md). In short: late charges are not flagged until the client sets a rule. Invoices come from a folder rather than SharePoint. There is no OCR for scans, and only single-page invoices are handled. The demo runs in the Agents Playground rather than a Teams tenant.

## Repository

| Path | What it is |
|---|---|
| `invoice-agent/` | The Agents Toolkit project: `src/agent.py` (the agent), `src/chain/` (the pipeline), `appPackage/` (the Teams manifest), `infra/` and `m365agents*.yml` (toolkit provisioning) |
| `golden/` | The golden set, client rulings, recorded Azure responses for replay, and the eval tools |
| `files/`, `template.xlsx` | The 12 sample PDFs and the finance team's template |
| `docs/` | ADRs, known gaps, the demo video and screenshots |
| `CLAUDE.md` | The rules the AI coding assistant worked under during the build, including the pipeline invariants |
| `docker-compose.yml`, `playground/` | The out-of-the-box stack |

**Spreadsheet safety.** Text copied from a document is stored in the workbook as text, never as a formula, even when it starts with `=`. Fault injection checks this.

**Secrets.** No key is in the repository, and each user brings their own. `.env` and the toolkit's `env/*.user` files are gitignored. gitleaks runs in CI on every push, and as a pre-commit hook once you run `git config core.hooksPath .githooks`.
