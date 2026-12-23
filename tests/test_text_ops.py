from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pymupdf
import pytest
from docx import Document as DocxDocument

from rebind.core.models import RebindError
from rebind.core.text_ops import extract_text


def _make_rich_pdf(path: Path) -> Path:
    doc = pymupdf.open()

    # Page 1: title heading + body + bordered table
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((72, 72), "Quarterly Report", fontsize=22)
    p1.insert_text((72, 110), "Overview of Q4 revenue and operating metrics.", fontsize=11)
    p1.insert_text((72, 130), "All figures are in USD thousands.", fontsize=11)

    # Draw a simple 2x2 bordered table
    x0, y0, col_w, row_h = 72, 170, 160, 26
    shape = p1.new_shape()
    for r in range(3):
        y = y0 + r * row_h
        shape.draw_line((x0, y), (x0 + 2 * col_w, y))
    for c in range(3):
        x = x0 + c * col_w
        shape.draw_line((x, y0), (x, y0 + 2 * row_h))
    shape.finish(color=(0, 0, 0), width=1)
    shape.commit()
    p1.insert_text((x0 + 8, y0 + 18), "Region", fontsize=11)
    p1.insert_text((x0 + col_w + 8, y0 + 18), "Revenue", fontsize=11)
    p1.insert_text((x0 + 8, y0 + row_h + 18), "North", fontsize=11)
    p1.insert_text((x0 + col_w + 8, y0 + row_h + 18), "1200", fontsize=11)

    # Page 2: secondary heading + body
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((72, 72), "Next Steps", fontsize=18)
    p2.insert_text((72, 110), "Ship version two with lighter dependencies.", fontsize=11)

    doc.save(str(path))
    doc.close()
    return path


def _make_rich_docx(path: Path) -> Path:
    doc = DocxDocument()
    doc.add_heading("Project Plan", level=1)
    doc.add_paragraph("Intro paragraph before the table.")

    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Item"
    tbl.cell(0, 1).text = "Status"
    tbl.cell(1, 0).text = "Text CLI"
    tbl.cell(1, 1).text = "Done"

    doc.add_heading("Tasks", level=2)
    doc.add_paragraph("Trim dependencies", style="List Bullet")
    doc.add_paragraph("Add tests", style="List Bullet")
    doc.add_paragraph("First step", style="List Number")
    doc.add_paragraph("Closing note after everything.")
    doc.save(str(path))
    return path


def test_extract_pdf_plain_text_and_page_range(make_pdf: Callable[..., Path]) -> None:
    pdf = make_pdf("manual.pdf", pages=4, text_prefix="Section")

    res_all = extract_text(pdf)
    assert res_all.kind == "pdf"
    assert res_all.fmt == "text"
    assert res_all.page_count == 4
    assert res_all.extracted_pages == [1, 2, 3, 4]
    assert res_all.pages is not None and len(res_all.pages) == 4
    assert "Section 1" in res_all.text and "Section 4" in res_all.text
    assert res_all.warnings == []

    res_sub = extract_text(pdf, pages="2-3")
    assert res_sub.page_count == 4
    assert res_sub.extracted_pages == [2, 3]
    assert "Section 2" in res_sub.text and "Section 3" in res_sub.text
    assert "Section 1" not in res_sub.text and "Section 4" not in res_sub.text


def test_extract_pdf_markdown_headings_tables_and_page_markers(tmp_path: Path) -> None:
    pdf = _make_rich_pdf(tmp_path / "quarterly.pdf")
    res = extract_text(pdf, fmt="markdown")

    assert res.fmt == "markdown"
    assert "<!-- page 1 -->" in res.text
    assert "<!-- page 2 -->" in res.text
    assert "## Quarterly Report" in res.text
    assert "## Next Steps" in res.text
    assert "| Region | Revenue |" in res.text
    assert "| North | 1200 |" in res.text


def test_extract_pdf_blank_or_image_only_warns(tmp_path: Path) -> None:
    blank = tmp_path / "blank.pdf"
    doc = pymupdf.open()
    doc.new_page(width=595, height=842)
    doc.save(str(blank))
    doc.close()

    res = extract_text(blank)
    assert res.text == ""
    assert any("no selectable text" in w.lower() for w in res.warnings)


def test_extract_encrypted_pdf_raises(make_pdf: Callable[..., Path]) -> None:
    locked = make_pdf("locked.pdf", pages=1, encrypted=True)
    with pytest.raises(RebindError) as exc:
        extract_text(locked)
    assert exc.value.code == "PDF_ENCRYPTED"


def test_extract_docx_text_and_markdown_preserves_interleaved_order(tmp_path: Path) -> None:
    src = _make_rich_docx(tmp_path / "plan.docx")

    plain = extract_text(src, fmt="text")
    assert plain.kind == "docx"
    assert plain.page_count is None
    assert plain.pages is None
    assert plain.extracted_pages == []
    assert "Item\tStatus" in plain.text
    assert plain.text.index("Intro paragraph") < plain.text.index("Item\tStatus")
    assert plain.text.index("Item\tStatus") < plain.text.index("Closing note")

    md = extract_text(src, fmt="markdown")
    assert "# Project Plan" in md.text
    assert "## Tasks" in md.text
    assert "| Item | Status |" in md.text
    assert "| Text CLI | Done |" in md.text
    assert "- Trim dependencies\n- Add tests" in md.text
    assert "1. First step" in md.text
    assert md.text.index("Intro paragraph") < md.text.index("| Item | Status |")
    assert md.text.index("| Text CLI | Done |") < md.text.index("## Tasks")


def test_extract_docx_rejects_pages_and_legacy_doc(tmp_path: Path) -> None:
    src = _make_rich_docx(tmp_path / "memo.docx")
    with pytest.raises(RebindError) as exc:
        extract_text(src, pages="1")
    assert exc.value.code == "INVALID_OPTION"

    legacy = tmp_path / "old.doc"
    legacy.write_bytes(b"fake legacy doc")
    with pytest.raises(RebindError) as exc_doc:
        extract_text(legacy)
    assert exc_doc.value.code == "INVALID_INPUT"
    assert exc_doc.value.hint and "docx2pdf" in exc_doc.value.hint

    corrupt = tmp_path / "broken.docx"
    corrupt.write_bytes(b"not a zip archive")
    with pytest.raises(RebindError) as exc_bad:
        extract_text(corrupt)
    assert exc_bad.value.code == "INVALID_INPUT"


def test_extract_text_writes_non_clobbering_outputs(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    pdf = make_pdf("notes.pdf", pages=2, text_prefix="Note")
    out_dir = tmp_path / "out"

    r1 = extract_text(pdf, fmt="markdown", output_dir=out_dir)
    assert len(r1.outputs) == 1
    assert r1.outputs[0] == out_dir / "notes.md"
    assert "Note 1" in r1.outputs[0].read_text(encoding="utf-8")

    # Calling again must suffix (2) instead of clobbering
    r2 = extract_text(pdf, fmt="markdown", output_path=out_dir / "notes.md")
    assert r2.outputs[0] == out_dir / "notes (2).md"
    assert r2.output_bytes > 0
