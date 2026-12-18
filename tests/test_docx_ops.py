from __future__ import annotations

import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from rebind.core import docx_ops
from rebind.core.models import RebindError
from rebind.windows import word_com


def test_pdf_to_docx_fast_produces_valid_docx(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    src = make_pdf("memo.pdf", pages=1, text_prefix="Hello Rebind")
    outputs, warnings = docx_ops.pdf_to_docx(src, tmp_path, engine="fast")
    assert warnings == []
    assert len(outputs) == 1
    assert outputs[0].name == "memo.docx"

    with zipfile.ZipFile(outputs[0]) as zf:
        xml = zf.read("word/document.xml").decode("utf-8")
        assert "Hello Rebind" in xml


def test_pdf_to_docx_encrypted_raises(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    locked = make_pdf("locked.pdf", pages=1, encrypted=True)
    with pytest.raises(RebindError) as exc:
        docx_ops.pdf_to_docx(locked, tmp_path, engine="fast")
    assert exc.value.code == "PDF_ENCRYPTED"


def test_pdf_to_docx_word_unavailable_and_auto_fallback(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    src = make_pdf("fallback.pdf", pages=1, text_prefix="Auto Engine")
    monkeypatch.setattr(docx_ops.word_com, "is_word_available", lambda: False)

    with pytest.raises(RebindError) as exc:
        docx_ops.pdf_to_docx(src, tmp_path, engine="word")
    assert exc.value.code == "ENGINE_UNAVAILABLE"

    outputs, warnings = docx_ops.pdf_to_docx(src, tmp_path, engine="auto")
    assert outputs[0].exists()
    assert any("pdf2docx" in w.lower() for w in warnings)


def test_pdf_to_docx_auto_falls_back_when_word_raises_at_runtime(
    tmp_path: Path,
    make_pdf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    src = make_pdf("runtime_fb.pdf", pages=1, text_prefix="Runtime Fallback")
    monkeypatch.setattr(docx_ops.word_com, "is_word_available", lambda: True)

    def _boom(s: Path, d: Path) -> None:
        raise RebindError("WORD_COM_ERROR", "Unactivated Word")

    monkeypatch.setattr(docx_ops.word_com, "pdf_to_docx_word", _boom)

    outputs, warnings = docx_ops.pdf_to_docx(src, tmp_path, engine="auto")
    assert outputs[0].exists()
    assert any("pdf2docx" in w.lower() for w in warnings)


def test_docx_to_pdf_reuses_single_word_session_for_batch(
    tmp_path: Path,
    make_docx: Callable[..., Path],
    make_pdf: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    d1 = make_docx("one.docx", text="One")
    d2 = make_docx("two.docx", text="Two")
    sample_pdf = make_pdf("tpl.pdf", pages=1)
    sessions = 0

    class FakeDoc:
        def ExportAsFixedFormat(self, dst_abs: str, fmt: int) -> None:
            Path(dst_abs).write_bytes(sample_pdf.read_bytes())

        def Close(self, save_changes: int = 0) -> None:
            pass

    class FakeDocuments:
        def Open(self, *args: Any, **kwargs: Any) -> FakeDoc:
            return FakeDoc()

    class FakeWord:
        Visible = True
        DisplayAlerts = 1

        def __init__(self) -> None:
            self.Documents = FakeDocuments()

        def Quit(self, save_changes: int = 0) -> None:
            pass

    def _dispatch(prog_id: str) -> FakeWord:
        nonlocal sessions
        sessions += 1
        return FakeWord()

    monkeypatch.setattr(docx_ops.word_com, "is_word_available", lambda: True)
    monkeypatch.setattr(
        word_com,
        "_load_com_modules",
        lambda: (
            type(
                "FakePyCom",
                (),
                {
                    "CoInitialize": staticmethod(lambda: None),
                    "CoUninitialize": staticmethod(lambda: None),
                },
            ),
            type("FakeClient", (), {"DispatchEx": staticmethod(_dispatch)}),
        ),
    )

    outputs, warnings = docx_ops.docx_to_pdf([d1, d2], tmp_path)
    assert len(outputs) == 2 and warnings == []
    assert sessions == 1


def test_word_com_drops_app_reference_before_co_uninitialize(
    tmp_path: Path,
    make_docx: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class FakeDoc:
        def ExportAsFixedFormat(self, dst_abs: str, fmt: int) -> None:
            Path(dst_abs).write_bytes(b"%PDF-1.4")

        def Close(self, save_changes: int = 0) -> None:
            events.append("doc.Close")

    class FakeDocuments:
        def Open(self, *args: Any, **kwargs: Any) -> FakeDoc:
            return FakeDoc()

    class FakeWord:
        Visible = True
        DisplayAlerts = 1

        def __init__(self) -> None:
            self.Documents = FakeDocuments()

        def Quit(self, save_changes: int = 0) -> None:
            events.append("app.Quit")

        def __del__(self) -> None:
            events.append("app.__del__")

    monkeypatch.setattr(
        word_com,
        "_load_com_modules",
        lambda: (
            type(
                "FakePyCom",
                (),
                {
                    "CoInitialize": staticmethod(lambda: events.append("CoInit")),
                    "CoUninitialize": staticmethod(lambda: events.append("CoUninit")),
                },
            ),
            type("FakeClient", (), {"DispatchEx": staticmethod(lambda _p: FakeWord())}),
        ),
    )

    word_com.docx_to_pdf_word(make_docx("ref.docx"), tmp_path / "ref.pdf")
    assert events.index("app.__del__") < events.index("CoUninit")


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
        raise RebindError("WORD_COM_ERROR", "Simulated Word COM failure.")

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
    with pytest.raises(RebindError) as exc:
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
    with pytest.raises(RebindError) as exc:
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
