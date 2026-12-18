from __future__ import annotations

import io
from pathlib import Path
from typing import Literal

import pymupdf
from PIL import Image, ImageOps, UnidentifiedImageError

from rebind.core.models import ProgressCallback, RebindError
from rebind.core.naming import atomic_output, unique_dir, unique_path
from rebind.core.pdf_ops import open_pdf
from rebind.core.ranges import parse_page_ranges

PageSize = Literal["fit", "a4"]
ImageFormat = Literal["png", "jpg"]

_A4_W = 595.0
_A4_H = 842.0
_A4_MARGIN = 24.0


def _report(progress: ProgressCallback | None, pct: float, label: str) -> None:
    if progress is not None:
        progress(max(0.0, min(1.0, pct)), label)


def _normalize_image(path: Path) -> tuple[bytes, int, int, float, float]:
    """Decode image, apply EXIF orientation, flatten alpha to white RGB, return PNG bytes + dims."""
    try:
        with Image.open(path) as raw:
            transposed = ImageOps.exif_transpose(raw)
            dpi_info = transposed.info.get("dpi")
            dpi_x = float(dpi_info[0]) if dpi_info and dpi_info[0] >= 36 else 96.0
            dpi_y = float(dpi_info[1]) if dpi_info and dpi_info[1] >= 36 else 96.0

            if "A" in transposed.getbands() or "transparency" in transposed.info:
                rgba = transposed.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.getchannel("A"))
                rgb = bg
            elif transposed.mode != "RGB":
                rgb = transposed.convert("RGB")
            else:
                rgb = transposed

            width, height = rgb.size
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=92, optimize=True)
            return buf.getvalue(), width, height, dpi_x, dpi_y
    except (
        OSError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        SyntaxError,
        ValueError,
        EOFError,
    ) as exc:
        raise RebindError(
            "INVALID_INPUT",
            f"Could not read '{path.name}' as a supported image.",
        ) from exc


def images_to_pdf(
    inputs: list[Path],
    output_dir: Path,
    page_size: PageSize = "fit",
    output_path: Path | None = None,
    progress: ProgressCallback | None = None,
) -> tuple[list[Path], list[str]]:
    if not inputs:
        raise RebindError("INVALID_INPUT", "At least one image file is required.")
    if page_size not in ("fit", "a4"):
        raise RebindError("INVALID_OPTION", f"Unsupported page size: '{page_size}'.")

    if output_path is not None:
        target = unique_path(output_path.parent, output_path.stem, output_path.suffix or ".pdf")
    elif len(inputs) == 1:
        target = unique_path(output_dir, inputs[0].stem, ".pdf")
    else:
        target = unique_path(output_dir, f"{inputs[0].stem}_merged", ".pdf")

    with atomic_output(target) as tmp:
        doc = pymupdf.open()
        try:
            total = len(inputs)
            for idx, img_path in enumerate(inputs):
                _report(progress, (idx + 0.5) / total, f"Adding {img_path.name}...")
                img_bytes, px_w, px_h, dpi_x, dpi_y = _normalize_image(img_path)

                if page_size == "fit":
                    pt_w = px_w * 72.0 / dpi_x
                    pt_h = px_h * 72.0 / dpi_y
                    page = doc.new_page(width=pt_w, height=pt_h)
                    rect = pymupdf.Rect(0, 0, pt_w, pt_h)
                else:
                    if px_w > px_h:
                        page_w, page_h = _A4_H, _A4_W
                    else:
                        page_w, page_h = _A4_W, _A4_H
                    page = doc.new_page(width=page_w, height=page_h)
                    avail_w = page_w - 2 * _A4_MARGIN
                    avail_h = page_h - 2 * _A4_MARGIN
                    scale = min(avail_w / px_w, avail_h / px_h)
                    draw_w = px_w * scale
                    draw_h = px_h * scale
                    x0 = (page_w - draw_w) / 2.0
                    y0 = (page_h - draw_h) / 2.0
                    rect = pymupdf.Rect(x0, y0, x0 + draw_w, y0 + draw_h)

                page.insert_image(rect, stream=img_bytes)
            doc.save(str(tmp), deflate=True)
        finally:
            doc.close()

    _report(progress, 1.0, "Done")
    return [target], []


def pdf_to_images(
    src: Path,
    output_dir: Path,
    fmt: ImageFormat = "png",
    dpi: int = 150,
    pages: str | None = None,
    progress: ProgressCallback | None = None,
) -> tuple[list[Path], list[str]]:
    if fmt not in ("png", "jpg"):
        raise RebindError("INVALID_OPTION", f"Unsupported image format: '{fmt}'.")
    if not (72 <= dpi <= 600):
        raise RebindError("INVALID_OPTION", f"DPI must be between 72 and 600 (got {dpi}).")

    doc = open_pdf(src)
    try:
        indices = parse_page_ranges(pages, len(doc)) if pages else list(range(len(doc)))
        single_page = len(indices) == 1
        out_folder = output_dir if single_page else unique_dir(output_dir, f"{src.stem}_images")
        out_folder.mkdir(parents=True, exist_ok=True)

        outputs: list[Path] = []
        total = len(indices)
        for pos, page_idx in enumerate(indices):
            _report(
                progress,
                (pos + 1) / total,
                f"Rendering page {page_idx + 1} ({pos + 1}/{total})...",
            )
            pix = doc[page_idx].get_pixmap(dpi=dpi, alpha=False)
            if single_page:
                target = unique_path(out_folder, src.stem, f".{fmt}")
            else:
                target = out_folder / f"page_{page_idx + 1:03d}.{fmt}"

            with atomic_output(target) as tmp:
                if fmt == "jpg":
                    pix.pil_save(str(tmp), format="JPEG", quality=90, optimize=True)
                else:
                    pix.save(str(tmp), output="png")
            outputs.append(target)

        _report(progress, 1.0, "Done")
        return outputs, []
    finally:
        doc.close()
