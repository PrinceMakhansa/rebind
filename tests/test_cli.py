from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from rebind import cli
from rebind.config import RebindConfig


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


def test_cli_returns_1_on_rebind_error(capsys: pytest.CaptureFixture[str]) -> None:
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
    monkeypatch.setattr(cli, "load_config", lambda: RebindConfig())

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
    monkeypatch.setattr(cli, "load_config", lambda: RebindConfig())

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


def test_cli_inspect_human_and_json(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    import json

    pdf = make_pdf("report.pdf", pages=3)
    locked = make_pdf("secret.pdf", pages=1, encrypted=True)
    missing = tmp_path / "missing.pdf"

    assert cli.main(["inspect", str(pdf), str(locked), str(missing), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert len(payload["files"]) == 3
    assert payload["files"][0]["page_count"] == 3
    assert payload["files"][0]["encrypted"] is False
    assert payload["files"][1]["encrypted"] is True
    assert payload["files"][2]["exists"] is False

    assert cli.main(["inspect", str(pdf)]) == 0
    human = capsys.readouterr().out
    assert "report.pdf" in human and "3 pages" in human


def test_cli_json_flag_before_and_after_subcommand_and_clean_pdf2docx(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    import json

    out_dir = tmp_path / "out"
    pdf = make_pdf("doc.pdf", pages=1, text_prefix="Agent Test")

    # --json BEFORE subcommand
    assert cli.main(["--json", "rotate", str(pdf), "--angle", "90", "--out", str(out_dir)]) == 0
    data1 = json.loads(capsys.readouterr().out)
    assert data1["ok"] is True
    assert data1["operation"] == "rotate"
    assert Path(data1["outputs"][0]).exists()

    # --json AFTER subcommand on pdf2docx must emit pure JSON on stdout
    assert (
        cli.main(["pdf2docx", str(pdf), "--engine", "fast", "--out", str(out_dir), "--json"])
        == 0
    )
    captured = capsys.readouterr()
    data2 = json.loads(captured.out)
    assert data2["ok"] is True
    assert data2["operation"] == "pdf2docx"
    assert Path(data2["outputs"][0]).suffix == ".docx"


def test_cli_json_error_schema_on_encrypted_and_missing_pdf(
    make_pdf: Callable[..., Path],
    capsys: pytest.CaptureFixture[str],
) -> None:
    import json

    locked = make_pdf("locked.pdf", pages=1, encrypted=True)
    assert cli.main(["compress", str(locked), "--json"]) == 1
    err = json.loads(capsys.readouterr().out)
    assert err["ok"] is False
    assert err["code"] == "PDF_ENCRYPTED"
    assert "password" in err["message"].lower()

    assert cli.main(["--json", "compress", "nope.pdf"]) == 1
    err2 = json.loads(capsys.readouterr().out)
    assert err2["ok"] is False
    assert err2["code"] == "INVALID_INPUT"
