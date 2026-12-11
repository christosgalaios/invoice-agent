"""Golden-set step 2: combine the two channels and compute the expected answers.

Inputs
  golden/visual/transcription.json   strings Claude read off the page images
  golden/artifacts/text/*.txt        the pypdf text layer (Python channel)

Outputs
  golden/expected/<invoice>.json     expected strings, parsed values, checks and flags
  golden/expected/summary.json       one row per invoice, plus cross-invoice findings

Rules (CLAUDE.md B1 to B6)
  - Strings are kept exactly as printed. Python parses them; nothing is corrected.
  - Money is Decimal from the string. No float anywhere.
  - A value that does not parse, or a channel disagreement, is null plus a flag.
  - Checks raise flags; they never change a value.

Usage: python build_golden.py <golden_dir>
"""
import json
import re
import sys
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

STANDARD_VAT_RATE = Decimal("0.20")  # UK standard rate; used only when the invoice states no rate
MONEY_RE = re.compile(r"^(\d{1,3}(,\d{3})*|\d+)\.\d{2}$")
RATE_RE = re.compile(r"^\d+\.\d+$")
UNITS_RE = re.compile(r"^(\d{1,3}(,\d{3})+|\d+)$")
NAMED_DATE_FORMATS = ["%d %B %Y", "%d-%b-%y", "%Y-%m-%d"]
NUMERIC_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})$")
HEADER_FIELDS = ["issuer", "invoice_number", "invoice_date", "net_total", "vat", "gross_total"]
LINE_FIELDS = ["promotion", "start", "end", "product", "units", "rate", "amount"]


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def parse_money(raw):
    if raw is None or not MONEY_RE.match(raw):
        return None
    return Decimal(raw.replace(",", ""))


def parse_rate(raw):
    if raw is None or not RATE_RE.match(raw):
        return None
    return Decimal(raw)


def parse_units(raw):
    if raw is None or not UNITS_RE.match(raw):
        return None
    return int(raw.replace(",", ""))


def day_first_settled(raw_dates) -> bool:
    """Numeric d/m dates are only read day-first if some date on the same
    invoice has a first part above 12, which proves the order."""
    for raw in raw_dates:
        match = NUMERIC_DATE_RE.match(raw or "")
        if match and int(match.group(1)) > 12:
            return True
    return False


def parse_date(raw, day_first_ok: bool):
    if raw is None:
        return None, "missing"
    for fmt in NAMED_DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date(), None
        except ValueError:
            pass
    match = NUMERIC_DATE_RE.match(raw)
    if match:
        first, second, year = int(match.group(1)), int(match.group(2)), match.group(3)
        if first <= 12 and second <= 12 and not day_first_ok:
            return None, "ambiguous day/month"
        full_year = int(year) + 2000 if len(year) == 2 else int(year)
        try:
            return date(full_year, second, first), None
        except ValueError:
            return None, "not a real date"
    return None, "unknown date format"


def stated_vat_rate(label):
    match = re.search(r"(\d+(\.\d+)?)%", label or "")
    return Decimal(match.group(1)) / 100 if match else None


def cross_check(inv, text: str):
    """Python channel against visual channel. Returns a list of disagreements."""
    flat = squash(text)
    problems = []
    for field in HEADER_FIELDS:
        value = inv[field]
        if value is not None and squash(value) not in flat:
            problems.append(f"{field} '{value}' not found in text layer")
    for index, line in enumerate(inv["lines"], start=1):
        for field in LINE_FIELDS:
            value = line[field]
            if value is not None and squash(value) not in flat:
                problems.append(f"line {index} {field} '{value}' not found in text layer")
    if inv["currency"] is not None and inv["currency"] not in text:
        if "�" in text:
            problems.append(
                f"currency '{inv['currency']}' is printed on the page but the text layer has an unreadable glyph"
            )
        else:
            problems.append(f"currency '{inv['currency']}' not found in text layer")
    # Coverage: each product must appear in the text layer as often as it was transcribed.
    counts = defaultdict(int)
    for line in inv["lines"]:
        counts[line["product"]] += 1
    for product, expected in counts.items():
        found = flat.count(product)
        if found != expected:
            problems.append(f"product '{product}' transcribed {expected} time(s), text layer has {found}")
    return problems


RULINGS = json.loads((Path(__file__).resolve().parents[1] / "client_rulings.json").read_text(encoding="utf-8"))


def build_invoice(inv, text: str):
    flags = []

    def flag(code, reason):
        flags.append({"code": code, "reason": reason})

    ruling = RULINGS["not_an_invoice"]
    if inv["file"] in ruling["files"]:
        flag("not_an_invoice", f"client ruling {ruling['date']}: {ruling['ruling']}")

    disagreements = cross_check(inv, text)
    for item in disagreements:
        flag("channel_disagreement", item)

    raw_dates = [inv["invoice_date"]] + [d for line in inv["lines"] for d in (line["start"], line["end"])]
    day_first_ok = day_first_settled(raw_dates)

    invoice_date, why = parse_date(inv["invoice_date"], day_first_ok)
    if why:
        flag("date_unparsed", f"invoice date '{inv['invoice_date']}': {why}")

    if inv["currency"] is None:
        flag("currency_missing", "no currency printed on the document; not assumed")

    totals = {}
    for field in ("net_total", "vat", "gross_total"):
        totals[field] = parse_money(inv[field])
        if totals[field] is None:
            flag("money_unparsed", f"{field} '{inv[field]}' did not parse")

    lines_out = []
    line_sum = Decimal("0")
    all_amounts_parsed = True
    for index, line in enumerate(inv["lines"], start=1):
        units = parse_units(line["units"])
        amount = parse_money(line["amount"])
        rate = parse_rate(line["rate"])
        start, why_start = parse_date(line["start"], day_first_ok)
        end, why_end = parse_date(line["end"], day_first_ok)
        if units is None:
            flag("units_unparsed", f"line {index} units '{line['units']}' did not parse")
        if amount is None:
            all_amounts_parsed = False
            flag("money_unparsed", f"line {index} amount '{line['amount']}' did not parse")
        else:
            line_sum += amount
        if why_start:
            flag("date_unparsed", f"line {index} start '{line['start']}': {why_start}")
        if why_end:
            flag("date_unparsed", f"line {index} end '{line['end']}': {why_end}")
        if start and end and end < start:
            flag("period_inverted", f"line {index} ends {end} before it starts {start}")
        if end and invoice_date and invoice_date < end:
            flag("invoiced_before_promotion_end", f"line {index}: invoice dated {invoice_date}, promotion ends {end}")
        if rate is not None and units is not None and amount is not None:
            if Decimal(units) * rate != amount:
                flag(
                    "units_times_rate_mismatch",
                    f"line {index}: {units} x {rate} = {Decimal(units) * rate}, invoice says {amount}",
                )
        implied_rate = None
        if units and amount is not None:
            implied_rate = amount / Decimal(units)
        lines_out.append(
            {
                "raw": line,
                "parsed": {
                    "promotion": line["promotion"],
                    "product": line["product"],
                    "start": start.isoformat() if start else None,
                    "end": end.isoformat() if end else None,
                    "units": units,
                    "rate": str(rate) if rate is not None else None,
                    "amount": str(amount) if amount is not None else None,
                    "implied_rate_per_unit": str(implied_rate) if implied_rate is not None else None,
                },
            }
        )

    net, vat, gross = totals["net_total"], totals["vat"], totals["gross_total"]
    computed = {"lines_add_up_to": str(line_sum) if all_amounts_parsed else None}
    if all_amounts_parsed and net is not None and line_sum != net:
        flag("lines_do_not_sum_to_net", f"lines add up to {line_sum}, invoice says {net}")
    if net is not None and vat is not None and gross is not None and net + vat != gross:
        flag("net_plus_vat_not_gross", f"{net} + {vat} = {net + vat}, invoice says {gross}")
    rate_label = stated_vat_rate(inv["vat_label"])
    vat_rate_used = rate_label if rate_label is not None else STANDARD_VAT_RATE
    if net is not None and vat is not None:
        expected_vat = (net * vat_rate_used).quantize(Decimal("0.01"))
        computed["vat_at_rate"] = str(expected_vat)
        computed["vat_rate_used"] = str(vat_rate_used)
        computed["vat_rate_source"] = "stated on invoice" if rate_label is not None else "not stated; UK standard 20% assumed for the check only"
        if expected_vat != vat:
            flag("vat_not_at_rate", f"{vat_rate_used:%} of {net} is {expected_vat}, invoice says {vat}")

    return {
        "file": inv["file"],
        "header_raw": {k: inv[k] for k in ["issuer", "invoice_number", "invoice_date", "currency", "net_total", "vat_label", "vat", "gross_total"]},
        "header_parsed": {
            "supplier": inv["issuer"],
            "supplier_note": "Taken as the issuing retailer. Open client question: which party the template's Supplier column means.",
            "invoice_number": inv["invoice_number"],
            "invoice_date": invoice_date.isoformat() if invoice_date else None,
            "currency": inv["currency"],
            "net_total": str(net) if net is not None else None,
            "vat": str(vat) if vat is not None else None,
            "gross_total": str(gross) if gross is not None else None,
        },
        "computed": computed,
        "lines": lines_out,
        "flags": flags,
    }


def cross_invoice(results):
    """Checks that need more than one invoice. Adds flags to the invoices involved."""
    findings = []
    by_number = defaultdict(list)
    by_claim = defaultdict(list)
    by_promo_product = defaultdict(list)
    for res in results:
        hp = res["header_parsed"]
        by_number[(hp["supplier"], hp["invoice_number"])].append(res)
        for index, line in enumerate(res["lines"], start=1):
            p = line["parsed"]
            by_claim[(hp["supplier"], p["promotion"], p["product"], p["start"], p["end"])].append((res, index))
            if p["implied_rate_per_unit"] is not None:
                # Same retailer only: rates legitimately differ between retailers.
                key = (hp["supplier"], p["promotion"], p["product"])
                by_promo_product[key].append((res, index, Decimal(p["implied_rate_per_unit"])))

    for (supplier, number), group in by_number.items():
        if len(group) > 1:
            files = [r["file"] for r in group]
            findings.append({"code": "duplicate_invoice_number", "detail": f"{supplier} {number} in {files}"})
            for r in group:
                r["flags"].append({"code": "duplicate_invoice_number", "reason": f"same supplier and number also in {files}"})

    for (supplier, promo, product, start, end), group in by_claim.items():
        files = sorted({r["file"] for r, _ in group})
        if len(group) > 1:
            detail = f"{supplier} / {promo} / {product} / {start} to {end} claimed on lines {[(r['file'], i) for r, i in group]}"
            findings.append({"code": "possible_double_claim", "detail": detail})
            for r, i in group:
                r["flags"].append({"code": "possible_double_claim", "reason": f"line {i}: {detail}"})

    for (supplier, promo, product), group in by_promo_product.items():
        rates = {rate for _, _, rate in group}
        if len(rates) > 1:
            detail = f"{supplier} / {promo} / {product}: implied rate per unit differs across invoices " + ", ".join(
                f"{r['file']} line {i} = {rate}" for r, i, rate in group
            )
            findings.append({"code": "rate_differs_across_invoices", "detail": detail})
            for r, i, rate in group:
                r["flags"].append({
                    "code": "rate_differs_across_invoices",
                    "reason": f"line {i}: implied {rate} per unit; same promotion and product at other rates elsewhere. Needs the agreed rate card.",
                })
    return findings


def main(golden_dir: Path) -> None:
    transcription = json.loads((golden_dir / "visual" / "transcription.json").read_text(encoding="utf-8"))
    out_dir = golden_dir / "expected"
    out_dir.mkdir(exist_ok=True)

    results = []
    for inv in transcription["invoices"]:
        text = (golden_dir / "artifacts" / "text" / (Path(inv["file"]).stem + ".txt")).read_text(encoding="utf-8")
        results.append(build_invoice(inv, text))

    findings = cross_invoice(results)

    numbers = sorted(int(re.search(r"(\d+)", r["file"]).group(1)) for r in results)
    gaps = [n for n in range(numbers[0], numbers[-1] + 1) if n not in numbers]

    summary = {"invoices": [], "cross_invoice_findings": findings, "file_number_gaps": gaps}
    for res in results:
        res["needs_person"] = bool(res["flags"])
        res["provenance"] = {
            "visual_channel": "Claude (claude-opus-5-5) reading golden/artifacts/png at 200 dpi",
            "python_channel": "pypdf text layer, golden/artifacts/text",
            "built_by": "golden/tools/build_golden.py",
            "status": "Claude-generated golden standard, accepted by the owner on 2026-12-07 without a human key",
        }
        (out_dir / (Path(res["file"]).stem + ".json")).write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        summary["invoices"].append({
            "file": res["file"],
            "supplier": res["header_parsed"]["supplier"],
            "invoice_number": res["header_parsed"]["invoice_number"],
            "lines": len(res["lines"]),
            "lines_add_up_to": res["computed"]["lines_add_up_to"],
            "invoice_says": res["header_parsed"]["net_total"],
            "needs_person": res["needs_person"],
            "flag_codes": sorted({f["code"] for f in res["flags"]}),
        })
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    for row in summary["invoices"]:
        print(f"{row['file']:16} {row['invoice_number']:16} lines={row['lines']} sum={row['lines_add_up_to']:>9} says={row['invoice_says']:>9} person={row['needs_person']!s:5} {row['flag_codes']}")
    print("cross-invoice findings:")
    for f in findings:
        print(" ", f["code"], "|", f["detail"])
    print("file number gaps:", gaps)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
