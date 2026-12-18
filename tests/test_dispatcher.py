from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from rebind.core.dispatcher import inspect_file, run_job
from rebind.core.models import JobRequest, Operation, RebindError


def test_run_job_validates_missing_empty_and_wrong_extension(
    tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    with pytest.raises(RebindError) as exc:
        run_job(JobRequest(Operation.COMPRESS_PDF, [tmp_path / "missing.pdf"]))
    assert exc.value.code == "INVALID_INPUT"

    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    with pytest.raises(RebindError) as exc:
        run_job(JobRequest(Operation.COMPRESS_PDF, [empty]))
    assert exc.value.code == "INVALID_INPUT"

    img = make_image("pic.png")
    with pytest.raises(RebindError) as exc:
        run_job(JobRequest(Operation.ROTATE_PDF, [img]))
    assert exc.value.code == "INVALID_INPUT"


def test_run_job_populates_byte_counts_and_timing(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    p1 = make_pdf("a.pdf", pages=1)
    p2 = make_pdf("b.pdf", pages=2)

    res = run_job(JobRequest(Operation.MERGE_PDF, [p1, p2], output_dir=tmp_path))
    assert res.operation == Operation.MERGE_PDF
    assert len(res.outputs) == 1 and res.outputs[0].exists()
    assert res.input_bytes == p1.stat().st_size + p2.stat().st_size
    assert res.output_bytes == res.outputs[0].stat().st_size
    assert res.duration_ms >= 0


def test_inspect_file_returns_metadata(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    make_docx: Callable[..., Path],
    make_image: Callable[..., Path],
) -> None:
    pdf = make_pdf("doc.pdf", pages=4)
    locked = make_pdf("locked.pdf", pages=2, encrypted=True)
    docx = make_docx("note.docx")
    png = make_image("shot.png")
    unknown = tmp_path / "data.xyz"
    unknown.write_text("hi", encoding="utf-8")

    pdf_info = inspect_file(pdf)
    assert pdf_info["kind"] == "pdf"
    assert pdf_info["exists"] is True
    assert pdf_info["encrypted"] is False
    assert pdf_info["page_count"] == 4
    assert pdf_info["size_bytes"] == pdf.stat().st_size

    locked_info = inspect_file(locked)
    assert locked_info["kind"] == "pdf"
    assert locked_info["exists"] is True
    assert locked_info["encrypted"] is True
    assert locked_info["page_count"] is None

    missing_info = inspect_file(tmp_path / "ghost.pdf")
    assert missing_info["exists"] is False
    assert missing_info["encrypted"] is False
    assert missing_info["page_count"] is None

    assert inspect_file(docx)["kind"] == "docx"
    assert inspect_file(png)["kind"] == "image"
    assert inspect_file(unknown)["kind"] == "unsupported"
