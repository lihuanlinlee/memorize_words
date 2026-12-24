from __future__ import annotations

import re

import pytest

from app import ocr
from app.errors import EngineUnavailableError, NoTextError
from app.imaging import prepare_image


def test_engine_info_detected() -> None:
    info = ocr.get_engine_info()
    assert info.exe.is_file()
    assert (info.tessdata_dir / "eng.traineddata").is_file()
    assert re.match(r"^Tesseract \d+(?:\.\d+)+", info.version)
    assert info.language == "eng"


def test_recognize_preserves_spaces_and_lines(sample_png: bytes, sample_text: str) -> None:
    result = ocr.recognize(prepare_image(sample_png))
    assert result.text == sample_text
    assert result.word_count == 11
    assert result.line_count == 2
    assert result.average_confidence is not None
    assert result.average_confidence > 0
    assert result.engine_version.startswith("Tesseract")


def test_recognize_blank_image_raises_no_text(blank_png: bytes) -> None:
    with pytest.raises(NoTextError) as excinfo:
        ocr.recognize(prepare_image(blank_png))
    assert excinfo.value.status_code == 422
    assert excinfo.value.code == "no_text"


def test_recognize_filters_chinese_but_keeps_digits_and_punctuation(
    mixed_png: bytes, mixed_text: str
) -> None:
    result = ocr.recognize(prepare_image(mixed_png))
    assert result.text == mixed_text
    assert result.word_count == 13
    assert result.line_count == 3
    assert result.average_confidence is not None
    assert result.average_confidence > 0


def test_recognize_keeps_numbers_and_separators(
    numbers_png: bytes, numbers_text: str
) -> None:
    result = ocr.recognize(prepare_image(numbers_png))
    assert result.text == numbers_text
    assert result.word_count == 6
    assert result.line_count == 2


def test_recognize_preserves_punctuation_apostrophes_and_dashes(
    punctuation_png: bytes, punctuation_text: str
) -> None:
    result = ocr.recognize(prepare_image(punctuation_png))
    assert result.text == punctuation_text
    assert result.word_count == 14
    assert result.line_count == 2


def test_recognize_chinese_only_image_raises_no_text(chinese_only_png: bytes) -> None:
    with pytest.raises(NoTextError) as excinfo:
        ocr.recognize(prepare_image(chinese_only_png))
    assert excinfo.value.status_code == 422
    assert excinfo.value.code == "no_text"


def test_missing_engine_raises_unavailable(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ocr.get_engine_info.cache_clear()
    monkeypatch.setenv("OCR_TESSERACT_EXE", str(tmp_path / "missing-tesseract.exe"))
    try:
        with pytest.raises(EngineUnavailableError) as excinfo:
            ocr.get_engine_info()
        assert excinfo.value.status_code == 503
        assert excinfo.value.code == "engine_unavailable"
    finally:
        ocr.get_engine_info.cache_clear()
