"""Step 5: write a new copy of the finance template. The template itself is never opened for writing."""
import shutil
from decimal import Decimal
from pathlib import Path

import openpyxl

TAB_LINES = "Promotional invoices"
TAB_PERSON = "Needs a person"
HEADERS = {
    TAB_LINES: ["Supplier", "Invoice number", "Invoice date", "Promotion", "Product", "Start date", "End date",
                "Units", "Amount (ex VAT)", "Check"],
    TAB_PERSON: ["File", "Supplier", "Invoice number", "Why it needs a person", "Lines read", "Lines add up to",
                 "Invoice says", "Correction (typed by a person)"],
}
MONEY_FORMAT = "#,##0.00"
DATE_FORMAT = "dd/mm/yyyy"
CENT = Decimal("0.01")


def _as_text(ws, row: int) -> None:
    """Text copied from a document is stored as text, never as a formula. openpyxl turns a
    string that starts with '=' into a formula; this sets it back. The value is unchanged."""
    for cell in ws[row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"


def _assert_headers(wb) -> None:
    for tab, expected in HEADERS.items():
        if tab not in wb.sheetnames:
            raise ValueError(f"template has no '{tab}' tab")
        actual = [c.value for c in wb[tab][1]][: len(expected)]
        if actual != expected:
            raise ValueError(f"template headers on '{tab}' changed: {actual}")


def write(template: Path, out_path: Path, results: list[dict]) -> list[tuple]:
    """Copy the template, fill both tabs, save, then read every money cell back.
    Returns the list of (tab, cell, Decimal) written, after verifying them."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(template, out_path)
    wb = openpyxl.load_workbook(out_path)
    _assert_headers(wb)
    lines_ws, person_ws = wb[TAB_LINES], wb[TAB_PERSON]
    money_cells = []

    for res in results:
        needs_person = bool(res["flags"])
        for line in res.get("lines", []):
            lines_ws.append([
                res.get("issuer"), res.get("invoice_number"), res.get("invoice_date"),
                line["promotion"], line["product"], line["start"], line["end"],
                line["units"], line["amount"], "Check" if needs_person else None,
            ])
            row = lines_ws.max_row
            _as_text(lines_ws, row)
            for col in (3, 6, 7):
                lines_ws.cell(row, col).number_format = DATE_FORMAT
            lines_ws.cell(row, 9).number_format = MONEY_FORMAT
            if line["amount"] is not None:
                money_cells.append((TAB_LINES, f"I{row}", line["amount"]))
        if needs_person:
            reasons = "; ".join(f["reason"] for f in res["flags"])
            person_ws.append([
                res["file"], res.get("issuer"), res.get("invoice_number"), reasons,
                len(res.get("lines", [])), res.get("lines_add_up_to"), res.get("net_total"), None,
            ])
            row = person_ws.max_row
            _as_text(person_ws, row)
            for col, value in ((6, res.get("lines_add_up_to")), (7, res.get("net_total"))):
                person_ws.cell(row, col).number_format = MONEY_FORMAT
                if value is not None:
                    money_cells.append((TAB_PERSON, f"{'F' if col == 6 else 'G'}{row}", value))

    wb.save(out_path)

    # Read back: Excel stores doubles, so check each money cell still equals its Decimal to the penny.
    check = openpyxl.load_workbook(out_path)
    for tab, ref, expected in money_cells:
        got = check[tab][ref].value
        if got is None or Decimal(repr(got)).quantize(CENT) != expected.quantize(CENT):
            raise ValueError(f"read-back mismatch {tab}!{ref}: wrote {expected}, read {got!r}")
    return money_cells
