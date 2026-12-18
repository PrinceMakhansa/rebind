from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

from rebind.core.image_ops import images_to_pdf, pdf_to_images
from rebind.core.models import RebindError


def test_images_to_pdf_fit_handles_rgba_webp_grayscale_and_exif(
    tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    webp = make_image("alpha.webp", size=(160, 100), mode="RGBA", color=(20, 100, 200, 128))
    gray = make_image("mono.png", size=(120, 120), mode="L", color=180)
    rotated = make_image(
        "phone.jpg",
        size=(200, 100),
        mode="RGB",
        color=(180, 60, 40),
        exif_orientation=6,  # 90 deg CW -> becomes 100x200 portrait
    )

    outputs, warnings = images_to_pdf([webp, gray, rotated], tmp_path, page_size="fit")
    assert warnings == []
    assert len(outputs) == 1
    assert outputs[0].name == "alpha_merged.pdf"

    with pymupdf.open(outputs[0]) as doc:
        assert len(doc) == 3
        # Page 3 must be portrait after EXIF transpose
        rect = doc[2].rect
        assert rect.height > rect.width


def test_images_to_pdf_single_image_naming_and_a4_orientation(
    tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    wide = make_image("banner.png", size=(400, 150), mode="RGB", color=(40, 80, 120))
    outputs, _ = images_to_pdf([wide], tmp_path, page_size="a4")
    assert outputs[0].name == "banner.pdf"

    with pymupdf.open(outputs[0]) as doc:
        rect = doc[0].rect
        assert abs(rect.width - 842) < 1.5
        assert abs(rect.height - 595) < 1.5


def test_pdf_to_images_single_page_outputs_direct_file(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    src = make_pdf("one.pdf", pages=1)
    outputs, _ = pdf_to_images(src, tmp_path, fmt="png", dpi=150)
    assert len(outputs) == 1
    assert outputs[0] == tmp_path / "one.png"
    with Image.open(outputs[0]) as img:
        assert img.width > 0 and img.height > 0


def test_pdf_to_images_multipage_outputs_folder_and_respects_range(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    src = make_pdf("deck.pdf", pages=4)
    outputs, _ = pdf_to_images(src, tmp_path, fmt="jpg", dpi=150, pages="1-2")
    assert len(outputs) == 2
    assert [p.name for p in outputs] == ["page_001.jpg", "page_002.jpg"]
    assert outputs[0].parent.name == "deck_images"


def test_pdf_to_images_encrypted_raises(
    tmp_path: Path, make_pdf: Callable[..., Path]
) -> None:
    locked = make_pdf("locked.pdf", pages=2, encrypted=True)
    with pytest.raises(RebindError) as exc:
        pdf_to_images(locked, tmp_path)
    assert exc.value.code == "PDF_ENCRYPTED"


def test_images_to_pdf_explicit_output_path_does_not_overwrite(
    tmp_path: Path, make_image: Callable[..., Path]
) -> None:
    img = make_image("shot.png")
    existing = tmp_path / "album.pdf"
    existing.write_bytes(b"keep-me")

    outputs, _ = images_to_pdf([img], tmp_path, output_path=existing)
    assert outputs[0].name == "album (2).pdf"
    assert existing.read_bytes() == b"keep-me"


def test_images_to_pdf_trns_transparency_flattens_to_white(tmp_path: Path) -> None:
    # RGB PNG with tRNS chunk (color (0,0,0) marked transparent) must composite to white, not black
    src = tmp_path / "trns.png"
    img = Image.new("RGB", (40, 40), (0, 0, 0))
    img.save(src, transparency=(0, 0, 0))

    outputs, _ = images_to_pdf([src], tmp_path, page_size="fit")
    with pymupdf.open(outputs[0]) as doc:
        pix = doc[0].get_pixmap(dpi=72, alpha=False)
        sample = pix.pixel(pix.width // 2, pix.height // 2)
        assert sample[0] > 240 and sample[1] > 240 and sample[2] > 240


def test_images_to_pdf_wraps_decompression_bomb_as_rebind_error(
    tmp_path: Path,
    make_image: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    img = make_image("pic.png")

    def _bomb(*args: object, **kwargs: object) -> object:
        raise Image.DecompressionBombError("too huge")

    monkeypatch.setattr(Image, "open", _bomb)
    with pytest.raises(RebindError) as exc:
        images_to_pdf([img], tmp_path)
    assert exc.value.code == "INVALID_INPUT"
