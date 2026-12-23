from __future__ import annotations

import base64
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

_APP_ID = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe"
_TOAST_ICON = Path(__file__).resolve().parent.parent / "ui" / "assets" / "rebind.png"


def send_toast(title: str, body: str) -> None:
    """Fire a non-blocking, best-effort Windows toast notification with zero console flash."""
    if sys.platform != "win32":
        return

    safe_title = escape(title).replace("'", "''")
    safe_body = escape(body).replace("'", "''")
    icon_tag = ""
    if _TOAST_ICON.is_file():
        safe_uri = escape(_TOAST_ICON.resolve().as_uri()).replace("'", "''")
        icon_tag = f'<image placement="appLogoOverride" hint-crop="none" src="{safe_uri}"/>'

    ps_script = (
        "[Windows.UI.Notifications.ToastNotificationManager, "
        "Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null; "
        "[Windows.Data.Xml.Dom.XmlDocument, "
        "Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null; "
        f"$xml = '<toast><visual><binding template=\"ToastGeneric\">"
        f"{icon_tag}<text>{safe_title}</text><text>{safe_body}</text>"
        "</binding></visual></toast>'; "
        "$doc = New-Object Windows.Data.Xml.Dom.XmlDocument; "
        "$doc.LoadXml($xml); "
        "$toast = New-Object Windows.UI.Notifications.ToastNotification $doc; "
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{_APP_ID}')"
        ".Show($toast)"
    )

    encoded = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-EncodedCommand",
                encoded,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
    except OSError:
        return
