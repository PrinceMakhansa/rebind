from __future__ import annotations

import base64
import subprocess
from pathlib import Path
from typing import Any

import pytest

from ream.windows import notify, registry


def test_build_menu_spec_covers_all_extensions_with_cascading_hkcu() -> None:
    pyw = Path(r"D:\coding\projects\ream\.venv\Scripts\pythonw.exe")
    spec = registry.build_menu_spec(pyw)

    for ext in registry.MENU_EXTENSIONS:
        root = rf"Software\Classes\SystemFileAssociations\{ext}\shell\Ream"
        assert root in spec
        assert spec[root]["MUIVerb"] == "Ream"
        assert spec[root]["SubCommands"] == ""

    pdf_root = r"Software\Classes\SystemFileAssociations\.pdf\shell\Ream\shell"
    pdf_cmd_keys = [k for k in spec if k.startswith(pdf_root) and k.endswith(r"\command")]
    assert len(pdf_cmd_keys) == 5

    docx_root = r"Software\Classes\SystemFileAssociations\.docx\shell\Ream\shell"
    docx_cmd_keys = [k for k in spec if k.startswith(docx_root) and k.endswith(r"\command")]
    assert len(docx_cmd_keys) == 2

    png_root = r"Software\Classes\SystemFileAssociations\.png\shell\Ream\shell"
    png_cmd_keys = [k for k in spec if k.startswith(png_root) and k.endswith(r"\command")]
    assert len(png_cmd_keys) == 2


def test_build_menu_spec_quotes_paths_with_spaces() -> None:
    pyw = Path(r"C:\Program Files\Ream Env\pythonw.exe")
    spec = registry.build_menu_spec(pyw)

    cmd_key = (
        r"Software\Classes\SystemFileAssociations\.pdf\shell\Ream\shell\01_pdf2docx\command"
    )
    cmd = spec[cmd_key][""]
    assert cmd == r'"C:\Program Files\Ream Env\pythonw.exe" -m ream context pdf2docx "%1"'

    open_key = r"Software\Classes\SystemFileAssociations\.pdf\shell\Ream\shell\05_open\command"
    assert spec[open_key][""] == r'"C:\Program Files\Ream Env\pythonw.exe" -m ream open "%1"'


def test_notify_escapes_xml_and_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def _fake_popen(args: list[str], **kwargs: Any) -> object:
        captured["args"] = args
        captured["kwargs"] = kwargs
        return object()

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)
    notify.send_toast("Ream <Done>", "Q4 & Q3 -> OK")

    assert "args" in captured
    encoded = captured["args"][-1]
    script = base64.b64decode(encoded).decode("utf-16-le")
    assert "Ream &lt;Done&gt;" in script
    assert "Q4 &amp; Q3 -&gt; OK" in script
    expected_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    assert captured["kwargs"].get("creationflags") == expected_flags

    # Errors inside Popen must be swallowed
    def _boom(*args: Any, **kwargs: Any) -> None:
        raise OSError("powershell missing")

    monkeypatch.setattr(subprocess, "Popen", _boom)
    notify.send_toast("Ream", "Should not raise")
