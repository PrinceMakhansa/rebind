from __future__ import annotations

import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


def unique_path(directory: Path, stem: str, suffix: str) -> Path:
    """Return a non-clobbering file path inside directory."""
    candidate = directory / f"{stem}{suffix}"
    if not candidate.exists():
        return candidate
    counter = 2
    while True:
        candidate = directory / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def unique_dir(directory: Path, name: str) -> Path:
    """Return a non-clobbering directory path inside directory."""
    candidate = directory / name
    if not candidate.exists():
        return candidate
    counter = 2
    while True:
        candidate = directory / f"{name} ({counter})"
        if not candidate.exists():
            return candidate
        counter += 1


def sanitize_range_tag(spec: str) -> str:
    """Convert a page range string into a compact, filename-safe tag."""
    tokens = [tok.strip() for tok in spec.split(",") if tok.strip()]
    joined = "_".join(tokens)
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", joined).strip("_")
    return cleaned[:32] or "pages"


@contextmanager
def atomic_output(target: Path) -> Iterator[Path]:
    """Yield a sibling temp path and atomically swap it into target on success."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{uuid4().hex[:8]}.tmp")
    try:
        yield tmp_path
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
