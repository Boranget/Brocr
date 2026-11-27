"""Page-level fallback: detect pages that should be kept as full-page images.

Validated rules (v3):
  - cover:        >=2 doc_title blocks, <80 text chars, >40% image area
  - no-text:      <15 text chars (full-page art / blank / section divider)
  - mostly-image: <40 text chars and >40% image area
  - vertical-text:>=3 vertical_text blocks (vertical TOC etc.)
  - chart-page:   a chart block covering >60% of the page
"""
import re
from pathlib import Path

IMAGE_LABELS = {"image", "header_image", "footer_image", "chart"}
VERTICAL_LABEL = "vertical_text"
TITLE_LABEL = "doc_title"
CHART_LABEL = "chart"


def _area(bbox):
    try:
        x1, y1, x2, y2 = bbox
        return max(0, x2 - x1) * max(0, y2 - y1)
    except (TypeError, ValueError):
        return 0


def should_fallback(page_data: dict, width: int, height: int):
    """Return (fallback: bool, reasons: list[str], stats: dict)."""
    blocks = page_data.get("parsing_res_list", []) or []
    total = (width or 0) * (height or 0)
    if not blocks or total <= 0:
        return False, [], {}

    img_area = sum(_area(b.get("block_bbox")) for b in blocks
                   if b.get("block_label") in IMAGE_LABELS)
    img_ratio = img_area / total
    text_chars = sum(len(b.get("block_content") or "") for b in blocks)
    n_vertical = sum(1 for b in blocks if b.get("block_label") == VERTICAL_LABEL)
    n_chart = sum(1 for b in blocks if b.get("block_label") == CHART_LABEL)
    n_doctitle = sum(1 for b in blocks if b.get("block_label") == TITLE_LABEL)

    reasons = []
    if n_doctitle >= 2 and text_chars < 80 and img_ratio > 0.4:
        reasons.append("cover")
    if text_chars < 15:
        reasons.append("no-text")
    elif text_chars < 40 and img_ratio > 0.4:
        reasons.append("mostly-image")
    if n_vertical >= 3:
        reasons.append("vertical-text")
    if n_chart and img_ratio > 0.6:
        reasons.append("chart-page")

    stats = {
        "img_ratio": round(img_ratio, 3),
        "text_chars": text_chars,
        "vertical_blocks": n_vertical,
        "chart_blocks": n_chart,
        "doctitle_blocks": n_doctitle,
    }
    return bool(reasons), reasons, stats


def render_page_image(pdf, page_index: int, out_path: Path, dpi: int = 200) -> bool:
    """Render one page of a pymupdf Document to a JPEG file."""
    try:
        pix = pdf[page_index].get_pixmap(dpi=dpi)
        pix.save(str(out_path))
        return True
    except Exception:
        return False


def fallback_markdown(img_rel_path: str, page_no: int) -> str:
    return (f'<div style="text-align: center;">'
            f'<img src="{img_rel_path}" alt="Page {page_no}" width="95%" />'
            f'</div>')
