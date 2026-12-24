from __future__ import annotations

import html

import pytest

from app.hocr import (
    RawLine,
    RawWord,
    _char_pitch_stats,
    _join_words,
    _looks_monospace,
    _merge_visual_lines,
    build_layout,
    clean_ocr_tokens,
    estimate_space_counts,
    parse_hocr_lines,
    reconstruct_text,
)


def make_word(
    text: str,
    left: int,
    *,
    top: int = 10,
    width: int | None = None,
    height: int = 34,
    confidence: float = 95.0,
    char_lefts: tuple[int, ...] = (),
    force_single_space: bool = False,
) -> RawWord:
    if width is None:
        width = 12 * len(text)
    return RawWord(
        text=text,
        left=left,
        top=top,
        right=left + width,
        bottom=top + height,
        confidence=confidence,
        char_lefts=char_lefts,
        force_single_space=force_single_space,
    )


def make_line(words: list[RawWord], *, x_size: float = 44.0) -> RawLine:
    return RawLine(
        left=min(word.left for word in words),
        top=min(word.top for word in words),
        right=max(word.right for word in words),
        bottom=max(word.bottom for word in words),
        x_size=x_size,
        words=list(words),
    )


def hocr_word(
    text: str,
    bbox: tuple[int, int, int, int],
    *,
    confidence: float = 95.0,
    char_lefts: tuple[int, ...] | None = None,
) -> str:
    left, top, right, bottom = bbox
    if char_lefts is None:
        inner = html.escape(text)
    else:
        inner = "".join(
            f"\n<span class='ocrx_cinfo' "
            f"title='x_bboxes {x} {top} {x + 8} {bottom}; x_conf 99.0'>"
            f"{html.escape(char)}</span>"
            for char, x in zip(text, char_lefts)
        )
    return (
        f"<span class='ocrx_word' "
        f"title='bbox {left} {top} {right} {bottom}; x_wconf {confidence}'>"
        f"{inner}</span>"
    )


def hocr_line(cls: str, words_html: str, bbox: tuple[int, int, int, int], x_size: float) -> str:
    left, top, right, bottom = bbox
    return (
        f"<span class='{cls}' title='bbox {left} {top} {right} {bottom}; x_size {x_size}'>"
        f"{words_html}</span>"
    )


# -- hOCR parsing -------------------------------------------------------------


def test_parser_collects_char_boxes_and_decodes_entities() -> None:
    first = hocr_word("Hi", (10, 12, 50, 46), confidence=93.5, char_lefts=(10, 30))
    second_entity = (
        "<span class='ocrx_word' title='bbox 60 12 99 46; x_wconf 88'>"
        "<span class='ocrx_cinfo' title='x_bboxes 60 12 70 46; x_conf 90'>A</span>"
        "<span class='ocrx_cinfo' title='x_bboxes 72 12 82 46; x_conf 90'>&amp;</span>"
        "<span class='ocrx_cinfo' title='x_bboxes 84 12 96 46; x_conf 90'>B</span>"
        "</span>"
    )
    fragment = hocr_line(
        "ocr_line", first + second_entity, (10, 10, 99, 48), x_size=35.0
    )

    lines = parse_hocr_lines(fragment)

    assert len(lines) == 1
    line = lines[0]
    assert line.x_size == pytest.approx(35.0)
    assert (line.left, line.top, line.right, line.bottom) == (10, 10, 99, 48)
    words = line.words
    assert [word.text for word in words] == ["Hi", "A&B"]
    assert words[0].confidence == pytest.approx(93.5)
    assert words[0].char_lefts == (10, 30)
    assert (words[0].left, words[0].top, words[0].right, words[0].bottom) == (
        10,
        12,
        50,
        46,
    )
    assert words[1].char_lefts == (60, 72, 84)


@pytest.mark.parametrize(
    "cls",
    [
        "ocr_line",
        "ocr_textline",
        "ocr_textfloat",
        "ocr_header",
        "ocr_caption",
        "ocr_footer",
    ],
)
def test_line_like_classes_are_parsed(cls: str) -> None:
    word = hocr_word("Word", (10, 10, 70, 40), confidence=90.0)
    lines = parse_hocr_lines(hocr_line(cls, word, (10, 10, 70, 40), x_size=30.0))
    assert len(lines) == 1
    assert [item.text for item in lines[0].words] == ["Word"]


def test_words_outside_a_line_are_ignored() -> None:
    orphan = hocr_word("Orphan", (1, 1, 60, 30), confidence=90.0)
    kept = hocr_word("Kept", (10, 10, 60, 40), confidence=90.0)
    lines = parse_hocr_lines(orphan + hocr_line("ocr_line", kept, (10, 10, 60, 40), 30.0))
    assert len(lines) == 1
    assert [word.text for word in lines[0].words] == ["Kept"]


def test_parser_tolerates_nested_cinfo_without_inserting_whitespace() -> None:
    word = (
        "<span class='ocrx_word' title='bbox 10 10 120 44; x_wconf 96'>\n"
        "  <span class='ocrx_cinfo' title='x_bboxes 10 10 20 44; x_conf 99'>H</span>\n"
        "  <span class='ocrx_cinfo' title='x_bboxes 24 10 34 44; x_conf 99'>e</span>\n"
        "  <span class='ocrx_cinfo' title='x_bboxes 38 10 48 44; x_conf 99'>l</span>\n"
        "  <span class='ocrx_cinfo' title='x_bboxes 52 10 62 44; x_conf 99'>l</span>\n"
        "  <span class='ocrx_cinfo' title='x_bboxes 66 10 76 44; x_conf 99'>o</span>\n"
        "</span>"
    )
    lines = parse_hocr_lines(hocr_line("ocr_line", word, (10, 10, 120, 44), 34.0))
    parsed = lines[0].words[0]
    assert parsed.text == "Hello"
    assert parsed.char_lefts == (10, 24, 38, 52, 66)


# -- spacing reconstruction ---------------------------------------------------


def test_join_words_preserves_multiple_spaces() -> None:
    double = [make_word("Hello", 0, width=50), make_word("world", 77, width=50)]
    single = [make_word("Hello", 0, width=50), make_word("world", 64, width=50)]
    assert _join_words(double, 44.0) == "Hello  world"
    assert _join_words(single, 44.0) == "Hello world"


def test_uniform_proportional_spacing() -> None:
    assert estimate_space_counts([13.2, 13.6, 13.9], 44.0) == [1, 1, 1]
    wide = estimate_space_counts([26.0, 26.3], 44.0)
    assert wide == [2, 2]


def test_mixed_proportional_ladder() -> None:
    gaps = [14.0, 27.0, 40.0, 53.0, 66.0]
    assert estimate_space_counts(gaps, 44.0) == [1, 2, 3, 4, 5]


def test_mixed_single_spaces_are_not_split() -> None:
    gaps = [13.5, 12.0, 15.8, 12.4, 14.9]
    assert estimate_space_counts(gaps, 45.0) == [1, 1, 1, 1, 1]


def test_char_pitch_stats_and_monospace_detection() -> None:
    word = make_word(
        "Hello", 0, width=140, char_lefts=(0, 30, 60, 90, 120)
    )
    cv, pitch = _char_pitch_stats([word])
    assert pitch == pytest.approx(30.0)
    assert cv == pytest.approx(0.0, abs=1e-6)
    assert _looks_monospace(48.0, cv, pitch)

    short = make_word("hi", 0, width=50, char_lefts=(0, 30))
    assert _char_pitch_stats([short]) == (None, None)


def test_monospace_spacing_uses_char_pitch() -> None:
    assert estimate_space_counts([30.0, 62.0, 92.0], 48.0, char_cv=0.04, char_pitch=30.0) == [
        1,
        2,
        3,
    ]
    assert estimate_space_counts([62.0, 62.0], 48.0, char_cv=0.04, char_pitch=30.0) == [2, 2]
    assert estimate_space_counts([30.0, 31.0], 48.0, char_cv=0.04, char_pitch=30.0) == [1, 1]

    # Wide char-advance dispersion means the text is proportional, not monospace.
    proportional = estimate_space_counts([13.2, 13.6, 13.9], 44.0, char_cv=0.4, char_pitch=20.0)
    assert proportional == [1, 1, 1]


# -- layout reconstruction ----------------------------------------------------


def test_merge_visual_lines_fragments_and_join() -> None:
    first = make_line([make_word("Hello", 10, top=12, width=80, height=34)])
    second = make_line([make_word("world", 110, top=13, width=80, height=34)])
    merged = _merge_visual_lines([second, first])

    assert len(merged) == 1
    assert [word.text for word in merged[0].words] == ["Hello", "world"]
    assert build_layout([second, first]).text == "Hello world"


def test_layout_inserts_blank_lines_and_indentation() -> None:
    specs = [
        (10, 100, "One"),
        (70, 100, "Two"),
        (130, 100, "Three"),
        (250, 130, "Four"),
    ]
    raw_lines = [
        make_line([make_word(text, left, top=top, width=50, height=30)], x_size=50.0)
        for top, left, text in specs
    ]

    layout = build_layout(raw_lines)

    assert layout.text == "One\nTwo\nThree\n\n  Four"
    assert layout.line_count == 4
    assert layout.word_count == 4
    assert layout.average_confidence == pytest.approx(95.0)
    assert layout.median_x_size == pytest.approx(50.0)


def test_reconstruct_text_orders_lines_and_handles_textfloat() -> None:
    first = hocr_line(
        "ocr_line",
        hocr_word("Alpha", (10, 10, 90, 44)) + hocr_word("line", (104, 10, 160, 44)),
        (10, 10, 160, 44),
        x_size=34.0,
    )
    floating = hocr_line(
        "ocr_textfloat",
        hocr_word("Beta", (10, 60, 90, 94)) + hocr_word("line", (104, 60, 160, 94)),
        (10, 60, 160, 94),
        x_size=34.0,
    )

    layout = reconstruct_text(floating + first)

    assert layout.text == "Alpha line\nBeta line"
    assert layout.line_count == 2
    assert layout.word_count == 4


def test_reconstruct_empty_hocr_returns_empty_layout() -> None:
    layout = reconstruct_text("<html><body></body></html>")
    assert layout.text == ""
    assert layout.word_count == 0
    assert layout.line_count == 0
    assert layout.average_confidence is None
    assert layout.median_x_size is None


# -- English filtering (keep digits, apostrophes and separators) --------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Hello,", ["Hello,"]),
        ("world!", ["world!"]),
        ("(test)", ["(test)"]),
        ("'quoted'?", ["'quoted'?"]),
        ("don't", ["don't"]),
        ("don\u2019t", ["don't"]),
        ("rock'n'roll", ["rock'n'roll"]),
        ("well-known", ["well-known"]),
        ("quick\u2014brown", ["quick\u2014brown"]),
        ("caf\u00e9", ["caf\u00e9"]),
        ("na\u00efve", ["na\u00efve"]),
        ("\uff21\uff22\uff23\uff11\uff12", ["ABC12"]),
        ("\u4f60\u597dWorld\uff0c\u4e16\u754c\uff01", ["World"]),
        ("abc123def", ["abc123def"]),
        ("123,456", ["123,456"]),
        ("2024-12-24", ["2024-12-24"]),
        ("3.14 100%", ["3.14", "100%"]),
        ("Hello\u4e16\u754c123", ["Hello", "123"]),
        ("\u2014\u2026\uff01", ["\u2014..."]),
        ("\u4e2d\u6587\u6d4b\u8bd5", []),
        ("\u4f60\u597d\uff0c\u4e16\u754c\uff01", []),
    ],
)
def test_clean_ocr_tokens_keeps_english_digits_and_punctuation(
    raw: str, expected: list[str]
) -> None:
    assert clean_ocr_tokens(raw) == expected


def test_layout_drops_chinese_and_low_confidence_words_but_keeps_punctuation() -> None:
    dirty = make_word("Hello,", 10, width=80, confidence=96.0)
    chinese = make_word("\u4e2d\u6587", 100, width=50, confidence=99.0)
    english = make_word("world!", 170, width=80, confidence=84.0)
    garbage = make_word("SRR", 270, width=50, confidence=30.0)
    raw_lines = [make_line([dirty, chinese, english, garbage], x_size=44.0)]

    layout = build_layout(raw_lines)

    assert layout.text == "Hello, world!"
    assert layout.word_count == 2
    assert layout.line_count == 1
    assert layout.average_confidence == pytest.approx(90.0)
    assert layout.median_x_size == pytest.approx(44.0)


def test_layout_keeps_multiple_spaces_inside_filtered_line() -> None:
    first = make_word("Hello,", 0, width=50)
    second = make_word("world!", 77, width=50)
    layout = build_layout([make_line([first, second], x_size=44.0)])
    assert layout.text == "Hello,  world!"
    assert layout.word_count == 2


def test_layout_drops_question_mark_placeholders_for_chinese_glyphs() -> None:
    hello = make_word("Hello", 0, width=60)
    placeholder = make_word("??", 74, width=24, confidence=88.0)
    world = make_word("world", 112, width=60)
    layout = build_layout([make_line([hello, placeholder, world], x_size=44.0)])
    assert layout.text == "Hello world"
    assert layout.word_count == 2


def test_layout_preserves_apostrophes_hyphens_dashes_and_numbers() -> None:
    apostrophe = make_word("Don\u2019t", 0, width=70)
    compound = make_word("well-known", 84, width=120)
    number = make_word("2024-12-24", 218, width=120)
    dash = make_word("\u2014", 352, width=20)
    last = make_word("stop!", 386, width=50)
    layout = build_layout(
        [make_line([apostrophe, compound, number, dash, last], x_size=44.0)]
    )
    assert layout.text == "Don't well-known 2024-12-24 — stop!"
    assert layout.word_count == 5


def test_layout_keeps_digits_and_separators_inside_english_line() -> None:
    hello = make_word("Hello", 0, width=60, confidence=95.0)
    number = make_word("123", 74, width=36, confidence=70.0)
    percent = make_word("100%", 124, width=60, confidence=96.0)
    amp = make_word("&", 198, width=20, confidence=92.0)
    world = make_word("world", 232, width=60, confidence=95.0)
    layout = build_layout(
        [make_line([hello, number, percent, amp, world], x_size=44.0)]
    )
    assert layout.text == "Hello 123 100% & world"
    assert layout.word_count == 5


def test_layout_keeps_confident_number_only_line() -> None:
    date = make_word("2024-12-24", 10, width=120, confidence=94.0)
    ratio = make_word("3.14", 144, width=50, confidence=96.0)
    layout = build_layout([make_line([date, ratio], x_size=44.0)])
    assert layout.text == "2024-12-24 3.14"
    assert layout.word_count == 2
    assert layout.average_confidence == pytest.approx(95.0)


@pytest.mark.parametrize(
    ("text", "confidence"),
    [
        ("999999", 93.0),
        ("299", 88.0),
        ("=", 85.0),
        ("??", 89.0),
        ("SRRSRET!", 46.0),
    ],
)
def test_layout_drops_unanchored_number_symbol_and_low_confidence_noise(
    text: str, confidence: float
) -> None:
    layout = build_layout(
        [make_line([make_word(text, 10, confidence=confidence)], x_size=44.0)]
    )
    assert layout.text == ""
    assert layout.word_count == 0
    assert layout.line_count == 0
    assert layout.average_confidence is None
    assert layout.median_x_size is None


def test_layout_removes_lines_without_english_and_recomputes_metadata() -> None:
    raw_lines = [
        make_line([make_word("Hello,", 10, top=10, confidence=96.0)], x_size=44.0),
        make_line(
            [
                make_word("\u4e2d\u6587", 10, top=70, confidence=99.0),
                make_word("\u2014\u2014", 80, top=70, confidence=99.0),
            ],
            x_size=44.0,
        ),
        make_line([make_word("World!", 10, top=130, confidence=84.0)], x_size=44.0),
        make_line([make_word("SRR", 10, top=190, confidence=35.0)], x_size=44.0),
    ]

    layout = build_layout(raw_lines)

    assert layout.text == "Hello,\nWorld!"
    assert layout.word_count == 2
    assert layout.line_count == 2
    assert layout.average_confidence == pytest.approx(90.0)


def test_layout_with_only_chinese_or_low_confidence_noise_is_empty() -> None:
    raw_lines = [
        make_line([make_word("\u4e2d\u6587", 10, confidence=99.0)], x_size=44.0),
        make_line([make_word("=", 10, top=70, confidence=85.0)], x_size=44.0),
    ]
    layout = build_layout(raw_lines)
    assert layout.text == ""
    assert layout.word_count == 0
    assert layout.line_count == 0
    assert layout.average_confidence is None
    assert layout.median_x_size is None


def test_layout_preserves_monospace_spacing_after_filtering() -> None:
    first = make_word(
        "Hello", 0, width=150, char_lefts=(0, 30, 60, 90, 120)
    )
    second = make_word(
        "world", 210, width=150, char_lefts=(210, 240, 270, 300, 330)
    )
    layout = build_layout([make_line([first, second], x_size=48.0)])
    assert layout.text == "Hello  world"


def test_layout_does_not_treat_filtered_prefix_as_indentation() -> None:
    first_line = make_line(
        [
            make_word("\u4f60\u597d", 10, top=10, width=70, confidence=99.0),
            make_word("Hello", 100, top=10, width=80),
            make_word("World", 195, top=10, width=80),
        ],
        x_size=44.0,
    )
    second_line = make_line(
        [
            make_word("Hello", 10, top=70, width=80),
            make_word("World", 105, top=70, width=80),
        ],
        x_size=44.0,
    )

    layout = build_layout([first_line, second_line])

    assert layout.text == "Hello World\nHello World"
    assert layout.word_count == 4
    assert layout.line_count == 2


def test_layout_requires_higher_confidence_for_short_tokens() -> None:
    raw_line = make_line(
        [
            make_word("m", 10, width=30, confidence=79.0),
            make_word("English", 50, width=130, confidence=60.0),
            make_word("NNN", 190, width=60, confidence=65.0),
            make_word("to", 260, width=30, confidence=80.0),
        ],
        x_size=44.0,
    )

    layout = build_layout([raw_line])

    assert layout.text == "English to"
    assert layout.word_count == 2
    assert layout.average_confidence == pytest.approx(70.0)



