from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pymupdf

from rebind.core import docx_ops, image_ops, pdf_ops
from rebind.core.models import JobRequest, JobResult, Operation, ProgressCallback, RebindError

PDF_EXTS = {".pdf"}
DOCX_EXTS = {".docx", ".doc"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

_ALLOWED_EXTS: dict[Operation, set[str]] = {
    Operation.PDF_TO_DOCX: PDF_EXTS,
    Operation.DOCX_TO_PDF: DOCX_EXTS,
    Operation.MERGE_PDF: PDF_EXTS,
    Operation.SPLIT_PDF: PDF_EXTS,
    Operation.COMPRESS_PDF: PDF_EXTS,
    Operation.ROTATE_PDF: PDF_EXTS,
    Operation.IMAGES_TO_PDF: IMAGE_EXTS,
    Operation.PDF_TO_IMAGES: PDF_EXTS,
}


def inspect_file(path: Path) -> dict[str, Any]:
    """Return lightweight metadata for UI/agent inspection without throwing on encrypted PDFs."""
    ext = path.suffix.lower()
    if ext in PDF_EXTS:
        kind = "pdf"
    elif ext in DOCX_EXTS:
        kind = "docx"
    elif ext in IMAGE_EXTS:
        kind = "image"
    else:
        kind = "unsupported"

    exists = path.is_file()
    size_bytes = path.stat().st_size if exists else 0
    page_count: int | None = None
    encrypted = False
    if kind == "pdf" and exists and size_bytes > 0:
        try:
            with pymupdf.open(str(path)) as doc:
                encrypted = bool(doc.needs_pass)
                if not encrypted:
                    page_count = len(doc)
        except Exception:
            page_count = None

    return {
        "path": str(path),
        "name": path.name,
        "ext": ext,
        "kind": kind,
        "exists": exists,
        "encrypted": encrypted,
        "size_bytes": size_bytes,
        "page_count": page_count,
    }


def _validate_inputs(request: JobRequest) -> list[Path]:
    if not request.inputs:
        raise RebindError("INVALID_INPUT", "At least one input file is required.")

    allowed = _ALLOWED_EXTS[request.operation]
    resolved: list[Path] = []
    for raw_path in request.inputs:
        path = Path(raw_path)
        if not path.exists() or not path.is_file():
            raise RebindError("INVALID_INPUT", f"File not found: '{path}'.")
        if path.stat().st_size == 0:
            raise RebindError("INVALID_INPUT", f"File is empty (0 bytes): '{path.name}'.")
        if path.suffix.lower() not in allowed:
            expected = ", ".join(sorted(allowed))
            raise RebindError(
                "INVALID_INPUT",
                f"'{path.name}' is not supported for {request.operation.value}.",
                hint=f"Expected file type: {expected}.",
            )
        resolved.append(path)
    return resolved


def run_job(
    request: JobRequest,
    progress: ProgressCallback | None = None,
) -> JobResult:
    inputs = _validate_inputs(request)
    output_dir = Path(request.output_dir) if request.output_dir else inputs[0].parent
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise RebindError(
            "INVALID_OUTPUT",
            f"Could not create output directory '{output_dir}': {exc}",
        ) from exc
    output_path = Path(request.output_path) if request.output_path else None
    opts = request.options

    input_bytes = sum(p.stat().st_size for p in inputs)
    started = time.perf_counter()

    match request.operation:
        case Operation.PDF_TO_DOCX:
            outputs, warnings = docx_ops.pdf_to_docx(
                inputs[0],
                output_dir,
                engine=opts.get("engine", "fast"),
                progress=progress,
            )
        case Operation.DOCX_TO_PDF:
            outputs, warnings = docx_ops.docx_to_pdf(
                inputs,
                output_dir,
                progress=progress,
            )
        case Operation.MERGE_PDF:
            outputs, warnings = pdf_ops.merge_pdfs(
                inputs,
                output_dir,
                output_path=output_path,
                progress=progress,
            )
        case Operation.SPLIT_PDF:
            outputs, warnings = pdf_ops.split_pdf(
                inputs[0],
                output_dir,
                mode=opts.get("mode", "extract"),
                pages=opts.get("pages"),
                progress=progress,
            )
        case Operation.COMPRESS_PDF:
            outputs, warnings = pdf_ops.compress_pdf(
                inputs[0],
                output_dir,
                preset=opts.get("preset", "balanced"),
                progress=progress,
            )
        case Operation.ROTATE_PDF:
            outputs, warnings = pdf_ops.rotate_pdf(
                inputs[0],
                output_dir,
                angle=int(opts.get("angle", 90)),
                pages=opts.get("pages"),
                progress=progress,
            )
        case Operation.IMAGES_TO_PDF:
            outputs, warnings = image_ops.images_to_pdf(
                inputs,
                output_dir,
                page_size=opts.get("page_size", "fit"),
                output_path=output_path,
                progress=progress,
            )
        case Operation.PDF_TO_IMAGES:
            outputs, warnings = image_ops.pdf_to_images(
                inputs[0],
                output_dir,
                fmt=opts.get("format", "png"),
                dpi=int(opts.get("dpi", 150)),
                pages=opts.get("pages"),
                progress=progress,
            )
        case _:
            raise RebindError("INVALID_OPTION", f"Unknown operation: '{request.operation}'.")

    duration_ms = int((time.perf_counter() - started) * 1000)
    output_bytes = sum(p.stat().st_size for p in outputs if p.is_file())

    return JobResult(
        operation=request.operation,
        outputs=outputs,
        input_bytes=input_bytes,
        output_bytes=output_bytes,
        duration_ms=duration_ms,
        warnings=warnings,
    )
