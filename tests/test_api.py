from __future__ import annotations

import wave
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import config, sessions, tts, word_banks
from app.errors import PromptNotFoundError, TtsUnavailableError, WordBankNotFoundError
from app.main import app
from conftest import render_lines

JS_MODULES = [
    "app.js",
    "api.js",
    "utils.js",
    "image-modal.js",
    "player.js",
    "camera.js",
    "result.js",
    "ocr.js",
    "dictation.js",
]


@pytest.fixture(scope="module")
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clean_sessions() -> None:
    sessions.clear_all()
    yield
    sessions.clear_all()


def _write_wav(path: Path, *, frames: int = 800) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(8000)
        writer.writeframes(b"\x00\x00" * frames)
    return path


def _fake_bank(
    words: tuple[str, ...] = ("apple", "banana", "orange", "grape"),
) -> word_banks.WordBank:
    return word_banks.WordBank(
        id="test-bank",
        name="测试词库",
        description="API 测试用词库",
        language="en",
        version=1,
        words=words,
        source_path=Path("<memory>"),
    )


class _FixedRng:
    """Return the first *k* words in order so tests know the expected answers."""

    def sample(self, population: list[str], k: int) -> list[str]:
        return list(population)[:k]


@pytest.fixture
def dictation_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, object]:
    bank = _fake_bank()
    wav_path = _write_wav(tmp_path / "word.wav")

    def fake_get_bank(bank_id: str) -> word_banks.WordBank:
        if bank_id != bank.id:
            raise WordBankNotFoundError("未找到所选词库。")
        return bank

    monkeypatch.setattr(word_banks, "get_bank", fake_get_bank)
    monkeypatch.setattr(tts, "ensure_bank_audio", lambda words: [wav_path for _ in words])
    monkeypatch.setattr(tts, "get_word_audio_path", lambda word: wav_path)
    monkeypatch.setattr(sessions, "_rng", _FixedRng())
    return {"bank": bank, "wav_path": wav_path}


def _create_session(client: TestClient, count: int = 4) -> dict:
    response = client.post(
        "/api/dictation-sessions", json={"bank_id": "test-bank", "count": count}
    )
    assert response.status_code == 200, response.text
    return response.json()


# ---------- Static pages & health ----------


def test_index_page_served(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "英语默写与 OCR 工具" in response.text
    assert "开始一轮默写" in response.text
    assert "OCR 工具" in response.text
    assert "过滤中文等非英文内容" in response.text
    assert "/static/js/app.js" in response.text
    assert "/static/style.css" in response.text
    assert "/static/app.js" not in response.text
    assert 'id="zoomBtn"' in response.text
    assert 'id="imageModal"' in response.text
    assert 'id="cameraModal"' in response.text
    assert 'id="cameraCaptureBtn"' in response.text
    assert 'id="cameraCaptureInput"' in response.text
    assert 'capture="environment"' in response.text
    assert 'id="gradeResultView"' in response.text
    assert 'id="liveWord"' in response.text
    assert 'id="toggleWordBtn"' in response.text
    assert "隐藏单词" in response.text


def test_static_assets_served(client: TestClient) -> None:
    contents: dict[str, str] = {}
    for name in JS_MODULES:
        response = client.get(f"/static/js/{name}")
        assert response.status_code == 200, name
        contents[name] = response.text

    assert "/api/ocr" in contents["api.js"]
    assert "/api/dictation-sessions" in contents["api.js"]
    assert "getHealth" in contents["app.js"]
    assert "initDictation" in contents["app.js"]
    assert "initOcrTool" in contents["app.js"]
    assert "cameraCaptureInput" in contents["camera.js"]
    assert "getUserMedia" not in contents["camera.js"]
    assert "repeat_gap" in contents["player.js"]
    assert "gradeResultView" in contents["result.js"]
    assert "zoomBtn" in contents["ocr.js"]
    assert "开始批改" in contents["dictation.js"] or "开始批改" in contents["result.js"]
    assert "liveWord" in contents["dictation.js"]
    assert "toggleWordBtn" in contents["dictation.js"]
    assert "wordsVisible" in contents["dictation.js"]

    legacy = client.get("/static/app.js")
    assert legacy.status_code == 404

    stylesheet = client.get("/static/style.css")
    assert stylesheet.status_code == 200
    assert "dropzone" in stylesheet.text
    assert ".tool-tabs" in stylesheet.text
    assert ".camera-modal-panel" in stylesheet.text
    assert ".grade-result-card" in stylesheet.text
    assert ".live-word-panel" in stylesheet.text
    assert ".live-word-toggle" in stylesheet.text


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
    assert data["tts_engine"] == "Piper"
    assert isinstance(data["tts_ready"], bool)
    assert data["tts_voice"] is None or isinstance(data["tts_voice"], str)
    assert data["tts_message"] is None or isinstance(data["tts_message"], str)


# ---------- Original OCR API regression ----------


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


# ---------- Word banks ----------


def test_word_banks_endpoint(client: TestClient) -> None:
    response = client.get("/api/word-banks")
    assert response.status_code == 200
    payload = response.json()
    banks = payload["banks"]
    assert isinstance(banks, list)
    bank = next(item for item in banks if item["id"] == "basic-100")
    assert bank["word_count"] == 100
    assert bank["name"]
    assert bank["language"] == "en"
    assert "words" not in bank


# ---------- Dictation sessions ----------


def test_create_session_and_playback_plan(client: TestClient, dictation_env: dict) -> None:
    response = client.post(
        "/api/dictation-sessions", json={"bank_id": "test-bank", "count": 4}
    )
    assert response.status_code == 200
    plan = response.json()

    assert isinstance(plan["session_id"], str) and plan["session_id"]
    assert plan["bank"] == {"id": "test-bank", "name": "测试词库"}
    assert plan["total"] == 4
    assert plan["repeats"] == config.DICTATION_REPEATS == 3
    assert plan["repeat_gap_ms"] == config.DICTATION_REPEAT_GAP_MS == 3000
    assert plan["word_gap_ms"] == config.DICTATION_WORD_GAP_MS == 3000
    assert plan["announcements"] == {
        "start_url": "/api/tts/prompts/start",
        "finish_url": "/api/tts/prompts/finish",
    }
    assert len(plan["items"]) == 4
    session_id = plan["session_id"]
    expected_words = list(dictation_env["bank"].words)[:4]
    for index, item in enumerate(plan["items"]):
        assert item == {
            "index": index,
            "word": expected_words[index],
            "audio_url": f"/api/dictation-sessions/{session_id}/audio/{index}",
        }
        assert expected_words[index] not in item["audio_url"]


@pytest.mark.parametrize(
    "payload",
    [
        {"bank_id": "basic-100", "count": 0},
        {"bank_id": "basic-100", "count": 101},
        {"bank_id": "basic-100", "count": -1},
        {"bank_id": "basic-100", "count": "10"},
        {"bank_id": "basic-100", "count": 1.5},
        {"bank_id": "basic-100", "count": True},
        {"bank_id": "basic-100"},
    ],
)
def test_create_session_invalid_count(client: TestClient, payload: dict) -> None:
    response = client.post("/api/dictation-sessions", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_count"


@pytest.mark.parametrize("payload", [{}, {"bank_id": ""}, {"bank_id": "   "}, {"bank_id": 123}])
def test_create_session_invalid_request(client: TestClient, payload: dict) -> None:
    response = client.post("/api/dictation-sessions", json=payload)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_request"


def test_create_session_unknown_bank(client: TestClient) -> None:
    response = client.post(
        "/api/dictation-sessions", json={"bank_id": "missing-bank", "count": 1}
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "word_bank_not_found"


def test_create_session_invalid_json(client: TestClient) -> None:
    response = client.post(
        "/api/dictation-sessions",
        content="not-json",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_request"


def test_create_session_tts_unavailable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    bank = _fake_bank()
    monkeypatch.setattr(word_banks, "get_bank", lambda bank_id: bank)
    monkeypatch.setattr(sessions, "_rng", _FixedRng())

    def fail_tts(_words: list[str]) -> list[Path]:
        raise TtsUnavailableError()

    monkeypatch.setattr(tts, "ensure_bank_audio", fail_tts)
    response = client.post(
        "/api/dictation-sessions", json={"bank_id": "test-bank", "count": 1}
    )
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["code"] == "tts_unavailable"
    assert detail["message"]


def test_session_audio_endpoint(client: TestClient, dictation_env: dict) -> None:
    plan = _create_session(client)
    session_id = plan["session_id"]

    response = client.get(plan["items"][0]["audio_url"])
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/wav")
    assert response.content.startswith(b"RIFF")

    bad_index = client.get(f"/api/dictation-sessions/{session_id}/audio/99")
    assert bad_index.status_code == 404
    assert bad_index.json()["detail"]["code"] == "not_found"

    unknown = client.get(f"/api/dictation-sessions/{session_id}/audio/-1")
    assert unknown.status_code == 404
    assert unknown.json()["detail"]["code"] == "not_found"

    missing_session = client.get("/api/dictation-sessions/missing/audio/0")
    assert missing_session.status_code == 404
    assert missing_session.json()["detail"]["code"] == "session_not_found"


def test_prompt_audio_endpoint(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    wav_path = _write_wav(tmp_path / "prompt.wav")

    def fake_prompt(kind: str) -> Path:
        if kind not in ("start", "finish"):
            raise PromptNotFoundError()
        return wav_path

    monkeypatch.setattr(tts, "get_prompt_audio_path", fake_prompt)
    for kind in ("start", "finish"):
        response = client.get(f"/api/tts/prompts/{kind}")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("audio/wav")
        assert response.content.startswith(b"RIFF")

    missing = client.get("/api/tts/prompts/unknown")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "not_found"


# ---------- Grading ----------


def test_grade_session_perfect_then_partial(
    client: TestClient, dictation_env: dict, font_path: Path
) -> None:
    plan = _create_session(client)
    session_id = plan["session_id"]
    words = list(dictation_env["bank"].words)

    answer_png = render_lines(words, font_path, size=48)
    response = client.post(
        f"/api/dictation-sessions/{session_id}/grade",
        files={"file": ("answer.png", answer_png, "image/png")},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["score"] == 100
    assert data["correct"] == 4
    assert data["total"] == 4
    assert len(data["results"]) == 4
    assert [item["expected"] for item in data["results"]] == words
    assert all(item["correct"] for item in data["results"])
    assert all(item["similarity"] == 100 for item in data["results"])
    assert "apple" in data["ocr_text"].lower()

    meta = data["meta"]
    assert isinstance(meta["elapsed_ms"], int) and meta["elapsed_ms"] >= 0
    assert isinstance(meta["average_confidence"], (int, float))
    assert meta["image_width"] > 0
    assert meta["image_height"] > 0

    # The same session keeps the original expected words for a retake.
    partial_png = render_lines(words[:3], font_path, size=48)
    retake = client.post(
        f"/api/dictation-sessions/{session_id}/grade",
        files={"file": ("partial.png", partial_png, "image/png")},
    )
    assert retake.status_code == 200, retake.text
    partial = retake.json()
    assert partial["score"] == 75
    assert partial["correct"] == 3
    assert partial["total"] == 4
    assert [item["expected"] for item in partial["results"]] == words
    assert partial["results"][0]["correct"] is True
    assert partial["results"][3]["correct"] is False
    assert partial["results"][3]["recognized"] == ""


def test_grade_blank_image_returns_422(
    client: TestClient, dictation_env: dict, blank_png: bytes
) -> None:
    plan = _create_session(client)
    response = client.post(
        f"/api/dictation-sessions/{plan['session_id']}/grade",
        files={"file": ("blank.png", blank_png, "image/png")},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "no_text"
    assert detail["message"]


def test_grade_missing_file_returns_422(client: TestClient, dictation_env: dict) -> None:
    plan = _create_session(client)
    response = client.post(f"/api/dictation-sessions/{plan['session_id']}/grade")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_request"


def test_grade_unknown_session_returns_404(client: TestClient, sample_png: bytes) -> None:
    response = client.post(
        "/api/dictation-sessions/missing/grade",
        files={"file": ("answer.png", sample_png, "image/png")},
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "session_not_found"


def test_grade_expired_session_returns_404(
    client: TestClient,
    dictation_env: dict,
    sample_png: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = {"now": 1000.0}
    monkeypatch.setattr(sessions, "_now", lambda: clock["now"])
    plan = _create_session(client)
    clock["now"] += config.SESSION_TTL_SECONDS + 1

    response = client.post(
        f"/api/dictation-sessions/{plan['session_id']}/grade",
        files={"file": ("answer.png", sample_png, "image/png")},
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "session_expired"
