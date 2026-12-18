from __future__ import annotations

from pathlib import Path

import pytest

from rebind.core.naming import atomic_output, sanitize_range_tag, unique_dir, unique_path


def test_unique_path_suffixes_and_preserves_unicode(tmp_path: Path) -> None:
    stem = "Q4 Report (Final) — résumé"
    p1 = unique_path(tmp_path, stem, ".docx")
    assert p1.name == f"{stem}.docx"
    p1.write_bytes(b"a")

    p2 = unique_path(tmp_path, stem, ".docx")
    assert p2.name == f"{stem} (2).docx"
    p2.write_bytes(b"b")

    p3 = unique_path(tmp_path, stem, ".docx")
    assert p3.name == f"{stem} (3).docx"


def test_unique_dir_suffixes(tmp_path: Path) -> None:
    d1 = unique_dir(tmp_path, "report_pages")
    d1.mkdir()
    d2 = unique_dir(tmp_path, "report_pages")
    assert d2.name == "report_pages (2)"


def test_sanitize_range_tag() -> None:
    assert sanitize_range_tag("1-3, 5, 8-end") == "1-3_5_8-end"
    assert len(sanitize_range_tag("1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15")) <= 32


def test_atomic_output_replaces_and_cleans_temp_on_error(tmp_path: Path) -> None:
    target = tmp_path / "out.pdf"
    with atomic_output(target) as tmp:
        assert tmp != target
        tmp.write_bytes(b"ok")
    assert target.read_bytes() == b"ok"
    assert list(tmp_path.glob(".*.tmp")) == []

    target2 = tmp_path / "fail.pdf"
    with pytest.raises(RuntimeError):
        with atomic_output(target2) as tmp:
            tmp.write_bytes(b"partial")
            raise RuntimeError("boom")
    assert not target2.exists()
    assert list(tmp_path.glob(".*.tmp")) == []
