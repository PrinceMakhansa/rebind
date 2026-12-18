from __future__ import annotations

import gc
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from rebind.core.models import RebindError

WD_FORMAT_DOCX = 16
WD_EXPORT_FORMAT_PDF = 17
WD_ALERTS_NONE = 0
WD_DO_NOT_SAVE_CHANGES = 0

_T = TypeVar("_T")


def _load_com_modules() -> tuple[Any, Any]:
    if sys.platform != "win32":
        raise RebindError(
            "ENGINE_UNAVAILABLE",
            "Microsoft Word COM automation is only available on Windows.",
        )
    try:
        import pythoncom  # type: ignore[import-untyped]
        import win32com.client  # type: ignore[import-untyped]
    except ImportError as exc:
        raise RebindError(
            "ENGINE_UNAVAILABLE",
            "pywin32 is not installed.",
            hint="Reinstall rebind with Windows dependencies.",
        ) from exc
    return pythoncom, win32com.client


def is_word_available() -> bool:
    """Fast registry check for Microsoft Word COM availability without launching Word."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID"):
            pass
    except OSError:
        return False

    try:
        _load_com_modules()
    except RebindError:
        return False
    return True


def run_with_word_app(fn: Callable[[Any], _T]) -> _T:
    """Run callback with an isolated Word COM app, releasing all proxies before CoUninitialize."""
    pythoncom, client = _load_com_modules()
    pythoncom.CoInitialize()
    app: Any = None
    try:
        app = client.DispatchEx("Word.Application")
        app.Visible = False
        app.DisplayAlerts = WD_ALERTS_NONE
        try:
            app.Options.ConfirmConversions = False
        except Exception:
            pass
        return fn(app)
    except RebindError:
        raise
    except Exception as exc:
        raise RebindError(
            "WORD_COM_ERROR",
            f"Microsoft Word failed: {exc}",
            hint="Ensure Microsoft Word is activated and not blocked by a modal dialog.",
        ) from exc
    finally:
        if app is not None:
            try:
                app.Quit(WD_DO_NOT_SAVE_CHANGES)
            except Exception:
                pass
            app = None
        gc.collect()
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass


def export_doc_to_pdf(app: Any, src: Path, dst: Path) -> None:
    """Export a single Word document to PDF using an already-open isolated Word instance."""
    src_abs = str(src.resolve())
    dst_abs = str(dst.resolve())
    doc: Any = None
    try:
        doc = app.Documents.Open(
            src_abs,
            ConfirmConversions=False,
            ReadOnly=True,
            AddToRecentFiles=False,
        )
        doc.ExportAsFixedFormat(dst_abs, WD_EXPORT_FORMAT_PDF)
    except Exception as exc:
        raise RebindError(
            "WORD_COM_ERROR",
            f"Microsoft Word could not export '{src.name}' to PDF: {exc}",
        ) from exc
    finally:
        if doc is not None:
            try:
                doc.Close(WD_DO_NOT_SAVE_CHANGES)
            except Exception:
                pass
            doc = None


def docx_to_pdf_word(src: Path, dst: Path) -> None:
    """Convert a .docx/.doc file to PDF via an isolated Microsoft Word COM instance."""
    run_with_word_app(lambda app: export_doc_to_pdf(app, src, dst))


def pdf_to_docx_word(src: Path, dst: Path) -> None:
    """Convert a PDF file to DOCX via Microsoft Word's built-in PDF reflow engine."""
    src_abs = str(src.resolve())
    dst_abs = str(dst.resolve())

    def _run(app: Any) -> None:
        doc: Any = None
        try:
            doc = app.Documents.Open(
                src_abs,
                ConfirmConversions=False,
                ReadOnly=True,
                AddToRecentFiles=False,
            )
            doc.SaveAs2(dst_abs, FileFormat=WD_FORMAT_DOCX)
        except Exception as exc:
            raise RebindError(
                "WORD_COM_ERROR",
                f"Microsoft Word could not convert '{src.name}' to DOCX: {exc}",
            ) from exc
        finally:
            if doc is not None:
                try:
                    doc.Close(WD_DO_NOT_SAVE_CHANGES)
                except Exception:
                    pass
                doc = None

    run_with_word_app(_run)
