"""FastAPI application: serves the local dictation + OCR web UI and APIs."""

from __future__ import annotations

import logging
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import config, grading, ocr, sessions, tts, word_banks
from app.errors import (
    ImageTooLargeError,
    InvalidCountError,
    InvalidRequestError,
    OcrToolError,
)
from app.imaging import prepare_image

logger = logging.getLogger(__name__)

WORD_AUDIO_CACHE_CONTROL = "private, max-age=3600"
PROMPT_AUDIO_CACHE_CONTROL = "public, max-age=86400"


class CreateSessionRequest(BaseModel):
    """Loose request model so bad counts map to the dedicated invalid_count error."""

    bank_id: Any = None
    count: Any = None


def _schedule_browser_open() -> None:
    if not config.OPEN_BROWSER:
        return
    host = config.HOST
    if host in ("0.0.0.0", "::", ""):
        host = "127.0.0.1"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    url = f"http://{host}:{config.PORT}/"

    def _open() -> None:
        try:
            webbrowser.open(url)
        except Exception:  # browser launch failure must never break the server
            logger.exception("Could not open the browser at %s", url)

    timer = threading.Timer(0.7, _open)
    timer.daemon = True
    timer.start()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    _schedule_browser_open()
    yield


app = FastAPI(
    title=config.APP_NAME,
    version=config.APP_VERSION,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"detail": {"code": code, "message": message}},
    )


@app.exception_handler(OcrToolError)
async def handle_domain_error(_: Request, exc: OcrToolError) -> JSONResponse:
    logger.info("Application error [%s]: %s", exc.code, exc.message)
    return _error_response(exc.status_code, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    logger.info("Request validation failed with %d issue(s)", len(exc.errors()))
    if request.url.path.startswith("/api/dictation-sessions"):
        message = "请求无效：请检查词库、背诵数量或会话参数。"
    else:
        message = "请求无效：请通过 file 字段上传一张图片。"
    return _error_response(422, "invalid_request", message)


@app.exception_handler(Exception)
async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled server error", exc_info=exc)
    return _error_response(
        500,
        "internal_error",
        "服务发生未预期错误，请稍后重试。",
    )


def _read_upload(file: UploadFile) -> bytes:
    try:
        data = file.file.read(config.MAX_UPLOAD_BYTES + 1)
    finally:
        file.file.close()

    if len(data) > config.MAX_UPLOAD_BYTES:
        raise ImageTooLargeError(
            f"图片大小超过 {config.MAX_UPLOAD_MB} MB 限制，请压缩或裁剪后重试。"
        )
    return data


def _confidence_value(value: float | None) -> float | None:
    return round(value, 1) if value is not None else None


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(
        config.STATIC_DIR / "index.html",
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/api/health")
def health() -> dict[str, Any]:
    info = ocr.get_engine_info()
    tts_status = tts.get_status()
    return {
        "status": "ok",
        "engine": info.version,
        "language": info.language,
        "max_upload_mb": config.MAX_UPLOAD_MB,
        "max_image_pixels": config.MAX_IMAGE_PIXELS,
        "accepted_formats": ["PNG", "JPG", "BMP", "WEBP", "TIFF"],
        "app_version": config.APP_VERSION,
        "tts_engine": tts_status.engine,
        "tts_ready": tts_status.ready,
        "tts_voice": tts_status.voice,
        "tts_message": tts_status.message,
    }


@app.get("/api/word-banks")
def list_word_banks() -> dict[str, Any]:
    return {"banks": word_banks.list_banks()}


@app.post("/api/dictation-sessions")
def create_dictation_session(payload: CreateSessionRequest) -> dict[str, Any]:
    raw_bank_id = payload.bank_id
    if not isinstance(raw_bank_id, str) or not raw_bank_id.strip():
        raise InvalidRequestError("请求无效：缺少词库标识 bank_id。")

    count = payload.count
    if isinstance(count, bool) or not isinstance(count, int):
        raise InvalidCountError("背诵数量必须是词库范围内的整数。")

    bank = word_banks.get_bank(raw_bank_id.strip())
    session = sessions.create_session(bank, count)
    return sessions.build_playback_plan(session)


@app.get("/api/dictation-sessions/{session_id}/audio/{index}")
def get_dictation_audio(session_id: str, index: int) -> FileResponse:
    word = sessions.get_audio_word(session_id, index)
    audio_path = tts.get_word_audio_path(word)
    return FileResponse(
        audio_path,
        media_type="audio/wav",
        headers={"Cache-Control": WORD_AUDIO_CACHE_CONTROL},
    )


@app.get("/api/tts/prompts/{kind}")
def get_tts_prompt(kind: str) -> FileResponse:
    prompt = tts.get_prompt_audio_path(kind)
    return FileResponse(
        prompt,
        media_type="audio/wav",
        headers={"Cache-Control": PROMPT_AUDIO_CACHE_CONTROL},
    )


@app.post("/api/dictation-sessions/{session_id}/grade")
def grade_dictation(session_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
    started = time.perf_counter()

    # Validate the session before spending time on OCR.
    session = sessions.get_session(session_id)

    data = _read_upload(file)
    prepared = prepare_image(data)
    # Answer sheets are a single column of words; PSM 6 avoids auto-layout
    # segmentation turning a short numbered list into scrambled columns.
    ocr_result = ocr.recognize(prepared, psm_hint=6)
    graded = grading.grade_words(session.expected_words, ocr_result.text)
    sessions.mark_graded(session_id)
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))

    return {
        "score": graded["score"],
        "correct": graded["correct"],
        "total": graded["total"],
        "ocr_text": ocr_result.text,
        "results": graded["results"],
        "meta": {
            "elapsed_ms": elapsed_ms,
            "average_confidence": _confidence_value(ocr_result.average_confidence),
            "image_width": prepared.original_width,
            "image_height": prepared.original_height,
        },
    }


@app.post("/api/ocr")
def recognize_image(file: UploadFile = File(...)) -> dict[str, Any]:
    started = time.perf_counter()

    data = _read_upload(file)
    prepared = prepare_image(data)
    result = ocr.recognize(prepared)
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))

    return {
        "text": result.text,
        "meta": {
            "elapsed_ms": elapsed_ms,
            "average_confidence": _confidence_value(result.average_confidence),
            "engine": result.engine_version,
            "image_width": prepared.original_width,
            "image_height": prepared.original_height,
            "line_count": result.line_count,
            "word_count": result.word_count,
        },
    }
