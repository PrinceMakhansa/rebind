from __future__ import annotations

import io
import zipfile
from collections.abc import Callable
from pathlib import Path
from xml.sax.saxutils import escape

import pymupdf
import pytest
from PIL import Image


@pytest.fixture
def make_pdf(tmp_path: Path) -> Callable[..., Path]:
    def _factory(
        name: str = "sample.pdf",
        pages: int = 3,
        encrypted: bool = False,
        with_large_image: bool = False,
        text_prefix: str = "Rebind Page",
    ) -> Path:
        path = tmp_path / name
        doc = pymupdf.open()
        for i in range(1, pages + 1):
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 72), f"{text_prefix} {i}", fontsize=14)
            if with_large_image:
                img = Image.new("RGB", (2400, 1800))
                pixels = img.load()
                for y in range(0, 1800, 4):
                    r = (y * 255) // 1800
                    for x in range(0, 2400, 4):
                        g = (x * 255) // 2400
                        b = ((x + y) * 127) // 2100
                        for dy in range(4):
                            for dx in range(4):
                                pixels[x + dx, y + dy] = (r, g, b)
                buf = io.BytesIO()
                img.save(buf, format="BMP")
                page.insert_image(pymupdf.Rect(72, 120, 520, 460), stream=buf.getvalue())
        if encrypted:
            doc.save(
                str(path),
                encryption=pymupdf.PDF_ENCRYPT_AES_256,
                user_pw="secret",
                owner_pw="owner",
            )
        else:
            doc.save(str(path))
        doc.close()
        return path

    return _factory


@pytest.fixture
def make_image(tmp_path: Path) -> Callable[..., Path]:
    def _factory(
        name: str = "sample.png",
        size: tuple[int, int] = (200, 120),
        mode: str = "RGB",
        color: tuple[int, ...] | int = (60, 120, 180),
        exif_orientation: int | None = None,
    ) -> Path:
        path = tmp_path / name
        img = Image.new(mode, size, color)
        save_kwargs: dict[str, object] = {}
        if exif_orientation is not None:
            exif = img.getexif()
            exif[274] = exif_orientation
            save_kwargs["exif"] = exif.tobytes()
        img.save(path, **save_kwargs)
        return path

    return _factory


@pytest.fixture
def make_docx(tmp_path: Path) -> Callable[..., Path]:
    def _factory(name: str = "sample.docx", text: str = "Hello from Rebind") -> Path:
        path = tmp_path / name
        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>"
        )
        rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/'
            'officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/>'
            "</Relationships>"
        )
        doc_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>"
            f"{escape(text)}"
            "</w:t></w:r></w:p></w:body></w:document>"
        )
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types)
            zf.writestr("_rels/.rels", rels)
            zf.writestr("word/document.xml", doc_xml)
        return path

    return _factory
