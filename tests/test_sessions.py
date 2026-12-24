from __future__ import annotations

from pathlib import Path

import pytest

from app import config, sessions, tts
from app.errors import (
    AudioNotFoundError,
    InvalidCountError,
    SessionExpiredError,
    SessionNotFoundError,
    TtsUnavailableError,
)
from app.word_banks import WordBank

WORDS = ("zebra", "quartz", "jungle", "violin", "castle", "planet", "garden", "silver", "bottle", "pencil")


def _bank(words: tuple[str, ...] = WORDS) -> WordBank:
    return WordBank(
        id="test-bank",
        name="测试词库",
        description="",
        language="en",
        version=1,
        words=words,
        source_path=Path("<memory>"),
    )


@pytest.fixture(autouse=True)
def clean_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    sessions.clear_all()
    monkeypatch.setattr(tts, "ensure_bank_audio", lambda words: None)
    yield
    sessions.clear_all()


def test_create_session_draws_unique_words_from_bank() -> None:
    session = sessions.create_session(_bank(), 5)
    assert session.bank_id == "test-bank"
    assert session.bank_name == "测试词库"
    assert len(session.expected_words) == 5
    assert len(set(session.expected_words)) == 5
    assert set(session.expected_words) <= set(WORDS)


def test_create_session_can_draw_whole_bank() -> None:
    session = sessions.create_session(_bank(), len(WORDS))
    assert set(session.expected_words) == set(WORDS)


@pytest.mark.parametrize("count", [0, -1, len(WORDS) + 1, 1000])
def test_create_session_rejects_out_of_range_count(count: int) -> None:
    with pytest.raises(InvalidCountError) as excinfo:
        sessions.create_session(_bank(), count)
    assert excinfo.value.code == "invalid_count"
    assert excinfo.value.status_code == 422


@pytest.mark.parametrize("count", [True, False, 1.5, "3", None])
def test_create_session_rejects_non_integer_count(count: object) -> None:
    with pytest.raises(InvalidCountError):
        sessions.create_session(_bank(), count)  # type: ignore[arg-type]


def test_create_session_ensures_audio_before_registering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested: list[tuple[str, ...]] = []

    def ensure(words):  # type: ignore[no-untyped-def]
        requested.append(tuple(words))
        raise TtsUnavailableError()

    monkeypatch.setattr(tts, "ensure_bank_audio", ensure)
    with pytest.raises(TtsUnavailableError):
        sessions.create_session(_bank(), 3)
    assert len(requested) == 1
    assert len(requested[0]) == 3
    # No half-created session may remain registered after a TTS failure.
    assert sessions._sessions == {}


def test_playback_plan_includes_words_and_urls() -> None:
    session = sessions.create_session(_bank(), 4)
    plan = sessions.build_playback_plan(session)
    assert plan["session_id"] == session.id
    assert plan["bank"] == {"id": "test-bank", "name": "测试词库"}
    assert plan["total"] == 4
    assert plan["repeats"] == config.DICTATION_REPEATS == 3
    assert plan["repeat_gap_ms"] == 3000
    assert plan["word_gap_ms"] == 3000
    assert plan["announcements"] == {
        "start_url": "/api/tts/prompts/start",
        "finish_url": "/api/tts/prompts/finish",
    }
    assert len(plan["items"]) == 4
    for index, item in enumerate(plan["items"]):
        assert item == {
            "index": index,
            "word": session.expected_words[index],
            "audio_url": f"/api/dictation-sessions/{session.id}/audio/{index}",
        }
        assert session.expected_words[index] not in item["audio_url"]


def test_get_audio_word_resolves_index() -> None:
    session = sessions.create_session(_bank(), 3)
    for index, word in enumerate(session.expected_words):
        assert sessions.get_audio_word(session.id, index) == word


@pytest.mark.parametrize("index", [-1, 3, 99, True, 1.5])
def test_get_audio_word_rejects_invalid_index(index: object) -> None:
    session = sessions.create_session(_bank(), 3)
    with pytest.raises(AudioNotFoundError) as excinfo:
        sessions.get_audio_word(session.id, index)  # type: ignore[arg-type]
    assert excinfo.value.code == "not_found"
    assert excinfo.value.status_code == 404


def test_missing_session_returns_not_found() -> None:
    with pytest.raises(SessionNotFoundError) as excinfo:
        sessions.get_session("does-not-exist")
    assert excinfo.value.code == "session_not_found"
    with pytest.raises(SessionNotFoundError):
        sessions.get_session("")


def test_session_expires_after_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = {"now": 1000.0}
    monkeypatch.setattr(sessions, "_now", lambda: clock["now"])
    monkeypatch.setattr(config, "SESSION_TTL_SECONDS", 60)

    session = sessions.create_session(_bank(), 2)
    clock["now"] = 1059.0
    assert sessions.get_session(session.id).id == session.id
    clock["now"] = 1061.0

    with pytest.raises(SessionExpiredError) as excinfo:
        sessions.get_session(session.id)
    assert excinfo.value.code == "session_expired"
    assert excinfo.value.status_code == 404
    # Expired ids are remembered so subsequent lookups keep reporting expiry.
    with pytest.raises(SessionExpiredError):
        sessions.get_session(session.id)


def test_cleanup_expired_removes_old_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = {"now": 500.0}
    monkeypatch.setattr(sessions, "_now", lambda: clock["now"])
    monkeypatch.setattr(config, "SESSION_TTL_SECONDS", 10)

    first = sessions.create_session(_bank(), 1)
    clock["now"] = 515.0
    # Creating a session sweeps expired sessions as a side effect.
    second = sessions.create_session(_bank(), 1)
    with pytest.raises(SessionExpiredError):
        sessions.get_session(first.id)
    assert sessions.get_session(second.id).id == second.id
    assert sessions.cleanup_expired() == 0

    clock["now"] = 530.0
    assert sessions.cleanup_expired() == 1
    with pytest.raises(SessionExpiredError):
        sessions.get_session(second.id)


def test_mark_graded_increments_counter(monkeypatch: pytest.MonkeyPatch) -> None:
    session = sessions.create_session(_bank(), 2)
    assert session.graded_count == 0
    sessions.mark_graded(session.id)
    sessions.mark_graded(session.id)
    assert sessions.get_session(session.id).graded_count == 2
    # Unknown session ids are ignored rather than raising.
    sessions.mark_graded("missing")


def test_clear_all_removes_sessions() -> None:
    session = sessions.create_session(_bank(), 2)
    sessions.clear_all()
    with pytest.raises(SessionNotFoundError):
        sessions.get_session(session.id)
