"""Step 1: PDF/image -> Markdown (with imgs/) + structured JSON via PaddleOCR-VL.

Pages are processed in batches (default 8). PaddleOCR-VL's internal CV/VLM
pipeline overlaps layout detection and VLM recognition across pages, which is
~4x faster than predicting one page at a time (measured 17.1 -> 4.3 s/page).

Each page's raw result is cached immediately, so an interrupted run resumes
from the last completed page. Page-level fallback (cover, vertical TOC,
illustration) is applied per page after OCR.
"""
import json
import time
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


def _load_cached(raw_json: Path, raw_md: Path):
    raw = json.loads(raw_json.read_text(encoding="utf-8"))
    texts = raw_md.read_text(encoding="utf-8")
    cached_imgs = raw.get("images", [])
    imgs = ({name: "" for name in cached_imgs}
            if isinstance(cached_imgs, list) else dict(cached_imgs))
    return texts, imgs, raw.get("titles", [])


def _extract_and_cache(res, i: int, raw_json: Path, raw_md: Path, out_dir: Path):
    # PaddleOCR writes cropped images to save_path.parent / <markdown_images key>.
    # Keys look like "imgs/xxx.jpg", so saving under out_dir lands them in out_dir/imgs/.
    # Without this call the Markdown has <img> references but no files on disk.
    tmp_md = out_dir / f"_page_{i:03d}.md"
    try:
        res.save_to_markdown(save_path=tmp_md)
    finally:
        tmp_md.unlink(missing_ok=True)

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
    return texts, imgs, titles


def parse_document(
    input_path: str,
    output_dir: str,
    *,
    use_llamacpp: bool = False,
    llama_url: Optional[str] = None,
    device: str = "cpu",
    dpi: int = 200,
    resume: bool = True,
    batch_size: int = 8,
) -> dict:
    """Parse a PDF or image into Markdown + JSON + extracted images, in batches."""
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
            vl_rec_max_concurrency=4,
        )

    print(f"[parse] initializing PaddleOCR-VL (device={device}, llama.cpp={use_llamacpp}) ...", flush=True)
    pipeline = PaddleOCRVL(**kwargs)
    print("[parse] pipeline ready.", flush=True)

    page_paths, total_pages = _load_or_render_pages(src, out, dpi)
    batch_size = max(1, int(batch_size))
    print(f"[parse] {total_pages} page(s) to process, batch_size={batch_size}", flush=True)

    pages_md = []
    page_results = []
    img_count = 0
    fallback_count = 0

    for start in range(0, total_pages, batch_size):
        indices = list(range(start + 1, min(start + batch_size, total_pages) + 1))
        pending = []
        batch_data = {}

        # cached pages load instantly; others are queued for one batched predict
        for i in indices:
            raw_json = raw_dir / f"{i:03d}_res.json"
            raw_md = raw_dir / f"{i:03d}.md"
            if resume and raw_json.exists() and raw_md.exists():
                batch_data[i] = _load_cached(raw_json, raw_md)
                print(f"[page {i:>3}/{total_pages}] cached", flush=True)
            else:
                pending.append(i)

        if pending:
            t0 = time.time()
            res_list = list(pipeline.predict([str(page_paths[i - 1]) for i in pending]))
            dt = time.time() - t0
            if len(res_list) != len(pending):
                raise RuntimeError(f"batch returned {len(res_list)} results for {len(pending)} pages")
            for i, res in zip(pending, res_list):
                if res is None:
                    raise RuntimeError(f"no result for page {i}")
                batch_data[i] = _extract_and_cache(
                    res, i, raw_dir / f"{i:03d}_res.json", raw_dir / f"{i:03d}.md", out
                )
            print(f"[batch {start // batch_size + 1}] {dt:.1f}s for {len(pending)} page(s)"
                  f" ({dt / len(pending):.2f}s/page)", flush=True)

        # process pages in order: fallback -> markdown -> partial outputs
        for i in indices:
            texts, imgs, titles = batch_data[i]

            fb, reasons, fb_stats = False, [], {}
            if src.suffix.lower() == ".pdf":
                layout = json.loads(
                    (raw_dir / f"{i:03d}_res.json").read_text(encoding="utf-8")
                ).get("layout", {})
                fb, reasons, fb_stats = should_fallback(
                    layout, layout.get("width", 0), layout.get("height", 0)
                )
                if fb:
                    img_name = f"full_page_{i:03d}.jpg"
                    if render_page_image_from_path(page_paths[i - 1], img_dir / img_name):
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

        (out / "document.md").write_text(
            "\n\n---\n\n".join(pages_md), encoding="utf-8"
        )
        (out / "pages.json").write_text(
            json.dumps(page_results, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    json_files = sorted(out.glob("*_res.json")) + sorted(raw_dir.glob("*_res.json"))
    print(f"[parse] done: {total_pages} pages, {fallback_count} fallback", flush=True)

    return {
        "output_dir": str(out),
        "markdown": str(out / "document.md"),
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
