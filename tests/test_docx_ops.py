from __future__ import annotations

import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from ream.core import docx_ops
from ream.core.models import ReamError
from ream.windows import word_com


def test_pdf_to_docx_fast_produces_valid_docx(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    src = make_pdf("memo.pdf", pages=1, text_prefix="Hello Ream")
    outputs, warnings = docx_ops.pdf_to_docx(src, tmp_path, engine="fast")
    assert warnings == []
    assert len(outputs) == 1
    assert outputs[0].name == "memo.docx"

    with zipfile.ZipFile(outputs[0]) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
        assert "Hello Ream" in xml


def test_pdf_to_docx_encrypted_raises(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    locked = make_pdf("locked.pdf", pages=1, encrypted=True)
    with pytest.raises(ReamError) as exc:
        docx_ops.pdf_to_docx(locked, tmp_path, engine="fast")
    assert exc.value.code == "PDF_ENCRYPTED"


def test_pdf_to_docx_word_unavailable_and_auto_fallback(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    src = make_pdf("fallback.pdf", pages=1, text_prefix="Auto Engine")
    monkeypatch.setattr(docx_ops.word_com, "is_word_available", lambda: False)

    with pytest.raises(ReamError) as exc:
        docx_ops.pdf_to_docx(src, tmp_path, engine="word")
    assert exc.value.code == "ENGINE_UNAVAILABLE"

    outputs, warnings = docx_ops.pdf_to_docx(src, tmp_path, engine="auto")
    assert outputs[0].exists()
    assert any("pdf2docx" in w.lower() for w in warnings)


def test_docx_to_pdf_falls_back_to_soffice_when_word_fails(
    tmp_path: Path,
    make_docx: Callable[..., Path],
    make_pdf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    src = make_docx("contract.docx", text="Fallback check")
    sample_pdf = make_pdf("template.pdf", pages=1)

    monkeypatch.setattr(docx_ops.word_com, "is_word_available", lambda: True)

    def _boom(s: Path, d: Path) -> None:
        raise ReamError("WORD_COM_ERROR", "Simulated Word COM failure.")

    def _fake_soffice(s: Path, d: Path) -> None:
        d.write_bytes(sample_pdf.read_bytes())

    monkeypatch.setattr(docx_ops.word_com, "docx_to_pdf_word", _boom)
    monkeypatch.setattr(docx_ops, "find_soffice", lambda: Path("soffice"))
    monkeypatch.setattr(docx_ops, "_convert_with_soffice", _fake_soffice)

    outputs, warnings = docx_ops.docx_to_pdf([src], tmp_path)
    assert len(outputs) == 1
    assert outputs[0].name == "contract.pdf"
    assert any("libreoffice" in w.lower() for w in warnings)

    # When neither Word nor LibreOffice is available -> ENGINE_UNAVAILABLE
    monkeypatch.setattr(docx_ops.word_com, "is_word_available", lambda: False)
    monkeypatch.setattr(docx_ops, "find_soffice", lambda: None)
    with pytest.raises(ReamError) as exc:
        docx_ops.docx_to_pdf([src], tmp_path)
    assert exc.value.code == "ENGINE_UNAVAILABLE"


def test_word_com_always_closes_isolated_instance_on_error(
    tmp_path: Path,
    make_docx: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class FakeDoc:
        def ExportAsFixedFormat(self, *args: Any, **kwargs: Any) -> None:
            raise RuntimeError("export failed")

        def Close(self, save_changes: int = 0) -> None:
            events.append(f"doc.Close({save_changes})")

    class FakeDocuments:
        def Open(self, *args: Any, **kwargs: Any) -> FakeDoc:
            events.append("docs.Open")
            return FakeDoc()

    class FakeWord:
        Visible = True
        DisplayAlerts = 1

        def __init__(self) -> None:
            self.Documents = FakeDocuments()

        def Quit(self, save_changes: int = 0) -> None:
            events.append(f"app.Quit({save_changes})")

    monkeypatch.setattr(
        word_com,
        "_load_com_modules",
        lambda: (
            type(
                "FakePyCom",
                (),
                {
                    "CoInitialize": staticmethod(lambda: events.append("CoInitialize")),
                    "CoUninitialize": staticmethod(lambda: events.append("CoUninitialize")),
                },
            ),
            type(
                "FakeClient",
                (),
                {"DispatchEx": staticmethod(lambda prog_id: FakeWord())},
            ),
        ),
    )

    src = make_docx("broken.docx")
    with pytest.raises(ReamError) as exc:
        word_com.docx_to_pdf_word(src, tmp_path / "broken.pdf")
    assert exc.value.code == "WORD_COM_ERROR"
    assert events == ["CoInitialize", "docs.Open", "doc.Close(0)", "app.Quit(0)", "CoUninitialize"]


@pytest.mark.word
def test_live_word_docx_to_pdf_smoke(
    tmp_path: Path, make_docx: Callable[..., Path]
) -> None:
    if not word_com.is_word_available():
        pytest.skip("Microsoft Word is not installed")
    src = make_docx("live_smoke.docx", text="Live Word Smoke Test")
    outputs, _ = docx_ops.docx_to_pdf([src], tmp_path)
    assert len(outputs) == 1
    with pymupdf.open(outputs[0]) as doc:
        assert len(doc) >= 1
        assert "Live Word Smoke Test" in doc[0].get_text()
