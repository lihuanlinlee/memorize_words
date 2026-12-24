from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import pytest

from app import config, tts
from app.errors import PromptNotFoundError, TtsUnavailableError


def _write_wav(path: Path, *, frames: int = 400) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(8000)
        writer.writeframes(b"\x00\x00" * frames)


@pytest.fixture()
def tts_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    exe = tmp_path / "piper.exe"
    exe.write_bytes(b"fake")
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"fake")
    model.with_name(model.name + ".json").write_text("{}", encoding="utf-8")
    cache = tmp_path / "cache"
    prompts = tmp_path / "prompts"
    cache.mkdir()
    prompts.mkdir()
    monkeypatch.setattr(config, "TTS_PIPER_EXE", exe)
    monkeypatch.setattr(config, "TTS_VOICE_EN", model)
    monkeypatch.setattr(config, "TTS_CACHE_DIR", cache)
    monkeypatch.setattr(config, "TTS_PROMPT_DIR", prompts)
    return {"exe": exe, "model": model, "cache": cache, "prompts": prompts}


def _fake_run(calls: list[dict[str, object]], *, returncode: int = 0, invalid: bool = False):
    def runner(command, **kwargs):  # type: ignore[no-untyped-def]
        stdin = kwargs.get("input", b"")
        lines = [line for line in stdin.decode("utf-8").splitlines() if line.strip()]
        outputs = []
        for line in lines:
            job = json.loads(line)
            destination = Path(job["output_file"])
            outputs.append(str(destination))
            if not invalid:
                _write_wav(destination)
        calls.append(
            {
                "command": list(command),
                "cwd": kwargs.get("cwd"),
                "outputs": outputs,
                "timeout": kwargs.get("timeout"),
                "texts": [json.loads(line)["text"] for line in lines],
            }
        )
        return subprocess.CompletedProcess(command, returncode, b"", b"")

    return runner


def test_word_cache_path_is_hashed_and_stable(tts_env: dict[str, Path]) -> None:
    first = tts.word_cache_path("apple")
    second = tts.word_cache_path("apple")
    other = tts.word_cache_path("banana")
    assert first == second
    assert first != other
    assert first.parent == tts_env["cache"]
    assert first.suffix == ".wav"
    assert "apple" not in first.name
    assert len(first.stem) == 32


def test_status_ready_when_engine_and_voice_exist(tts_env: dict[str, Path]) -> None:
    status = tts.get_status()
    assert status.ready is True
    assert status.engine == "Piper"
    assert status.voice == "voice"
    assert status.message is None
    assert tts.is_ready() is True


def test_missing_engine_reports_unavailable(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "TTS_PIPER_EXE", tts_env["exe"].with_name("missing.exe"))
    status = tts.get_status()
    assert status.ready is False
    assert "Piper" in (status.message or "")

    with pytest.raises(TtsUnavailableError) as excinfo:
        tts.get_word_audio_path("apple")
    assert excinfo.value.code == "tts_unavailable"
    assert excinfo.value.status_code == 503


def test_missing_voice_model_reports_unavailable(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "TTS_VOICE_EN", tts_env["model"].with_name("none.onnx"))
    status = tts.get_status()
    assert status.ready is False
    assert "语音模型" in (status.message or "")


def test_is_valid_wav_checks_content(tmp_path: Path) -> None:
    good = tmp_path / "good.wav"
    _write_wav(good)
    assert tts.is_valid_wav(good) is True
    assert tts.is_valid_wav(tmp_path / "missing.wav") is False
    empty = tmp_path / "empty.wav"
    empty.write_bytes(b"")
    assert tts.is_valid_wav(empty) is False
    junk = tmp_path / "junk.wav"
    junk.write_bytes(b"not a wav file" * 10)
    assert tts.is_valid_wav(junk) is False
    too_short = tmp_path / "short.wav"
    too_short.write_bytes(b"RIFF" + b"\x00" * 40)
    assert tts.is_valid_wav(too_short) is False


def test_build_word_audio_runs_piper_batch_and_caches(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(tts.subprocess, "run", _fake_run(calls))

    path = tts.build_word_audio("apple")
    assert path == tts.word_cache_path("apple")
    assert tts.is_valid_wav(path) is True
    assert len(calls) == 1
    call = calls[0]
    assert call["texts"] == ["apple"]
    temp_name = Path(str(call["outputs"][0])).name
    assert temp_name.startswith(".") and temp_name.endswith(".tmp.wav")
    assert call["command"][0] == str(tts_env["exe"])
    assert "--json-input" in call["command"]
    assert call["cwd"] == str(tts_env["exe"].parent)

    # Second call must hit the cache and not spawn Piper again.
    assert tts.get_word_audio_path("apple") == path
    assert len(calls) == 1


def test_build_words_audio_deduplicates_and_skips_cached(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(tts.subprocess, "run", _fake_run(calls))

    paths = tts.build_words_audio(["apple", "banana", "apple"])
    assert len(paths) == 2
    assert calls[0]["texts"] == ["apple", "banana"]

    tts.ensure_words_audio(["apple", "banana", "cherry"])
    assert len(calls) == 2
    assert calls[1]["texts"] == ["cherry"]

    tts.build_words_audio(["apple"], force=True)
    assert len(calls) == 3
    assert calls[2]["texts"] == ["apple"]


def test_run_piper_batch_raises_on_non_zero_exit(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(tts.subprocess, "run", _fake_run(calls, returncode=1))
    with pytest.raises(TtsUnavailableError) as excinfo:
        tts.build_word_audio("apple")
    assert excinfo.value.code == "tts_unavailable"
    assert not tts.word_cache_path("apple").exists()


def test_run_piper_batch_rejects_invalid_wav_output(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(tts.subprocess, "run", _fake_run(calls, invalid=True))
    with pytest.raises(TtsUnavailableError) as excinfo:
        tts.build_word_audio("apple")
    assert excinfo.value.status_code == 503
    assert not tts.word_cache_path("apple").exists()


def test_run_piper_batch_handles_timeout(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def timeout_runner(command, **kwargs):  # type: ignore[no-untyped-def]
        raise subprocess.TimeoutExpired(command, 1)

    monkeypatch.setattr(tts.subprocess, "run", timeout_runner)
    with pytest.raises(TtsUnavailableError, match="超时"):
        tts.build_word_audio("apple")


def test_run_piper_batch_handles_start_failure(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def oserror_runner(command, **kwargs):  # type: ignore[no-untyped-def]
        raise OSError("cannot start")

    monkeypatch.setattr(tts.subprocess, "run", oserror_runner)
    with pytest.raises(TtsUnavailableError, match="无法启动"):
        tts.build_word_audio("apple")


def test_prompt_path_whitelist(tts_env: dict[str, Path]) -> None:
    assert tts.prompt_path("start").name == "start.wav"
    assert tts.prompt_path("finish").name == "finish.wav"
    with pytest.raises(PromptNotFoundError) as excinfo:
        tts.prompt_path("../secret")
    assert excinfo.value.status_code == 404
    with pytest.raises(PromptNotFoundError):
        tts.get_prompt_audio_path("unknown")


def test_get_prompt_audio_path_prefers_valid_bundled_file(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    bundled = tts_env["prompts"] / "start.wav"
    _write_wav(bundled)

    def fail_runner(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("Piper must not run for a valid bundled prompt")

    monkeypatch.setattr(tts.subprocess, "run", fail_runner)
    assert tts.get_prompt_audio_path("start") == bundled


def test_prompt_falls_back_when_bundled_file_missing(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(tts.subprocess, "run", _fake_run(calls))

    path = tts.get_prompt_audio_path("finish")
    assert path.parent == tts_env["cache"] / "prompts"
    assert tts.is_valid_wav(path) is True
    assert len(calls) == 1
    assert "Dictation finished" in str(calls[0]["texts"][0])

    # Cached fallback is reused on next call.
    assert tts.get_prompt_audio_path("finish") == path
    assert len(calls) == 1


def test_ensure_prompts_returns_both_kinds(
    tts_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(tts.subprocess, "run", _fake_run(calls))
    paths = tts.ensure_prompts()
    assert set(paths) == {"start", "finish"}
    assert all(tts.is_valid_wav(path) for path in paths.values())
    assert len(calls) == 1
    assert len(calls[0]["texts"]) == 2
