"""Local offline text-to-speech using the standalone Piper executable.

Piper (MIT) is invoked as a subprocess so it works on Python 3.15 without
binary wheels. Generated WAV files are cached under ``data/tts_cache`` using
hashed names so audio URLs never reveal the word being dictated.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import tempfile
import threading
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from app import config
from app.errors import PromptNotFoundError, TtsUnavailableError

logger = logging.getLogger(__name__)

CREATION_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_TTS_LOCK = threading.Lock()

ENGINE_NAME = "Piper"

PROMPT_FILES: dict[str, str] = {
    "start": "start.wav",
    "finish": "finish.wav",
}

# English fallback prompts used only when the bundled prompt WAV files are
# missing or damaged.  The bundled files are pre-generated from the same
# public-domain Piper voice used for word dictation.
PROMPT_FALLBACK_TEXT: dict[str, str] = {
    "start": "Start dictation. Please get your paper and pen ready.",
    "finish": "Dictation finished. Please click Start Grading.",
}


@dataclass(frozen=True, slots=True)
class TtsStatus:
    ready: bool
    engine: str
    voice: str | None
    message: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "ready": self.ready,
            "voice": self.voice,
            "message": self.message,
        }


def _resolve_paths() -> tuple[Path, Path]:
    return Path(config.TTS_PIPER_EXE), Path(config.TTS_VOICE_EN)


def _missing_reason() -> str | None:
    exe, model = _resolve_paths()
    if not exe.is_file():
        return "未找到 Piper 可执行文件，请确认 tools/piper/piper.exe 存在。"
    if not model.is_file():
        return "未找到英文语音模型，请确认 tools/piper/voices 下的模型文件存在。"
    config_path = model.with_name(model.name + ".json")
    if not config_path.is_file():
        return "未找到英文语音模型配置文件（.onnx.json）。"
    return None


def _require_ready() -> tuple[Path, Path]:
    reason = _missing_reason()
    if reason:
        raise TtsUnavailableError(reason)
    return _resolve_paths()


def is_ready() -> bool:
    return _missing_reason() is None


def get_status() -> TtsStatus:
    exe, model = _resolve_paths()
    voice = model.stem if model.is_file() else None
    reason = _missing_reason()
    return TtsStatus(
        ready=reason is None,
        engine=ENGINE_NAME,
        voice=voice,
        message=reason,
    )


def _voice_id() -> str:
    _, model = _resolve_paths()
    return model.stem.lower()


def word_cache_path(word: str) -> Path:
    """Return the deterministic cache path for *word* (hashed filename)."""

    digest = hashlib.sha256(f"{_voice_id()}|{word}".encode("utf-8")).hexdigest()[:32]
    return Path(config.TTS_CACHE_DIR) / f"{digest}.wav"


def prompt_path(kind: str) -> Path:
    if kind not in PROMPT_FILES:
        raise PromptNotFoundError()
    return Path(config.TTS_PROMPT_DIR) / PROMPT_FILES[kind]


def is_valid_wav(path: Path) -> bool:
    """Check that *path* is a readable, non-empty PCM WAV file."""

    try:
        if not path.is_file() or path.stat().st_size <= 44:
            return False
        with wave.open(str(path), "rb") as reader:
            return (
                reader.getnchannels() > 0
                and reader.getsampwidth() > 0
                and reader.getframerate() > 0
                and reader.getnframes() > 0
            )
    except (OSError, EOFError, wave.Error):
        return False


def _batch_timeout(job_count: int) -> float:
    # Piper loads the voice model once per process.  Give larger batches extra
    # time so a cold cache can still be rebuilt in one go.
    base = float(config.TTS_TIMEOUT_SECONDS)
    if job_count <= 1:
        return base
    return min(180.0, base + 1.5 * (job_count - 1))


def _run_piper_batch(jobs: Sequence[tuple[str, Path]]) -> None:
    """Synthesize ``(text, destination)`` jobs in one Piper process.

    Caller must hold ``_TTS_LOCK``.  Output is written to a temporary file in
    the destination directory, validated, then atomically moved into place.
    """

    if not jobs:
        return

    exe, model = _require_ready()
    pending: list[tuple[Path, Path]] = []
    lines: list[str] = []

    try:
        for text, destination in jobs:
            destination.parent.mkdir(parents=True, exist_ok=True)
            temp_path = destination.with_name(f".{destination.stem}.{uuid.uuid4().hex}.tmp.wav")
            pending.append((temp_path, destination))
            lines.append(
                json.dumps(
                    {"text": text, "output_file": str(temp_path)},
                    ensure_ascii=False,
                )
            )

        command = [
            str(exe),
            "-q",
            "--model",
            str(model),
            "--json-input",
            "--length_scale",
            f"{float(config.TTS_LENGTH_SCALE):g}",
            "--sentence_silence",
            "0",
        ]
        try:
            completed = subprocess.run(
                command,
                input=("\n".join(lines) + "\n").encode("utf-8"),
                capture_output=True,
                check=False,
                timeout=_batch_timeout(len(jobs)),
                creationflags=CREATION_FLAGS,
                cwd=str(exe.parent),
            )
        except subprocess.TimeoutExpired as exc:
            raise TtsUnavailableError("本地语音生成超时，请稍后重试。") from exc
        except OSError as exc:
            raise TtsUnavailableError("无法启动本地语音引擎，请检查 tools/piper。") from exc

        if completed.returncode != 0:
            logger.warning("Piper exited with code %s", completed.returncode)
            raise TtsUnavailableError("语音生成失败，请检查本地 Piper 与英文语音模型。")

        for temp_path, destination in pending:
            if not is_valid_wav(temp_path):
                logger.warning("Piper produced an invalid WAV file")
                raise TtsUnavailableError("语音生成失败，生成的音频文件无效。")

        for temp_path, destination in pending:
            os.replace(temp_path, destination)
    finally:
        for temp_path, _ in pending:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def _validate_word(word: str) -> str:
    if not isinstance(word, str) or not word.strip():
        raise ValueError("word must be a non-empty string")
    return word.strip()


def get_word_audio_path(word: str) -> Path:
    """Return a cached WAV for *word*, synthesizing it on demand."""

    word = _validate_word(word)
    destination = word_cache_path(word)
    if is_valid_wav(destination):
        return destination

    with _TTS_LOCK:
        if is_valid_wav(destination):
            return destination
        _run_piper_batch([(word, destination)])
    return destination


def build_word_audio(word: str, *, force: bool = False) -> Path:
    """Synthesize a single word (optionally overwriting an existing cache)."""

    word = _validate_word(word)
    destination = word_cache_path(word)
    with _TTS_LOCK:
        if force or not is_valid_wav(destination):
            _run_piper_batch([(word, destination)])
    return destination


def build_words_audio(words: Sequence[str], *, force: bool = False) -> list[Path]:
    """Batch-synthesize words, optionally overwriting existing cache files."""

    unique_words = list(dict.fromkeys(_validate_word(word) for word in words))
    destinations = [word_cache_path(word) for word in unique_words]
    with _TTS_LOCK:
        jobs = [
            (word, destination)
            for word, destination in zip(unique_words, destinations, strict=True)
            if force or not is_valid_wav(destination)
        ]
        if jobs:
            _run_piper_batch(jobs)
    return destinations


def ensure_words_audio(words: Sequence[str]) -> list[Path]:
    """Ensure every unique word in *words* has a valid cached WAV."""

    return build_words_audio(words, force=False)


# Alias matching the name used in the development plan.
ensure_bank_audio = ensure_words_audio


def ensure_prompts() -> dict[str, Path]:
    """Return valid start/finish prompt WAVs, generating fallbacks if needed."""

    result: dict[str, Path] = {}
    missing: list[tuple[str, Path]] = []
    for kind in PROMPT_FILES:
        bundled = prompt_path(kind)
        if is_valid_wav(bundled):
            result[kind] = bundled
            continue
        fallback = Path(config.TTS_CACHE_DIR) / "prompts" / PROMPT_FILES[kind]
        if is_valid_wav(fallback):
            result[kind] = fallback
            continue
        result[kind] = fallback
        missing.append((PROMPT_FALLBACK_TEXT[kind], fallback))

    if missing:
        with _TTS_LOCK:
            jobs = [(text, path) for text, path in missing if not is_valid_wav(path)]
            if jobs:
                _run_piper_batch(jobs)
    return result


def get_prompt_audio_path(kind: str) -> Path:
    """Return the pre-generated start/finish prompt WAV for *kind*."""

    if kind not in PROMPT_FILES:
        raise PromptNotFoundError()
    bundled = prompt_path(kind)
    if is_valid_wav(bundled):
        return bundled
    fallback = Path(config.TTS_CACHE_DIR) / "prompts" / PROMPT_FILES[kind]
    if is_valid_wav(fallback):
        return fallback
    with _TTS_LOCK:
        if not is_valid_wav(fallback):
            _run_piper_batch([(PROMPT_FALLBACK_TEXT[kind], fallback)])
    return fallback
