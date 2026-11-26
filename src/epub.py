"""Step 2: Markdown + imgs/ -> EPUB (embedded images, real text)."""
from pathlib import Path
import re

import markdown as md_lib
from ebooklib import epub


def build_epub(markdown_path: str, epub_path: str, *, title: str = "Converted Document", lang: str = "zh") -> str:
    md_path = Path(markdown_path)
    out_path = Path(epub_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    text = md_path.read_text(encoding="utf-8")
    body = md_lib.markdown(text, extensions=["extra", "tables", "sane_lists"])

    # <img src="imgs/xxx.jpg"> -> embed as EPUB item, rewrite src
    img_dir = md_path.parent / "imgs"
    used_images = set(re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', body))

    book = epub.EpubBook()
    book.set_identifier(f"pdf2book-{Path(markdown_path).stem}")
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
        item = epub.EpubItem(uid=f"img_{i}", file_name=f"images/{actual.name}", media_type=media, content=actual.read_bytes())
        book.add_item(item)
        new_body = new_body.replace(f'"{src}"', f'"images/{actual.name}"').replace(f"'{src}'", f"'images/{actual.name}'")
    chapter.content = f"<html><body>{new_body}</body></html>"

    book.add_item(chapter)
    book.toc = [epub.Link("content.xhtml", "Content", "content")]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", chapter]

    epub.write_epub(str(out_path), book)
    return str(out_path)
