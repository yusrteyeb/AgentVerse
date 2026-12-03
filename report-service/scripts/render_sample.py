"""Render the test fixtures to out/*.local.pdf for visual checking.

Usage (from report-service/):
    .\\.venv\\Scripts\\python scripts\\render_sample.py           # PDFs only
    .\\.venv\\Scripts\\python scripts\\render_sample.py --png     # + PNG of every page (pypdfium2)
"""

import argparse
import json
import sys
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE_DIR))

from app.pdf import render_report  # noqa: E402

FIXTURES = SERVICE_DIR / "tests" / "fixtures" / "sample_report.json"
OUT_DIR = SERVICE_DIR / "out"


def to_png(pdf_path: Path, scale: float = 1.6) -> list[Path]:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(str(pdf_path))
    paths = []
    for index in range(len(document)):
        image = document[index].render(scale=scale).to_pil()
        path = pdf_path.with_name(f"{pdf_path.stem}-p{index + 1}.png")
        image.save(path)
        paths.append(path)
    document.close()
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--png", action="store_true", help="also export every page as PNG (pypdfium2)")
    args = parser.parse_args()

    OUT_DIR.mkdir(exist_ok=True)
    samples = json.loads(FIXTURES.read_text(encoding="utf-8"))
    for name, data in samples.items():
        path = OUT_DIR / f"sample-{name}.local.pdf"
        path.write_bytes(render_report(data))
        print(f"{path.relative_to(SERVICE_DIR)}  {path.stat().st_size:,} bytes")
        if args.png:
            for png in to_png(path):
                print(f"  {png.relative_to(SERVICE_DIR)}")


if __name__ == "__main__":
    main()
