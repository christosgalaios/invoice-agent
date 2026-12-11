"""Golden-set step 1: the Python channel.

For every PDF in the input folder, save:
  - the pypdf text layer, one file per invoice, pages separated by a form feed
  - a PNG render of every page at 200 dpi, for visual transcription

Usage: python extract.py <pdf_dir> <artifact_dir>
Needs pypdf and pypdfium2. No AI is called here.
"""
import sys
from pathlib import Path

import pypdf
import pypdfium2


def main(pdf_dir: Path, out_dir: Path) -> None:
    text_dir = out_dir / "text"
    png_dir = out_dir / "png"
    text_dir.mkdir(parents=True, exist_ok=True)
    png_dir.mkdir(parents=True, exist_ok=True)

    for pdf_path in sorted(pdf_dir.glob("*.pdf")):
        reader = pypdf.PdfReader(pdf_path)
        pages = [page.extract_text() or "" for page in reader.pages]
        (text_dir / f"{pdf_path.stem}.txt").write_text("\f".join(pages), encoding="utf-8")

        doc = pypdfium2.PdfDocument(str(pdf_path))
        for index in range(len(doc)):
            image = doc[index].render(scale=200 / 72).to_pil()
            image.save(png_dir / f"{pdf_path.stem}-p{index + 1}.png")
        print(f"{pdf_path.name}: {len(pages)} page(s)")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
