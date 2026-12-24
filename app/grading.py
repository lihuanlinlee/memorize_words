"""Answer parsing, normalization, sequence alignment and scoring."""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Sequence

from app.errors import NoTextError

_APOSTROPHE_TABLE = str.maketrans(
    {
        "\u2018": "'",  # left single quotation mark
        "\u2019": "'",  # right single quotation mark
        "\u02bb": "'",  # modifier letter turned comma
        "\u02bc": "'",  # modifier letter apostrophe
        "\uff07": "'",  # fullwidth apostrophe
        "\u00b4": "'",  # acute accent used as apostrophe
        "`": "'",
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\uff0d": "-",
    }
)
_WHITESPACE_RE = re.compile(r"\s+")
_SEPARATOR_RE = re.compile(r"[\s-]+")
_EDGE_JUNK_RE = re.compile(r"^[^a-z0-9]+|[^a-z0-9]+$")
_NUMBER_PREFIX_RE = re.compile(r"^\s*(?:\(\d+\)|\d+\s*[.)、:：]|\d+\s+)\s*")
_HAS_LETTER_RE = re.compile(r"[a-z]")


@dataclass(frozen=True, slots=True)
class _Token:
    display: str
    canonical: str


def _translate_specials(text: str) -> str:
    return unicodedata.normalize("NFKC", text).translate(_APOSTROPHE_TABLE)


def normalize_token(raw: str) -> str:
    """Normalize one token while keeping inner apostrophes and hyphens."""

    text = _translate_specials(raw).strip().lower()
    text = _WHITESPACE_RE.sub(" ", text)
    text = _EDGE_JUNK_RE.sub("", text)
    return text


def canonicalize(normalized: str) -> str:
    """Comparison key: hyphens and whitespace are equivalent separators."""

    return _SEPARATOR_RE.sub(" ", normalized).strip()


def extract_recognized_tokens(text: str) -> list[str]:
    """Parse OCR text into normalized answer tokens.

    Handles line-leading numbering (``1.``, ``1)``, ``1、``, ``1:``, ``1 ``),
    multiple tokens per line, surrounding punctuation and curly apostrophes.
    Tokens without any ASCII letter (pure numbers, pure symbols) are ignored.
    """

    if not isinstance(text, str) or not text:
        return []

    tokens: list[str] = []
    for raw_line in text.splitlines():
        line = _translate_specials(raw_line).strip()
        if not line:
            continue
        line = _NUMBER_PREFIX_RE.sub("", line, count=1).strip()
        if not line:
            continue
        for raw_token in _WHITESPACE_RE.split(line):
            if not raw_token:
                continue
            token = normalize_token(raw_token)
            if not token or not _HAS_LETTER_RE.search(token):
                continue
            tokens.append(token)
    return tokens


def _span_matches(
    expected: list[str], recognized: list[_Token]
) -> list[list[list[int]]]:
    """Precompute recognized-token spans that canonicalize to each expected word."""

    expected_count = len(expected)
    recognized_count = len(recognized)
    matches: list[list[list[int]]] = [
        [[] for _ in range(recognized_count)] for _ in range(expected_count)
    ]
    for i, target in enumerate(expected):
        for j in range(recognized_count):
            joined = ""
            for k in range(j, recognized_count):
                piece = recognized[k].canonical
                joined = piece if not joined else f"{joined} {piece}"
                if joined == target:
                    matches[i][j].append(k - j + 1)
                    break
                if len(joined) >= len(target) or not target.startswith(joined):
                    break
    return matches


def _similarity(expected_canonical: str, recognized_canonical: str) -> int:
    if not expected_canonical or not recognized_canonical:
        return 0
    ratio = difflib.SequenceMatcher(
        None, expected_canonical, recognized_canonical, autojunk=False
    ).ratio()
    return int(round(ratio * 100))


def _align(
    expected_norm: list[str],
    expected_canon: list[str],
    recognized: list[_Token],
) -> list[dict[str, Any]]:
    """Align expected words to recognized tokens with edit-distance DP.

    Match cost 0, substitution/deletion/insertion cost 1.  Multi-token spans
    are accepted when they canonicalize to one expected word (``well known``
    for ``well-known``).  Extra recognized tokens are ignored.
    """

    m = len(expected_norm)
    n = len(recognized)

    span_matches = _span_matches(expected_canon, recognized)

    inf = 10**9
    dp = [[inf] * (n + 1) for _ in range(m + 1)]
    choice: list[list[tuple[str, int] | None]] = [
        [None] * (n + 1) for _ in range(m + 1)
    ]

    for j in range(n + 1):
        dp[m][j] = n - j
    for i in range(m + 1):
        dp[i][n] = m - i

    for i in range(m - 1, -1, -1):
        for j in range(n - 1, -1, -1):
            best_cost = inf
            best_rank = inf
            best_choice: tuple[str, int] | None = None

            def consider(cost: int, rank: int, action: tuple[str, int]) -> None:
                nonlocal best_cost, best_rank, best_choice
                if (cost, rank) < (best_cost, best_rank):
                    best_cost = cost
                    best_rank = rank
                    best_choice = action

            for length in span_matches[i][j]:
                consider(dp[i + 1][j + length], 0, ("match", j + length))
            consider(1 + dp[i + 1][j + 1], 1, ("substitute", j + 1))
            consider(1 + dp[i + 1][j], 2, ("delete", j))
            consider(1 + dp[i][j + 1], 3, ("insert", j + 1))

            dp[i][j] = best_cost
            choice[i][j] = best_choice

    results: list[dict[str, Any] | None] = [None] * m
    i = 0
    j = 0
    while i < m:
        if j >= n:
            results[i] = {
                "expected": "",
                "recognized": "",
                "correct": False,
                "similarity": 0,
            }
            i += 1
            continue

        action = choice[i][j]
        if action is None:  # pragma: no cover - defensive guard
            break
        kind, next_j = action

        if kind == "match":
            matched = recognized[j:next_j]
            results[i] = {
                "recognized": " ".join(token.display for token in matched),
                "correct": True,
                "similarity": 100,
            }
            i += 1
            j = next_j
        elif kind == "substitute":
            token = recognized[j]
            results[i] = {
                "recognized": token.display,
                "correct": False,
                "similarity": _similarity(expected_canon[i], token.canonical),
            }
            i += 1
            j += 1
        elif kind == "delete":
            results[i] = {
                "recognized": "",
                "correct": False,
                "similarity": 0,
            }
            i += 1
        else:  # insert: extra recognized token, ignored for scoring
            j = next_j

    # Fill any unexpected gaps defensively.
    for index in range(m):
        if results[index] is None:
            results[index] = {
                "recognized": "",
                "correct": False,
                "similarity": 0,
            }

    return [dict(item, expected=expected_norm[index]) for index, item in enumerate(results)]  # type: ignore[arg-type]


def grade_words(
    expected_words: Sequence[str], ocr_text: str
) -> dict[str, Any]:
    """Compare expected words with OCR text and return score + per-word detail."""

    raw_expected = [str(word) for word in expected_words]
    if not raw_expected:
        raise ValueError("expected_words must not be empty")

    expected_norm: list[str] = []
    expected_canon: list[str] = []
    for word in raw_expected:
        normalized = normalize_token(word)
        if not normalized:
            raise ValueError(f"invalid expected word: {word!r}")
        expected_norm.append(normalized)
        expected_canon.append(canonicalize(normalized))

    recognized_tokens = extract_recognized_tokens(ocr_text)
    if not recognized_tokens:
        raise NoTextError("未识别到可批改的英文单词，请重新拍照上传。")

    recognized = [
        _Token(display=token, canonical=canonicalize(token)) for token in recognized_tokens
    ]

    aligned = _align(expected_norm, expected_canon, recognized)
    results: list[dict[str, Any]] = []
    correct = 0
    for index, item in enumerate(aligned):
        is_correct = bool(item["correct"])
        if is_correct:
            correct += 1
        results.append(
            {
                "index": index,
                "expected": raw_expected[index],
                "recognized": item["recognized"],
                "correct": is_correct,
                "similarity": int(item["similarity"]),
            }
        )

    total = len(raw_expected)
    score = int(round(correct / total * 100))
    return {
        "score": score,
        "correct": correct,
        "total": total,
        "results": results,
    }
