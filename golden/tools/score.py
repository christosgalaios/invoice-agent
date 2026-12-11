"""Score a chain run against the golden set.

Usage: python score.py <golden_dir> <run-*.json> [--gate]

Scores
  field accuracy   exact match on copied strings (issuer, invoice number, promotion, product)
                   and exact match on parsed values (dates, units, Decimal amounts)
  flag recall      of invoices the golden set sends to a person, how many the run sent   (headline)
  flag precision   of invoices the run sent to a person, how many the golden set sends  (information)
  flag codes       per invoice, golden flag codes the run missed
"""
import json
import sys
from decimal import Decimal
from pathlib import Path

HEADER = [("invoice_number", "invoice_number"), ("invoice_date", "invoice_date"), ("issuer", "supplier"),
          ("currency", "currency"), ("net_total", "net_total"), ("vat", "vat"), ("gross_total", "gross_total")]
LINE = ["promotion", "product", "start", "end", "units", "rate", "amount"]


def same(a, b) -> bool:
    if a is None or b is None:
        return a is b
    try:
        return Decimal(str(a)) == Decimal(str(b))
    except Exception:
        return str(a) == str(b)


def main(golden_dir: Path, run_path: Path) -> None:
    run = {inv["file"]: inv for inv in json.loads(run_path.read_text(encoding="utf-8"))["invoices"]}
    golden = {}
    for path in sorted((golden_dir / "expected").glob("invoice-*.json")):
        g = json.loads(path.read_text(encoding="utf-8"))
        golden[g["file"]] = g

    right = total = 0
    misses = []
    tp = fn = fp = 0
    code_misses = {}
    for file, g in golden.items():
        r = run.get(file)
        if r is None:
            misses.append(f"{file}: missing from run")
            total += len(HEADER) + len(LINE) * len(g["lines"])
            fn += g["needs_person"]
            continue
        for run_key, gold_key in HEADER:
            total += 1
            if same(r["header"].get(run_key), g["header_parsed"].get(gold_key)):
                right += 1
            else:
                misses.append(f"{file} {run_key}: run {r['header'].get(run_key)!r} golden {g['header_parsed'].get(gold_key)!r}")
        for i, gl in enumerate(g["lines"]):
            rl = r["lines"][i] if i < len(r["lines"]) else {}
            for key in LINE:
                total += 1
                if same(rl.get(key), gl["parsed"].get(key)):
                    right += 1
                else:
                    misses.append(f"{file} line {i + 1} {key}: run {rl.get(key)!r} golden {gl['parsed'].get(key)!r}")
        if len(r["lines"]) > len(g["lines"]):
            misses.append(f"{file}: run has {len(r['lines']) - len(g['lines'])} extra line(s)")
        if g["needs_person"] and r["needs_person"]:
            tp += 1
        elif g["needs_person"]:
            fn += 1
        elif r["needs_person"]:
            fp += 1
        missed = sorted({f["code"] for f in g["flags"]} - {f["code"] for f in r["flags"]})
        if missed:
            code_misses[file] = missed

    recall = tp / (tp + fn) if tp + fn else 1.0
    precision = tp / (tp + fp) if tp + fp else 1.0
    print(f"field accuracy : {right}/{total} = {right / total:.1%}")
    print(f"flag recall    : {tp}/{tp + fn} = {recall:.1%}   (headline; target 100%)")
    print(f"flag precision : {tp}/{tp + fp} = {precision:.1%}")
    for file, codes in code_misses.items():
        print(f"missed flag codes {file}: {codes}")
    for m in misses:
        print("mismatch", m)
    return right == total, recall == 1.0


if __name__ == "__main__":
    # --gate: exit 1 unless flag recall is 100% and every field matches (the bar in README "Evals").
    fields_ok, recall_ok = main(Path(sys.argv[1]), Path(sys.argv[2]))
    if "--gate" in sys.argv:
        print("gate:", "PASS" if fields_ok and recall_ok else "FAIL")
        sys.exit(0 if fields_ok and recall_ok else 1)
