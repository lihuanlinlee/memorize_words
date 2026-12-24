"""Tesseract OCR engine wrapper.

Tesseract is invoked as a local subprocess (no Python binary wheels needed, which
matters on Python 3.15).  hOCR output gives us word bounding boxes, which the
``app.hocr`` module turns into text that keeps spacing and layout.
"""

from __future__ import annotations

import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image

from app import config
from app.errors import (
    EngineUnavailableError,
    NoTextError,
    OcrProcessingError,
    OcrTimeoutError,
)
from app.hocr import HocrLayout, reconstruct_text
from app.imaging import PreparedImage

logger = logging.getLogger(__name__)

LANGUAGE = "eng"
TINY_TEXT_X_SIZE = 22.0
CREATION_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_OCR_LOCK = threading.Lock()
_VERSION_RE = re.compile(r"(\d+(?:\.\d+)+)")


@dataclass(slots=True)
class TesseractInfo:
    exe: Path
    tessdata_dir: Path
    version: str
    language: str = LANGUAGE


@dataclass(slots=True)
class OcrResult:
    text: str
    average_confidence: float | None
    word_count: int
    line_count: int
    engine_version: str


@dataclass(slots=True)
class _Attempt:
    layout: HocrLayout
    scale: float
    psm: int


def _resolve_paths() -> tuple[Path, Path]:
    exe_env = os.getenv("OCR_TESSERACT_EXE")
    data_env = os.getenv("OCR_TESSDATA_DIR")

    if exe_env:
        exe = Path(exe_env)
    else:
        exe_name = "tesseract.exe" if os.name == "nt" else "tesseract"
        bundled = config.DEFAULT_TESSERACT_DIR / exe_name
        if bundled.is_file():
            exe = bundled
        else:
            found = shutil.which("tesseract")
            exe = Path(found) if found else bundled

    if data_env:
        tessdata_dir = Path(data_env)
    else:
        tessdata_dir = exe.parent / "tessdata"
        if not tessdata_dir.is_dir() and (config.DEFAULT_TESSERACT_DIR / "tessdata").is_dir():
            tessdata_dir = config.DEFAULT_TESSERACT_DIR / "tessdata"

    return exe, tessdata_dir


@lru_cache(maxsize=1)
def get_engine_info() -> TesseractInfo:
    """Detect and cache the local Tesseract installation.

    Raises EngineUnavailableError when the executable or English model is
    missing so the API can report a clear 503 instead of a generic failure.
    """

    exe, tessdata_dir = _resolve_paths()
    if not exe.is_file():
        raise EngineUnavailableError(
            "未找到 OCR 引擎 Tesseract，请确认 tools/tesseract 目录完整。"
        )
    if not (tessdata_dir / f"{LANGUAGE}.traineddata").is_file():
        raise EngineUnavailableError(
            "OCR 英文语言数据缺失，请确认 tools/tesseract/tessdata/eng.traineddata 存在。"
        )

    try:
        completed = subprocess.run(
            [str(exe), "--version"],
            capture_output=True,
            check=False,
            timeout=10,
            creationflags=CREATION_FLAGS,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise EngineUnavailableError("OCR 引擎无法启动，请检查 Tesseract 安装。") from exc

    output = (completed.stdout or completed.stderr or b"").decode(
        "utf-8", errors="replace"
    )
    first_line = next((line.strip() for line in output.splitlines() if line.strip()), "")
    if completed.returncode != 0 or not first_line:
        raise EngineUnavailableError("OCR 引擎无法正常运行，请检查 Tesseract 安装。")

    match = _VERSION_RE.search(first_line)
    version = f"Tesseract {match.group(1)}" if match else first_line
    return TesseractInfo(
        exe=exe, tessdata_dir=tessdata_dir, version=version, language=LANGUAGE
    )


# -- adaptive scaling helpers -------------------------------------------------


def _scaled_dimensions(width: int, height: int, scale: float) -> tuple[int, int]:
    new_width = max(1, int(round(width * scale)))
    new_height = max(1, int(round(height * scale)))
    area = new_width * new_height
    if area <= config.MAX_IMAGE_PIXELS:
        return new_width, new_height

    # Rounding pushed us over the pixel budget: shrink to the largest size that fits.
    max_scale = math.sqrt(config.MAX_IMAGE_PIXELS / float(width * height))
    new_width = max(1, int(math.floor(width * max_scale)))
    new_height = max(1, int(math.floor(height * max_scale)))
    while new_width * new_height > config.MAX_IMAGE_PIXELS:
        new_width = max(1, new_width - 1)
    return new_width, new_height


def _scale_fits(width: int, height: int, scale: float) -> bool:
    new_width, new_height = _scaled_dimensions(width, height, scale)
    return new_width * new_height <= config.MAX_IMAGE_PIXELS


def _initial_scale(width: int, height: int) -> float:
    if max(width, height) <= 900 and _scale_fits(width, height, 2.0):
        return 2.0
    return 1.0


def _max_upscale(width: int, height: int) -> float:
    for scale in (3.0, 2.0):
        if _scale_fits(width, height, scale):
            return scale
    return 1.0


def _next_upscale(current: float, width: int, height: int) -> float | None:
    """Next scale step for the no-text fallback (at most 3x total)."""

    if current < 2.0 and _scale_fits(width, height, 2.0):
        return 2.0
    if current < 3.0 and _scale_fits(width, height, 3.0):
        return 3.0
    return None


def _is_better(candidate: _Attempt, current: _Attempt) -> bool:
    if candidate.layout.word_count == 0:
        return False
    if current.layout.word_count == 0:
        return True
    candidate_conf = candidate.layout.average_confidence
    current_conf = current.layout.average_confidence
    if candidate_conf is not None and current_conf is not None:
        if candidate_conf > current_conf + 1e-9:
            return True
        if candidate_conf < current_conf - 1e-9:
            return False
    if candidate.layout.word_count != current.layout.word_count:
        return candidate.layout.word_count > current.layout.word_count
    return candidate.scale > current.scale


# -- subprocess runner --------------------------------------------------------


def _run_tesseract_attempt(
    info: TesseractInfo,
    image_path: Path,
    output_base: Path,
    psm: int,
    timeout: float,
) -> HocrLayout:
    command = [
        str(info.exe),
        str(image_path),
        str(output_base),
        "-l",
        info.language,
        "--oem",
        "1",
        "--psm",
        str(psm),
        "--tessdata-dir",
        str(info.tessdata_dir),
        "-c",
        "hocr_char_boxes=1",
        "hocr",
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            check=False,
            timeout=timeout,
            creationflags=CREATION_FLAGS,
        )
    except subprocess.TimeoutExpired as exc:
        raise OcrTimeoutError() from exc
    except FileNotFoundError as exc:
        raise EngineUnavailableError() from exc
    except OSError as exc:
        raise OcrProcessingError() from exc

    if completed.returncode != 0:
        stderr = (completed.stderr or b"").decode("utf-8", errors="replace").strip()
        logger.warning("Tesseract exited with %s: %s", completed.returncode, stderr[:800])
        raise OcrProcessingError()

    hocr_path = Path(f"{output_base}.hocr")
    if not hocr_path.is_file():
        logger.warning("Tesseract did not produce an hOCR file: %s", hocr_path)
        raise OcrProcessingError()

    try:
        hocr_html = hocr_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise OcrProcessingError() from exc

    try:
        return reconstruct_text(hocr_html)
    except Exception as exc:  # malformed hOCR should not crash the server
        logger.exception("Failed to parse hOCR output")
        raise OcrProcessingError() from exc


def recognize(prepared: PreparedImage, *, psm_hint: int | None = None) -> OcrResult:
    """Run OCR on a prepared image and return reconstructed text + metadata.

    ``psm_hint`` lets callers that know the layout (e.g. a single column of
    dictation answers) request a specific Tesseract page segmentation mode.
    Without it the original adaptive OCR behaviour is unchanged.
    """

    info = get_engine_info()
    image = prepared.image
    width, height = image.size

    with _OCR_LOCK:
        deadline = time.monotonic() + config.OCR_TIMEOUT_SECONDS
        with tempfile.TemporaryDirectory(
            prefix="memorize_words_ocr_", ignore_cleanup_errors=True
        ) as temp_dir:
            work_dir = Path(temp_dir)
            image_cache: dict[float, Path] = {}
            attempt_counter = 0

            def run_attempt(scale: float, psm: int) -> HocrLayout:
                nonlocal attempt_counter

                remaining = deadline - time.monotonic()
                if remaining <= 0.05:
                    raise OcrTimeoutError()

                key = round(scale, 4)
                image_path = image_cache.get(key)
                if image_path is None:
                    if abs(scale - 1.0) < 1e-6:
                        attempt_image = image
                    else:
                        size = _scaled_dimensions(width, height, scale)
                        attempt_image = image.resize(size, Image.Resampling.LANCZOS)
                    image_path = work_dir / f"input_{len(image_cache)}.png"
                    try:
                        attempt_image.save(
                            image_path,
                            format="PNG",
                            dpi=(300, 300),
                            compress_level=1,
                        )
                    except OSError as exc:
                        raise OcrProcessingError() from exc
                    image_cache[key] = image_path

                remaining = deadline - time.monotonic()
                if remaining <= 0.05:
                    raise OcrTimeoutError()

                attempt_counter += 1
                output_base = work_dir / f"output_{attempt_counter}"
                return _run_tesseract_attempt(
                    info, image_path, output_base, psm, timeout=remaining
                )

            # 1) Initial recognition at the default (or hinted) segmentation mode.
            initial_scale = _initial_scale(width, height)
            best = _Attempt(
                layout=run_attempt(initial_scale, 3 if psm_hint is None else psm_hint),
                scale=initial_scale,
                psm=3 if psm_hint is None else psm_hint,
            )

            # 2) No words: try alternative page segmentation modes on the same image.
            if best.layout.word_count == 0:
                fallback_psms = (
                    (6, 11)
                    if psm_hint is None
                    else tuple(psm for psm in (3, 4, 6, 11) if psm != psm_hint)
                )
                for psm in fallback_psms:
                    candidate = _Attempt(
                        layout=run_attempt(initial_scale, psm),
                        scale=initial_scale,
                        psm=psm,
                    )
                    if candidate.layout.word_count > 0:
                        best = candidate
                        break

            # 3) Still no words: upscale one step (up to the pixel budget) and retry.
            if best.layout.word_count == 0:
                fallback_scale = _next_upscale(initial_scale, width, height)
                if fallback_scale is not None:
                    retry_psms = (
                        (3, 6, 11) if psm_hint is None else (psm_hint, 6, 4, 11, 3)
                    )
                    for psm in dict.fromkeys(retry_psms):
                        candidate = _Attempt(
                            layout=run_attempt(fallback_scale, psm),
                            scale=fallback_scale,
                            psm=psm,
                        )
                        if candidate.layout.word_count > 0:
                            best = candidate
                            break

            if best.layout.word_count == 0 or not best.layout.text.strip():
                raise NoTextError()

            # 4) Very small text: rerun at up to 3x total and keep the more confident result.
            median_x_size = best.layout.median_x_size or 0.0
            effective_x_size = median_x_size / best.scale if median_x_size > 0 else 0.0
            if 0 < effective_x_size < TINY_TEXT_X_SIZE:
                refined_scale = _max_upscale(width, height)
                if refined_scale > best.scale + 0.05:
                    refined_layout = run_attempt(refined_scale, best.psm)
                    candidate = _Attempt(
                        layout=refined_layout, scale=refined_scale, psm=best.psm
                    )
                    if _is_better(candidate, best):
                        best = candidate

            return OcrResult(
                text=best.layout.text,
                average_confidence=best.layout.average_confidence,
                word_count=best.layout.word_count,
                line_count=best.layout.line_count,
                engine_version=info.version,
            )
