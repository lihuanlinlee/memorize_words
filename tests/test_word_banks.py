from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import word_banks
from app.errors import WordBankNotFoundError
from app.word_banks import (
    LocalJsonWordBankSource,
    WordBankFormatError,
    is_valid_word,
    load_bank_file,
    normalize_word,
    parse_word_bank,
    scan_word_banks,
)


def _write_bank(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _payload(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "id": "demo-bank",
        "name": "示例词库",
        "description": "测试用",
        "language": "en",
        "version": 1,
        "words": ["apple", "banana", "cat"],
    }
    data.update(overrides)
    return data


def test_builtin_bank_has_exactly_100_unique_valid_words() -> None:
    bank = word_banks.get_bank("basic-100")
    assert bank.id == "basic-100"
    assert bank.name == "小学基础 100 词"
    assert len(bank.words) == 100
    assert len(set(bank.words)) == 100
    assert all(is_valid_word(word) for word in bank.words)
    assert all(word == word.lower() for word in bank.words)
    assert "don't" in bank.words
    assert "well-known" in bank.words


def test_builtin_metadata_via_module() -> None:
    banks = word_banks.list_banks()
    assert len(banks) == 1
    meta = banks[0]
    assert meta["id"] == "basic-100"
    assert meta["word_count"] == 100
    assert "words" not in meta
    assert "apple" not in json.dumps(meta, ensure_ascii=False)


def test_parse_word_bank_normalizes_case_and_deduplicates() -> None:
    bank = parse_word_bank(
        _payload(words=["Apple", " apple ", "DON'T", "well-known", "ice cream"])
    )
    assert bank.words == ("apple", "don't", "well-known", "ice cream")
    assert bank.language == "en"
    assert bank.version == 1


@pytest.mark.parametrize(
    "word",
    ["apple", "don't", "O'clock", "well-known", "ice cream", "mother-in-law", "can't"],
)
def test_valid_word_shapes(word: str) -> None:
    assert is_valid_word(word.lower())


@pytest.mark.parametrize(
    "word",
    [
        "",
        "apple pie!",
        "苹果",
        "apple123",
        "123",
        "-apple",
        "apple-",
        "'apple",
        "apple'",
        "don''t",
        "well--known",
        "rock 'n' roll",
        "ice  cream",
        "a" * 65,
    ],
)
def test_invalid_word_shapes(word: str) -> None:
    assert not is_valid_word(word)


@pytest.mark.parametrize(
    ("overrides", "message_part"),
    [
        ({"id": "Bad_ID"}, "id"),
        ({"name": "  "}, "name"),
        ({"words": []}, "words"),
        ({"words": "apple"}, "words"),
        ({"words": ["apple", 12]}, "words"),
        ({"words": ["apple", "苹果"]}, "单词"),
        ({"description": 123}, "description"),
        ({"version": 0}, "version"),
        ({"language": ""}, "language"),
    ],
)
def test_parse_rejects_invalid_payloads(overrides: dict[str, object], message_part: str) -> None:
    with pytest.raises(WordBankFormatError, match=message_part):
        parse_word_bank(_payload(**overrides))


def test_parse_rejects_non_object_payload() -> None:
    with pytest.raises(WordBankFormatError):
        parse_word_bank(["apple"])


def test_load_bank_file_rejects_broken_json(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(WordBankFormatError, match="JSON"):
        load_bank_file(path)


def test_scan_skips_broken_and_duplicate_banks(tmp_path: Path) -> None:
    # Files are scanned in sorted order; the first valid occurrence of an id wins.
    _write_bank(tmp_path / "a-valid.json", _payload(id="good-bank"))
    _write_bank(tmp_path / "b-invalid.json", _payload(id="bad-bank", words=["bad!"]))
    _write_bank(tmp_path / "c-duplicate.json", _payload(id="good-bank", name="重复"))
    (tmp_path / "d-not-json.json").write_text("oops", encoding="utf-8")

    banks = scan_word_banks(tmp_path)
    assert list(banks) == ["good-bank"]
    assert banks["good-bank"].name == "示例词库"


def test_source_lazy_loads_and_reloads(tmp_path: Path) -> None:
    _write_bank(tmp_path / "one.json", _payload(id="one", name="一"))
    source = LocalJsonWordBankSource(tmp_path)
    assert [bank.id for bank in source.list_banks()] == ["one"]

    _write_bank(tmp_path / "two.json", _payload(id="two", name="二"))
    # Cached until reload.
    assert [bank.id for bank in source.list_banks()] == ["one"]
    source.reload()
    assert [bank.id for bank in source.list_banks()] == ["one", "two"]


def test_source_rejects_unknown_bank() -> None:
    bank = word_banks.get_bank("basic-100")
    assert bank.id == "basic-100"
    with pytest.raises(WordBankNotFoundError) as excinfo:
        word_banks.get_bank("does-not-exist")
    assert excinfo.value.code == "word_bank_not_found"
    assert excinfo.value.status_code == 404
    with pytest.raises(WordBankNotFoundError):
        word_banks.LocalJsonWordBankSource(Path("missing-dir")).get_bank("x")


def test_normalize_word_strips_and_lowercases() -> None:
    assert normalize_word("  Hello ") == "hello"
