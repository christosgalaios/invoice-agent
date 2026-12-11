"""Run the chain over a folder of PDFs.

Usage (from invoice-agent/src):
  python -m chain.run [<pdf_dir> <template.xlsx> <out_dir>] [--env <path to .env>]
  With no paths it reads <repo>/files, <repo>/template.xlsx and writes <repo>/output.
  The ATK agent calls run_batch() directly.

Writes:
  <out_dir>/invoices-<timestamp>.xlsx   the filled copy of the template
  <out_dir>/run-<timestamp>.json        every value, flag and provenance, for audit and scoring
  <out_dir>/artifacts/*.txt             the PDF text the model saw (grounding source)
  <out_dir>/raw/*.json                  raw model responses
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from . import checks, extract, ledger, model, sheet


def _jsonable(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if value.__class__.__name__ == "Decimal":
        return str(value)
    return value


def to_record(res: dict) -> dict:
    return {
        "file": res["file"],
        "sha256": res.get("sha256"),
        "artifact": res.get("artifact"),
        "raw_response": res.get("raw_response"),
        "failed": res.get("failed", False),
        "header": {k: _jsonable(res.get(k)) for k in
                   ["issuer", "invoice_number", "invoice_date", "currency", "net_total", "vat", "gross_total"]},
        "lines_add_up_to": _jsonable(res.get("lines_add_up_to")),
        "lines": [{k: _jsonable(v) for k, v in line.items()} for line in res.get("lines", [])],
        "needs_person": bool(res["flags"]),
        "flags": res["flags"],
    }


REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PDF_DIR = REPO_ROOT / "files"
DEFAULT_TEMPLATE = REPO_ROOT / "template.xlsx"
DEFAULT_OUT_DIR = REPO_ROOT / "output"
DEFAULT_REPLAY_DIR = REPO_ROOT / "golden" / "recorded"


class Replay:
    """Stands in for Azure: returns the model response recorded for the same PDF.
    Used when no key is set, and in CI. Grounding, checks and the sheet still run for real."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))

    def call(self, stem: str) -> tuple[dict, str]:
        raw = (self.folder / "raw" / f"{stem}.json").read_text(encoding="utf-8")
        return json.loads(raw), raw


def run_batch(pdf_dir: Path, template: Path, out_dir: Path, log=print, replay: Path | None = None) -> dict:
    """Process every PDF in pdf_dir. One failing invoice never stops the batch.
    With replay set, recorded model responses stand in for Azure (no key, no cost).
    Returns a summary: counts, the flagged invoices with their reasons, and the output paths."""
    if replay is not None:
        recorded = Replay(replay)
        deployment = f"replay of {recorded.meta['deployment']} responses recorded {recorded.meta['recorded']}"
        api_version = recorded.meta["api_version"]
    else:
        recorded = None
        deployment = model.deployment_name()
        client, api_version = model.make_client()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for pdf in sorted(pdf_dir.glob("*.pdf")):
        res = {"file": pdf.name, "flags": [], "lines": [], "sha256": ledger.sha256(pdf),
               "artifact": str(out_dir / "artifacts" / f"{pdf.stem}.txt")}
        try:
            text, problems = extract.extract_text(pdf, out_dir / "artifacts")
        except Exception as exc:  # an unreadable PDF goes to a person
            res["failed"] = True
            res["flags"].append({"code": "extraction_problem", "reason": f"could not read the PDF: {type(exc).__name__}"})
            results.append(res)
            log(f"{pdf.name}: could not read")
            continue
        for p in problems:
            res["flags"].append({"code": "extraction_problem", "reason": p})
        if not text.strip():  # nothing to read: do not send an empty page to the model
            res["failed"] = True
            results.append(res)
            log(f"{pdf.name}: no text layer")
            continue
        try:
            if recorded is not None:
                data, raw = recorded.call(pdf.stem)
            else:
                data, raw = model.call_model(client, deployment, text)
            (raw_dir / f"{pdf.stem}.json").write_text(raw, encoding="utf-8")
            res["raw_response"] = str(raw_dir / f"{pdf.stem}.json")
        except Exception as exc:  # any model failure sends the invoice to a person, never stops the run
            res["failed"] = True
            res["flags"].append({"code": "model_failed", "reason": f"model call failed: {type(exc).__name__}: {exc}"})
            results.append(res)
            log(f"{pdf.name}: model failed")
            continue
        for failure in model.ground(data, text):
            res["flags"].append({"code": "grounding_failed", "reason": failure})
        built = checks.build(data, text)
        built["flags"] = res["flags"] + built["flags"]
        for key in ("file", "sha256", "artifact", "raw_response"):
            built[key] = res.get(key)
        results.append(built)
        log(f"{pdf.name}: {len(built['lines'])} lines, {len(built['flags'])} flag(s)")

    checks.cross_invoice(results)
    ledger_path = out_dir / "ledger.json"
    ledger.check(results, ledger.load(ledger_path))

    xlsx = out_dir / f"invoices-{stamp}.xlsx"
    money_cells = sheet.write(template, xlsx, results)

    record = {
        "provenance": {
            "run_at": stamp,
            "deployment": deployment,
            "api_version": api_version,
            "prompt_version": recorded.meta["prompt_version"] if recorded else model.PROMPT_VERSION,
            "mode": "replay" if recorded else "live",
            "schema_version": model.SCHEMA_VERSION,
            "template": str(template),
            "workbook": str(xlsx),
        },
        "invoices": [to_record(r) for r in results],
    }
    run_json = out_dir / f"run-{stamp}.json"
    run_json.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    ledger.update(ledger_path, ledger.load(ledger_path), results, stamp)

    flagged = [r for r in results if r["flags"]]
    return {
        "mode": "replay" if recorded else "live",
        "invoices": len(results),
        "lines": sum(len(r.get("lines", [])) for r in results),
        "flagged": [{"file": r["file"], "reasons": [f["reason"] for f in r["flags"]]} for r in flagged],
        "money_cells_verified": len(money_cells),
        "workbook": xlsx,
        "record": run_json,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf_dir", type=Path, nargs="?", default=DEFAULT_PDF_DIR)
    ap.add_argument("template", type=Path, nargs="?", default=DEFAULT_TEMPLATE)
    ap.add_argument("out_dir", type=Path, nargs="?", default=DEFAULT_OUT_DIR)
    ap.add_argument("--env", type=Path, default=None)
    ap.add_argument("--replay", action="store_true",
                    help="use the recorded model responses in golden/recorded instead of Azure (no key, no cost)")
    args = ap.parse_args()

    load_dotenv(args.env) if args.env else load_dotenv()
    summary = run_batch(args.pdf_dir, args.template, args.out_dir, replay=DEFAULT_REPLAY_DIR if args.replay else None)
    print(f"invoices: {summary['invoices']}  flagged for a person: {len(summary['flagged'])}  "
          f"money cells verified: {summary['money_cells_verified']}")
    print(f"workbook: {summary['workbook']}")
    print(f"record:   {summary['record']}")


if __name__ == "__main__":
    main()
