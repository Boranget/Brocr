"""Step 1: PDF/image -> Markdown (with imgs/) + structured JSON via PaddleOCR-VL.

The PaddleOCR-VL pipeline handles: layout detection, reading order, OCR,
table/formula/chart recognition, and image cropping. We keep all of it and
persist the real outputs: <name>.md, <name>_res.json, imgs/*.
"""
from pathlib import Path
import shutil
from typing import Optional

from paddleocr import PaddleOCRVL


def parse_document(
    input_path: str,
    output_dir: str,
    *,
    use_llamacpp: bool = False,
    llama_url: Optional[str] = None,
    device: str = "cpu",
) -> dict:
    """Parse a PDF or image into Markdown + JSON + extracted images.

    Returns a dict describing the generated files.
    """
    src = Path(input_path)
    if not src.exists():
        raise FileNotFoundError(src)

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # Disable pipeline modules that are useless for clean scanned books.
    # Each enabled module loads its own model and adds inference time.
    kwargs = dict(
        use_doc_orientation_classify=False,   # no rotated pages
        use_doc_unwarping=False,              # no curved/warped pages
        use_chart_recognition=False,          # no charts in novels
        use_seal_recognition=False,           # no seals/stamps
    )
    if use_llamacpp:
        if not llama_url:
            raise ValueError("llama_url is required when use_llamacpp=True")
        kwargs.update(vl_rec_backend="llama-cpp-server", vl_rec_server_url=llama_url)

    print(f"[parse] initializing PaddleOCR-VL (device={device}, llama.cpp={use_llamacpp}) ...", flush=True)
    pipeline = PaddleOCRVL(**kwargs)
    print("[parse] pipeline ready. Running prediction ...", flush=True)

    pages_md = []
    page_results = []
    img_count = 0

    for i, res in enumerate(pipeline.predict(str(src)), start=1):
        res.save_to_json(save_path=str(out))
        res.save_to_markdown(save_path=str(out))

        md = res.markdown or {}
        texts = md.get("markdown_texts", "") or ""
        pages_md.append(texts if isinstance(texts, str) else "\n".join(texts))

        imgs = md.get("markdown_images", {}) or {}
        img_count += len(imgs)

        # capture structured layout info for later use
        try:
            data = res.json.get("res", res.json) if hasattr(res, "json") else {}
        except Exception:
            data = {}
        page_results.append({"page": i, "markdown": texts, "images": list(imgs.keys())})

    # PaddleOCR writes <basename>.md and <basename>_res.json into out/.
    # Normalize names so downstream steps have a predictable entry point.
    md_files = sorted(out.glob("*.md"))
    json_files = sorted(out.glob("*_res.json"))
    if not md_files:
        raise RuntimeError("PaddleOCR produced no Markdown output")

    combined_md = out / "document.md"
    combined_md.write_text("\n\n---\n\n".join(pages_md) if pages_md else md_files[0].read_text(encoding="utf-8"), encoding="utf-8")

    (out / "pages.json").write_text(
        __import__("json").dumps(page_results, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    img_dir = out / "imgs"
    return {
        "output_dir": str(out),
        "markdown": str(combined_md),
        "raw_markdown_files": [str(p) for p in md_files],
        "json_files": [str(p) for p in json_files],
        "images_dir": str(img_dir) if img_dir.exists() else None,
        "image_count": img_count,
        "pages": len(pages_md),
    }
