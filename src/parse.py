"""Step 1: PDF/image -> Markdown (with imgs/) + structured JSON via PaddleOCR-VL.

Pages are rendered and processed ONE AT A TIME:
  - progress is visible per page
  - each page's raw result is saved immediately (resume-safe)
  - page-level fallback (cover, vertical TOC, illustration) is applied per page
"""
import json
from pathlib import Path
from typing import Optional

from paddleocr import PaddleOCRVL

from src.page_fallback import should_fallback, render_page_image, fallback_markdown

TITLE_LABELS = {"doc_title", "header", "paragraph_title", "section_title", "chapter_title"}


def _load_or_render_pages(src: Path, out: Path, dpi: int = 200):
    """Return list of per-page image paths. PDF pages are rendered once and cached."""
    page_dir = out / "page_images"
    page_dir.mkdir(parents=True, exist_ok=True)

    if src.suffix.lower() == ".pdf":
        import pymupdf
        doc = pymupdf.open(str(src))
        paths = []
        for i in range(len(doc)):
            p = page_dir / f"page_{i+1:03d}.png"
            if not p.exists():
                doc[i].get_pixmap(dpi=dpi).save(str(p))
            paths.append(p)
        n = len(doc)
        doc.close()
        return paths, n
    else:
        return [src], 1


def parse_document(
    input_path: str,
    output_dir: str,
    *,
    use_llamacpp: bool = False,
    llama_url: Optional[str] = None,
    device: str = "cpu",
    dpi: int = 200,
    resume: bool = True,
) -> dict:
    """Parse a PDF or image into Markdown + JSON + extracted images, page by page."""
    src = Path(input_path)
    if not src.exists():
        raise FileNotFoundError(src)

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    img_dir = out / "imgs"
    img_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = out / "raw_pages"
    raw_dir.mkdir(parents=True, exist_ok=True)

    kwargs = dict(
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_chart_recognition=False,
        use_seal_recognition=False,
    )
    if use_llamacpp:
        if not llama_url:
            raise ValueError("llama_url is required when use_llamacpp=True")
        kwargs.update(
            vl_rec_backend="llama-cpp-server",
            vl_rec_server_url=llama_url,
            vl_rec_max_concurrency=4,  # 3x faster; requires service --parallel 4
        )

    print(f"[parse] initializing PaddleOCR-VL (device={device}, llama.cpp={use_llamacpp}) ...", flush=True)
    pipeline = PaddleOCRVL(**kwargs)
    print("[parse] pipeline ready.", flush=True)

    page_paths, total_pages = _load_or_render_pages(src, out, dpi)
    print(f"[parse] {total_pages} page(s) to process", flush=True)

    pages_md = []
    page_results = []
    img_count = 0
    fallback_count = 0

    for i, page_img in enumerate(page_paths, start=1):
        # resume: load cached raw result if available
        raw_json = raw_dir / f"{i:03d}_res.json"
        raw_md = raw_dir / f"{i:03d}.md"
        if resume and raw_json.exists() and raw_md.exists():
            raw = json.loads(raw_json.read_text(encoding="utf-8"))
            texts = raw_md.read_text(encoding="utf-8")
            cached_imgs = raw.get("images", [])
            imgs = {name: "" for name in cached_imgs} if isinstance(cached_imgs, list) else dict(cached_imgs)
            titles = raw.get("titles", [])
            print(f"[page {i:>3}/{total_pages}] cached", flush=True)
        else:
            t0 = __import__("time").time()
            res_list = pipeline.predict(str(page_img))
            res = res_list[0] if res_list else None
            if res is None:
                raise RuntimeError(f"no result for page {i}")

            res.save_to_json(save_path=str(raw_dir))
            res.save_to_markdown(save_path=str(raw_dir))

            md = res.markdown or {}
            texts = md.get("markdown_texts", "") or ""
            if not isinstance(texts, str):
                texts = "\n".join(texts)
            imgs = md.get("markdown_images", {}) or {}

            try:
                data = res.json.get("res", res.json) if hasattr(res, "json") else {}
            except Exception:
                data = {}

            titles = []
            for blk in (data.get("parsing_res_list") or []):
                label = blk.get("block_label", "")
                if label in TITLE_LABELS:
                    content = (blk.get("block_content") or "").strip()
                    if content:
                        titles.append({
                            "label": label, "text": content,
                            "bbox": blk.get("block_bbox"),
                        })

            # cache raw page result for resume
            raw_json.write_text(json.dumps({
                "page": i,
                "images": list(imgs.keys()),
                "titles": titles,
                "layout": {
                    "width": data.get("width", 0),
                    "height": data.get("height", 0),
                    "parsing_res_list": data.get("parsing_res_list", []),
                },
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            raw_md.write_text(texts, encoding="utf-8")
            dt = __import__("time").time() - t0
            print(f"[page {i:>3}/{total_pages}] {dt:.1f}s", flush=True)

        # page-level fallback
        fb, reasons, fb_stats = False, [], {}
        if src.suffix.lower() == ".pdf":
            layout = json.loads(raw_json.read_text(encoding="utf-8")).get("layout", {})
            fb, reasons, fb_stats = should_fallback(
                layout, layout.get("width", 0), layout.get("height", 0)
            )
            if fb:
                img_name = f"full_page_{i:03d}.jpg"
                if render_page_image_from_path(page_img, img_dir / img_name):
                    texts = fallback_markdown(f"imgs/{img_name}", i)
                    imgs = {}
                    fallback_count += 1
                else:
                    fb, reasons = False, []

        img_count += len(imgs)
        pages_md.append(texts)
        page_results.append({
            "page": i,
            "markdown": texts,
            "images": list(imgs.keys()),
            "titles": titles,
            "as_image": fb,
            "fallback_reasons": reasons,
            "fallback_stats": fb_stats,
        })

        # update partial outputs after every page (resume-safe)
        (out / "document.md").write_text(
            "\n\n---\n\n".join(pages_md), encoding="utf-8"
        )
        (out / "pages.json").write_text(
            json.dumps(page_results, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    combined_md = out / "document.md"
    json_files = sorted(out.glob("*_res.json")) + sorted(raw_dir.glob("*_res.json"))
    print(f"[parse] done: {total_pages} pages, {fallback_count} fallback", flush=True)

    return {
        "output_dir": str(out),
        "markdown": str(combined_md),
        "raw_markdown_files": [str(p) for p in out.glob("*.md")],
        "json_files": [str(p) for p in json_files],
        "images_dir": str(img_dir),
        "image_count": img_count,
        "pages": len(pages_md),
        "fallback_pages": fallback_count,
    }


def render_page_image_from_path(page_path: Path, out_path: Path) -> bool:
    """Render a cached page image to JPEG for fallback."""
    try:
        from PIL import Image
        Image.open(page_path).convert("RGB").save(str(out_path), quality=92)
        return True
    except Exception:
        return False
