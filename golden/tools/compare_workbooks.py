"""Determinism check: compare two chain workbooks cell by cell.

Usage: python compare_workbooks.py <a.xlsx> <b.xlsx>

Compares cell values on every tab. File names and run times differ between runs,
so only the cells are compared. Exits 1 on any difference.
"""
import sys

import openpyxl


def cells(path):
    wb = openpyxl.load_workbook(path)
    return {ws.title: [[c.value for c in row] for row in ws.iter_rows()] for ws in wb.worksheets}


def main(a_path, b_path):
    a, b = cells(a_path), cells(b_path)
    diffs = []
    if a.keys() != b.keys():
        diffs.append(f"tabs differ: {list(a)} vs {list(b)}")
    compared = 0
    for tab in a.keys() & b.keys():
        rows_a, rows_b = a[tab], b[tab]
        if len(rows_a) != len(rows_b):
            diffs.append(f"{tab}: {len(rows_a)} rows vs {len(rows_b)} rows")
        for r, (ra, rb) in enumerate(zip(rows_a, rows_b), start=1):
            for c, (va, vb) in enumerate(zip(ra, rb), start=1):
                compared += 1
                if va != vb:
                    diffs.append(f"{tab} row {r} col {c}: {va!r} vs {vb!r}")
    print(f"cells compared: {compared}  differences: {len(diffs)}")
    for d in diffs:
        print("  " + d)
    sys.exit(1 if diffs else 0)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
