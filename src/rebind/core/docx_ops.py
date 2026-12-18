from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Literal
from uuid import uuid4

from rebind.core.models import ProgressCallback, RebindError
from rebind.core.naming import atomic_output, unique_path
from rebind.core.pdf_ops import open_pdf
from rebind.windows import word_com

PdfToDocxEngine = Literal["fast", "word", "auto"]

_WINDOWS_SOFFICE_CANDIDATES = (
    Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
    Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
)


def _report(progress: ProgressCallback | None, pct: float, label: str) -> None:
    if progress is not None:
        progress(max(0.0, min(1.0, pct)), label)


def find_soffice() -> Path | None:
    found = shutil.which("soffice")
    if found:
        return Path(found)
    for candidate in _WINDOWS_SOFFICE_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def _convert_with_soffice(src: Path, dst: Path) -> None:
    soffice = find_soffice()
    if soffice is None:
        raise RebindError(
            "ENGINE_UNAVAILABLE",
            "LibreOffice is not installed.",
        )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with tempfile.TemporaryDirectory(prefix="rebind_soffice_") as tmp_dir:
        try:
            proc = subprocess.run(
                [
                    str(soffice),
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    tmp_dir,
                    str(src.resolve()),
                ],
                capture_output=True,
                text=True,
                timeout=120,
                creationflags=creationflags,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RebindError(
                "CONVERSION_FAILED",
                f"LibreOffice timed out converting '{src.name}' to PDF.",
            ) from exc
        except OSError as exc:
            raise RebindError(
                "CONVERSION_FAILED",
                f"Could not launch LibreOffice for '{src.name}': {exc}",
            ) from exc
        produced = Path(tmp_dir) / f"{src.stem}.pdf"
        if proc.returncode != 0 or not produced.is_file():
            detail = (proc.stderr or proc.stdout or "").strip()
            raise RebindError(
                "CONVERSION_FAILED",
                f"LibreOffice failed to convert '{src.name}' to PDF.",
                hint=detail or None,
            )
        try:
            shutil.copyfile(produced, dst)
        except OSError as exc:
            raise RebindError(
                "CONVERSION_FAILED",
                f"Could not write converted PDF for '{src.name}': {exc}",
            ) from exc


def _convert_pdf_with_pdf2docx(src: Path, dst: Path) -> None:
    root_logger = logging.getLogger()
    prev_level = root_logger.level
    root_logger.setLevel(logging.ERROR)
    try:
        from pdf2docx import Converter

        root_logger.setLevel(logging.ERROR)
        logging.getLogger("pdf2docx").setLevel(logging.ERROR)
        converter = Converter(str(src))
        try:
            converter.convert(str(dst))
        except Exception as exc:
            raise RebindError(
                "CONVERSION_FAILED",
                f"Could not convert '{src.name}' to Word: {exc}",
            ) from exc
        finally:
            converter.close()
    finally:
        root_logger.setLevel(prev_level)


def pdf_to_docx(
    src: Path,
    output_dir: Path,
    engine: PdfToDocxEngine = "fast",
    progress: ProgressCallback | None = None,
) -> tuple[list[Path], list[str]]:
    if engine not in ("fast", "word", "auto"):
        raise RebindError("INVALID_OPTION", f"Unsupported PDF-to-DOCX engine: '{engine}'.")

    # Validate readable, unencrypted PDF upfront
    doc = open_pdf(src)
    doc.close()

    target = unique_path(output_dir, src.stem, ".docx")
    warnings: list[str] = []

    use_word = False
    if engine == "word":
        if not word_com.is_word_available():
            raise RebindError(
                "ENGINE_UNAVAILABLE",
                "Microsoft Word is not available on this machine.",
                hint="Switch to the 'fast' (pdf2docx) engine in Settings.",
            )
        use_word = True
    elif engine == "auto":
        if word_com.is_word_available():
            use_word = True
        else:
            warnings.append("Microsoft Word unavailable; used fast pdf2docx engine.")

    _report(progress, 0.2, f"Converting {src.name} to Word...")
    if use_word:
        # Word SaveAs2 requires a .docx extension on the staging path
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.with_name(f".{target.stem}.{uuid4().hex[:8]}.docx")
        try:
            word_com.pdf_to_docx_word(src, staging)
            os.replace(staging, target)
            _report(progress, 1.0, "Done")
            return [target], warnings
        except RebindError:
            staging.unlink(missing_ok=True)
            if engine == "auto":
                warnings.append("Microsoft Word failed; fell back to fast pdf2docx engine.")
            else:
                raise
        except BaseException:
            staging.unlink(missing_ok=True)
            raise

    with atomic_output(target) as tmp:
        _convert_pdf_with_pdf2docx(src, tmp)

    _report(progress, 1.0, "Done")
    return [target], warnings


def docx_to_pdf(
    inputs: list[Path],
    output_dir: Path,
    progress: ProgressCallback | None = None,
) -> tuple[list[Path], list[str]]:
    if not inputs:
        raise RebindError("INVALID_INPUT", "At least one Word document is required.")

    outputs: list[Path] = []
    warnings: list[str] = []
    total = len(inputs)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Reuse a single isolated Word COM instance across multi-file batches
    word_available = word_com.is_word_available()
    failed_for_soffice: list[tuple[int, Path, RebindError]] = []

    if word_available and len(inputs) > 1:
        staged: list[tuple[Path, Path]] = []
        try:
            def _batch(app: object) -> None:
                for idx, src in enumerate(inputs):
                    _report(progress, (idx + 0.2) / total, f"Converting {src.name} to PDF...")
                    target = unique_path(output_dir, src.stem, ".pdf")
                    staging = target.with_name(f".{target.stem}.{uuid4().hex[:8]}.pdf")
                    staged.append((staging, target))
                    try:
                        word_com.export_doc_to_pdf(app, src, staging)
                        os.replace(staging, target)
                        outputs.append(target)
                    except RebindError as exc:
                        staging.unlink(missing_ok=True)
                        failed_for_soffice.append((idx, src, exc))

            word_com.run_with_word_app(_batch)
        except RebindError as exc:
            for staging, _ in staged:
                staging.unlink(missing_ok=True)
            failed_for_soffice = [(i, p, exc) for i, p in enumerate(inputs)]
            outputs.clear()

        for _, src, word_err in failed_for_soffice:
            _convert_single_docx_with_fallback(src, output_dir, outputs, warnings, word_err)
        _report(progress, 1.0, "Done")
        return outputs, warnings

    for idx, src in enumerate(inputs):
        _report(progress, (idx + 0.2) / total, f"Converting {src.name} to PDF...")
        target = unique_path(output_dir, src.stem, ".pdf")
        staging = target.with_name(f".{target.stem}.{uuid4().hex[:8]}.pdf")

        word_ok = False
        word_err: RebindError | None = None
        try:
            if word_available:
                try:
                    word_com.docx_to_pdf_word(src, staging)
                    word_ok = True
                except RebindError as exc:
                    word_err = exc

            if word_ok:
                os.replace(staging, target)
                outputs.append(target)
            else:
                staging.unlink(missing_ok=True)
                _convert_single_docx_with_fallback(src, output_dir, outputs, warnings, word_err)
        except BaseException:
            staging.unlink(missing_ok=True)
            raise

    _report(progress, 1.0, "Done")
    return outputs, warnings


def _convert_single_docx_with_fallback(
    src: Path,
    output_dir: Path,
    outputs: list[Path],
    warnings: list[str],
    word_err: RebindError | None,
) -> None:
    if find_soffice() is not None:
        target = unique_path(output_dir, src.stem, ".pdf")
        staging = target.with_name(f".{target.stem}.{uuid4().hex[:8]}.pdf")
        try:
            _convert_with_soffice(src, staging)
            os.replace(staging, target)
            outputs.append(target)
            if word_err is not None:
                warnings.append(f"Word COM failed for {src.name}; fell back to LibreOffice.")
        except BaseException:
            staging.unlink(missing_ok=True)
            raise
    elif word_err is not None:
        raise word_err
    else:
        raise RebindError(
            "ENGINE_UNAVAILABLE",
            "Microsoft Word or LibreOffice is required to convert Word files to PDF.",
            hint="Install Microsoft Word or LibreOffice.",
        )
