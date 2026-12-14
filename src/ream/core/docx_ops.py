from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Literal
from uuid import uuid4

from ream.core.models import ProgressCallback, ReamError
from ream.core.naming import atomic_output, unique_path
from ream.core.pdf_ops import open_pdf
from ream.windows import word_com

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
        raise ReamError(
            "ENGINE_UNAVAILABLE",
            "LibreOffice is not installed.",
        )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    with tempfile.TemporaryDirectory(prefix="ream_soffice_") as tmp_dir:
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
        produced = Path(tmp_dir) / f"{src.stem}.pdf"
        if proc.returncode != 0 or not produced.is_file():
            detail = (proc.stderr or proc.stdout or "").strip()
            raise ReamError(
                "CONVERSION_FAILED",
                f"LibreOffice failed to convert '{src.name}' to PDF.",
                hint=detail or None,
            )
        shutil.copy2(produced, dst)


def _convert_pdf_with_pdf2docx(src: Path, dst: Path) -> None:
    from pdf2docx import Converter

    # Silence verbose pdf2docx info logging during normal runs
    logging.getLogger("pdf2docx").setLevel(logging.ERROR)
    converter = Converter(str(src))
    try:
        converter.convert(str(dst))
    except Exception as exc:
        raise ReamError(
            "CONVERSION_FAILED",
            f"Could not convert '{src.name}' to Word: {exc}",
        ) from exc
    finally:
        converter.close()


def pdf_to_docx(
    src: Path,
    output_dir: Path,
    engine: PdfToDocxEngine = "fast",
    progress: ProgressCallback | None = None,
) -> tuple[list[Path], list[str]]:
    if engine not in ("fast", "word", "auto"):
        raise ReamError("INVALID_OPTION", f"Unsupported PDF-to-DOCX engine: '{engine}'.")

    # Validate readable, unencrypted PDF upfront
    doc = open_pdf(src)
    doc.close()

    target = unique_path(output_dir, src.stem, ".docx")
    warnings: list[str] = []

    use_word = False
    if engine == "word":
        if not word_com.is_word_available():
            raise ReamError(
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
        except BaseException:
            staging.unlink(missing_ok=True)
            raise
    else:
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
        raise ReamError("INVALID_INPUT", "At least one Word document is required.")

    outputs: list[Path] = []
    warnings: list[str] = []
    total = len(inputs)

    for idx, src in enumerate(inputs):
        _report(progress, (idx + 0.2) / total, f"Converting {src.name} to PDF...")
        target = unique_path(output_dir, src.stem, ".pdf")
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.with_name(f".{target.stem}.{uuid4().hex[:8]}.pdf")

        word_ok = False
        word_err: ReamError | None = None
        try:
            if word_com.is_word_available():
                try:
                    word_com.docx_to_pdf_word(src, staging)
                    word_ok = True
                except ReamError as exc:
                    word_err = exc

            if not word_ok:
                if find_soffice() is not None:
                    _convert_with_soffice(src, staging)
                    if word_err is not None:
                        warnings.append(
                            f"Word COM failed for {src.name}; fell back to LibreOffice."
                        )
                elif word_err is not None:
                    raise word_err
                else:
                    raise ReamError(
                        "ENGINE_UNAVAILABLE",
                        "Microsoft Word or LibreOffice is required to convert Word files to PDF.",
                        hint="Install Microsoft Word or LibreOffice.",
                    )

            os.replace(staging, target)
            outputs.append(target)
        except BaseException:
            staging.unlink(missing_ok=True)
            raise

    _report(progress, 1.0, "Done")
    return outputs, warnings
