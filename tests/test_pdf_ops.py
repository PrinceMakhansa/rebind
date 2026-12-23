from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pymupdf
import pytest

from rebind.core.models import RebindError
from rebind.core.pdf_ops import compress_pdf, merge_pdfs, rotate_pdf, split_pdf


def test_merge_pdfs_order_and_page_count(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    p1 = make_pdf("first.pdf", pages=2, text_prefix="First")
    p2 = make_pdf("second.pdf", pages=3, text_prefix="Second")

    outputs, warnings = merge_pdfs([p1, p2], tmp_path)
    assert warnings == []
    assert len(outputs) == 1
    assert outputs[0].name == "first_merged.pdf"

    with pymupdf.open(outputs[0]) as doc:
        assert len(doc) == 5
        assert "First 1" in doc[0].get_text()
        assert "Second 3" in doc[4].get_text()


def test_merge_requires_at_least_two_files(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    p1 = make_pdf("only.pdf", pages=1)
    with pytest.raises(RebindError) as exc:
        merge_pdfs([p1], tmp_path)
    assert exc.value.code == "INVALID_INPUT"


def test_merge_explicit_output_path_never_clobbers_existing_or_input(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    p1 = make_pdf("a.pdf", pages=1, text_prefix="A")
    p2 = make_pdf("b.pdf", pages=1, text_prefix="B")
    orig_p1_bytes = p1.read_bytes()

    outputs, _ = merge_pdfs([p1, p2], tmp_path, output_path=p1)
    assert outputs[0].name == "a (2).pdf"
    assert p1.read_bytes() == orig_p1_bytes


def test_compress_compares_against_raw_stream_size(
    tmp_path: Path,
) -> None:
    # A 1-bit monochrome Flate-compressed image is tiny in PDF stream (~few hundred bytes)
    # even though its decoded PNG representation is larger; compress must not bloat it.
    src = tmp_path / "mono_scan.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    from PIL import Image

    img = Image.new("1", (1600, 1200), 1)
    import io

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    page.insert_image(pymupdf.Rect(72, 72, 520, 420), stream=buf.getvalue())
    doc.save(str(src), garbage=4, deflate=True, clean=True)
    doc.close()

    outputs, _ = compress_pdf(src, tmp_path, preset="balanced")
    assert outputs[0].stat().st_size <= src.stat().st_size


def test_split_extract_and_burst(tmp_path: Path, make_pdf: Callable[..., Path]) -> None:
    src = make_pdf("book.pdf", pages=4, text_prefix="Ch")

    extracted, _ = split_pdf(src, tmp_path, mode="extract", pages="2-3")
    assert len(extracted) == 1
    assert extracted[0].name == "book_p2-3.pdf"
    with pymupdf.open(extracted[0]) as doc:
        assert len(doc) == 2
        assert "Ch 2" in doc[0].get_text()
        assert "Ch 3" in doc[1].get_text()

    burst, _ = split_pdf(src, tmp_path, mode="burst")
    assert len(burst) == 4
    assert [p.name for p in burst] == [
        "page_001.pdf",
        "page_002.pdf",
        "page_003.pdf",
        "page_004.pdf",
    ]
    assert burst[0].parent.name == "book_pages"


def test_rotate_all_and_subset(tmp_path: Path, make_pdf: Callable[..., Path]) -> None:
    src = make_pdf("slides.pdf", pages=3)

    outputs, _ = rotate_pdf(src, tmp_path, angle=90, pages="2")
    assert outputs[0].name == "slides_rotated.pdf"
    with pymupdf.open(outputs[0]) as doc:
        assert doc[0].rotation == 0
        assert doc[1].rotation == 90
        assert doc[2].rotation == 0

    with pytest.raises(RebindError) as exc:
        rotate_pdf(src, tmp_path, angle=45)
    assert exc.value.code == "INVALID_OPTION"


def test_compress_reduces_image_heavy_pdf(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    src = make_pdf("heavy.pdf", pages=1, with_large_image=True)
    orig_size = src.stat().st_size

    balanced_out, _ = compress_pdf(src, tmp_path, preset="balanced")
    max_out, _ = compress_pdf(src, tmp_path, preset="max")

    assert balanced_out[0].stat().st_size < orig_size
    assert max_out[0].stat().st_size < orig_size
    assert max_out[0].stat().st_size <= balanced_out[0].stat().st_size


def test_compress_already_optimal_emits_warning_without_bloat(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    src = make_pdf("tiny.pdf", pages=1)
    first_out, _ = compress_pdf(src, tmp_path, preset="balanced")

    outputs, warnings = compress_pdf(first_out[0], tmp_path, preset="balanced")
    assert outputs[0].stat().st_size <= first_out[0].stat().st_size
    assert any("already well-compressed" in w.lower() for w in warnings)


def test_compress_fallback_does_not_propagate_readonly_bit(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    import os
    import stat

    src = make_pdf("readonly.pdf", pages=1)
    first_out, _ = compress_pdf(src, tmp_path, preset="balanced")
    ro_src = first_out[0]
    os.chmod(ro_src, stat.S_IREAD)
    try:
        outputs, warnings = compress_pdf(ro_src, tmp_path, preset="balanced")
        assert any("already well-compressed" in w.lower() for w in warnings)
        assert bool(outputs[0].stat().st_mode & stat.S_IWRITE)
    finally:
        os.chmod(ro_src, stat.S_IWRITE | stat.S_IREAD)


def test_encrypted_pdf_rejected_across_ops(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    locked = make_pdf("locked.pdf", pages=2, encrypted=True)
    plain = make_pdf("plain.pdf", pages=1)

    for fn in (
        lambda: merge_pdfs([locked, plain], tmp_path),
        lambda: split_pdf(locked, tmp_path, mode="burst"),
        lambda: compress_pdf(locked, tmp_path, preset="balanced"),
        lambda: rotate_pdf(locked, tmp_path, angle=90),
    ):
        with pytest.raises(RebindError) as exc:
            fn()
        assert exc.value.code == "PDF_ENCRYPTED"

    assert list(tmp_path.glob(".*.tmp")) == []
