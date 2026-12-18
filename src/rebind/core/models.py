from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

ProgressCallback = Callable[[float, str], None]


class Operation(StrEnum):
    PDF_TO_DOCX = "pdf2docx"
    DOCX_TO_PDF = "docx2pdf"
    MERGE_PDF = "merge"
    SPLIT_PDF = "split"
    COMPRESS_PDF = "compress"
    ROTATE_PDF = "rotate"
    IMAGES_TO_PDF = "img2pdf"
    PDF_TO_IMAGES = "pdf2img"


@dataclass(slots=True)
class JobRequest:
    operation: Operation
    inputs: list[Path]
    output_dir: Path | None = None
    output_path: Path | None = None
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class JobResult:
    operation: Operation
    outputs: list[Path]
    input_bytes: int
    output_bytes: int
    duration_ms: int
    warnings: list[str] = field(default_factory=list)


class RebindError(Exception):
    def __init__(self, code: str, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
