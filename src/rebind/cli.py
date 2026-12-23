from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from rebind import __version__
from rebind.config import load_config
from rebind.core.dispatcher import inspect_file, run_job
from rebind.core.models import JobRequest, JobResult, Operation, RebindError
from rebind.core.text_ops import TextResult, extract_text
from rebind.windows.notify import send_toast
from rebind.windows.registry import install_context_menu, uninstall_context_menu


def _format_bytes(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def _resolve_out_args(out_arg: str | None) -> tuple[Path | None, Path | None]:
    if not out_arg:
        return None, None
    p = Path(out_arg)
    if p.suffix.lower() == ".pdf" and not p.is_dir():
        return p.parent, p
    return p, None


def _resolve_text_out_args(out_arg: str | None) -> tuple[Path | None, Path | None]:
    if not out_arg:
        return None, None
    p = Path(out_arg)
    if p.suffix.lower() in (".txt", ".md") and not p.is_dir():
        return p.parent, p
    return p, None


def _safe_print(text: str) -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        enc = sys.stdout.encoding or "utf-8"
        print(text.encode(enc, errors="replace").decode(enc, errors="replace"))


def _emit_json(payload: dict[str, Any]) -> None:
    try:
        print(json.dumps(payload, ensure_ascii=False))
    except UnicodeEncodeError:
        print(json.dumps(payload, ensure_ascii=True))


def build_parser() -> argparse.ArgumentParser:
    # Shared parent lets --json appear either before or after the subcommand
    json_parent = argparse.ArgumentParser(add_help=False)
    json_parent.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Emit machine-readable JSON to stdout",
    )

    parser = argparse.ArgumentParser(
        prog="rebind",
        description="Local document conversion utility.",
    )
    parser.add_argument("--version", action="version", version=f"rebind {__version__}")
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        default=False,
        help="Emit machine-readable JSON to stdout",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_open = sub.add_parser("open", help="Open desktop UI with preloaded files")
    p_open.add_argument("files", nargs="*", help="Files to preload")

    p_inspect = sub.add_parser(
        "inspect",
        parents=[json_parent],
        help="Inspect file type, size, page count, and encryption",
    )
    p_inspect.add_argument("files", nargs="+", help="Files to inspect")

    p_text = sub.add_parser(
        "text",
        parents=[json_parent],
        help="Extract text or Markdown from a PDF or Word (.docx) file",
    )
    p_text.add_argument("file", help="Input PDF or DOCX file")
    p_text.add_argument("--format", dest="fmt", choices=("text", "markdown"), default="text")
    p_text.add_argument("--pages", help="Optional PDF page range (e.g. '1-3, 5')")
    p_text.add_argument("--out", help="Optional output file (.txt/.md) or directory")

    p_p2d = sub.add_parser(
        "pdf2docx",
        parents=[json_parent],
        help="Convert PDF to Word (.docx)",
    )
    p_p2d.add_argument("file", help="Input PDF file")
    p_p2d.add_argument("--engine", choices=("fast", "word", "auto"), default="fast")
    p_p2d.add_argument("--out", help="Output directory")

    p_d2p = sub.add_parser(
        "docx2pdf",
        parents=[json_parent],
        help="Convert Word (.docx/.doc) to PDF",
    )
    p_d2p.add_argument("files", nargs="+", help="Input Word document(s)")
    p_d2p.add_argument("--out", help="Output directory")

    p_merge = sub.add_parser(
        "merge",
        parents=[json_parent],
        help="Merge multiple PDFs in order",
    )
    p_merge.add_argument("files", nargs="+", help="Input PDF files (2+)")
    p_merge.add_argument("--out", help="Output PDF file path or directory")

    p_split = sub.add_parser(
        "split",
        parents=[json_parent],
        help="Extract page range or burst PDF pages",
    )
    p_split.add_argument("file", help="Input PDF file")
    grp = p_split.add_mutually_exclusive_group(required=True)
    grp.add_argument("--pages", help="Page range to extract (e.g. '1-3, 5')")
    grp.add_argument("--burst", action="store_true", help="Split every page into its own PDF")
    p_split.add_argument("--out", help="Output directory")

    p_comp = sub.add_parser(
        "compress",
        parents=[json_parent],
        help="Compress a PDF file",
    )
    p_comp.add_argument("file", help="Input PDF file")
    p_comp.add_argument("--preset", choices=("light", "balanced", "max"), default="balanced")
    p_comp.add_argument("--out", help="Output directory")

    p_rot = sub.add_parser(
        "rotate",
        parents=[json_parent],
        help="Rotate PDF pages clockwise",
    )
    p_rot.add_argument("file", help="Input PDF file")
    p_rot.add_argument("--angle", type=int, choices=(90, 180, 270), required=True)
    p_rot.add_argument("--pages", help="Optional page range (defaults to all pages)")
    p_rot.add_argument("--out", help="Output directory")

    p_i2p = sub.add_parser(
        "img2pdf",
        parents=[json_parent],
        help="Combine images (PNG/JPG/WEBP) into a PDF",
    )
    p_i2p.add_argument("files", nargs="+", help="Input image files")
    p_i2p.add_argument("--page-size", choices=("fit", "a4"), default="fit")
    p_i2p.add_argument("--out", help="Output PDF file path or directory")

    p_p2i = sub.add_parser(
        "pdf2img",
        parents=[json_parent],
        help="Render PDF pages to PNG or JPG images",
    )
    p_p2i.add_argument("file", help="Input PDF file")
    p_p2i.add_argument("--format", dest="fmt", choices=("png", "jpg"), default="png")
    p_p2i.add_argument("--dpi", type=int, default=150)
    p_p2i.add_argument("--pages", help="Optional page range")
    p_p2i.add_argument("--out", help="Output directory")

    sub.add_parser(
        "install-menu",
        parents=[json_parent],
        help="Register Windows Explorer right-click menu (HKCU)",
    )
    sub.add_parser(
        "uninstall-menu",
        parents=[json_parent],
        help="Remove Windows Explorer right-click menu (HKCU)",
    )

    p_ctx = sub.add_parser("context", help="Internal runner for Explorer right-click actions")
    p_ctx.add_argument(
        "action",
        choices=("pdf2docx", "docx2pdf", "compress", "pdf2img", "rotate90", "img2pdf"),
    )
    p_ctx.add_argument("file", help="Target file path")

    return parser


def _print_result(result: JobResult, *, as_json: bool) -> None:
    if as_json:
        _emit_json(
            {
                "ok": True,
                "operation": result.operation.value,
                "outputs": [str(p) for p in result.outputs],
                "input_bytes": result.input_bytes,
                "output_bytes": result.output_bytes,
                "duration_ms": result.duration_ms,
                "warnings": result.warnings,
            }
        )
        return

    names = ", ".join(str(p) for p in result.outputs[:3])
    if len(result.outputs) > 3:
        names += f" (+{len(result.outputs) - 3} more)"
    secs = result.duration_ms / 1000.0
    print(
        f"{names} ({_format_bytes(result.input_bytes)} -> "
        f"{_format_bytes(result.output_bytes)}, {secs:.2f}s)"
    )
    for warning in result.warnings:
        print(f"note: {warning}", file=sys.stderr)


def _print_inspect(items: list[dict[str, Any]], *, as_json: bool) -> None:
    if as_json:
        _emit_json({"ok": True, "files": items})
        return

    for item in items:
        if not item["exists"]:
            print(f"{item['name']}: missing")
            continue
        parts = [item["kind"], _format_bytes(item["size_bytes"])]
        if item["kind"] == "pdf":
            if item["encrypted"]:
                parts.append("encrypted")
            elif item["page_count"] is not None:
                count = item["page_count"]
                parts.append(f"{count} {'page' if count == 1 else 'pages'}")
        print(f"{item['name']}: {', '.join(parts)}")


def _print_text_result(result: TextResult, *, as_json: bool) -> None:
    if as_json:
        payload: dict[str, Any] = {
            "ok": True,
            "operation": "text",
            "source": str(result.source),
            "kind": result.kind,
            "format": result.fmt,
            "page_count": result.page_count,
            "extracted_pages": result.extracted_pages,
            "char_count": result.char_count,
            "duration_ms": result.duration_ms,
            "warnings": result.warnings,
        }
        if result.outputs:
            payload["outputs"] = [str(p) for p in result.outputs]
            payload["output_bytes"] = result.output_bytes
        else:
            payload["text"] = result.text
            payload["pages"] = (
                [{"page": p.page, "text": p.text} for p in result.pages]
                if result.pages is not None
                else None
            )
        _emit_json(payload)
        return

    if result.outputs:
        secs = result.duration_ms / 1000.0
        print(f"{result.outputs[0]} ({_format_bytes(result.output_bytes)}, {secs:.2f}s)")
    else:
        _safe_print(result.text)
    for warning in result.warnings:
        print(f"note: {warning}", file=sys.stderr)


def _run_context_action(action: str, file_arg: str) -> int:
    cfg = load_config()
    src = Path(file_arg)
    out_dir = (
        Path(cfg.custom_output_dir)
        if cfg.output_mode == "custom" and cfg.custom_output_dir
        else None
    )

    if action == "pdf2docx":
        req = JobRequest(
            Operation.PDF_TO_DOCX,
            [src],
            output_dir=out_dir,
            options={"engine": cfg.pdf_to_docx_engine},
        )
    elif action == "docx2pdf":
        req = JobRequest(Operation.DOCX_TO_PDF, [src], output_dir=out_dir)
    elif action == "compress":
        req = JobRequest(
            Operation.COMPRESS_PDF,
            [src],
            output_dir=out_dir,
            options={"preset": "balanced"},
        )
    elif action == "pdf2img":
        req = JobRequest(
            Operation.PDF_TO_IMAGES,
            [src],
            output_dir=out_dir,
            options={"format": "png", "dpi": 150},
        )
    elif action == "rotate90":
        req = JobRequest(
            Operation.ROTATE_PDF,
            [src],
            output_dir=out_dir,
            options={"angle": 90},
        )
    elif action == "img2pdf":
        req = JobRequest(
            Operation.IMAGES_TO_PDF,
            [src],
            output_dir=out_dir,
            options={"page_size": "fit"},
        )
    else:
        send_toast("Rebind failed", f"Unknown action: {action}")
        return 1

    try:
        res = run_job(req)
    except RebindError as exc:
        send_toast("Rebind failed", exc.message)
        print(f"error: {exc.message}", file=sys.stderr)
        return 1
    except Exception as exc:
        send_toast("Rebind failed", str(exc))
        print(f"error: {exc}", file=sys.stderr)
        return 1

    secs = res.duration_ms / 1000.0
    if not res.outputs:
        summary = f"Completed ({secs:.1f}s)"
    elif len(res.outputs) == 1:
        summary = f"Saved {res.outputs[0].name} ({_format_bytes(res.output_bytes)}, {secs:.1f}s)"
    else:
        summary = f"Saved {len(res.outputs)} files in {res.outputs[0].parent.name} ({secs:.1f}s)"
    send_toast("Rebind done", summary)
    return 0


def _emit_error(
    code: str,
    message: str,
    hint: str | None = None,
    *,
    as_json: bool,
) -> int:
    if as_json:
        _emit_json({"ok": False, "code": code, "message": message, "hint": hint})
    else:
        print(f"error: {message}", file=sys.stderr)
        if hint:
            print(f"hint: {hint}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    as_json = bool(getattr(args, "as_json", False))

    if args.command == "open":
        from rebind.ui.app import launch_ui

        launch_ui([Path(f) for f in args.files])
        return 0

    if args.command == "context":
        return _run_context_action(args.action, args.file)

    try:
        if args.command == "inspect":
            items = [inspect_file(Path(f)) for f in args.files]
            _print_inspect(items, as_json=as_json)
            return 0
        if args.command == "text":
            out_dir, out_path = _resolve_text_out_args(args.out)
            text_res = extract_text(
                Path(args.file),
                fmt=args.fmt,
                pages=args.pages,
                output_dir=out_dir,
                output_path=out_path,
            )
            _print_text_result(text_res, as_json=as_json)
            return 0
        if args.command == "install-menu":
            keys = install_context_menu()
            if as_json:
                _emit_json({"ok": True, "action": "install-menu", "entries": len(keys)})
            else:
                print(f"Installed Windows Explorer context menu ({len(keys)} registry entries).")
            return 0
        if args.command == "uninstall-menu":
            roots = uninstall_context_menu()
            if as_json:
                _emit_json({"ok": True, "action": "uninstall-menu", "removed": len(roots)})
            else:
                print(f"Removed Windows Explorer context menu ({len(roots)} file associations).")
            return 0

        req: JobRequest
        if args.command == "pdf2docx":
            req = JobRequest(
                Operation.PDF_TO_DOCX,
                [Path(args.file)],
                output_dir=Path(args.out) if args.out else None,
                options={"engine": args.engine},
            )
        elif args.command == "docx2pdf":
            req = JobRequest(
                Operation.DOCX_TO_PDF,
                [Path(f) for f in args.files],
                output_dir=Path(args.out) if args.out else None,
            )
        elif args.command == "merge":
            out_dir, out_path = _resolve_out_args(args.out)
            req = JobRequest(
                Operation.MERGE_PDF,
                [Path(f) for f in args.files],
                output_dir=out_dir,
                output_path=out_path,
            )
        elif args.command == "split":
            req = JobRequest(
                Operation.SPLIT_PDF,
                [Path(args.file)],
                output_dir=Path(args.out) if args.out else None,
                options={
                    "mode": "burst" if args.burst else "extract",
                    "pages": args.pages,
                },
            )
        elif args.command == "compress":
            req = JobRequest(
                Operation.COMPRESS_PDF,
                [Path(args.file)],
                output_dir=Path(args.out) if args.out else None,
                options={"preset": args.preset},
            )
        elif args.command == "rotate":
            req = JobRequest(
                Operation.ROTATE_PDF,
                [Path(args.file)],
                output_dir=Path(args.out) if args.out else None,
                options={"angle": args.angle, "pages": args.pages},
            )
        elif args.command == "img2pdf":
            out_dir, out_path = _resolve_out_args(args.out)
            req = JobRequest(
                Operation.IMAGES_TO_PDF,
                [Path(f) for f in args.files],
                output_dir=out_dir,
                output_path=out_path,
                options={"page_size": args.page_size},
            )
        elif args.command == "pdf2img":
            req = JobRequest(
                Operation.PDF_TO_IMAGES,
                [Path(args.file)],
                output_dir=Path(args.out) if args.out else None,
                options={"format": args.fmt, "dpi": args.dpi, "pages": args.pages},
            )
        else:
            parser.error(f"Unknown command: {args.command}")
            return 2

        result = run_job(req)
        _print_result(result, as_json=as_json)
        return 0
    except RebindError as exc:
        return _emit_error(exc.code, exc.message, exc.hint, as_json=as_json)
    except Exception as exc:
        return _emit_error("UNEXPECTED_ERROR", str(exc), as_json=as_json)
