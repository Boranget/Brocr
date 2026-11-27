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
from src.llm_input import build_llm_input


def main():
    ap = argparse.ArgumentParser(description="Scanned PDF -> Markdown/JSON -> EPUB or searchable PDF")
    ap.add_argument("input", help="input PDF or image file")
    ap.add_argument("--format", choices=["md", "epub", "pdf"], default="epub", help="output format (default: epub)")
    ap.add_argument("--out", default=None, help="output directory (default: <input>_converted)")
    ap.add_argument("--title", default=None, help="book title")
    ap.add_argument("--lang", default="zh", help="language tag (default: zh)")
    ap.add_argument("--llamacpp", default="auto", help="llama.cpp VLM backend URL; 'auto'=detect local service, 'none'=force PaddlePaddle")
    ap.add_argument("--keep", action="store_true", help="keep intermediate Markdown/JSON/imgs (default: yes)")
    args = ap.parse_args()

    src = Path(args.input)
    if not src.exists():
        ap.error(f"input not found: {src}")

    out_dir = Path(args.out) if args.out else src.with_name(src.stem + "_converted")
    title = args.title or src.stem

    # Auto-detect local llama.cpp OCR service (5-6x faster than PaddlePaddle CPU)
    import urllib.request
    llamacpp_url = None
    if args.llamacpp == "auto":
        try:
            urllib.request.urlopen("http://127.0.0.1:57000/health", timeout=2)
            llamacpp_url = "http://127.0.0.1:57000"
        except Exception:
            pass
    elif args.llamacpp != "none":
        llamacpp_url = args.llamacpp

    print(f"[pdf2book] input: {src}")
    print(f"[pdf2book] output dir: {out_dir}")
    print(f"[pdf2book] format: {args.format}")
    print(f"[pdf2book] VLM backend: {'llama.cpp ' + llamacpp_url if llamacpp_url else 'PaddlePaddle CPU (slow)'}\n")

    result = parse_document(
        str(src), str(out_dir),
        use_llamacpp=bool(llamacpp_url),
        llama_url=llamacpp_url,
    )
    print(f"\n[pdf2book] parsed {result['pages']} page(s), {result['image_count']} image(s), "
          f"{result['fallback_pages']} page(s) kept as full-page image")
    print(f"[pdf2book] markdown: {result['markdown']}")

    md = result["markdown"]

    # Extract PDF bookmarks (the ONLY TOC source). Used by both EPUB and for-llm.md.
    pdf_bookmarks = []
    if src.suffix.lower() == ".pdf":
        try:
            import pymupdf
            doc = pymupdf.open(str(src))
            pdf_bookmarks = [
                {"level": b[0], "text": b[1], "page": b[2]}
                for b in doc.get_toc()
            ]
            doc.close()
        except Exception:
            pdf_bookmarks = []

    # Always produce the LLM-friendly Markdown for downstream TOC completion.
    llm_md = build_llm_input(
        md, str(out_dir / "for-llm.md"),
        title=title, bookmarks=pdf_bookmarks,
    )
    print(f"[pdf2book] LLM input: {llm_md}")

    if args.format == "md":
        final = md
    elif args.format == "epub":
        final = build_epub(
            md, str(out_dir / (src.stem + ".epub")),
            title=title, lang=args.lang,
            pdf_bookmarks=pdf_bookmarks,
        )
    else:
        final = build_pdf(md, str(out_dir / (src.stem + "_searchable.pdf")), title=title)

    print(f"\n[pdf2book] DONE -> {final}")


if __name__ == "__main__":
    main()
