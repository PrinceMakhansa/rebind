from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from rebind.ui.app import RebindAPI


def test_inspect_files_suggests_operations(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    make_docx: Callable[..., Path],
    make_image: Callable[..., Path],
) -> None:
    api = RebindAPI(config_path=tmp_path / "config.json")
    p1 = make_pdf("one.pdf", pages=3)
    p2 = make_pdf("two.pdf", pages=2)
    doc = make_docx("memo.docx")
    img = make_image("photo.png")

    single_pdf = api.inspect_files([str(p1)])
    assert single_pdf["mode"] == "single_pdf"
    assert single_pdf["operations"] == ["pdf2docx", "compress", "split", "rotate", "pdf2img"]

    multi_pdf = api.inspect_files([str(p1), str(p2)])
    assert multi_pdf["mode"] == "multi_pdf"
    assert multi_pdf["operations"] == ["merge"]

    docx_batch = api.inspect_files([str(doc)])
    assert docx_batch["mode"] == "docx"
    assert docx_batch["operations"] == ["docx2pdf"]

    img_batch = api.inspect_files([str(img)])
    assert img_batch["mode"] == "images"
    assert img_batch["operations"] == ["img2pdf"]

    mixed = api.inspect_files([str(p1), str(doc)])
    assert mixed["mode"] == "mixed"
    assert mixed["operations"] == []


def test_execute_job_sync_and_settings_roundtrip(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
) -> None:
    cfg_path = tmp_path / "config.json"
    api = RebindAPI(config_path=cfg_path)

    settings = api.get_settings()
    assert settings["pdf_to_docx_engine"] == "fast"
    assert settings["output_mode"] == "same_as_source"

    updated = api.save_settings(
        {
            "pdf_to_docx_engine": "word",
            "output_mode": "custom",
            "custom_output_dir": str(tmp_path / "custom_out"),
        }
    )
    assert updated["pdf_to_docx_engine"] == "word"
    assert updated["output_mode"] == "custom"

    pdf = make_pdf("report.pdf", pages=2)
    res = api.execute_job_sync(
        {
            "operation": "rotate",
            "inputs": [str(pdf)],
            "options": {"angle": 90},
        }
    )
    assert res["ok"] is True
    assert len(res["outputs"]) == 1
    out_file = Path(res["outputs"][0])
    assert out_file.exists()
    assert out_file.parent == tmp_path / "custom_out"
    assert res["input_bytes"] > 0 and res["output_bytes"] > 0


def test_reveal_in_explorer_passes_separate_select_arg_for_spaced_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import subprocess

    spaced = tmp_path / "Q4 Report (Final).pdf"
    spaced.write_bytes(b"%PDF-1.4")
    called: list[list[str]] = []

    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: called.append(list(args)))
    api = RebindAPI(config_path=tmp_path / "config.json")
    assert api.reveal_in_explorer(str(spaced)) is True
    assert called[0] == ["explorer.exe", "/select,", str(spaced.resolve())]


def test_pick_files_and_folder_pass_home_directory(tmp_path: Path) -> None:
    calls: list[dict[str, object]] = []

    class _StubWindow:
        def create_file_dialog(self, mode: object, **kwargs: object) -> list[str]:
            calls.append({"mode": mode, **kwargs})
            return [str(tmp_path)]

    api = RebindAPI(config_path=tmp_path / "config.json")
    api.attach_window(_StubWindow())

    assert api.pick_files() == [str(tmp_path)]
    assert api.pick_folder() == str(tmp_path)
    assert len(calls) == 2
    assert calls[0]["directory"] == str(Path.home())
    assert calls[1]["directory"] == str(Path.home())
