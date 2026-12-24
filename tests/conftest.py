from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

# Never launch a browser from the FastAPI lifespan during tests.
os.environ["OCR_OPEN_BROWSER"] = "0"

_FONT_DIRS = [
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/truetype/dejavu"),
    Path("/usr/share/fonts/truetype/liberation"),
    Path("/Library/Fonts"),
]
_PREFERRED_FONTS = (
    "arial.ttf",
    "calibri.ttf",
    "segoeui.ttf",
    "DejaVuSans.ttf",
    "LiberationSans-Regular.ttf",
)
_PREFERRED_CJK_FONTS = (
    "msyh.ttc",
    "msyhbd.ttc",
    "simhei.ttf",
    "simsun.ttc",
    "simkai.ttf",
    "NotoSansCJK-Regular.ttc",
    "NotoSansCJKsc-Regular.otf",
    "wqy-zenhei.ttc",
)


def find_font() -> Path | None:
    for directory in _FONT_DIRS:
        if not directory.is_dir():
            continue
        for name in _PREFERRED_FONTS:
            candidate = directory / name
            if candidate.is_file():
                return candidate
    return None


def find_cjk_font() -> Path | None:
    for directory in _FONT_DIRS:
        if not directory.is_dir():
            continue
        for name in _PREFERRED_CJK_FONTS:
            candidate = directory / name
            if candidate.is_file():
                return candidate
    return None


def render_lines(
    lines: list[str],
    font_path: Path,
    *,
    size: int = 48,
    margin: int = 60,
    line_step_factor: float = 2.1,
) -> bytes:
    """Render black text on white and return PNG bytes (300 dpi)."""

    font = ImageFont.truetype(str(font_path), size)
    max_width = max((int(font.getlength(line)) for line in lines), default=size)
    line_step = int(size * line_step_factor)
    width = max_width + margin * 2 + 40
    height = margin * 2 + line_step * max(0, len(lines) - 1) + size * 2
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines):
        draw.text((margin, margin + index * line_step), line, fill="black", font=font)
    buffer = BytesIO()
    image.save(buffer, format="PNG", dpi=(300, 300))
    return buffer.getvalue()


@pytest.fixture(scope="session")
def font_path() -> Path:
    path = find_font()
    if path is None:
        pytest.skip("No TrueType font available for OCR test images")
    return path


@pytest.fixture(scope="session")
def cjk_font_path() -> Path:
    path = find_cjk_font()
    if path is None:
        pytest.skip("No CJK font available for Chinese filtering OCR tests")
    return path


@pytest.fixture(scope="session")
def sample_lines() -> list[str]:
    return ["Hello  world", "The quick brown fox jumps over the lazy dog."]


@pytest.fixture(scope="session")
def sample_text(sample_lines: list[str]) -> str:
    # The final period is preserved, digits/punctuation are not filtered.
    return "Hello  world\nThe quick brown fox jumps over the lazy dog."


@pytest.fixture(scope="session")
def sample_png(font_path: Path, sample_lines: list[str]) -> bytes:
    return render_lines(sample_lines, font_path)


@pytest.fixture(scope="session")
def paragraph_lines() -> list[str]:
    return [
        "Alpha beta gamma.",
        "Delta epsilon zeta.",
        "Eta theta iota.",
        "Kappa lambda mu.",
    ]


@pytest.fixture(scope="session")
def paragraph_png(font_path: Path, paragraph_lines: list[str]) -> bytes:
    font = ImageFont.truetype(str(font_path), 36)
    margin = 60
    normal_step = 72
    top_gap = int(normal_step * 1.85)  # wide gap -> one blank line
    ys = [
        margin,
        margin + normal_step,
        margin + normal_step + top_gap,
        margin + normal_step * 2 + top_gap,
    ]
    max_width = max(int(font.getlength(line)) for line in paragraph_lines)
    width = max_width + margin * 2 + 40
    height = ys[-1] + 36 * 2 + margin
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    for y, line in zip(ys, paragraph_lines):
        draw.text((margin, y), line, fill="black", font=font)
    buffer = BytesIO()
    image.save(buffer, format="PNG", dpi=(300, 300))
    return buffer.getvalue()


@pytest.fixture(scope="session")
def paragraph_text(paragraph_lines: list[str]) -> str:
    # Punctuation in the rendered image is preserved in the OCR output.
    first, second, third, fourth = paragraph_lines
    return f"{first}\n{second}\n\n{third}\n{fourth}"


@pytest.fixture(scope="session")
def blank_png() -> bytes:
    image = Image.new("RGB", (640, 320), "white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture(scope="session")
def mixed_lines() -> list[str]:
    return [
        "你好 Hello 世界 World",
        "Hello,  world!  你好 123",
        "Hello, world! 123 (test) don't stop, well-known. 2024-12-24",
        "中文测试：今天天气很好！",
    ]


@pytest.fixture(scope="session")
def mixed_text() -> str:
    # Chinese (and its punctuation) is filtered; digits, apostrophes, hyphens
    # and English punctuation stay verbatim.
    return (
        "Hello World\n"
        "Hello,  world! 123\n"
        "Hello, world! 123 (test) don't stop, well-known. 2024-12-24"
    )


@pytest.fixture(scope="session")
def mixed_png(cjk_font_path: Path, mixed_lines: list[str]) -> bytes:
    return render_lines(mixed_lines, cjk_font_path, size=44)


@pytest.fixture(scope="session")
def chinese_only_lines() -> list[str]:
    return ["中文测试：今天天气很好！", "英语单词记忆方法"]


@pytest.fixture(scope="session")
def chinese_only_png(cjk_font_path: Path, chinese_only_lines: list[str]) -> bytes:
    return render_lines(chinese_only_lines, cjk_font_path, size=44)


@pytest.fixture(scope="session")
def numbers_lines() -> list[str]:
    return ["123 456 789", "2024-12-24 3.14 100%"]


@pytest.fixture(scope="session")
def numbers_text(numbers_lines: list[str]) -> str:
    return "\n".join(numbers_lines)


@pytest.fixture(scope="session")
def numbers_png(font_path: Path, numbers_lines: list[str]) -> bytes:
    return render_lines(numbers_lines, font_path, size=40)


@pytest.fixture(scope="session")
def punctuation_lines() -> list[str]:
    return [
        "Hello, world! 123 (test) don't stop — go.",
        "well-known e-mail rock'n'roll 2024-12-24 3.14 100%",
    ]


@pytest.fixture(scope="session")
def punctuation_text(punctuation_lines: list[str]) -> str:
    return "\n".join(punctuation_lines)


@pytest.fixture(scope="session")
def punctuation_png(font_path: Path, punctuation_lines: list[str]) -> bytes:
    return render_lines(punctuation_lines, font_path, size=40)
