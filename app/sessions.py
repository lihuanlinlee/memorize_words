"""In-memory dictation sessions (no database, no persistence)."""

from __future__ import annotations

import random
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable

from app import config, tts
from app.errors import (
    AudioNotFoundError,
    InvalidCountError,
    SessionExpiredError,
    SessionNotFoundError,
)
from app.word_banks import WordBank

_MAX_TRACKED_EXPIRED = 1024


@dataclass(slots=True)
class DictationSession:
    id: str
    bank_id: str
    bank_name: str
    expected_words: tuple[str, ...]
    created_at: float
    graded_count: int = 0


_lock = threading.RLock()
_sessions: dict[str, DictationSession] = {}
_expired_ids: OrderedDict[str, None] = OrderedDict()
_rng = random.Random()
_now: Callable[[], float] = time.monotonic


def _remember_expired_locked(session_id: str) -> None:
    _expired_ids[session_id] = None
    _expired_ids.move_to_end(session_id)
    while len(_expired_ids) > _MAX_TRACKED_EXPIRED:
        _expired_ids.popitem(last=False)


def _expire_locked(session_id: str) -> None:
    _sessions.pop(session_id, None)
    _remember_expired_locked(session_id)


def cleanup_expired(*, now: float | None = None) -> int:
    """Remove sessions older than the configured TTL; return removed count."""

    current = _now() if now is None else now
    with _lock:
        expired = [
            session_id
            for session_id, session in _sessions.items()
            if current - session.created_at > config.SESSION_TTL_SECONDS
        ]
        for session_id in expired:
            _expire_locked(session_id)
        return len(expired)


def create_session(bank: WordBank, count: int) -> DictationSession:
    """Create a session by drawing *count* unique random words from *bank*.

    Audio for the selected words is ensured before the session is registered;
    a TTS failure therefore leaves no half-created session behind.
    """

    total = len(bank.words)
    if isinstance(count, bool) or not isinstance(count, int):
        raise InvalidCountError("背诵数量必须是整数。")
    if count < 1 or count > total:
        raise InvalidCountError(f"背诵数量需在 1 到 {total} 之间。")

    cleanup_expired()
    selected = tuple(_rng.sample(list(bank.words), count))

    # Generate any missing cache entries up-front so playback does not stall.
    tts.ensure_bank_audio(selected)

    with _lock:
        session_id = secrets.token_urlsafe(16)
        while session_id in _sessions:
            session_id = secrets.token_urlsafe(16)
        session = DictationSession(
            id=session_id,
            bank_id=bank.id,
            bank_name=bank.name,
            expected_words=selected,
            created_at=_now(),
        )
        _sessions[session_id] = session
        return session


def get_session(session_id: str) -> DictationSession:
    """Return a live session or raise not-found / expired errors."""

    if not isinstance(session_id, str) or not session_id:
        raise SessionNotFoundError()

    current = _now()
    with _lock:
        expired = [
            sid
            for sid, session in _sessions.items()
            if current - session.created_at > config.SESSION_TTL_SECONDS
        ]
        for sid in expired:
            _expire_locked(sid)

        session = _sessions.get(session_id)
        if session is not None:
            return session
        if session_id in _expired_ids:
            raise SessionExpiredError()
        raise SessionNotFoundError()


def get_audio_word(session_id: str, index: int) -> str:
    """Resolve a session audio index to its word."""

    session = get_session(session_id)
    if (
        isinstance(index, bool)
        or not isinstance(index, int)
        or index < 0
        or index >= len(session.expected_words)
    ):
        raise AudioNotFoundError()
    return session.expected_words[index]


def mark_graded(session_id: str) -> None:
    """Record that a session was graded (best effort, in-memory only)."""

    with _lock:
        session = _sessions.get(session_id)
        if session is not None:
            session.graded_count += 1


def build_playback_plan(session: DictationSession) -> dict[str, Any]:
    """Public session response with ordered words for on-screen display."""

    return {
        "session_id": session.id,
        "bank": {"id": session.bank_id, "name": session.bank_name},
        "total": len(session.expected_words),
        "repeats": config.DICTATION_REPEATS,
        "repeat_gap_ms": config.DICTATION_REPEAT_GAP_MS,
        "word_gap_ms": config.DICTATION_WORD_GAP_MS,
        "announcements": {
            "start_url": "/api/tts/prompts/start",
            "finish_url": "/api/tts/prompts/finish",
        },
        "items": [
            {
                "index": index,
                "word": session.expected_words[index],
                "audio_url": f"/api/dictation-sessions/{session.id}/audio/{index}",
            }
            for index in range(len(session.expected_words))
        ],
    }


def clear_all() -> None:
    """Clear all sessions (used by tests)."""

    with _lock:
        _sessions.clear()
        _expired_ids.clear()
