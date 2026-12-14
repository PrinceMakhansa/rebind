from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from ream.ui.app import ReamAPI


def test_inspect_files_suggests_operations(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    make_docx: Callable[..., Path],
    make_image: Callable[..., Path],
) -> None:
    api = ReamAPI(config_path=tmp_path / "config.json")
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
    api = ReamAPI(config_path=cfg_path)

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
