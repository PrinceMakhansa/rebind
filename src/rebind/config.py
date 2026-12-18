from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

PdfToDocxEngine = Literal["fast", "word"]
OutputMode = Literal["same_as_source", "custom"]

_VALID_ENGINES: set[str] = {"fast", "word"}
_VALID_OUTPUT_MODES: set[str] = {"same_as_source", "custom"}


@dataclass(slots=True)
class RebindConfig:
    pdf_to_docx_engine: PdfToDocxEngine = "fast"
    output_mode: OutputMode = "same_as_source"
    custom_output_dir: str | None = None


def default_config_path() -> Path:
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "rebind" / "config.json"


def load_config(path: Path | None = None) -> RebindConfig:
    target = path or default_config_path()
    if not target.exists():
        return RebindConfig()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return RebindConfig()
    if not isinstance(raw, dict):
        return RebindConfig()

    engine = raw.get("pdf_to_docx_engine", "fast")
    if engine not in _VALID_ENGINES:
        engine = "fast"

    output_mode = raw.get("output_mode", "same_as_source")
    if output_mode not in _VALID_OUTPUT_MODES:
        output_mode = "same_as_source"

    custom_dir = raw.get("custom_output_dir")
    if custom_dir is not None and not isinstance(custom_dir, str):
        custom_dir = None

    return RebindConfig(
        pdf_to_docx_engine=engine,
        output_mode=output_mode,
        custom_output_dir=custom_dir,
    )


def save_config(cfg: RebindConfig, path: Path | None = None) -> Path:
    target = path or default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(asdict(cfg), indent=2) + "\n", encoding="utf-8")
    return target
