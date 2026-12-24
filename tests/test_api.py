from __future__ import annotations

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import config
from app.main import app


@pytest.fixture(scope="module")
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def test_index_page_served(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "英文 OCR 文字提取" in response.text
    assert "过滤中文内容，保留数字、撇号与标点符号" in response.text
    assert "/static/app.js" in response.text
    assert "/static/style.css" in response.text


def test_static_assets_served(client: TestClient) -> None:
    script = client.get("/static/app.js")
    stylesheet = client.get("/static/style.css")
    assert script.status_code == 200
    assert "/api/ocr" in script.text
    assert stylesheet.status_code == 200
    assert "dropzone" in stylesheet.text


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["language"] == "eng"
    assert data["engine"].startswith("Tesseract")
    assert data["max_upload_mb"] == config.MAX_UPLOAD_MB
    assert data["max_image_pixels"] == config.MAX_IMAGE_PIXELS
    assert data["accepted_formats"] == ["PNG", "JPG", "BMP", "WEBP", "TIFF"]
    assert data["app_version"] == config.APP_VERSION


def test_ocr_success(client: TestClient, sample_png: bytes, sample_text: str) -> None:
    response = client.post(
        "/api/ocr", files={"file": ("sample.png", sample_png, "image/png")}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["text"] == sample_text

    meta = data["meta"]
    assert isinstance(meta["elapsed_ms"], int)
    assert meta["elapsed_ms"] >= 0
    assert isinstance(meta["average_confidence"], (int, float))
    assert meta["word_count"] == 11
    assert meta["line_count"] == 2
    assert meta["engine"].startswith("Tesseract")
    assert meta["image_width"] > 0
    assert meta["image_height"] > 0


def test_ocr_preserves_blank_line_between_paragraphs(
    client: TestClient, paragraph_png: bytes, paragraph_text: str
) -> None:
    response = client.post(
        "/api/ocr", files={"file": ("paragraphs.png", paragraph_png, "image/png")}
    )
    assert response.status_code == 200
    assert response.json()["text"] == paragraph_text


def test_corrupt_image_returns_400(client: TestClient) -> None:
    response = client.post(
        "/api/ocr", files={"file": ("broken.png", b"not an image", "image/png")}
    )
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "invalid_image"
    assert detail["message"]


def test_empty_file_returns_400(client: TestClient) -> None:
    response = client.post(
        "/api/ocr", files={"file": ("empty.png", b"", "image/png")}
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_image"


def test_gif_returns_415(client: TestClient) -> None:
    buffer = BytesIO()
    Image.new("P", (32, 32)).save(buffer, format="GIF")
    response = client.post(
        "/api/ocr", files={"file": ("animated.gif", buffer.getvalue(), "image/gif")}
    )
    assert response.status_code == 415
    assert response.json()["detail"]["code"] == "unsupported_image"


def test_missing_file_returns_422(client: TestClient) -> None:
    response = client.post("/api/ocr")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_request"


def test_oversized_upload_returns_413(
    client: TestClient, sample_png: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 64)
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 1)
    response = client.post(
        "/api/ocr", files={"file": ("big.png", sample_png, "image/png")}
    )
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "image_too_large"


def test_blank_image_returns_422(client: TestClient, blank_png: bytes) -> None:
    response = client.post(
        "/api/ocr", files={"file": ("blank.png", blank_png, "image/png")}
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "no_text"
    assert detail["message"]
