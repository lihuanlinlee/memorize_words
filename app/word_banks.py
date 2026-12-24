"""Word bank loading, validation and lookup.

Word banks are local JSON files under ``data/word_banks``.  The first version
only ships the built-in 100-word bank; the repository boundary leaves room for
future importers or remote providers without changing callers.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app import config
from app.errors import WordBankNotFoundError

logger = logging.getLogger(__name__)

MAX_WORD_LENGTH = 64
_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_WORD_RE = re.compile(r"^[a-z]+(?:['-][a-z]+)*(?: [a-z]+(?:['-][a-z]+)*)*$")


class WordBankFormatError(ValueError):
    """Raised when a word bank file violates the documented format."""


@dataclass(frozen=True, slots=True)
class WordBank:
    id: str
    name: str
    description: str
    language: str
    version: int
    words: tuple[str, ...]
    source_path: Path

    def metadata(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "language": self.language,
            "version": self.version,
            "word_count": len(self.words),
        }


class WordBankSource(Protocol):
    """Read-only data source abstraction (local JSON today, API later)."""

    def list_banks(self) -> list[WordBank]: ...

    def get_bank(self, bank_id: str) -> WordBank: ...


def normalize_word(raw: str) -> str:
    """Normalize a word bank entry to trimmed lowercase form."""

    return raw.strip().lower()


def is_valid_word(word: str) -> bool:
    """Return True when *word* only contains allowed English word characters."""

    if not word or len(word) > MAX_WORD_LENGTH:
        return False
    return bool(_WORD_RE.fullmatch(word))


def parse_word_bank(payload: Any, *, source_path: Path | None = None) -> WordBank:
    """Validate raw JSON data and build a :class:`WordBank`."""

    if not isinstance(payload, dict):
        raise WordBankFormatError("词库顶层必须是 JSON 对象。")

    bank_id = payload.get("id")
    if not isinstance(bank_id, str) or not _ID_RE.fullmatch(bank_id):
        raise WordBankFormatError("id 必须为非空的小写字母、数字与连字符组合。")

    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        raise WordBankFormatError("name 必须为非空字符串。")
    name = name.strip()
    if len(name) > 120:
        raise WordBankFormatError("name 长度不能超过 120 个字符。")

    description = payload.get("description", "")
    if description is None:
        description = ""
    if not isinstance(description, str):
        raise WordBankFormatError("description 必须为字符串。")
    description = description.strip()
    if len(description) > 500:
        raise WordBankFormatError("description 长度不能超过 500 个字符。")

    language = payload.get("language", "en")
    if not isinstance(language, str) or not language.strip():
        raise WordBankFormatError("language 必须为非空字符串。")
    language = language.strip().lower()

    version = payload.get("version", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise WordBankFormatError("version 必须为大于等于 1 的整数。")

    raw_words = payload.get("words")
    if not isinstance(raw_words, list) or not raw_words:
        raise WordBankFormatError("words 必须为非空字符串数组。")

    words: list[str] = []
    seen: set[str] = set()
    for entry in raw_words:
        if not isinstance(entry, str):
            raise WordBankFormatError("words 中的每一项都必须是字符串。")
        word = normalize_word(entry)
        if not is_valid_word(word):
            raise WordBankFormatError(f"非法单词：{entry!r}")
        if word in seen:
            continue
        seen.add(word)
        words.append(word)

    if not words:
        raise WordBankFormatError("words 去重后不能为空。")

    return WordBank(
        id=bank_id,
        name=name,
        description=description,
        language=language,
        version=version,
        words=tuple(words),
        source_path=source_path or Path("<memory>"),
    )


def load_bank_file(path: Path) -> WordBank:
    """Load and validate one JSON word bank file."""

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise WordBankFormatError(f"无法读取词库文件：{path.name}") from exc
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise WordBankFormatError(f"词库文件不是合法 JSON：{path.name}") from exc
    return parse_word_bank(payload, source_path=path)


def scan_word_banks(directory: Path) -> dict[str, WordBank]:
    """Scan a directory and return valid banks keyed by id.

    A broken file is logged and skipped at runtime so one bad bank never takes
    the whole service down.
    """

    banks: dict[str, WordBank] = {}
    if not directory.is_dir():
        logger.warning("Word bank directory does not exist: %s", directory)
        return banks

    for path in sorted(directory.glob("*.json")):
        try:
            bank = load_bank_file(path)
        except WordBankFormatError as exc:
            logger.warning("Skipping invalid word bank %s: %s", path.name, exc)
            continue
        if bank.id in banks:
            logger.warning("Skipping duplicate word bank id %s in %s", bank.id, path.name)
            continue
        banks[bank.id] = bank
    return banks


class LocalJsonWordBankSource:
    """Thread-safe, lazily loaded repository backed by local JSON files."""

    def __init__(self, directory: Path) -> None:
        self._directory = Path(directory)
        self._lock = threading.RLock()
        self._banks: dict[str, WordBank] | None = None

    def _ensure_loaded(self) -> dict[str, WordBank]:
        with self._lock:
            if self._banks is None:
                self._banks = scan_word_banks(self._directory)
            return self._banks

    def reload(self) -> None:
        with self._lock:
            self._banks = None

    def list_banks(self) -> list[WordBank]:
        return list(self._ensure_loaded().values())

    def get_bank(self, bank_id: str) -> WordBank:
        if not isinstance(bank_id, str) or not bank_id:
            raise WordBankNotFoundError("未找到所选词库，请刷新页面后重试。")
        bank = self._ensure_loaded().get(bank_id)
        if bank is None:
            raise WordBankNotFoundError(f"未找到词库：{bank_id}。")
        return bank


_default_source = LocalJsonWordBankSource(config.WORD_BANKS_DIR)


def get_source() -> LocalJsonWordBankSource:
    return _default_source


def reset_source(directory: Path | None = None) -> LocalJsonWordBankSource:
    """Rebind the default source (used by tests and future hot reload)."""

    global _default_source
    _default_source = LocalJsonWordBankSource(directory or config.WORD_BANKS_DIR)
    return _default_source


def list_banks() -> list[dict[str, Any]]:
    return [bank.metadata() for bank in _default_source.list_banks()]


def get_bank(bank_id: str) -> WordBank:
    return _default_source.get_bank(bank_id)
