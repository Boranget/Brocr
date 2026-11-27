"""Build an LLM-friendly Markdown file for downstream TOC completion.

Output format:
  # <title>

  <!-- PDF_BOOKMARKS (source-provided, may be incomplete) -->
  ## Existing TOC
  - P1  封面
  - P11 第一章 往事
  - P18 第二章 柴垛
  <!-- /PDF_BOOKMARKS -->

  [P1]
  ...page text...

  [P2]
  ...page text...

Key design:
- Each page is prefixed with [P<absolute page number>] so a large AI can
  locate chapters and output exact page numbers.
- Image tags are stripped to save tokens; image placeholders like [IMAGE]
  keep the reading flow intact.
- PDF bookmarks are shown as-is (source of truth, may be incomplete). The
  downstream AI is asked to verify/complete them, not to trust them blindly.
"""
import re
from pathlib import Path


def build_llm_input(
    markdown_path: str,
    output_path: str,
    *,
    title: str = "",
    bookmarks=None,
) -> str:
    md_path = Path(markdown_path)
    out_path = Path(output_path)
    text = md_path.read_text(encoding="utf-8")

    # Split by page separator used in parse.py
    pages = re.split(r"\n\n---\n\n", text)

    parts = [f"# {title or md_path.stem}\n"]

    # Bookmark section
    if bookmarks:
        parts.append("## Existing TOC (from PDF bookmarks; verify and complete)\n")
        for b in bookmarks:
            indent = "  " * (b.get("level", 1) - 1)
            parts.append(f"{indent}- P{b.get('page', 0)}  {b.get('text', '').strip()}")
        parts.append("")

    # Page text with absolute markers, images collapsed
    for i, page in enumerate(pages, start=1):
        page = re.sub(r"!\[[^\]]*\]\([^)]*\)", "[IMAGE]", page)
        page = re.sub(r"<div[^>]*>.*?</div>", "[IMAGE]", page, flags=re.S)
        page = re.sub(r"<img[^>]*/?>", "[IMAGE]", page)
        page = page.strip()
        if page:
            parts.append(f"[P{i}]\n{page}\n")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")
    return str(out_path)
