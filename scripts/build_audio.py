"""Pre-generate dictation audio for all word banks and announcement prompts.

Usage:
    .venv\\Scripts\\python.exe scripts\\build_audio.py [--force]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app import config, tts, word_banks  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="预生成英语默写音频缓存")
    parser.add_argument(
        "--force",
        action="store_true",
        help="忽略已有缓存，重新生成全部单词音频",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    status = tts.get_status()
    if not status.ready:
        print(f"[错误] TTS 未就绪：{status.message}", file=sys.stderr)
        return 1

    banks = word_banks.get_source().list_banks()
    if not banks:
        print("[错误] 未找到任何词库，请检查 data/word_banks。", file=sys.stderr)
        return 1

    print(f"Piper 引擎：{status.engine} / 语音：{status.voice}")
    print(f"缓存目录：{config.TTS_CACHE_DIR}")

    started = time.perf_counter()
    total_words = 0
    generated_words = 0

    for bank in banks:
        before = sum(1 for word in bank.words if tts.is_valid_wav(tts.word_cache_path(word)))
        tts.build_words_audio(bank.words, force=args.force)
        after = sum(1 for word in bank.words if tts.is_valid_wav(tts.word_cache_path(word)))
        total_words += len(bank.words)
        generated_words += len(bank.words) - before if not args.force else len(bank.words)
        print(
            f"词库 {bank.id}（{bank.name}）：{len(bank.words)} 词，"
            f"有效音频 {after} 个"
        )

    prompts = tts.ensure_prompts()
    for kind, path in prompts.items():
        print(f"提示音 {kind}：{path.name}（{path.stat().st_size} 字节）")

    elapsed = time.perf_counter() - started
    print(
        f"完成：共检查 {total_words} 个单词，本次生成 {generated_words} 个，"
        f"耗时 {elapsed:.1f} 秒。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
