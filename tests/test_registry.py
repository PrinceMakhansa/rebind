from __future__ import annotations

import base64
import subprocess
from pathlib import Path
from typing import Any

import pytest

from rebind.windows import notify, registry


def test_build_menu_spec_covers_all_extensions_with_cascading_hkcu() -> None:
    pyw = Path(r"D:\coding\projects\rebind\.venv\Scripts\pythonw.exe")
    icon = Path(r"D:\coding\projects\rebind\src\rebind\ui\assets\rebind.ico")
    spec = registry.build_menu_spec(pyw, icon_path=icon)

    for ext in registry.MENU_EXTENSIONS:
        root = rf"Software\Classes\SystemFileAssociations\{ext}\shell\Rebind"
        assert root in spec
        assert spec[root]["MUIVerb"] == "Rebind"
        assert spec[root]["SubCommands"] == ""
        assert spec[root]["Icon"] == str(icon)

    pdf_root = r"Software\Classes\SystemFileAssociations\.pdf\shell\Rebind\shell"
    pdf_cmd_keys = [k for k in spec if k.startswith(pdf_root) and k.endswith(r"\command")]
    assert len(pdf_cmd_keys) == 5

    docx_root = r"Software\Classes\SystemFileAssociations\.docx\shell\Rebind\shell"
    docx_cmd_keys = [k for k in spec if k.startswith(docx_root) and k.endswith(r"\command")]
    assert len(docx_cmd_keys) == 2

    png_root = r"Software\Classes\SystemFileAssociations\.png\shell\Rebind\shell"
    png_cmd_keys = [k for k in spec if k.startswith(png_root) and k.endswith(r"\command")]
    assert len(png_cmd_keys) == 2


def test_build_menu_spec_quotes_paths_with_spaces() -> None:
    pyw = Path(r"C:\Program Files\Rebind Env\pythonw.exe")
    spec = registry.build_menu_spec(pyw)

    cmd_key = (
        r"Software\Classes\SystemFileAssociations\.pdf\shell\Rebind\shell\01_pdf2docx\command"
    )
    cmd = spec[cmd_key][""]
    assert cmd == r'"C:\Program Files\Rebind Env\pythonw.exe" -m rebind context pdf2docx "%1"'

    open_key = r"Software\Classes\SystemFileAssociations\.pdf\shell\Rebind\shell\05_open\command"
    assert spec[open_key][""] == r'"C:\Program Files\Rebind Env\pythonw.exe" -m rebind open "%1"'


def test_notify_escapes_xml_and_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def _fake_popen(args: list[str], **kwargs: Any) -> object:
        captured["args"] = args
        captured["kwargs"] = kwargs
        return object()

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)
    notify.send_toast("Rebind <Done>", "Q4 & Q3 -> OK")

    assert "args" in captured
    encoded = captured["args"][-1]
    script = base64.b64decode(encoded).decode("utf-16-le")
    assert "Rebind &lt;Done&gt;" in script
    assert "Q4 &amp; Q3 -&gt; OK" in script
    assert 'placement="appLogoOverride"' in script
    assert "rebind.png" in script
    expected_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    assert captured["kwargs"].get("creationflags") == expected_flags

    # Errors inside Popen must be swallowed
    def _boom(*args: Any, **kwargs: Any) -> None:
        raise OSError("powershell missing")

    monkeypatch.setattr(subprocess, "Popen", _boom)
    notify.send_toast("Rebind", "Should not raise")
