"""Step 1: pull the text layer out of a PDF with pypdf. No AI.

The saved artifact is the source of truth for the grounding check: every string
the model returns must appear in it.
"""
from pathlib import Path

import pypdf


def extract_text(pdf_path: Path, artifact_dir: Path) -> tuple[str, list[str]]:
    """Return (artifact text, list of problems). Pages are joined with a form feed."""
    problems = []
    reader = pypdf.PdfReader(pdf_path)
    pages = [page.extract_text() or "" for page in reader.pages]
    if len(pages) > 1:
        problems.append(f"PDF has {len(pages)} pages; multi-page invoices are not handled yet")
    if not any(p.strip() for p in pages):
        problems.append("PDF has no text layer; needs OCR (Azure Document Intelligence)")
    if any("�" in p for p in pages):
        problems.append("text layer contains an unreadable character")
    text = "\f".join(pages)
    artifact_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / f"{pdf_path.stem}.txt").write_text(text, encoding="utf-8")
    return text, problems
