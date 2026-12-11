"""Cross-run memory for the duplicate checks (CLAUDE.md B6: "in this run or in earlier runs").

The ledger is a JSON file next to the output. For every invoice the chain has read, it keeps
the file name, the SHA-256 of the PDF bytes, the invoice-number key and the claim keys.

Matching rule:
- Same file name and same bytes as a ledger entry is a re-run of the same document. It is not
  flagged, so re-running a batch gives the same workbook (B8).
- Any other match on a key is flagged, including the same bytes under a new file name,
  which is a resubmission.
"""
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def _keys(res: dict) -> tuple[list | None, list[list]]:
    number = [res["issuer"], res["invoice_number"]]
    claims = []
    for line in res["lines"]:
        claim = [res["issuer"], line["promotion"], line["product"], _iso(line["start"]), _iso(line["end"])]
        if None not in claim:
            claims.append(claim)
    return (number if None not in number else None), claims


def load(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def check(results: list[dict], entries: list[dict]) -> None:
    """Flag invoices in this batch that match an invoice from an earlier run. Adds flags in place.
    Entries for documents that are in this batch again are skipped: the in-batch checks cover them."""
    in_batch = {(r["file"], r["sha256"]) for r in results}
    entries = [e for e in entries if (e["file"], e["sha256"]) not in in_batch]
    for res in results:
        if res.get("failed"):
            continue
        number, claims = _keys(res)
        for entry in entries:
            same_bytes = " (the same PDF under a new name)" if entry["sha256"] == res["sha256"] else ""
            if number is not None and entry["number"] == number:
                res["flags"].append({"code": "duplicate_invoice_number",
                                     "reason": f"{number[0]} {number[1]} was already read in an earlier run "
                                               f"from {entry['file']} on {entry['run_at']}{same_bytes}"})
            for i, line in enumerate(res["lines"], start=1):
                claim = [res["issuer"], line["promotion"], line["product"], _iso(line["start"]), _iso(line["end"])]
                if claim in entry["claims"]:
                    res["flags"].append({"code": "possible_double_claim",
                                         "reason": f"line {i}: same retailer, promotion, product and dates were "
                                                   f"claimed in an earlier run, in {entry['file']} on {entry['run_at']}"})


def update(path: Path, entries: list[dict], results: list[dict], run_at: str) -> None:
    """Record this batch. A re-read of the same document replaces its old entry."""
    seen = {(r["file"], r["sha256"]) for r in results if not r.get("failed")}
    kept = [e for e in entries if (e["file"], e["sha256"]) not in seen]
    for res in results:
        if res.get("failed"):
            continue
        number, claims = _keys(res)
        kept.append({"file": res["file"], "sha256": res["sha256"], "run_at": run_at, "number": number, "claims": claims})
    path.write_text(json.dumps(kept, indent=1, ensure_ascii=False), encoding="utf-8")
