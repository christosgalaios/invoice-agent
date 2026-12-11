# Known gaps

What this build does not do, or does not prove, and what the client said about each. Logged on purpose: a gap written down is a decision; a gap found later is a defect.

## Accepted by the client

| Gap | Status |
|---|---|
| **The golden set was built by Claude, not keyed by a person.** Two channels (the pypdf text layer and Claude reading the page images) agreed on every field, but Claude had seen the text layer first, so they are not fully independent. | Accepted for this demo by the client on 11 December 2026: treat it as if a person keyed it. Before real client data, a person keys or spot-checks it. See `golden/README.md`. |
| **No invoice prints a VAT registration number.** | Expected for these sample documents. Not checked. |
| **`invoice-08` is missing from the file numbering.** | Found and raised with the client during the working session. The client said it is not a problem. Recorded in `golden/expected/summary.json`, not flagged on the sheet. |
| **Claims are not invoices.** Orchard Lane sends "Claim for promotional support" letters. | Client ruling, 11 December 2026: claims cannot be paid, so they go to a person. Built: the `not_an_invoice` check. |

## Open: needs a client answer

| Gap | What is needed |
|---|---|
| **Late charges.** Some lines are invoiced weeks after the promotion ended. Nothing flags this. | The client's rule for how late is too late. It would live in config, not code. |
| **No currency printed** on Kestrel and Dovecote documents, so all of them go to a person every time (4 of the 10 flags). | Confirm all retailers bill in GBP, or a per-retailer currency list. The rule stays: currency is never assumed in code. |
| **"Supplier" column.** The documents are issued by retailers to Brightwell; the sheet uses the issuer. | Which party the finance team wants in that column. |
| **Reference data.** No product master list or agreed rate card, so "not on the master list" and "rate differs from agreed" are not checked. The cross-invoice rate check catches the same product at two rates. | The master list and rate card. |

## Not built

| Gap | Why, and what it would take |
|---|---|
| **Invoices come from a folder, not Teams.** | Custom engine agents cannot take file attachments in Teams. In production the agent would read a SharePoint or OneDrive library through Microsoft Graph. |
| **Runs in the Agents Playground, not a Teams tenant.** | Docker gives a working agent with no tenant. Teams needs an Azure Bot registration and an app upload to the client's tenant; the toolkit's `infra/` and `m365agents.yml` do that with the client's own accounts. |
| **No OCR.** A scanned PDF with no text layer is flagged and stops there. | Azure AI Document Intelligence (Read or Layout) in `extract.py`, its output saved as the same text artifact so the grounding check still works. |
| **One page per invoice.** A multi-page PDF is flagged. | Page-aware extraction and a page number per line. |
| **The workbook is not sent anywhere.** It is written to `output/`. | Upload to the finance team's SharePoint folder through Graph. |

## Limits of the evidence

- **Small set, and it is the tuning set.** 12 documents, 10 that need a person. The prompt was changed after seeing failures on three of them, then scored on the same 12. A held-out set of new layouts would give an honest generalisation number.
- **Same inputs, same workbook was shown on three live runs,** with temperature 0 and a fixed seed. Azure does not guarantee determinism with a seed, so this is observed, not promised. Replay runs are deterministic by construction.
- **Replay mode proves the Python half, not the model.** CI replays recorded Azure responses. A change to the prompt, model, deployment or API version needs a live run and a new recording.
