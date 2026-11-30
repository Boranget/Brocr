"""Step 2: Markdown + imgs/ -> EPUB.

TOC comes ONLY from the source PDF's own bookmarks. If the PDF has no bookmarks,
the EPUB has no chapter TOC. Chapter discovery/completion is intentionally
delegated to a downstream large AI using the LLM-friendly Markdown produced
in Step 1 (see src/llm_input.py).
"""
import re
from pathlib import Path

import markdown as md_lib
from ebooklib import epub


def _clean_markdown(text: str) -> str:
    """Strip OCR-emitted LaTeX artifacts that render as raw markup in EPUB.

    PaddleOCR-VL sometimes emits emphasis as ``$\\underset{\\cdot}{字}$`` and
    simple numbers/math as ``$ ^{23} $`` / ``$ 145 \\times 220 $``. Readers
    display these literally, so unwrap to the plain text.
    """
    def unwrap_dollar(m):
        inner = m.group(1).strip()
        inner = re.sub(r"\\underset\s*\{[^}]*\}\s*\{([^}]*)\}", r"\1", inner)
        inner = re.sub(r"\\times", "×", inner)
        inner = re.sub(r"\^\{([^}]*)\}", r"\1", inner)
        inner = re.sub(r"\\([A-Za-z]+)", r"\1", inner)
        return inner

    text = re.sub(r"\$([^$\n]{1,200}?)\$", unwrap_dollar, text)
    text = re.sub(r"\\underset\s*\{[^}]*\}\s*\{([^}]*)\}", r"\1", text)
    return text


def _collect_toc(pdf_bookmarks=None, fallback_title: str = "Content"):
    """Build TOC entries from PDF bookmarks only."""
    entries = []
    for b in (pdf_bookmarks or []):
        text = (b.get("text") or "").strip()
        if text:
            entries.append({
                "text": text,
                "page": b.get("page", 0),
                "level": b.get("level", 1),
                "label": "bookmark",
                "id": f"toc-{len(entries)+1}",
            })
    if not entries:
        # ebooklib needs at least one spine/nav item; a single placeholder is
        # used so readers don't show a broken empty TOC.
        entries = [{"text": fallback_title, "page": 0, "level": 1,
                    "label": "placeholder", "id": "toc-1"}]
    return entries


def build_epub(
    markdown_path: str,
    epub_path: str,
    *,
    title: str = "Converted Document",
    lang: str = "zh",
    pdf_bookmarks=None,
) -> str:
    md_path = Path(markdown_path)
    out_path = Path(epub_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    text = _clean_markdown(md_path.read_text(encoding="utf-8"))
    body = md_lib.markdown(text, extensions=["extra", "tables", "sane_lists"])

    # Wrap each page in an anchor div (pages separated by '---' in combined MD)
    page_chunks = re.split(r"<hr\s*/?>", body)
    if len(page_chunks) > 1:
        body = "".join(
            f'<div id="page-{i}">{chunk}</div>' for i, chunk in enumerate(page_chunks, start=1)
        )
    else:
        body = f'<div id="page-1">{body}</div>'

    toc_entries = _collect_toc(pdf_bookmarks, title)

    # Place a TOC anchor at the start of the bookmarked page. Do NOT inject
    # visible headings from bookmark text: bookmark names often differ from
    # OCR'd headings and would duplicate/contradict the body.
    for entry in toc_entries:
        anchor = f'<a id="{entry["id"]}"></a>'
        pnum = entry.get("page", 0)
        if pnum:
            pat = re.compile(rf'(<div id="page-{pnum}">)')
            if pat.search(body):
                body = pat.sub(lambda m: m.group(1) + anchor, body, count=1)
                continue
        body = anchor + body

    # Embed images
    img_dir = md_path.parent / "imgs"
    used_images = set(re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', body))

    book = epub.EpubBook()
    book.set_identifier(f"pdf2book-{md_path.stem}")
    book.set_title(title)
    book.set_language(lang)

    chapter = epub.EpubHtml(title="Content", file_name="content.xhtml", lang=lang)
    new_body = body
    for i, src in enumerate(sorted(used_images)):
        img_file = Path(src)
        candidates = [md_path.parent / img_file, img_dir / img_file.name]
        actual = next((c for c in candidates if c.exists()), None)
        if not actual:
            continue
        ext = actual.suffix.lower().lstrip(".") or "jpg"
        media = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
        item = epub.EpubItem(uid=f"img_{i}", file_name=f"images/{actual.name}",
                            media_type=media, content=actual.read_bytes())
        book.add_item(item)
        new_body = new_body.replace(f'"{src}"', f'"images/{actual.name}"').replace(
            f"'{src}'", f"'images/{actual.name}'"
        )
    chapter.content = f"<html><body>{new_body}</body></html>"
    book.add_item(chapter)

    # TOC from bookmarks, nested by level when sub-items exist
    links = [epub.Link(f"content.xhtml#{e['id']}", e["text"], e["id"]) for e in toc_entries]
    levels = [e.get("level", 1) for e in toc_entries]
    if any(l > 1 for l in levels):
        tree, stack = [], []
        for link, lv in zip(links, levels):
            node = (link, [])
            while len(stack) >= lv:
                stack.pop()
            if stack:
                stack[-1][1].append(node)
            else:
                tree.append(node)
            stack.append(node)
        def to_epub(nodes):
            out = []
            for link, children in nodes:
                out.append(link if not children else (link, to_epub(children)))
            return out
        book.toc = to_epub(tree)
    else:
        book.toc = links
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", chapter]

    epub.write_epub(str(out_path), book)
    return str(out_path)
