"""Parse Tesseract hOCR output and rebuild text as close to the image as possible.

Tesseract's plain-text output collapses runs of spaces and may split a visual
line into several blocks.  We therefore read the hOCR word boxes and rebuild:

* spacing between words on a line (including multiple spaces),
* visual lines (merging fragments that overlap vertically),
* blank lines from the vertical rhythm between lines,
* leading indentation from the dominant left margin.
"""

from __future__ import annotations

import math
import re
import statistics
import string
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Final

_BBOX_RE: Final = re.compile(r"\bbbox\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\b")
_X_SIZE_RE: Final = re.compile(r"\bx_size\s+([0-9]+(?:\.[0-9]+)?)")
_X_WCONF_RE: Final = re.compile(r"\bx_wconf\s+(-?[0-9]+(?:\.[0-9]+)?)")
_X_BBOXES_RE: Final = re.compile(r"\bx_bboxes\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)")

LINE_CLASSES: Final = frozenset(
    {
        "ocr_line",
        "ocr_textline",
        # Tesseract emits these for lines it classifies as floating text,
        # headers, captions or footers; they still carry word boxes.
        "ocr_textfloat",
        "ocr_header",
        "ocr_caption",
        "ocr_footer",
    }
)

MAX_SPACES_PER_GAP: Final = 64
MAX_LEADING_SPACES: Final = 12
MAX_BLANK_LINES: Final = 3
LINE_MERGE_OVERLAP: Final = 0.5
BLANK_LINE_FACTOR: Final = 1.45
MIN_CHAR_PITCH_SAMPLES: Final = 4

# The English model cannot read Chinese, but it still emits Latin/digit/symbol
# guesses for CJK glyphs (very often ``??``).  We keep all genuine English
# content -- letters, digits, apostrophes, hyphens/dashes and punctuation --
# and only strip CJK text and low-confidence noise:
# * letter tokens need >=50% confidence; short ones (1-3 letters) need >=80%
#   because garbled single Chinese strokes can score up to ~79%;
# * digits/punctuation are kept freely inside a line that contains a confident
#   English word (or a confident number); on a line with no English at all,
#   only a digit token scoring >=94% can anchor it (real numbers score 94-96,
#   pure-Chinese noise peaks at 93 in our font/size survey).
MIN_ENGLISH_WORD_CONFIDENCE: Final = 50.0
MIN_SHORT_ENGLISH_WORD_CONFIDENCE: Final = 80.0
SHORT_ENGLISH_WORD_LENGTH: Final = 3
MIN_DIGIT_ONLY_CONFIDENCE: Final = 94.0
_APOSTROPHE_TRANSLATION: Final = str.maketrans(
    {
        "\u2019": "'",
        "\u2018": "'",
        "\u201b": "'",
        "\u02bc": "'",
        "\u2032": "'",
        "\u00b4": "'",
        "`": "'",
        "\uff07": "'",
    }
)
_FULLWIDTH_ALNUM_RANGES: Final = (
    (0xFF10, 0xFF19),
    (0xFF21, 0xFF3A),
    (0xFF41, 0xFF5A),
)
_CJK_RANGES: Final = (
    (0x2E80, 0x2EFF),  # CJK radicals supplement
    (0x2F00, 0x2FDF),  # Kangxi radicals
    (0x3000, 0x303F),  # CJK symbols and punctuation
    (0x3040, 0x30FF),  # Hiragana and Katakana
    (0x3100, 0x312F),  # Bopomofo
    (0x3190, 0x31FF),  # Kanbun, Bopomofo extended, ...
    (0x3200, 0x4DBF),  # Enclosed CJK, CJK compatibility, extension A
    (0x4E00, 0x9FFF),  # CJK unified ideographs
    (0xA960, 0xA97F),  # Hangul Jamo extended-A
    (0xAC00, 0xD7FF),  # Hangul syllables and Jamo extended-B
    (0xF900, 0xFAFF),  # CJK compatibility ideographs
    (0xFE10, 0xFE1F),  # Vertical forms
    (0xFE30, 0xFE4F),  # CJK compatibility forms
    (0xFE50, 0xFE6F),  # Small form variants
    (0xFF00, 0xFFEF),  # Halfwidth and fullwidth forms
    (0x1B000, 0x1B2FF),  # Kana supplement / extended
    (0x20000, 0x323AF),  # CJK extensions B+
)
# Non-ASCII symbols that are meaningful in English/numeric text and survive
# NFKC; other symbols (e.g. the (R)/(C) marks) are treated as noise.
_EXTRA_SYMBOLS: Final = frozenset("°")

# Spacing classification (calibrated on Tesseract hOCR output).
MONO_CV_MAX: Final = 0.155
MONO_PITCH_MIN: Final = 0.45
MONO_PITCH_MAX: Final = 0.85
UNIFORM_GAP_TOLERANCE: Final = 0.22
MONO_SINGLE_SPACE_MAX: Final = 1.85
PROP_SINGLE_SPACE_MAX: Final = 0.56
PROP_UNIFORM_CENTER: Final = 0.36
PROP_UNIFORM_STEP: Final = 0.28
SINGLE_LINE_MEDIAN_FRACTION: Final = 0.35
SINGLE_LINE_FACTOR: Final = 0.24
LOW_CLUSTER_TOLERANCE: Final = 0.14
SPACE_UNIT_PRIOR: Final = 0.30
SPACE_UNIT_MIN: Final = 0.16
SPACE_UNIT_MAX: Final = 0.50
SPACE_UNIT_SEARCH_STEPS: Final = 120
SPACE_UNIT_PRIOR_WEIGHT: Final = 0.30


@dataclass(slots=True)
class RawWord:
    text: str
    left: int
    top: int
    right: int
    bottom: int
    confidence: float
    char_lefts: tuple[int, ...] = ()
    # Set when earlier OCR content was filtered out (or this word is a fragment
    # of one raw token); the gap before it should be exactly one space instead
    # of being estimated from the now-misleading word boxes.
    force_single_space: bool = False


@dataclass(slots=True)
class RawLine:
    left: int
    top: int
    right: int
    bottom: int
    x_size: float
    words: list[RawWord] = field(default_factory=list)


@dataclass(slots=True)
class VisualLine:
    left: int
    top: int
    right: int
    bottom: int
    x_size: float
    words: list[RawWord]


@dataclass(slots=True)
class HocrLayout:
    text: str
    average_confidence: float | None
    word_count: int
    line_count: int
    median_x_size: float | None


def _parse_bbox(title: str) -> tuple[int, int, int, int] | None:
    match = _BBOX_RE.search(title)
    if match is None:
        return None
    left, top, right, bottom = (int(value) for value in match.groups())
    if right < left:
        left, right = right, left
    if bottom < top:
        top, bottom = bottom, top
    return left, top, right, bottom


def _parse_x_size(title: str) -> float | None:
    match = _X_SIZE_RE.search(title)
    if match is None:
        return None
    value = float(match.group(1))
    return value if value > 0 else None


def _parse_x_wconf(title: str) -> float:
    match = _X_WCONF_RE.search(title)
    if match is None:
        return 0.0
    return float(match.group(1))


class _HocrParser(HTMLParser):
    """Collect raw hOCR lines and words; tolerant of entities and nested spans."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[RawLine] = []
        self._span_roles: list[str] = []
        self._current_line: RawLine | None = None
        self._word_parts: list[str] | None = None
        self._word_bbox: tuple[int, int, int, int] | None = None
        self._word_confidence: float = 0.0
        self._word_char_lefts: list[int] = []

    # -- line/word lifecycle -------------------------------------------------

    def _finish_word(self) -> None:
        if self._word_parts is None:
            return
        parts = self._word_parts
        bbox = self._word_bbox
        confidence = self._word_confidence
        char_lefts = tuple(self._word_char_lefts)
        self._word_parts = None
        self._word_bbox = None
        self._word_confidence = 0.0
        self._word_char_lefts = []

        if bbox is None or self._current_line is None:
            return
        # With char boxes each data chunk is one character (possibly surrounded
        # by pretty-printing whitespace); without them the whole word arrives in
        # one chunk.  Strip the markup whitespace but never insert separators.
        text = "".join(parts)
        if not text:
            return
        left, top, right, bottom = bbox
        self._current_line.words.append(
            RawWord(
                text=text,
                left=left,
                top=top,
                right=right,
                bottom=bottom,
                confidence=confidence,
                char_lefts=char_lefts,
            )
        )

    def _finish_line(self) -> None:
        self._finish_word()
        line = self._current_line
        self._current_line = None
        if line is not None and line.words:
            self.lines.append(line)

    def _start_line(self, title: str) -> None:
        if self._current_line is not None:
            self._finish_line()
        bbox = _parse_bbox(title)
        if bbox is None:
            return
        left, top, right, bottom = bbox
        x_size = _parse_x_size(title)
        if x_size is None:
            x_size = max(1.0, (bottom - top) * 0.75)
        self._current_line = RawLine(
            left=left, top=top, right=right, bottom=bottom, x_size=x_size
        )

    # -- HTMLParser callbacks ------------------------------------------------

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        if tag != "span":
            return
        attributes = {name.lower(): (value or "") for name, value in attrs}
        classes = set(attributes.get("class", "").split())
        title = attributes.get("title", "")

        if "ocrx_word" in classes:
            if self._current_line is None:
                self._span_roles.append("ignored_word")
                return
            if self._word_parts is not None:
                self._finish_word()
            self._span_roles.append("word")
            self._word_parts = []
            self._word_char_lefts = []
            self._word_bbox = _parse_bbox(title)
            self._word_confidence = _parse_x_wconf(title)
            return

        if "ocrx_cinfo" in classes:
            self._span_roles.append("cinfo")
            if self._word_parts is not None:
                match = _X_BBOXES_RE.search(title)
                if match is not None:
                    self._word_char_lefts.append(int(match.group(1)))
            return

        if classes & LINE_CLASSES:
            self._span_roles.append("line")
            self._start_line(title)
            return

        self._span_roles.append("other")

    def handle_endtag(self, tag: str) -> None:
        if tag != "span" or not self._span_roles:
            return
        role = self._span_roles.pop()
        if role == "word":
            self._finish_word()
        elif role == "line":
            self._finish_line()

    def handle_data(self, data: str) -> None:
        if self._word_parts is None:
            return
        chunk = data.strip()
        if chunk:
            self._word_parts.append(chunk)

    def close(self) -> None:
        super().close()
        if self._span_roles:
            self._span_roles.clear()
        self._finish_line()


def parse_hocr_lines(hocr_html: str) -> list[RawLine]:
    """Extract raw lines (with word boxes) from a Tesseract hOCR document."""

    parser = _HocrParser()
    parser.feed(hocr_html)
    parser.close()
    return parser.lines


# -- geometry helpers ---------------------------------------------------------


def _vertical_overlap_ratio(a_top: int, a_bottom: int, b_top: int, b_bottom: int) -> float:
    overlap = min(a_bottom, b_bottom) - max(a_top, b_top)
    if overlap <= 0:
        return 0.0
    smaller = min(a_bottom - a_top, b_bottom - b_top)
    if smaller <= 0:
        return 0.0
    return overlap / smaller


def _merge_visual_lines(raw_lines: list[RawLine]) -> list[VisualLine]:
    """Merge hOCR line fragments that belong to the same visual row."""

    groups: list[list[RawLine]] = []
    boxes: list[list[int]] = []  # [left, top, right, bottom] per group

    for line in sorted(raw_lines, key=lambda item: (item.top, item.left)):
        best_index = -1
        best_ratio = 0.0
        for index, box in enumerate(boxes):
            ratio = _vertical_overlap_ratio(box[1], box[3], line.top, line.bottom)
            if ratio >= LINE_MERGE_OVERLAP and ratio > best_ratio:
                best_index = index
                best_ratio = ratio

        if best_index < 0:
            groups.append([line])
            boxes.append([line.left, line.top, line.right, line.bottom])
        else:
            groups[best_index].append(line)
            box = boxes[best_index]
            box[0] = min(box[0], line.left)
            box[1] = min(box[1], line.top)
            box[2] = max(box[2], line.right)
            box[3] = max(box[3], line.bottom)

    visual_lines: list[VisualLine] = []
    for lines in groups:
        words = [word for line in lines for word in line.words]
        if not words:
            continue
        x_sizes = [line.x_size for line in lines if line.x_size > 0]
        left = min([*[line.left for line in lines], *[word.left for word in words]])
        top = min([*[line.top for line in lines], *[word.top for word in words]])
        right = max([*[line.right for line in lines], *[word.right for word in words]])
        bottom = max(
            [*[line.bottom for line in lines], *[word.bottom for word in words]]
        )
        if x_sizes:
            x_size = statistics.median(x_sizes)
        else:
            x_size = max(1.0, (bottom - top) * 0.75)
        words.sort(key=lambda word: (word.left, word.top, word.right))
        visual_lines.append(
            VisualLine(
                left=left,
                top=top,
                right=right,
                bottom=bottom,
                x_size=x_size,
                words=words,
            )
        )

    visual_lines.sort(key=lambda line: (line.top, line.left))
    return visual_lines


# -- English filtering --------------------------------------------------------


def _is_fullwidth_alnum(char: str) -> bool:
    code = ord(char)
    return any(start <= code <= end for start, end in _FULLWIDTH_ALNUM_RANGES)


def _is_cjk_char(char: str) -> bool:
    code = ord(char)
    return any(start <= code <= end for start, end in _CJK_RANGES)


def _keep_normalised_char(char: str) -> bool:
    """Return True for Latin letters, digits and Western punctuation."""

    if char.isascii():
        return char.isalnum() or char in string.punctuation
    if char.isspace() or _is_cjk_char(char):
        return False
    category = unicodedata.category(char)
    if category.startswith("M"):
        return False
    if char.isdigit():
        return True
    if category.startswith("P"):
        return True
    if char in _EXTRA_SYMBOLS:
        return True
    return category.startswith("L") and "LATIN" in unicodedata.name(char, "")


def _normalise_for_english(text: str) -> str:
    """Drop CJK text and compatibility noise while preserving English content.

    CJK characters and fullwidth punctuation are removed before NFKC
    normalisation so that Chinese punctuation such as ``，`` or ``！`` cannot
    turn into ASCII punctuation.  Fullwidth Latin letters/digits and
    compatibility forms (``ﬁ``, ``…``, ``“”`` ...) are then normalised; Latin
    accents, digits, apostrophes, hyphens/dashes and punctuation are kept.
    """

    translated = text.translate(_APOSTROPHE_TRANSLATION)
    prefiltered: list[str] = []
    for char in translated:
        if char.isascii():
            prefiltered.append(char)
        elif _is_fullwidth_alnum(char):
            prefiltered.append(chr(ord(char) - 0xFEE0))
        elif _is_cjk_char(char):
            prefiltered.append(" ")
        else:
            prefiltered.append(char)
    normalised = unicodedata.normalize("NFKC", "".join(prefiltered))
    return "".join(
        char if _keep_normalised_char(char) else " " for char in normalised
    )


def clean_ocr_tokens(text: str) -> list[str]:
    """Clean one raw OCR token and split it into English-preserving tokens.

    Chinese/CJK characters act as separators, while English letters, digits,
    apostrophes, hyphens/dashes, punctuation and other separators are kept
    unchanged (apart from compatibility normalisation such as ``’`` -> ``'``).
    """

    return _normalise_for_english(text).split()


def _latin_letter_count(token: str) -> int:
    return sum(
        1
        for char in token
        if char.isalpha() and "LATIN" in unicodedata.name(char, "")
    )


def _is_confident_english_token(token: str, confidence: float) -> bool:
    letters = _latin_letter_count(token)
    if letters == 0:
        return False
    if letters <= SHORT_ENGLISH_WORD_LENGTH:
        return confidence >= MIN_SHORT_ENGLISH_WORD_CONFIDENCE
    return confidence >= MIN_ENGLISH_WORD_CONFIDENCE


def _is_question_placeholder(token: str) -> bool:
    """Tesseract renders unreadable CJK glyphs as ``?``/``??``; drop those."""

    return bool(token) and all(char == "?" for char in token)


def _has_digit(token: str) -> bool:
    return any(char.isdigit() for char in token)


@dataclass(slots=True)
class _TokenCandidate:
    source: RawWord
    text: str
    exact: bool
    first_segment: bool


def _filter_english_lines(visual_lines: list[VisualLine]) -> list[VisualLine]:
    """Keep English content (letters, digits, punctuation) and drop CJK noise.

    A line is kept when it has a confident English word, or a confident digit
    token (for images that contain only numbers).  Inside a kept line, digits
    and punctuation are preserved; pure ``?`` runs produced for Chinese glyphs
    are dropped, and the original line box is retained so filtered prefixes do
    not turn surviving words into indentation.
    """

    filtered: list[VisualLine] = []
    for line in visual_lines:
        candidates: list[_TokenCandidate] = []
        for word in line.words:
            tokens = clean_ocr_tokens(word.text)
            if not tokens:
                candidates.append(_TokenCandidate(word, "", False, False))
                continue
            exact = len(tokens) == 1 and tokens[0] == word.text
            for index, token in enumerate(tokens):
                candidates.append(
                    _TokenCandidate(word, token, exact, index == 0)
                )

        has_alpha_anchor = any(
            item.text
            and _is_confident_english_token(item.text, item.source.confidence)
            for item in candidates
        )
        has_digit_anchor = any(
            item.text
            and not _is_question_placeholder(item.text)
            and _latin_letter_count(item.text) == 0
            and _has_digit(item.text)
            and item.source.confidence >= MIN_DIGIT_ONLY_CONFIDENCE
            for item in candidates
        )
        if not (has_alpha_anchor or has_digit_anchor):
            continue

        kept: list[RawWord] = []
        dropped_since_kept = False
        for item in candidates:
            if not item.text:
                dropped_since_kept = True
                continue

            confidence = item.source.confidence
            letters = _latin_letter_count(item.text)
            if letters:
                accepted = _is_confident_english_token(item.text, confidence)
            elif _is_question_placeholder(item.text):
                accepted = False
            else:
                accepted = confidence >= MIN_ENGLISH_WORD_CONFIDENCE

            if not accepted:
                dropped_since_kept = True
                continue

            kept.append(
                RawWord(
                    text=item.text,
                    left=item.source.left,
                    top=item.source.top,
                    right=item.source.right,
                    bottom=item.source.bottom,
                    confidence=confidence,
                    char_lefts=item.source.char_lefts if item.exact else (),
                    force_single_space=bool(kept)
                    and (dropped_since_kept or not item.first_segment),
                )
            )
            dropped_since_kept = False

        if not kept:
            continue
        # Keep the original line box: when a line starts with filtered text
        # (e.g. Chinese), the surviving English words must not look indented.
        filtered.append(
            VisualLine(
                left=line.left,
                top=line.top,
                right=line.right,
                bottom=line.bottom,
                x_size=line.x_size,
                words=kept,
            )
        )
    return filtered


# -- spacing estimation -------------------------------------------------------


def _char_pitch_stats(words: list[RawWord]) -> tuple[float | None, float | None]:
    """Return (coefficient of variation, median pitch) of character advances.

    Tesseract char boxes give ink boxes; the left-to-left distance between two
    neighbouring characters inside a word is the advance of the first one.
    Monospace fonts have a near-constant advance (very low variation), while
    proportional fonts vary widely (narrow ``i`` versus wide ``m``).
    """

    pitches: list[float] = []
    for word in words:
        lefts = word.char_lefts
        for first, second in zip(lefts, lefts[1:]):
            pitch = float(second - first)
            if pitch > 0:
                pitches.append(pitch)
    if len(pitches) < MIN_CHAR_PITCH_SAMPLES:
        return None, None
    count = len(pitches)
    mean = sum(pitches) / count
    if mean <= 0:
        return None, None
    variance = sum((pitch - mean) ** 2 for pitch in pitches) / count
    return math.sqrt(variance) / mean, float(statistics.median(pitches))


def _looks_monospace(
    x_size: float, char_cv: float | None, char_pitch: float | None
) -> bool:
    if char_cv is None or char_pitch is None:
        return False
    return (
        char_cv <= MONO_CV_MAX
        and MONO_PITCH_MIN * x_size <= char_pitch <= MONO_PITCH_MAX * x_size
    )


def _low_gap_baseline(gaps: list[float], x_size: float) -> float:
    """Mean of the narrowest cluster of gaps (the single-space baseline)."""

    tolerance = max(1.0, LOW_CLUSTER_TOLERANCE * x_size)
    ordered = sorted(gaps)
    cluster = [ordered[0]]
    for value in ordered[1:]:
        if value - cluster[-1] <= tolerance:
            cluster.append(value)
        else:
            break
    return sum(cluster) / len(cluster)


def _estimate_mixed_space_unit(
    gaps: list[float], baseline: float, x_size: float
) -> float:
    """Fit the width of one extra space to a mixed-spacing line.

    Extra spaces widen a gap by whole multiples of the space advance, while
    glyph side bearings add a small per-pair offset.  A coarse lattice search
    around a 0.30 em prior finds the step that maps the gaps best; the prior
    keeps the estimate stable when only one wide gap is present.
    """

    prior = SPACE_UNIT_PRIOR * x_size
    deltas = [max(0.0, gap - baseline) for gap in gaps]
    low = SPACE_UNIT_MIN * x_size
    high = SPACE_UNIT_MAX * x_size
    best_score = math.inf
    best_unit = prior
    count = SPACE_UNIT_SEARCH_STEPS
    for index in range(count + 1):
        unit = low + (high - low) * index / count
        residual = 0.0
        for delta in deltas:
            steps = round(delta / unit)
            residual += (delta - steps * unit) ** 2
        score = residual / len(deltas) / (unit * unit)
        deviation = (unit - prior) / prior
        score += SPACE_UNIT_PRIOR_WEIGHT * deviation * deviation
        if score < best_score:
            best_score = score
            best_unit = unit
    return best_unit


def estimate_space_counts(
    gaps: list[float],
    x_size: float,
    *,
    char_cv: float | None = None,
    char_pitch: float | None = None,
) -> list[int]:
    """Estimate how many spaces separate each adjacent pair of words.

    Parameters
    ----------
    gaps:
        Horizontal gaps (``next.left - prev.right``) between adjacent words.
    x_size:
        Tesseract's hOCR line ``x_size`` (roughly the rendered font height).
    char_cv, char_pitch:
        Character-advance dispersion and median pitch of the line (from
        Tesseract's ``hocr_char_boxes`` output), used to recognise monospace
        text.  ``None`` falls back to proportional-font heuristics.
    """

    if not gaps:
        return []

    x_size = x_size if x_size > 0 else 1.0
    base = min(gaps)
    spread = max(gaps) - base
    monospace = _looks_monospace(x_size, char_cv, char_pitch)

    def clamp(count: int) -> int:
        return max(1, min(MAX_SPACES_PER_GAP, int(count)))

    # Uniform spacing: every gap is the same.  Decide between a single space
    # and a run of wide spaces.
    if spread <= max(1.0, UNIFORM_GAP_TOLERANCE * base):
        if monospace:
            # In monospace text a single space plus side bearings stays below
            # ~1.75 pitch; two spaces already exceed ~2.0 pitch.
            ratio = base / char_pitch
            if ratio <= MONO_SINGLE_SPACE_MAX:
                return [1] * len(gaps)
            return [clamp(round(ratio))] * len(gaps)
        ratio = base / x_size
        if ratio <= PROP_SINGLE_SPACE_MAX:
            return [1] * len(gaps)
        count = 1 + round((ratio - PROP_UNIFORM_CENTER) / PROP_UNIFORM_STEP)
        return [clamp(count)] * len(gaps)

    # Mixed spacing in monospace text: every extra space adds exactly one
    # pitch, so each gap can be classified on its own.
    if monospace:
        counts: list[int] = []
        for gap in gaps:
            ratio = gap / char_pitch
            if ratio <= MONO_SINGLE_SPACE_MAX:
                counts.append(1)
            else:
                counts.append(clamp(round(ratio)))
        return counts

    # Mixed spacing in proportional text: first rule out ordinary single
    # spacing whose gaps only vary because of glyph side bearings.
    center = statistics.median(gaps)
    tolerance = max(
        SINGLE_LINE_MEDIAN_FRACTION * center, SINGLE_LINE_FACTOR * x_size, 1.0
    )
    if max(abs(gap - center) for gap in gaps) <= tolerance:
        return [1] * len(gaps)

    baseline = _low_gap_baseline(gaps, x_size)
    unit = _estimate_mixed_space_unit(gaps, baseline, x_size)
    counts = []
    for gap in gaps:
        delta = gap - baseline
        if delta <= 0.5 * unit:
            counts.append(1)
        else:
            counts.append(clamp(1 + round(delta / unit)))
    return counts


def _join_words(words: list[RawWord], x_size: float) -> str:
    if len(words) == 1:
        return words[0].text
    gaps = [
        max(0.0, float(next_word.left - prev_word.right))
        for prev_word, next_word in zip(words, words[1:])
    ]
    # Forced gaps come from filtered-out tokens or punctuation splits: their
    # boxes no longer describe real spacing, so estimate only free gaps.
    free_indices = [
        index for index in range(len(gaps)) if not words[index + 1].force_single_space
    ]
    char_cv, char_pitch = _char_pitch_stats(words)
    free_counts = estimate_space_counts(
        [gaps[index] for index in free_indices],
        x_size,
        char_cv=char_cv,
        char_pitch=char_pitch,
    )
    counts = [1] * len(gaps)
    for index, count in zip(free_indices, free_counts):
        counts[index] = count
    parts = [words[0].text]
    for count, word in zip(counts, words[1:]):
        parts.append(" " * count)
        parts.append(word.text)
    return "".join(parts)


# -- layout reconstruction ----------------------------------------------------


def _find_body_left(visual_lines: list[VisualLine]) -> float | None:
    """Find the dominant left margin (the body text's left edge)."""

    if len(visual_lines) < 2:
        return None
    lefts = sorted(float(line.left) for line in visual_lines)
    median_x_size = statistics.median(line.x_size for line in visual_lines)
    tolerance = max(3.0, 0.35 * median_x_size)

    clusters: list[list[float]] = []
    for value in lefts:
        if clusters and value - clusters[-1][-1] <= tolerance:
            clusters[-1].append(value)
        else:
            clusters.append([value])

    best_cluster = clusters[0]
    for cluster in clusters[1:]:
        if len(cluster) > len(best_cluster) or (
            len(cluster) == len(best_cluster) and cluster[0] < best_cluster[0]
        ):
            best_cluster = cluster
    return float(statistics.median(best_cluster))


def build_layout(raw_lines: list[RawLine]) -> HocrLayout:
    """Rebuild text (with spacing and blank lines) from parsed hOCR lines."""

    visual_lines = _filter_english_lines(_merge_visual_lines(raw_lines))
    if not visual_lines:
        return HocrLayout(
            text="",
            average_confidence=None,
            word_count=0,
            line_count=0,
            median_x_size=None,
        )

    all_words = [word for line in visual_lines for word in line.words]
    word_count = len(all_words)
    average_confidence = (
        sum(word.confidence for word in all_words) / word_count
        if word_count
        else None
    )
    median_x_size = statistics.median(line.x_size for line in visual_lines)

    body_left = _find_body_left(visual_lines)

    # Typical distance between consecutive lines (25th percentile).
    steps = [
        float(next_line.top - line.top)
        for line, next_line in zip(visual_lines, visual_lines[1:])
        if next_line.top > line.top
    ]
    normal_step = 0.0
    if steps:
        ordered_steps = sorted(steps)
        normal_step = ordered_steps[max(0, (len(ordered_steps) - 1) // 4)]
        normal_step = max(1.0, normal_step)

    blocks: list[str] = []
    for index, line in enumerate(visual_lines):
        content = _join_words(line.words, line.x_size)

        if body_left is not None:
            unit = 0.30 * line.x_size
            offset = line.left - body_left
            if unit > 0 and offset > 0:
                lead = int(round(offset / unit))
                if 1 <= lead <= MAX_LEADING_SPACES:
                    content = " " * lead + content

        if index > 0 and normal_step > 0:
            previous = visual_lines[index - 1]
            spacing = line.top - previous.top
            if spacing > BLANK_LINE_FACTOR * normal_step:
                blanks = int(round(spacing / normal_step)) - 1
                blanks = max(1, min(MAX_BLANK_LINES, blanks))
                blocks.extend([""] * blanks)

        blocks.append(content)

    return HocrLayout(
        text="\n".join(blocks),
        average_confidence=average_confidence,
        word_count=word_count,
        line_count=len(visual_lines),
        median_x_size=median_x_size,
    )


def reconstruct_text(hocr_html: str) -> HocrLayout:
    """Convenience helper: parse hOCR and rebuild the text layout."""

    return build_layout(parse_hocr_lines(hocr_html))
