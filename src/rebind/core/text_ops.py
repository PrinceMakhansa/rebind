from __future__ import annotations

import contextlib
import io
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pymupdf
from docx import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph

from rebind.core.models import RebindError
from rebind.core.naming import atomic_output, unique_path
from rebind.core.pdf_ops import open_pdf
from rebind.core.ranges import parse_page_ranges

TextFormat = Literal["text", "markdown"]


@dataclass(slots=True)
class PageText:
    page: int
    text: str


@dataclass(slots=True)
class TextResult:
    source: Path
    kind: Literal["pdf", "docx"]
    fmt: TextFormat
    text: str
    pages: list[PageText] | None
    page_count: int | None
    extracted_pages: list[int]
    char_count: int
    duration_ms: int
    outputs: list[Path] = field(default_factory=list)
    output_bytes: int = 0
    warnings: list[str] = field(default_factory=list)


def _clean_cell(raw: str | None) -> str:
    if not raw:
        return ""
    return " ".join(raw.split())


def _format_markdown_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    col_count = max(len(r) for r in rows)
    if col_count == 0:
        return ""

    def _pad(row: list[str]) -> list[str]:
        escaped = [_clean_cell(cell).replace("|", r"\|") for cell in row]
        if len(escaped) < col_count:
            escaped.extend([""] * (col_count - len(escaped)))
        return escaped

    header = _pad(rows[0])
    sep = ["---"] * col_count
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(sep) + " |",
    ]
    for row in rows[1:]:
        lines.append("| " + " | ".join(_pad(row)) + " |")
    return "\n".join(lines)


def _overlap_ratio(
    box_a: tuple[float, float, float, float],
    box_b: tuple[float, float, float, float],
) -> float:
    ax0, ay0, ax1, ay1 = box_a
    bx0, by0, bx1, by1 = box_b
    area_a = max(0.0, ax1 - ax0) * max(0.0, ay1 - ay0)
    if area_a <= 0.0:
        return 0.0
    ix = max(0.0, min(ax1, bx1) - max(ax0, bx0))
    iy = max(0.0, min(ay1, by1) - max(ay0, by0))
    return (ix * iy) / area_a


def _median_font_size(doc: pymupdf.Document, indices: list[int]) -> float:
    sizes: list[float] = []
    for idx in indices:
        page_dict: dict[str, Any] = doc[idx].get_text("dict")
        for block in page_dict.get("blocks", ()):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", ()):
                for span in line.get("spans", ()):
                    text = span.get("text", "").strip()
                    size = float(span.get("size", 0.0) or 0.0)
                    if text and size > 0:
                        # Weight roughly by text presence while keeping list bounded
                        sizes.extend([round(size, 1)] * min(len(text), 20))
    if not sizes:
        return 0.0
    return float(statistics.median(sizes))


def _extract_pdf_page_markdown(page: pymupdf.Page, body_size: float) -> str:
    items: list[tuple[float, float, str]] = []
    table_bboxes: list[tuple[float, float, float, float]] = []

    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            finder = page.find_tables()
            tables = list(finder.tables) if finder is not None else []
    except Exception:
        tables = []

    for tbl in tables:
        raw_rows = tbl.extract() or []
        cleaned_rows = [[_clean_cell(c) for c in row] for row in raw_rows]
        cleaned_rows = [r for r in cleaned_rows if any(r)]
        if not cleaned_rows:
            continue
        md_table = _format_markdown_table(cleaned_rows)
        if md_table:
            bbox = tuple(float(v) for v in tbl.bbox)
            table_bboxes.append((bbox[0], bbox[1], bbox[2], bbox[3]))
            items.append((bbox[1], bbox[0], md_table))

    page_dict: dict[str, Any] = page.get_text("dict")
    for block in page_dict.get("blocks", ()):
        if block.get("type") != 0:
            continue
        raw_bbox = block.get("bbox", (0.0, 0.0, 0.0, 0.0))
        bbox = (float(raw_bbox[0]), float(raw_bbox[1]), float(raw_bbox[2]), float(raw_bbox[3]))
        if any(_overlap_ratio(bbox, tb) > 0.5 for tb in table_bboxes):
            continue

        line_texts: list[str] = []
        size_weights: dict[float, int] = {}
        for line in block.get("lines", ()):
            spans_text = "".join(str(s.get("text", "")) for s in line.get("spans", ())).strip()
            if spans_text:
                line_texts.append(spans_text)
            for span in line.get("spans", ()):
                stext = str(span.get("text", "")).strip()
                ssize = round(float(span.get("size", 0.0) or 0.0), 1)
                if stext and ssize > 0:
                    size_weights[ssize] = size_weights.get(ssize, 0) + len(stext)

        block_text = "\n".join(line_texts).strip()
        if not block_text:
            continue

        dominant_size = max(size_weights, key=size_weights.__getitem__) if size_weights else 0.0
        if (
            body_size > 0
            and dominant_size > 0
            and "\n" not in block_text
            and len(block_text) <= 140
        ):
            if dominant_size >= body_size * 1.45:
                block_text = f"## {block_text}"
            elif dominant_size >= body_size * 1.18:
                block_text = f"### {block_text}"

        items.append((bbox[1], bbox[0], block_text))

    items.sort(key=lambda entry: (round(entry[0], 1), entry[1]))
    return "\n\n".join(text for _, _, text in items).strip()


def _extract_pdf(
    src: Path,
    *,
    fmt: TextFormat,
    pages: str | None,
) -> tuple[str, list[PageText], int, list[int], list[str]]:
    doc = open_pdf(src)
    try:
        total_pages = len(doc)
        indices = parse_page_ranges(pages, total_pages) if pages else list(range(total_pages))
        body_size = _median_font_size(doc, indices) if fmt == "markdown" else 0.0

        page_items: list[PageText] = []
        for idx in indices:
            page = doc[idx]
            if fmt == "markdown":
                content = _extract_pdf_page_markdown(page, body_size)
            else:
                content = page.get_text("text").strip()
            page_items.append(PageText(page=idx + 1, text=content))

        if fmt == "markdown" and len(page_items) > 1:
            chunks = [
                f"<!-- page {p.page} -->\n\n{p.text}" if p.text else f"<!-- page {p.page} -->"
                for p in page_items
            ]
            combined = "\n\n".join(chunks).strip()
        else:
            combined = "\n\n".join(p.text for p in page_items if p.text)

        warnings: list[str] = []
        if all(not p.text.strip() for p in page_items):
            warnings.append("No selectable text found (document may be scanned images).")

        extracted_pages = [p.page for p in page_items]
        return combined, page_items, total_pages, extracted_pages, warnings
    finally:
        doc.close()


def _format_docx_paragraph(para: Paragraph, *, fmt: TextFormat) -> tuple[str, bool]:
    text = para.text.strip()
    if not text:
        return "", False
    if fmt == "text":
        return text, False

    style_name = (para.style.name if para.style is not None else "") or ""
    lower = style_name.lower()
    if lower == "title":
        return f"# {text}", False
    if lower.startswith("heading "):
        suffix = lower.removeprefix("heading ").strip()
        if suffix.isdigit():
            level = max(1, min(6, int(suffix)))
            return f"{'#' * level} {text}", False
    if lower.startswith("list bullet"):
        return f"- {text}", True
    if lower.startswith("list number"):
        return f"1. {text}", True
    return text, False


def _extract_docx(src: Path, *, fmt: TextFormat) -> tuple[str, list[str]]:
    try:
        doc = DocxDocument(str(src))
    except Exception as exc:
        raise RebindError(
            "INVALID_INPUT",
            f"Could not open '{src.name}' as a valid Word (.docx) document.",
            hint="Verify the file is not corrupted.",
        ) from exc

    blocks: list[tuple[str, bool]] = []
    for child in doc.element.body.iterchildren():
        tag = child.tag
        if tag.endswith("}p"):
            para = Paragraph(child, doc)
            formatted, is_list = _format_docx_paragraph(para, fmt=fmt)
            if formatted:
                blocks.append((formatted, is_list))
        elif tag.endswith("}tbl"):
            tbl = Table(child, doc)
            rows = [[_clean_cell(cell.text) for cell in row.cells] for row in tbl.rows]
            rows = [r for r in rows if any(r)]
            if not rows:
                continue
            if fmt == "markdown":
                blocks.append((_format_markdown_table(rows), False))
            else:
                blocks.append(("\n".join("\t".join(r) for r in rows), False))

    parts: list[str] = []
    for idx, (content, is_list) in enumerate(blocks):
        if idx > 0:
            prev_is_list = blocks[idx - 1][1]
            parts.append("\n" if (is_list and prev_is_list) else "\n\n")
        parts.append(content)
    combined = "".join(parts).strip()

    warnings: list[str] = []
    if not combined:
        warnings.append("Document contains no readable text.")
    return combined, warnings


def extract_text(
    src: Path,
    *,
    fmt: TextFormat = "text",
    pages: str | None = None,
    output_dir: Path | None = None,
    output_path: Path | None = None,
) -> TextResult:
    if fmt not in ("text", "markdown"):
        raise RebindError("INVALID_OPTION", f"Unsupported text format: '{fmt}'.")

    path = Path(src)
    if not path.exists() or not path.is_file():
        raise RebindError("INVALID_INPUT", f"File not found: '{path}'.")
    if path.stat().st_size == 0:
        raise RebindError("INVALID_INPUT", f"File is empty (0 bytes): '{path.name}'.")

    ext = path.suffix.lower()
    if ext == ".doc":
        raise RebindError(
            "INVALID_INPUT",
            f"Legacy .doc file '{path.name}' is not directly supported for text extraction.",
            hint="Convert to PDF first with 'rebind docx2pdf', then run 'rebind text'.",
        )
    if ext not in (".pdf", ".docx"):
        raise RebindError(
            "INVALID_INPUT",
            f"'{path.name}' is not supported for text extraction.",
            hint="Expected file type: .docx, .pdf.",
        )
    if ext == ".docx" and pages:
        raise RebindError(
            "INVALID_OPTION",
            "--pages is only supported for PDF files.",
            hint="Omit --pages when reading Word documents.",
        )

    started = time.perf_counter()
    if ext == ".pdf":
        text, page_items, page_count, extracted_pages, warnings = _extract_pdf(
            path,
            fmt=fmt,
            pages=pages,
        )
        kind: Literal["pdf", "docx"] = "pdf"
    else:
        text, warnings = _extract_docx(path, fmt=fmt)
        page_items = None
        page_count = None
        extracted_pages = []
        kind = "docx"

    outputs: list[Path] = []
    output_bytes = 0
    if output_path is not None or output_dir is not None:
        default_ext = ".md" if fmt == "markdown" else ".txt"
        if output_path is not None:
            target_dir = output_path.parent
            try:
                target_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise RebindError(
                    "INVALID_OUTPUT",
                    f"Could not create output directory '{target_dir}': {exc}",
                ) from exc
            target = unique_path(target_dir, output_path.stem, output_path.suffix or default_ext)
        else:
            assert output_dir is not None
            try:
                output_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise RebindError(
                    "INVALID_OUTPUT",
                    f"Could not create output directory '{output_dir}': {exc}",
                ) from exc
            target = unique_path(output_dir, path.stem, default_ext)

        with atomic_output(target) as tmp:
            tmp.write_text(text, encoding="utf-8")
        outputs = [target]
        output_bytes = target.stat().st_size

    duration_ms = int((time.perf_counter() - started) * 1000)
    return TextResult(
        source=path,
        kind=kind,
        fmt=fmt,
        text=text,
        pages=page_items,
        page_count=page_count,
        extracted_pages=extracted_pages,
        char_count=len(text),
        duration_ms=duration_ms,
        outputs=outputs,
        output_bytes=output_bytes,
        warnings=warnings,
    )
