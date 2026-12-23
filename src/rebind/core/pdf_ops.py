from __future__ import annotations

import io
import shutil
from pathlib import Path
from typing import Literal

import pymupdf
from PIL import Image

from rebind.core.models import ProgressCallback, RebindError
from rebind.core.naming import atomic_output, sanitize_range_tag, unique_dir, unique_path
from rebind.core.ranges import parse_page_ranges

CompressPreset = Literal["light", "balanced", "max"]
SplitMode = Literal["extract", "burst"]

_COMPRESS_PROFILES: dict[str, tuple[int, int]] = {
    "balanced": (1800, 75),
    "max": (1200, 55),
}


def open_pdf(path: Path) -> pymupdf.Document:
    """Open a PDF and reject corrupt or password-protected files upfront."""
    try:
        doc = pymupdf.open(str(path))
    except Exception as exc:
        raise RebindError(
            "INVALID_INPUT",
            f"Could not open '{path.name}' as a valid PDF.",
            hint="Verify the file is not corrupted.",
        ) from exc

    if doc.needs_pass:
        doc.close()
        raise RebindError(
            "PDF_ENCRYPTED",
            f"'{path.name}' is password-protected and cannot be processed.",
            hint="Remove the PDF password first.",
        )
    if len(doc) < 1:
        doc.close()
        raise RebindError("INVALID_INPUT", f"'{path.name}' has no pages.")
    return doc


def _report(progress: ProgressCallback | None, pct: float, label: str) -> None:
    if progress is not None:
        progress(max(0.0, min(1.0, pct)), label)


def merge_pdfs(
    inputs: list[Path],
    output_dir: Path,
    output_path: Path | None = None,
    progress: ProgressCallback | None = None,
) -> tuple[list[Path], list[str]]:
    if len(inputs) < 2:
        raise RebindError("INVALID_INPUT", "Merge requires at least 2 PDF files.")

    # Validate every input upfront before creating output
    docs: list[pymupdf.Document] = []
    try:
        for idx, path in enumerate(inputs):
            _report(progress, (idx / len(inputs)) * 0.3, f"Checking {path.name}...")
            docs.append(open_pdf(path))

        target = (
            unique_path(output_path.parent, output_path.stem, output_path.suffix or ".pdf")
            if output_path is not None
            else unique_path(output_dir, f"{inputs[0].stem}_merged", ".pdf")
        )

        with atomic_output(target) as tmp:
            merged = pymupdf.open()
            try:
                for idx, src_doc in enumerate(docs):
                    _report(
                        progress,
                        0.3 + ((idx + 1) / len(docs)) * 0.65,
                        f"Merging {inputs[idx].name}...",
                    )
                    merged.insert_pdf(src_doc)
                merged.save(str(tmp), deflate=True)
            finally:
                merged.close()

        _report(progress, 1.0, "Done")
        return [target], []
    finally:
        for doc in docs:
            doc.close()


def split_pdf(
    src: Path,
    output_dir: Path,
    mode: SplitMode = "extract",
    pages: str | None = None,
    progress: ProgressCallback | None = None,
) -> tuple[list[Path], list[str]]:
    if mode not in ("extract", "burst"):
        raise RebindError("INVALID_OPTION", f"Unsupported split mode: '{mode}'.")

    doc = open_pdf(src)
    try:
        total = len(doc)
        if mode == "extract":
            if not pages:
                raise RebindError(
                    "INVALID_OPTION",
                    "Page range is required when extracting pages.",
                    hint="Example: 1-3, 5",
                )
            indices = parse_page_ranges(pages, total)
            tag = sanitize_range_tag(pages)
            target = unique_path(output_dir, f"{src.stem}_p{tag}", ".pdf")
            _report(progress, 0.4, f"Extracting {len(indices)} pages...")
            with atomic_output(target) as tmp:
                out_doc = pymupdf.open()
                try:
                    for page_idx in indices:
                        out_doc.insert_pdf(doc, from_page=page_idx, to_page=page_idx)
                    out_doc.save(str(tmp), deflate=True)
                finally:
                    out_doc.close()
            _report(progress, 1.0, "Done")
            return [target], []

        # mode == "burst"
        out_folder = unique_dir(output_dir, f"{src.stem}_pages")
        out_folder.mkdir(parents=True, exist_ok=True)
        outputs: list[Path] = []
        for idx in range(total):
            _report(progress, (idx + 1) / total, f"Writing page {idx + 1} of {total}...")
            page_target = out_folder / f"page_{idx + 1:03d}.pdf"
            with atomic_output(page_target) as tmp:
                single = pymupdf.open()
                try:
                    single.insert_pdf(doc, from_page=idx, to_page=idx)
                    single.save(str(tmp), deflate=True)
                finally:
                    single.close()
            outputs.append(page_target)
        _report(progress, 1.0, "Done")
        return outputs, []
    finally:
        doc.close()


def compress_pdf(
    src: Path,
    output_dir: Path,
    preset: CompressPreset = "balanced",
    progress: ProgressCallback | None = None,
) -> tuple[list[Path], list[str]]:
    if preset not in ("light", "balanced", "max"):
        raise RebindError("INVALID_OPTION", f"Unsupported compression preset: '{preset}'.")

    orig_size = src.stat().st_size
    target = unique_path(output_dir, f"{src.stem}_compressed", ".pdf")
    warnings: list[str] = []

    doc = open_pdf(src)
    try:
        if preset in _COMPRESS_PROFILES:
            max_dim, quality = _COMPRESS_PROFILES[preset]
            _downsample_images(doc, max_dim=max_dim, quality=quality, progress=progress)

        _report(progress, 0.85, "Optimizing PDF streams...")
        with atomic_output(target) as tmp:
            doc.save(str(tmp), garbage=4, deflate=True, clean=True)
            new_size = tmp.stat().st_size
            if new_size >= orig_size:
                shutil.copyfile(src, tmp)
                warnings.append("PDF is already well-compressed.")
            elif orig_size > 0 and (orig_size - new_size) / orig_size < 0.01:
                warnings.append("PDF is already well-compressed.")

        _report(progress, 1.0, "Done")
        return [target], warnings
    finally:
        doc.close()


def _downsample_images(
    doc: pymupdf.Document,
    max_dim: int,
    quality: int,
    progress: ProgressCallback | None,
) -> None:
    seen_xrefs: set[int] = set()
    total_pages = max(len(doc), 1)

    for page_idx, page in enumerate(doc):
        _report(
            progress,
            ((page_idx + 1) / total_pages) * 0.8,
            f"Compressing images on page {page_idx + 1} of {total_pages}...",
        )
        for img_info in page.get_images(full=True):
            xref = img_info[0]
            smask = img_info[1]
            if xref in seen_xrefs or smask != 0:
                continue
            seen_xrefs.add(xref)

            base = doc.extract_image(xref)
            if not base or not base.get("image"):
                continue
            orig_bytes: bytes = base["image"]
            raw_stream = doc.xref_stream_raw(xref)
            stored_size = min(len(orig_bytes), len(raw_stream)) if raw_stream else len(orig_bytes)
            try:
                pil_img = Image.open(io.BytesIO(orig_bytes))
                if pil_img.mode == "1" and max(pil_img.size) <= max_dim:
                    continue
                if pil_img.mode not in ("RGB", "L"):
                    pil_img = pil_img.convert("RGB")
                if max(pil_img.size) > max_dim:
                    pil_img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                pil_img.save(buf, format="JPEG", quality=quality, optimize=True)
                new_bytes = buf.getvalue()
            except Exception:
                continue

            if len(new_bytes) < stored_size:
                page.replace_image(xref, stream=new_bytes)


def rotate_pdf(
    src: Path,
    output_dir: Path,
    angle: int = 90,
    pages: str | None = None,
    progress: ProgressCallback | None = None,
) -> tuple[list[Path], list[str]]:
    if angle not in (90, 180, 270):
        raise RebindError(
            "INVALID_OPTION",
            f"Rotation angle must be 90, 180, or 270 (got {angle}).",
        )

    doc = open_pdf(src)
    try:
        indices = parse_page_ranges(pages, len(doc)) if pages else list(range(len(doc)))
        _report(progress, 0.4, f"Rotating {len(indices)} pages by {angle}°...")
        for idx in indices:
            page = doc[idx]
            page.set_rotation((page.rotation + angle) % 360)

        target = unique_path(output_dir, f"{src.stem}_rotated", ".pdf")
        with atomic_output(target) as tmp:
            doc.save(str(tmp), deflate=True)
        _report(progress, 1.0, "Done")
        return [target], []
    finally:
        doc.close()
