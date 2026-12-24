from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "英语默写与 OCR 工具"
APP_VERSION = "0.2.0"

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
STATIC_DIR = PACKAGE_DIR / "static"
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_TESSERACT_DIR = PROJECT_ROOT / "tools" / "tesseract"
DEFAULT_TTS_DIR = PROJECT_ROOT / "tools" / "piper"


def _env_number(name: str, default: float, minimum: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value >= minimum else default


MAX_UPLOAD_MB = int(_env_number("OCR_MAX_UPLOAD_MB", 20, 1))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
MAX_IMAGE_PIXELS = int(_env_number("OCR_MAX_PIXELS", 40_000_000, 100_000))
OCR_TIMEOUT_SECONDS = _env_number("OCR_TIMEOUT_SECONDS", 30.0, 1.0)

HOST = os.getenv("OCR_HOST", "127.0.0.1")
PORT = int(_env_number("OCR_PORT", 8000, 1))
OPEN_BROWSER = os.getenv("OCR_OPEN_BROWSER") == "1"

# ---- Word banks / dictation / TTS --------------------------------------------

WORD_BANKS_DIR = Path(os.getenv("WORD_BANKS_DIR", str(DATA_DIR / "word_banks")))

TTS_PIPER_EXE = Path(os.getenv("TTS_PIPER_EXE", str(DEFAULT_TTS_DIR / "piper.exe")))
TTS_VOICE_EN = Path(
    os.getenv(
        "TTS_VOICE_EN",
        str(DEFAULT_TTS_DIR / "voices" / "en_US-ljspeech-medium.onnx"),
    )
)
TTS_CACHE_DIR = Path(os.getenv("TTS_CACHE_DIR", str(DATA_DIR / "tts_cache")))
TTS_PROMPT_DIR = Path(os.getenv("TTS_PROMPT_DIR", str(DATA_DIR / "prompts")))
TTS_TIMEOUT_SECONDS = _env_number("TTS_TIMEOUT_SECONDS", 20.0, 1.0)
TTS_LENGTH_SCALE = _env_number("TTS_LENGTH_SCALE", 1.0, 0.5)

DICTATION_REPEATS = int(_env_number("DICTATION_REPEATS", 3, 1))
DICTATION_REPEAT_GAP_MS = int(_env_number("DICTATION_REPEAT_GAP_MS", 3000, 0))
DICTATION_WORD_GAP_MS = int(_env_number("DICTATION_WORD_GAP_MS", 3000, 0))
SESSION_TTL_SECONDS = _env_number("SESSION_TTL_SECONDS", 7200.0, 1.0)
