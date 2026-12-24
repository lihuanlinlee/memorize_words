from __future__ import annotations

import pytest

from app.errors import NoTextError
from app.grading import (
    canonicalize,
    extract_recognized_tokens,
    grade_words,
    normalize_token,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Apple,", "apple"),
        ("  banana.  ", "banana"),
        ("(cat)", "cat"),
        ("'dog'", "dog"),
        ("don’t", "don't"),
        ("don\u2019t", "don't"),
        ("well—known", "well-known"),
        ("well–known", "well-known"),
        ("--orange--", "orange"),
        ("Ａｐｐｌｅ", "apple"),
    ],
)
def test_normalize_token(raw: str, expected: str) -> None:
    assert normalize_token(raw) == expected


def test_canonicalize_treats_hyphen_and_space_as_equivalent() -> None:
    assert canonicalize("well-known") == "well known"
    assert canonicalize("well known") == "well known"
    assert canonicalize("wellknown") == "wellknown"
    assert canonicalize("don't") == "don't"


def test_extract_tokens_handles_numbering_and_punctuation() -> None:
    text = "1. Apple\n2) banana\n3、cat\n4: dog\n(5) egg\n6 fish\n7. well known\n8 don’t\n123\n!!!"
    assert extract_recognized_tokens(text) == [
        "apple",
        "banana",
        "cat",
        "dog",
        "egg",
        "fish",
        "well",
        "known",
        "don't",
    ]


def test_extract_tokens_allows_multiple_words_per_line() -> None:
    assert extract_recognized_tokens("apple banana,  cat") == ["apple", "banana", "cat"]


def test_extract_tokens_ignores_empty_and_numeric_only_text() -> None:
    assert extract_recognized_tokens("") == []
    assert extract_recognized_tokens("123 456\n---\n...") == []


def test_grade_all_correct_ignores_case_punctuation_and_numbering() -> None:
    expected = ["apple", "banana", "cat", "dog", "egg"]
    ocr_text = "1. Apple,\n2) BANANA.\n3、cat\n4: (dog)\n5 egg!"
    graded = grade_words(expected, ocr_text)
    assert graded["score"] == 100
    assert graded["correct"] == 5
    assert graded["total"] == 5
    assert all(item["correct"] for item in graded["results"])
    assert all(item["similarity"] == 100 for item in graded["results"])
    assert [item["expected"] for item in graded["results"]] == expected
    assert [item["index"] for item in graded["results"]] == [0, 1, 2, 3, 4]


def test_grade_accepts_hyphen_and_space_equivalents() -> None:
    graded = grade_words(
        ["well-known", "don't"],
        "well-known\ndon’t",
    )
    assert graded["score"] == 100

    graded = grade_words(
        ["well-known", "don't"],
        "well known\ndont",
    )
    assert graded["correct"] == 1
    assert graded["score"] == 50
    results = graded["results"]
    assert results[0]["correct"] is True
    assert results[0]["recognized"] == "well known"
    assert results[1]["correct"] is False
    assert results[1]["recognized"] == "dont"
    assert 50 <= results[1]["similarity"] < 100


def test_grade_rejects_missing_separator() -> None:
    graded = grade_words(["well-known"], "wellknown")
    assert graded["score"] == 0
    assert graded["results"][0]["correct"] is False
    assert graded["results"][0]["recognized"] == "wellknown"
    assert graded["results"][0]["similarity"] == 95


def test_grade_apostrophe_is_strict_but_curly_variants_match() -> None:
    strict = grade_words(["don't"], "don't")
    assert strict["score"] == 100
    curly = grade_words(["don't"], "don\u2019t")
    assert curly["score"] == 100
    missing = grade_words(["don't"], "dont")
    assert missing["score"] == 0
    assert missing["results"][0]["correct"] is False


def test_grade_missing_middle_word_aligns_following_answers() -> None:
    expected = ["apple", "banana", "cat", "dog"]
    graded = grade_words(expected, "1. apple\n3. cat\n4. dog")
    assert graded["correct"] == 3
    assert graded["score"] == 75
    results = graded["results"]
    assert [item["correct"] for item in results] == [True, False, True, True]
    assert results[1]["recognized"] == ""
    assert results[1]["similarity"] == 0
    assert results[2]["recognized"] == "cat"


def test_grade_missing_leading_word_aligns_following_answers() -> None:
    graded = grade_words(["apple", "banana", "cat"], "banana cat")
    assert [item["correct"] for item in graded["results"]] == [False, True, True]
    assert graded["score"] == 67


def test_grade_ignores_extra_recognized_tokens() -> None:
    graded = grade_words(["apple", "banana"], "header\napple\nextra\nbanana\nfooter")
    assert graded["score"] == 100
    assert graded["correct"] == 2


def test_grade_substitution_shows_partial_similarity() -> None:
    graded = grade_words(["apple", "banana"], "apple\nbanan")
    assert graded["score"] == 50
    results = graded["results"]
    assert results[1]["correct"] is False
    assert results[1]["recognized"] == "banan"
    assert results[1]["similarity"] == 91


def test_grade_all_wrong_scores_zero() -> None:
    graded = grade_words(["apple", "banana"], "xyz\nqwerty")
    assert graded["score"] == 0
    assert graded["correct"] == 0
    assert all(not item["correct"] for item in graded["results"])


def test_grade_rounds_score_to_integer() -> None:
    graded = grade_words(["apple", "banana", "cat"], "apple\nnan\ncat")
    assert graded["correct"] == 2
    assert graded["score"] == 67


def test_grade_raises_no_text_when_ocr_has_no_english_tokens() -> None:
    with pytest.raises(NoTextError):
        grade_words(["apple"], "123\n---")
    with pytest.raises(NoTextError):
        grade_words(["apple"], "")


def test_grade_requires_non_empty_expected_words() -> None:
    with pytest.raises(ValueError):
        grade_words([], "apple")
