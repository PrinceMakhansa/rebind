from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from ream import cli
from ream.config import ReamConfig


def test_cli_operations_end_to_end(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    make_image: Callable[..., Path],
) -> None:
    out_dir = tmp_path / "out"
    p1 = make_pdf("a.pdf", pages=2)
    p2 = make_pdf("b.pdf", pages=1)
    img = make_image("shot.png")

    assert cli.main(["compress", str(p1), "--preset", "light", "--out", str(out_dir)]) == 0
    assert (out_dir / "a_compressed.pdf").exists()

    assert cli.main(["merge", str(p1), str(p2), "--out", str(out_dir / "combined.pdf")]) == 0
    assert (out_dir / "combined.pdf").exists()

    assert cli.main(["split", str(p1), "--pages", "1", "--out", str(out_dir)]) == 0
    assert (out_dir / "a_p1.pdf").exists()

    assert cli.main(["rotate", str(p1), "--angle", "90", "--out", str(out_dir)]) == 0
    assert (out_dir / "a_rotated.pdf").exists()

    assert cli.main(["img2pdf", str(img), "--page-size", "a4", "--out", str(out_dir)]) == 0
    assert (out_dir / "shot.pdf").exists()

    assert (
        cli.main(["pdf2img", str(p2), "--format", "png", "--dpi", "150", "--out", str(out_dir)])
        == 0
    )
    assert (out_dir / "b.png").exists()

    assert cli.main(["pdf2docx", str(p2), "--engine", "fast", "--out", str(out_dir)]) == 0
    assert (out_dir / "b.docx").exists()


def test_cli_returns_1_on_ream_error(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["compress", "definitely_missing_file.pdf"])
    assert code == 1
    captured = capsys.readouterr()
    assert "not found" in captured.err.lower()
    assert "Traceback" not in captured.err


def test_cli_context_action_triggers_toast(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf = make_pdf("report.pdf", pages=1)
    toasts: list[tuple[str, str]] = []
    monkeypatch.setattr(cli, "send_toast", lambda title, body: toasts.append((title, body)))
    monkeypatch.setattr(cli, "load_config", lambda: ReamConfig())

    code = cli.main(["context", "compress", str(pdf)])
    assert code == 0
    assert (tmp_path / "report_compressed.pdf").exists()
    assert len(toasts) == 1
    assert "report_compressed.pdf" in toasts[0][1]


def test_cli_context_error_triggers_error_toast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    toasts: list[tuple[str, str]] = []
    monkeypatch.setattr(cli, "send_toast", lambda title, body: toasts.append((title, body)))
    monkeypatch.setattr(cli, "load_config", lambda: ReamConfig())

    code = cli.main(["context", "compress", "nope.pdf"])
    assert code == 1
    assert len(toasts) == 1
    assert "failed" in toasts[0][0].lower() or "error" in toasts[0][0].lower()


def test_cli_catches_unexpected_errors_without_traceback(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pdf = make_pdf("a.pdf", pages=1)

    def _boom(_req: object) -> object:
        raise OSError("disk full")

    monkeypatch.setattr(cli, "run_job", _boom)
    code = cli.main(["compress", str(pdf)])
    assert code == 1
    captured = capsys.readouterr()
    assert "disk full" in captured.err.lower()
    assert "Traceback" not in captured.err


def test_cli_out_dir_named_dot_pdf_treated_as_directory(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
) -> None:
    p1 = make_pdf("a.pdf", pages=1)
    p2 = make_pdf("b.pdf", pages=1)
    weird_dir = tmp_path / "folder.pdf"
    weird_dir.mkdir()

    code = cli.main(["merge", str(p1), str(p2), "--out", str(weird_dir)])
    assert code == 0
    assert (weird_dir / "a_merged.pdf").exists()
