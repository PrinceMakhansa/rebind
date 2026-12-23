from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from rebind import __version__
from rebind.config import RebindConfig, load_config, save_config
from rebind.core.dispatcher import inspect_file, run_job
from rebind.core.models import JobRequest, Operation, ProgressCallback, RebindError
from rebind.windows.registry import (
    install_context_menu,
    is_menu_installed,
    uninstall_context_menu,
)
from rebind.windows.word_com import is_word_available

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
ICON_PATH = ASSETS_DIR / "rebind.ico"

_SINGLE_PDF_OPS = ["pdf2docx", "compress", "split", "rotate", "pdf2img"]


def _suggest_mode(files: list[dict[str, Any]]) -> tuple[str, list[str]]:
    if not files:
        return "empty", []
    kinds = {f["kind"] for f in files}
    if "unsupported" in kinds:
        return "unsupported", []
    if len(kinds) > 1:
        return "mixed", []
    kind = next(iter(kinds))
    if kind == "pdf":
        if len(files) == 1:
            return "single_pdf", list(_SINGLE_PDF_OPS)
        return "multi_pdf", ["merge"]
    if kind == "docx":
        return "docx", ["docx2pdf"]
    if kind == "image":
        return "images", ["img2pdf"]
    return "unsupported", []


class RebindAPI:
    """JS-accessible Python bridge for the pywebview desktop window."""

    def __init__(
        self,
        initial_files: list[Path] | None = None,
        config_path: Path | None = None,
    ) -> None:
        self._window: Any = None
        self._initial_files = [str(p) for p in (initial_files or []) if Path(p).exists()]
        self._config_path = config_path
        self._job_lock = threading.Lock()

    def attach_window(self, window: Any) -> None:
        self._window = window

    def get_initial_files(self) -> list[str]:
        return list(self._initial_files)

    def get_app_info(self) -> dict[str, Any]:
        return {
            "version": __version__,
            "word_available": is_word_available(),
            "is_windows": sys.platform == "win32",
        }

    def inspect_files(self, paths: list[str]) -> dict[str, Any]:
        deduped: list[str] = []
        seen: set[str] = set()
        for raw in paths:
            norm = os.path.normcase(os.path.abspath(raw))
            if norm not in seen and Path(raw).is_file():
                seen.add(norm)
                deduped.append(raw)

        items = [inspect_file(Path(p)) for p in deduped]
        mode, operations = _suggest_mode(items)
        return {
            "files": items,
            "mode": mode,
            "operations": operations,
        }

    def pick_files(self) -> list[str]:
        if self._window is None:
            return []
        import webview

        file_types = (
            "Supported documents (*.pdf;*.docx;*.doc;*.png;*.jpg;*.jpeg;*.webp)",
            "All files (*.*)",
        )
        dialog_type = getattr(webview, "FileDialog", None)
        mode = dialog_type.OPEN if dialog_type is not None else webview.OPEN_DIALOG
        selected = self._window.create_file_dialog(
            mode,
            directory=str(Path.home()),
            allow_multiple=True,
            file_types=file_types,
        )
        return list(selected) if selected else []

    def pick_folder(self) -> str | None:
        if self._window is None:
            return None
        import webview

        dialog_type = getattr(webview, "FileDialog", None)
        mode = dialog_type.FOLDER if dialog_type is not None else webview.FOLDER_DIALOG
        selected = self._window.create_file_dialog(mode, directory=str(Path.home()))
        if not selected:
            return None
        return str(selected[0])

    def get_settings(self) -> dict[str, Any]:
        cfg = load_config(self._config_path)
        return {
            "pdf_to_docx_engine": cfg.pdf_to_docx_engine,
            "output_mode": cfg.output_mode,
            "custom_output_dir": cfg.custom_output_dir,
            "menu_installed": is_menu_installed(),
            "word_available": is_word_available(),
            "is_windows": sys.platform == "win32",
        }

    def save_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        current = load_config(self._config_path)
        engine = patch.get("pdf_to_docx_engine", current.pdf_to_docx_engine)
        output_mode = patch.get("output_mode", current.output_mode)
        custom_dir = patch.get("custom_output_dir", current.custom_output_dir)

        valid_engine = engine if engine in ("fast", "word") else current.pdf_to_docx_engine
        valid_mode = (
            output_mode if output_mode in ("same_as_source", "custom") else current.output_mode
        )
        valid_dir = custom_dir if isinstance(custom_dir, str) and custom_dir.strip() else None

        updated = RebindConfig(
            pdf_to_docx_engine=valid_engine,
            output_mode=valid_mode,
            custom_output_dir=valid_dir,
        )
        save_config(updated, self._config_path)
        return self.get_settings()

    def toggle_context_menu(self, enabled: bool) -> dict[str, Any]:
        try:
            if enabled:
                install_context_menu()
            else:
                uninstall_context_menu()
            return {"ok": True, "menu_installed": is_menu_installed()}
        except RebindError as exc:
            return {"ok": False, "error": exc.message, "menu_installed": is_menu_installed()}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "menu_installed": is_menu_installed()}

    def execute_job_sync(
        self,
        payload: dict[str, Any],
        progress: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        cfg = load_config(self._config_path)
        try:
            op = Operation(payload["operation"])
        except (KeyError, ValueError):
            return {"ok": False, "code": "INVALID_OPTION", "message": "Invalid operation."}

        inputs = [Path(p) for p in payload.get("inputs", [])]
        options = dict(payload.get("options") or {})

        if op == Operation.PDF_TO_DOCX and "engine" not in options:
            options["engine"] = cfg.pdf_to_docx_engine

        output_dir: Path | None = None
        if cfg.output_mode == "custom" and cfg.custom_output_dir:
            output_dir = Path(cfg.custom_output_dir)

        request = JobRequest(
            operation=op,
            inputs=inputs,
            output_dir=output_dir,
            options=options,
        )
        try:
            res = run_job(request, progress=progress)
        except RebindError as exc:
            return {
                "ok": False,
                "code": exc.code,
                "message": exc.message,
                "hint": exc.hint,
            }
        except Exception as exc:
            return {
                "ok": False,
                "code": "UNEXPECTED_ERROR",
                "message": str(exc),
                "hint": None,
            }

        return {
            "ok": True,
            "operation": res.operation.value,
            "outputs": [str(p) for p in res.outputs],
            "output_dir": str(res.outputs[0].parent) if res.outputs else "",
            "input_bytes": res.input_bytes,
            "output_bytes": res.output_bytes,
            "duration_ms": res.duration_ms,
            "warnings": res.warnings,
        }

    def start_job(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self._job_lock.acquire(blocking=False):
            return {"started": False, "message": "A conversion is already in progress."}

        def _push(fn_name: str, *args: Any) -> None:
            if self._window is None:
                return
            encoded = ", ".join(json.dumps(arg) for arg in args)
            try:
                self._window.evaluate_js(f"window.{fn_name} && window.{fn_name}({encoded})")
            except Exception:
                pass

        def _worker() -> None:
            try:
                result = self.execute_job_sync(
                    payload,
                    progress=lambda pct, label: _push("__rebindProgress", pct, label),
                )
                if result.get("ok"):
                    _push("__rebindDone", result)
                else:
                    _push("__rebindError", result)
            finally:
                self._job_lock.release()

        threading.Thread(target=_worker, daemon=True).start()
        return {"started": True}

    def open_path(self, path_str: str) -> bool:
        target = Path(path_str)
        if not target.exists():
            return False
        try:
            if sys.platform == "win32":
                os.startfile(str(target))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(target)])
            else:
                subprocess.Popen(["xdg-open", str(target)])
            return True
        except OSError:
            return False

    def reveal_in_explorer(self, path_str: str) -> bool:
        target = Path(path_str)
        if not target.exists():
            return False
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer.exe", "/select,", str(target.resolve())])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(target.resolve())])
            else:
                subprocess.Popen(["xdg-open", str(target.parent.resolve())])
            return True
        except OSError:
            return False


def _bind_native_drop(window: Any) -> None:
    def _on_drop(event: dict[str, Any]) -> None:
        files = event.get("dataTransfer", {}).get("files", [])
        paths = [
            f["pywebviewFullPath"]
            for f in files
            if isinstance(f, dict) and f.get("pywebviewFullPath")
        ]
        if paths:
            payload = json.dumps(paths)
            window.evaluate_js(f"window.__rebindAddFiles && window.__rebindAddFiles({payload})")

    try:
        window.dom.document.events.drop += _on_drop
    except Exception:
        pass


def launch_ui(initial_files: list[Path] | None = None) -> None:
    import webview

    api = RebindAPI(initial_files=initial_files)
    index_url = (ASSETS_DIR / "index.html").as_uri()
    window = webview.create_window(
        "Rebind",
        url=index_url,
        js_api=api,
        width=760,
        height=580,
        min_size=(640, 480),
        easy_drag=False,
        background_color="#F7F6F3",
    )
    api.attach_window(window)
    icon = str(ICON_PATH) if ICON_PATH.is_file() else None
    webview.start(_bind_native_drop, window, debug=False, icon=icon)
