"""Step 3: Markdown -> searchable PDF with reportlab (text is selectable)."""
from pathlib import Path
import re
import html as html_mod

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, PageBreak
from reportlab.lib.units import mm
from reportlab.lib.enums import TA_CENTER


def build_pdf(markdown_path: str, pdf_path: str, *, title: str = "Converted Document") -> str:
    md_path = Path(markdown_path)
    out_path = Path(pdf_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    lines = md_path.read_text(encoding="utf-8").splitlines()
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="ZhBody", parent=styles["BodyText"], leading=16, spaceAfter=6))
    styles.add(ParagraphStyle(name="ZhCenter", parent=styles["BodyText"], alignment=TA_CENTER, fontSize=10))

    doc = SimpleDocTemplate(str(out_path), pagesize=A4, leftMargin=18*mm, rightMargin=18*mm, topMargin=16*mm, bottomMargin=16*mm, title=title)
    story = []

    for line in lines:
        s = line.strip()
        if not s:
            story.append(Spacer(1, 4))
            continue
        if s == "---":
            story.append(PageBreak())
            continue
        m = re.match(r'<div[^>]*text-align:\s*center[^>]*>(.*?)</div>', s, re.I)
        img = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', s, re.I)
        if img:
            src = img.group(1)
            actual = next((p for p in [md_path.parent / src, md_path.parent / "imgs" / Path(src).name] if p.exists()), None)
            if actual:
                from PIL import Image as PILImage
                with PILImage.open(actual) as im:
                    w, h = im.size
                maxw = 150*mm
                scale = min(1.0, maxw / (w * 0.75))
                story.append(Image(str(actual), width=w*0.75*scale, height=h*0.75*scale))
                story.append(Spacer(1, 4))
            continue
        if m:
            inner = re.sub(r'<[^>]+>', '', m.group(1)).strip()
            if inner:
                story.append(Paragraph(html_mod.escape(inner), styles["ZhCenter"]))
            continue

        if s.startswith("#### "):
            story.append(Paragraph(html_mod.escape(s[5:]), styles["Heading4"]))
        elif s.startswith("### "):
            story.append(Paragraph(html_mod.escape(s[4:]), styles["Heading3"]))
        elif s.startswith("## "):
            story.append(Paragraph(html_mod.escape(s[3:]), styles["Heading2"]))
        elif s.startswith("# "):
            story.append(Paragraph(html_mod.escape(s[2:]), styles["Heading1"]))
        else:
            clean = re.sub(r'<[^>]+>', '', s)
            story.append(Paragraph(html_mod.escape(clean), styles["ZhBody"]))

    doc.build(story)
    return str(out_path)
