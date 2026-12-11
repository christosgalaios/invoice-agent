"""Step 4b: validation. Every check raises a flag with a plain reason; no check changes a value.
Overflagging is intended (CLAUDE.md B6)."""
import re
from collections import Counter, defaultdict
from decimal import Decimal

from . import parse

STANDARD_VAT_RATE = Decimal("0.20")  # used only when the invoice prints no rate
MONEY_TOKEN_RE = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})*\.\d{2}(?![\d])|(?<![\d.,])\d+\.\d{2}(?![\d])")
# Client ruling, 11 December 2026: Brightwell can only pay invoices. A document that
# describes its charge as a claim goes to a person. Checked on the PDF text, not by the model.
CLAIM_RE = re.compile(r"\bclaim(?:s|ed|ing)?\b", re.IGNORECASE)
REQUIRED_HEADER = ["issuer", "invoice_number", "invoice_date", "net_total", "vat", "gross_total"]
REQUIRED_LINE = ["promotion", "start", "end", "product", "units", "amount"]


def build(data: dict, text: str) -> dict:
    """Parse one grounded model result and run the single-invoice checks."""
    flags = []

    def flag(code, reason):
        flags.append({"code": code, "reason": reason})

    for field in REQUIRED_HEADER:
        if data.get(field) is None:
            flag("required_field_missing", f"{field} is empty")
    if data.get("currency") is None:
        flag("currency_missing", "no currency printed on the invoice; not assumed")
    if not data.get("lines"):
        flag("no_lines", "no product lines were read")
    claim_lines = [line.strip() for line in text.splitlines() if CLAIM_RE.search(line)]
    if claim_lines:
        flag("not_an_invoice", f"the document is a claim, not an invoice, and claims cannot be paid: '{claim_lines[0]}'")

    raw_dates = [data.get("invoice_date")] + [d for l in data.get("lines", []) for d in (l.get("start"), l.get("end"))]
    day_first_ok = parse.day_first_proven(raw_dates)
    invoice_date, why = parse.a_date(data.get("invoice_date"), day_first_ok)
    if why and data.get("invoice_date") is not None:
        flag("date_unparsed", f"invoice date '{data['invoice_date']}': {why}")

    totals = {}
    for field in ("net_total", "vat", "gross_total"):
        totals[field] = parse.money(data.get(field))
        if totals[field] is None and data.get(field) is not None:
            flag("money_unparsed", f"{field} '{data[field]}' is not a plain amount")

    lines = []
    line_sum = Decimal("0")
    sum_complete = True
    for index, raw in enumerate(data.get("lines", []), start=1):
        for field in REQUIRED_LINE:
            if raw.get(field) is None:
                flag("required_field_missing", f"line {index} {field} is empty")
        u = parse.units(raw.get("units"))
        a = parse.money(raw.get("amount"))
        r = parse.rate(raw.get("rate"))
        start, why_s = parse.a_date(raw.get("start"), day_first_ok)
        end, why_e = parse.a_date(raw.get("end"), day_first_ok)
        if u is None and raw.get("units") is not None:
            flag("units_unparsed", f"line {index} units '{raw['units']}' is not a whole number")
        if a is None:
            sum_complete = False
            if raw.get("amount") is not None:
                flag("money_unparsed", f"line {index} amount '{raw['amount']}' is not a plain amount")
        else:
            line_sum += a
        for label, value, reason in (("start", raw.get("start"), why_s), ("end", raw.get("end"), why_e)):
            if reason and value is not None:
                flag("date_unparsed", f"line {index} {label} '{value}': {reason}")
        if start and end and end < start:
            flag("period_inverted", f"line {index} ends {end} before it starts {start}")
        if end and invoice_date and invoice_date < end:
            flag("invoiced_before_promotion_end", f"line {index}: invoice dated {invoice_date}, promotion ends {end}")
        if r is not None and u is not None and a is not None and Decimal(u) * r != a:
            flag("units_times_rate_mismatch", f"line {index}: {u} x {r} = {Decimal(u) * r}, invoice says {a}")
        lines.append({
            "raw": raw,
            "promotion": raw.get("promotion"),
            "product": raw.get("product"),
            "start": start,
            "end": end,
            "units": u,
            "rate": r,
            "amount": a,
            "implied_rate": (a / Decimal(u)) if (a is not None and u) else None,
        })

    net, vat, gross = totals["net_total"], totals["vat"], totals["gross_total"]
    if sum_complete and net is not None and line_sum != net:
        flag("lines_do_not_sum_to_net", f"lines add up to {line_sum}, invoice says {net}")
    if None not in (net, vat, gross) and net + vat != gross:
        flag("net_plus_vat_not_gross", f"{net} + {vat} = {net + vat}, invoice says {gross}")
    vat_rate = parse.vat_rate_from_label(data.get("vat_label")) or STANDARD_VAT_RATE
    if net is not None and vat is not None:
        expected = (net * vat_rate).quantize(Decimal("0.01"))
        if expected != vat:
            flag("vat_not_at_rate", f"{vat_rate:%} of {net} is {expected}, invoice says {vat}")

    # Coverage: every amount printed in the text must be a line amount, a rate or a total.
    printed = Counter(MONEY_TOKEN_RE.findall(text))
    used = Counter(v for v in [data.get("net_total"), data.get("vat"), data.get("gross_total")] if v)
    for raw in data.get("lines", []):
        for field in ("amount", "rate"):
            if raw.get(field):
                used[raw[field]] += 1
    leftover = printed - used
    if leftover:
        flag("amount_not_accounted_for", f"amounts in the PDF text not read as a line, rate or total: {sorted(leftover.elements())}")
    reused = used - printed
    if reused:
        flag("amount_read_twice", f"amounts read more often than the PDF prints them: {sorted(reused.elements())}")

    return {
        "issuer": data.get("issuer"),
        "invoice_number": data.get("invoice_number"),
        "invoice_date": invoice_date,
        "currency": data.get("currency"),
        "net_total": net,
        "vat": vat,
        "gross_total": gross,
        "lines": lines,
        "lines_add_up_to": line_sum if sum_complete else None,
        "flags": flags,
    }


def cross_invoice(results: list[dict]) -> None:
    """Checks that need the whole batch. Adds flags in place."""
    by_number = defaultdict(list)
    by_claim = defaultdict(list)
    by_rate = defaultdict(list)
    for res in results:
        if res.get("failed"):
            continue
        # A null in a key already raises its own flag; it must not also match other nulls.
        if None not in (res["issuer"], res["invoice_number"]):
            by_number[(res["issuer"], res["invoice_number"])].append(res)
        for i, line in enumerate(res["lines"], start=1):
            claim = (res["issuer"], line["promotion"], line["product"], line["start"], line["end"])
            if None not in claim:
                by_claim[claim].append((res, i))
            if line["implied_rate"] is not None and None not in claim[:3]:
                by_rate[claim[:3]].append((res, i, line["implied_rate"]))

    for (issuer, number), group in by_number.items():
        if len(group) > 1:
            files = [r["file"] for r in group]
            for r in group:
                r["flags"].append({"code": "duplicate_invoice_number", "reason": f"{issuer} {number} also appears in {files}"})
    for key, group in by_claim.items():
        if len(group) > 1:
            where = ", ".join(f"{r['file']} line {i}" for r, i in group)
            for r, i in group:
                r["flags"].append({"code": "possible_double_claim",
                                   "reason": f"line {i}: same retailer, promotion, product and dates also claimed in {where}"})
    for key, group in by_rate.items():
        if len({rate for _, _, rate in group}) > 1:
            where = ", ".join(f"{r['file']} line {i} = {rate}" for r, i, rate in group)
            for r, i, _ in group:
                r["flags"].append({"code": "rate_differs_across_invoices",
                                   "reason": f"line {i}: same retailer, promotion and product at different rates per unit: {where}"})
