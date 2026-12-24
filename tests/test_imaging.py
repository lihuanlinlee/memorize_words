from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from app import config
from app.errors import ImageTooLargeError, InvalidImageError, UnsupportedImageError
from app.imaging import prepare_image


def image_bytes(image: Image.Image, fmt: str, **save_kwargs: object) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format=fmt, **save_kwargs)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("fmt", "expected"),
    [
        ("PNG", "PNG"),
        ("JPEG", "JPG"),
        ("BMP", "BMP"),
        ("WEBP", "WEBP"),
        ("TIFF", "TIFF"),
    ],
)
def test_accepted_formats(fmt: str, expected: str) -> None:
    data = image_bytes(Image.new("RGB", (64, 32), "white"), fmt)
    prepared = prepare_image(data)
    assert prepared.source_format == expected
    assert prepared.image.size == (64, 32)
    assert prepared.original_width == 64
    assert prepared.original_height == 32


def test_transparent_pixels_are_flattened_onto_white() -> None:
    image = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
    image.putpixel((5, 5), (255, 0, 0, 255))
    prepared = prepare_image(image_bytes(image, "PNG"))
    assert prepared.image.mode == "RGB"
    assert prepared.image.getpixel((0, 0)) == (255, 255, 255)
    assert prepared.image.getpixel((5, 5)) == (255, 0, 0)


def test_grayscale_image_kept_as_l() -> None:
    prepared = prepare_image(image_bytes(Image.new("L", (12, 12), 255), "PNG"))
    assert prepared.image.mode == "L"


def test_exif_orientation_is_applied() -> None:
    image = Image.new("RGB", (40, 20), "white")
    exif = Image.Exif()
    exif[274] = 6  # orientation: rotate 90 degrees
    prepared = prepare_image(image_bytes(image, "JPEG", exif=exif))
    assert prepared.image.size == (20, 40)
    assert prepared.original_width == 20
    assert prepared.original_height == 40


def test_empty_payload_is_rejected() -> None:
    with pytest.raises(InvalidImageError) as excinfo:
        prepare_image(b"")
    assert excinfo.value.status_code == 400
    assert excinfo.value.code == "invalid_image"


def test_garbage_payload_is_rejected() -> None:
    with pytest.raises(InvalidImageError):
        prepare_image(b"this is definitely not an image")


def test_truncated_png_is_rejected() -> None:
    data = image_bytes(Image.new("RGB", (64, 64), "white"), "PNG")
    with pytest.raises(InvalidImageError):
        prepare_image(data[:24])


def test_gif_is_rejected_as_unsupported() -> None:
    data = image_bytes(Image.new("P", (32, 32)), "GIF")
    with pytest.raises(UnsupportedImageError) as excinfo:
        prepare_image(data)
    assert excinfo.value.status_code == 415
    assert excinfo.value.code == "unsupported_image"


def test_pixel_limit_is_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_IMAGE_PIXELS", 10_000)
    data = image_bytes(Image.new("RGB", (200, 100), "white"), "PNG")
    with pytest.warns(Image.DecompressionBombWarning):
        with pytest.raises(ImageTooLargeError) as excinfo:
            prepare_image(data)
    assert excinfo.value.status_code == 413
    assert excinfo.value.code == "image_too_large"
