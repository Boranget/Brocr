#!/usr/bin/env python3
"""pdf2book - Convert scanned PDF into a reflowable book (EPUB) or searchable PDF.

Usage:
    python main.py <input.pdf> [--format epub|pdf|md] [--out DIR]
                   [--title TITLE] [--llamacpp URL] [--lang zh]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.parse import parse_document
from src.epub import build_epub
from src.pdfout import build_pdf


def main():
    ap = argparse.ArgumentParser(description="Scanned PDF -> Markdown/JSON -> EPUB or searchable PDF")
    ap.add_argument("input", help="input PDF or image file")
    ap.add_argument("--format", choices=["md", "epub", "pdf"], default="epub", help="output format (default: epub)")
    ap.add_argument("--out", default=None, help="output directory (default: <input>_converted)")
    ap.add_argument("--title", default=None, help="book title")
    ap.add_argument("--lang", default="zh", help="language tag (default: zh)")
    ap.add_argument("--llamacpp", default=None, help="use llama.cpp VLM backend at this URL")
    ap.add_argument("--keep", action="store_true", help="keep intermediate Markdown/JSON/imgs (default: yes)")
    args = ap.parse_args()

    src = Path(args.input)
    if not src.exists():
        ap.error(f"input not found: {src}")

    out_dir = Path(args.out) if args.out else src.with_name(src.stem + "_converted")
    title = args.title or src.stem

    print(f"[pdf2book] input: {src}")
    print(f"[pdf2book] output dir: {out_dir}")
    print(f"[pdf2book] format: {args.format}\n")

    result = parse_document(
        str(src), str(out_dir),
        use_llamacpp=bool(args.llamacpp),
        llama_url=args.llamacpp,
    )
    print(f"\n[pdf2book] parsed {result['pages']} page(s), {result['image_count']} image(s)")
    print(f"[pdf2book] markdown: {result['markdown']}")

    md = result["markdown"]
    if args.format == "md":
        final = md
    elif args.format == "epub":
        final = build_epub(md, str(out_dir / (src.stem + ".epub")), title=title, lang=args.lang)
    else:
        final = build_pdf(md, str(out_dir / (src.stem + "_searchable.pdf")), title=title)

    print(f"\n[pdf2book] DONE -> {final}")


if __name__ == "__main__":
    main()
