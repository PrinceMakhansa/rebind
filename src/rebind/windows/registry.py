from __future__ import annotations

import sys
from pathlib import Path

from rebind.core.models import RebindError

MENU_EXTENSIONS: tuple[str, ...] = (
    ".pdf",
    ".docx",
    ".doc",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
)

# (verb_id, label, args_after_module)
_PDF_ACTIONS: tuple[tuple[str, str, str], ...] = (
    ("01_pdf2docx", "Convert to Word (.docx)", "context pdf2docx"),
    ("02_compress", "Compress PDF", "context compress"),
    ("03_pdf2img", "Export Pages as PNG", "context pdf2img"),
    ("04_rotate90", "Rotate 90° Clockwise", "context rotate90"),
    ("05_open", "Open in Rebind...", "open"),
)

_DOCX_ACTIONS: tuple[tuple[str, str, str], ...] = (
    ("01_docx2pdf", "Convert to PDF", "context docx2pdf"),
    ("02_open", "Open in Rebind...", "open"),
)

_IMAGE_ACTIONS: tuple[tuple[str, str, str], ...] = (
    ("01_img2pdf", "Convert to PDF", "context img2pdf"),
    ("02_open", "Open in Rebind...", "open"),
)


def _actions_for_ext(ext: str) -> tuple[tuple[str, str, str], ...]:
    if ext == ".pdf":
        return _PDF_ACTIONS
    if ext in (".docx", ".doc"):
        return _DOCX_ACTIONS
    return _IMAGE_ACTIONS


def resolve_pythonw(override: Path | None = None) -> Path:
    if override is not None:
        return override
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return pyw if pyw.is_file() else exe


def resolve_icon(override: Path | None = None) -> Path | None:
    if override is not None:
        return override
    candidate = Path(__file__).resolve().parent.parent / "ui" / "assets" / "rebind.ico"
    return candidate if candidate.is_file() else None


def build_menu_spec(
    pythonw_exe: Path,
    icon_path: Path | None = None,
) -> dict[str, dict[str, str]]:
    """Build pure HKCU registry key/value mapping for Explorer cascading submenus."""
    spec: dict[str, dict[str, str]] = {}
    exe_str = str(pythonw_exe)

    for ext in MENU_EXTENSIONS:
        root = rf"Software\Classes\SystemFileAssociations\{ext}\shell\Rebind"
        root_vals: dict[str, str] = {
            "MUIVerb": "Rebind",
            "SubCommands": "",
        }
        if icon_path is not None:
            root_vals["Icon"] = str(icon_path)
        spec[root] = root_vals
        for verb_id, label, sub_args in _actions_for_ext(ext):
            verb_key = rf"{root}\shell\{verb_id}"
            spec[verb_key] = {"MUIVerb": label}
            spec[rf"{verb_key}\command"] = {
                "": f'"{exe_str}" -m rebind {sub_args} "%1"',
            }
    return spec


def _delete_tree(winreg_mod: object, root_hive: int, subkey: str) -> None:
    import winreg

    try:
        with winreg.OpenKey(root_hive, subkey, 0, winreg.KEY_ALL_ACCESS) as key:
            children: list[str] = []
            idx = 0
            while True:
                try:
                    children.append(winreg.EnumKey(key, idx))
                    idx += 1
                except OSError:
                    break
            for child in children:
                _delete_tree(winreg_mod, root_hive, rf"{subkey}\{child}")
        winreg.DeleteKey(root_hive, subkey)
    except FileNotFoundError:
        return


def install_context_menu(
    pythonw_exe: Path | None = None,
    icon_path: Path | None = None,
) -> list[str]:
    """Register per-user HKCU Explorer context menus (no Admin/UAC required)."""
    if sys.platform != "win32":
        raise RebindError("UNSUPPORTED_OS", "Explorer context menu is only available on Windows.")
    import winreg

    spec = build_menu_spec(resolve_pythonw(pythonw_exe), icon_path=resolve_icon(icon_path))
    written: list[str] = []
    for key_path, values in spec.items():
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE
        ) as key:
            for name, data in values.items():
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, data)
        written.append(key_path)
    return written


def uninstall_context_menu() -> list[str]:
    """Remove all Rebind HKCU Explorer context menu entries cleanly."""
    if sys.platform != "win32":
        raise RebindError("UNSUPPORTED_OS", "Explorer context menu is only available on Windows.")
    import winreg

    removed: list[str] = []
    for ext in MENU_EXTENSIONS:
        root = rf"Software\Classes\SystemFileAssociations\{ext}\shell\Rebind"
        _delete_tree(winreg, winreg.HKEY_CURRENT_USER, root)
        removed.append(root)
    return removed


def is_menu_installed() -> bool:
    """Return True if Rebind's HKCU context menu is currently registered."""
    if sys.platform != "win32":
        return False
    import winreg

    probe = r"Software\Classes\SystemFileAssociations\.pdf\shell\Rebind"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, probe):
            return True
    except OSError:
        return False
