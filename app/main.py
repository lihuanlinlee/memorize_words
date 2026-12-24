"""FastAPI application: serves the single-page UI and the OCR endpoints."""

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

from app import config, ocr
from app.errors import ImageTooLargeError, OcrToolError
from app.imaging import prepare_image

logger = logging.getLogger(__name__)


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
async def handle_ocr_tool_error(_: Request, exc: OcrToolError) -> JSONResponse:
    logger.info("OCR tool error [%s]: %s", exc.code, exc.message)
    return _error_response(exc.status_code, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    logger.info("Request validation failed with %d issue(s)", len(exc.errors()))
    return _error_response(
        422,
        "invalid_request",
        "请求无效：请通过 file 字段上传一张图片。",
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled server error", exc_info=exc)
    return _error_response(
        500,
        "internal_error",
        "服务发生未预期错误，请稍后重试。",
    )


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
    return {
        "status": "ok",
        "engine": info.version,
        "language": info.language,
        "max_upload_mb": config.MAX_UPLOAD_MB,
        "max_image_pixels": config.MAX_IMAGE_PIXELS,
        "accepted_formats": ["PNG", "JPG", "BMP", "WEBP", "TIFF"],
        "app_version": config.APP_VERSION,
    }


@app.post("/api/ocr")
def recognize_image(file: UploadFile = File(...)) -> dict[str, Any]:
    started = time.perf_counter()

    try:
        data = file.file.read(config.MAX_UPLOAD_BYTES + 1)
    finally:
        file.file.close()

    if len(data) > config.MAX_UPLOAD_BYTES:
        raise ImageTooLargeError(
            f"图片大小超过 {config.MAX_UPLOAD_MB} MB 限制，请压缩或裁剪后重试。"
        )

    prepared = prepare_image(data)
    result = ocr.recognize(prepared)
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))

    confidence = result.average_confidence
    if confidence is not None:
        confidence = round(confidence, 1)

    return {
        "text": result.text,
        "meta": {
            "elapsed_ms": elapsed_ms,
            "average_confidence": confidence,
            "engine": result.engine_version,
            "image_width": prepared.original_width,
            "image_height": prepared.original_height,
            "line_count": result.line_count,
            "word_count": result.word_count,
        },
    }
