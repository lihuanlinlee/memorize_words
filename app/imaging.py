from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Final

from PIL import Image, ImageOps, UnidentifiedImageError

from app import config
from app.errors import ImageTooLargeError, InvalidImageError, UnsupportedImageError

ALLOWED_FORMATS: Final[dict[str, str]] = {
    "PNG": "PNG",
    "JPEG": "JPG",
    "BMP": "BMP",
    "WEBP": "WEBP",
    "TIFF": "TIFF",
}


@dataclass(slots=True)
class PreparedImage:
    """A decoded, orientation-corrected image ready for OCR."""

    image: Image.Image
    source_format: str
    original_width: int
    original_height: int


def _composite_on_white(img: Image.Image) -> Image.Image:
    rgba = img.convert("RGBA")
    background = Image.new("RGB", rgba.size, (255, 255, 255))
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background


def prepare_image(data: bytes) -> PreparedImage:
    """Validate image bytes and normalize them without changing text content.

    - Rejects empty, oversized, corrupt and unsupported images.
    - Applies EXIF orientation only; no rotation/deskew/cropping is performed.
    - Flattens transparent pixels onto white and converts to L or RGB.
    """

    if not data:
        raise InvalidImageError("图片内容为空，请重新选择图片。")

    if len(data) > config.MAX_UPLOAD_BYTES:
        raise ImageTooLargeError(
            f"图片大小超过 {config.MAX_UPLOAD_MB} MB 限制，请压缩或裁剪后重试。"
        )

    # Pillow emits a warning above this value and raises above twice this value.
    # We enforce our own, lower pixel limit before decoding pixels.
    Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS

    try:
        with Image.open(BytesIO(data)) as opened:
            raw_format = (opened.format or "").upper()
            if not raw_format:
                raise InvalidImageError()

            if raw_format not in ALLOWED_FORMATS:
                raise UnsupportedImageError()

            width, height = opened.size
            if width <= 0 or height <= 0:
                raise InvalidImageError()

            if width * height > config.MAX_IMAGE_PIXELS:
                max_mp = config.MAX_IMAGE_PIXELS / 1_000_000
                raise ImageTooLargeError(
                    f"图片像素过大（{width} × {height}），请压缩到 {max_mp:.0f} MP 以内后重试。"
                )

            # Load pixels now so truncated or malformed files fail inside this block.
            opened.load()
            transposed = ImageOps.exif_transpose(opened)

            if transposed.mode == "L":
                normalized = transposed.copy()
            elif transposed.mode in ("RGBA", "LA") or (
                transposed.mode == "P" and "transparency" in transposed.info
            ):
                normalized = _composite_on_white(transposed)
            else:
                normalized = transposed.convert("RGB")

            return PreparedImage(
                image=normalized,
                source_format=ALLOWED_FORMATS[raw_format],
                original_width=normalized.width,
                original_height=normalized.height,
            )
    except (UnsupportedImageError, ImageTooLargeError, InvalidImageError):
        raise
    except Image.DecompressionBombError as exc:
        raise ImageTooLargeError("图片像素过大，请压缩或裁剪后重试。") from exc
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise InvalidImageError() from exc
