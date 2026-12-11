"""Fault injection: break a correct model answer on purpose and check a flag fires.

Usage (from the repo root): python golden/tools/fault_injection.py

No Azure call. Each golden invoice's raw strings stand in for a perfect model answer.
Each fault below mutates that answer the way a model or a document could go wrong,
then runs the chain's own grounding and checks. A fault passes when the expected
flag code fires. The figures come from the golden files at run time, never from
this file.
"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "invoice-agent" / "src"))

import tempfile  # noqa: E402

from chain import checks, ledger, model, sheet  # noqa: E402
import openpyxl  # noqa: E402


def base_answer(golden: dict) -> dict:
    data = dict(golden["header_raw"])
    data["lines"] = [dict(l["raw"], source_quote=None) for l in golden["lines"]]
    return data


def flags_for(data: dict, text: str) -> set[str]:
    codes = {"grounding_failed" for _ in model.ground(data, text)}
    return codes | {f["code"] for f in checks.build(data, text)["flags"]}


def bump(amount: str) -> str:
    """Change the last digit, so the string is still a plain amount but a different one."""
    return amount[:-1] + str((int(amount[-1]) + 1) % 10)


# name, expected flag code, mutation (returns False when it does not apply to this invoice)
def f_invented_amount(d):
    d["lines"][0]["amount"] = bump(d["lines"][0]["amount"])
    return True


def f_dropped_line(d):
    if len(d["lines"]) < 2:
        return False
    d["lines"].pop()
    return True


def f_net_misread(d):
    d["net_total"] = d["vat"]
    return True


def f_gross_misread(d):
    d["gross_total"] = d["net_total"]
    return True


def f_rate_copied_from_amount(d):
    d["lines"][0]["rate"] = d["lines"][0]["amount"]
    return True


def f_null_invoice_number(d):
    d["invoice_number"] = None
    return True


def f_null_amount(d):
    d["lines"][0]["amount"] = None
    return True


FAULTS = [
    ("model invents an amount not in the PDF", "grounding_failed", f_invented_amount),
    ("model skips a line", "lines_do_not_sum_to_net", f_dropped_line),
    ("model reads VAT as the net total", "lines_do_not_sum_to_net", f_net_misread),
    ("model reads the net as the gross", "net_plus_vat_not_gross", f_gross_misread),
    ("model copies the amount into the rate", "amount_read_twice", f_rate_copied_from_amount),
    ("model is not sure of the invoice number", "required_field_missing", f_null_invoice_number),
    ("model is not sure of a line amount", "required_field_missing", f_null_amount),
]


def main() -> None:
    goldens = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "golden" / "expected").glob("invoice-*.json"))]
    failures = 0
    tried = 0

    # Baseline: the unbroken answer raises exactly the golden set's single-invoice flags, no more, no fewer.
    cross = {"duplicate_invoice_number", "possible_double_claim", "rate_differs_across_invoices"}
    for g in goldens:
        text = (ROOT / "golden" / "artifacts" / "text" / g["file"].replace(".pdf", ".txt")).read_text(encoding="utf-8")
        expected = {f["code"] for f in g["flags"]} - cross
        got = flags_for(base_answer(g), text)
        if got != expected:
            failures += 1
            print(f"FAIL baseline {g['file']}: got {sorted(got)}, golden expects {sorted(expected)}")
    print(f"{'PASS' if not failures else 'FAIL'} baseline: unbroken answers raise exactly the golden flags on all {len(goldens)} invoices")

    for name, expected, mutate in FAULTS:
        hit = total = 0
        for g in goldens:
            text = (ROOT / "golden" / "artifacts" / "text" / g["file"].replace(".pdf", ".txt")).read_text(encoding="utf-8")
            data = copy.deepcopy(base_answer(g))
            if not mutate(data):
                continue
            total += 1
            if expected in flags_for(data, text):
                hit += 1
            else:
                print(f"  missed on {g['file']}")
        tried += total
        status = "PASS" if hit == total else "FAIL"
        failures += hit != total
        print(f"{status} {name}: '{expected}' fired on {hit}/{total} invoices")

    # Cross-invoice: the same invoice submitted twice.
    g = goldens[0]
    text = (ROOT / "golden" / "artifacts" / "text" / g["file"].replace(".pdf", ".txt")).read_text(encoding="utf-8")
    twins = []
    for name in ("a.pdf", "b.pdf"):
        built = checks.build(base_answer(g), text)
        built["file"] = name
        twins.append(built)
    checks.cross_invoice(twins)
    codes = {f["code"] for r in twins for f in r["flags"]}
    ok = {"duplicate_invoice_number", "possible_double_claim"} <= codes
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'} same invoice sent twice: duplicate and double-claim flags {'fired' if ok else 'missing'}")

    # Cross-run, through the ledger: earlier batch holds invoice A; this batch brings it back.
    def batch(name, sha):
        built = checks.build(base_answer(g), text)
        built.update(file=name, sha256=sha)
        return built

    cases = [
        ("same file and bytes read again (a re-run)", batch("a.pdf", "h1"), set()),
        ("same bytes under a new name (a resubmission)", batch("b.pdf", "h1"), {"duplicate_invoice_number", "possible_double_claim"}),
        ("different file with the same number and claims", batch("c.pdf", "h2"), {"duplicate_invoice_number", "possible_double_claim"}),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ledger.json"
        ledger.update(path, [], [batch("a.pdf", "h1")], "earlier")
        for name, res, expected in cases:
            ledger.check([res], ledger.load(path))
            codes = {f["code"] for f in res["flags"]}
            ok = codes == expected
            failures += not ok
            print(f"{'PASS' if ok else 'FAIL'} earlier run, {name}: flags {sorted(codes) or 'none'}")

    # A document whose text starts with '=' must land in the sheet as text, never as a formula.
    hostile = checks.build(base_answer(g), text)
    hostile.update(file="=HYPERLINK(\"http://example.invalid\",\"x\").pdf", sha256="h9")
    hostile["lines"][0]["product"] = "=1+1"
    hostile["flags"].append({"code": "test", "reason": "=2+2"})
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "t.xlsx"
        sheet.write(ROOT / "template.xlsx", out, [hostile])
        wb = openpyxl.load_workbook(out)
        cells = [c for ws in wb.worksheets for row in ws.iter_rows(min_row=2) for c in row
                 if isinstance(c.value, str) and c.value.startswith("=")]
        ok = len(cells) == 3 and all(c.data_type == "s" for c in cells)
    failures += not ok
    print(f"{'PASS' if ok else 'FAIL'} text that starts with '=' is written as text, not a formula: {len(cells)} cells checked")

    print(f"\nfaults injected: {tried + 2 + len(cases)}  failures: {failures}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
