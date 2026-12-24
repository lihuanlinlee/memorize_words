const CANCELLED = Symbol("dictation-cancelled");

function playerError(message, code) {
  const error = new Error(message);
  error.code = code;
  return error;
}

export class DictationPlayer {
  constructor({ onUpdate, onDone, onError } = {}) {
    this.onUpdate = typeof onUpdate === "function" ? onUpdate : () => {};
    this.onDone = typeof onDone === "function" ? onDone : () => {};
    this.onError = typeof onError === "function" ? onError : () => {};

    this._sequence = 0;
    this._active = null;
    this._startUrl = null;
    this._startAudio = null;
  }

  prepareStartPrompt(url) {
    if (!url || this._startUrl === url) return;
    this.stop();
    this._startUrl = url;
    const audio = new Audio();
    audio.preload = "auto";
    audio.src = url;
    try {
      audio.load();
    } catch (_) {
      // Loading failures are surfaced through the audio error event on play.
    }
    this._startAudio = audio;
  }

  /**
   * Start the start-prompt audio synchronously inside a click gesture so
   * browsers allow later audio playback without a new user interaction.
   */
  startPromptNow() {
    const run = this._createRun();
    if (!this._startAudio) {
      const error = playerError("开始提示音尚未准备好，请刷新页面后重试。", "audio_unavailable");
      const promise = Promise.reject(error);
      promise.catch(() => {});
      return { run, promise };
    }
    const promise = this._playAudio(this._startAudio, run);
    promise.catch(() => {});
    return { run, promise };
  }

  async run(plan, handle = null) {
    let run;
    let startPromise;
    if (handle && handle.run === this._active && !handle.run.cancelled) {
      run = handle.run;
      startPromise = handle.promise;
    } else {
      run = this._createRun();
      if (plan && plan.announcements && plan.announcements.start_url) {
        this.prepareStartPrompt(plan.announcements.start_url);
      }
      if (!this._startAudio) {
        this._fail(run, playerError("开始提示音尚未准备好，请刷新页面后重试。", "audio_unavailable"));
        return;
      }
      startPromise = this._playAudio(this._startAudio, run);
      startPromise.catch(() => {});
    }

    try {
      this._ensureActive(run);

      const items = Array.isArray(plan.items) ? plan.items : [];
      const total = Math.max(0, Number(plan.total) || items.length);
      const repeats = Math.max(1, Number(plan.repeats) || 1);
      const repeatGap = Math.max(0, Number(plan.repeat_gap_ms) || 0);
      const wordGap = Math.max(0, Number(plan.word_gap_ms) || 0);

      this._preloadItems(items, run);
      this.onUpdate({
        phase: "start",
        wordIndex: 0,
        repeat: 0,
        total,
        repeats,
        gapMs: 0,
        gapRemainingMs: 0,
      });

      await startPromise;
      this._ensureActive(run);

      for (let index = 0; index < items.length; index += 1) {
        const item = items[index];
        if (!item || typeof item.audio_url !== "string" || !item.audio_url) {
          throw playerError("服务返回的播放列表不完整，请重新开始一轮。", "invalid_plan");
        }

        for (let repeat = 1; repeat <= repeats; repeat += 1) {
          this._ensureActive(run);
          this.onUpdate({
            phase: "speak",
            wordIndex: index,
            repeat,
            total,
            repeats,
            gapMs: 0,
            gapRemainingMs: 0,
          });
          const audio = this._itemAudio(item, index, run);
          await this._playAudio(audio, run);

          if (repeat < repeats) {
            this._ensureActive(run);
            this.onUpdate({
              phase: "repeat_gap",
              wordIndex: index,
              repeat,
              total,
              repeats,
              gapMs: repeatGap,
              gapRemainingMs: repeatGap,
            });
            await this._delay(repeatGap, run, (remaining) => {
              this.onUpdate({
                phase: "repeat_gap",
                wordIndex: index,
                repeat,
                total,
                repeats,
                gapMs: repeatGap,
                gapRemainingMs: remaining,
              });
            });
          }
        }

        this._ensureActive(run);
        this.onUpdate({
          phase: "word_gap",
          wordIndex: index,
          repeat: repeats,
          total,
          repeats,
          gapMs: wordGap,
          gapRemainingMs: wordGap,
        });
        await this._delay(wordGap, run, (remaining) => {
          this.onUpdate({
            phase: "word_gap",
            wordIndex: index,
            repeat: repeats,
            total,
            repeats,
            gapMs: wordGap,
            gapRemainingMs: remaining,
          });
        });
      }

      this._ensureActive(run);
      this.onUpdate({
        phase: "finish",
        wordIndex: Math.max(0, total - 1),
        repeat: repeats,
        total,
        repeats,
        gapMs: 0,
        gapRemainingMs: 0,
      });

      const finishUrl = plan.announcements && plan.announcements.finish_url;
      if (typeof finishUrl !== "string" || !finishUrl) {
        throw playerError("缺少完成提示音地址，请重新开始一轮。", "invalid_plan");
      }
      const finishAudio = new Audio();
      finishAudio.preload = "auto";
      finishAudio.src = finishUrl;
      await this._playAudio(finishAudio, run);

      this._ensureActive(run);
      this._releaseRun(run);
      this._active = null;
      this.onDone();
    } catch (error) {
      this._fail(run, error);
    }
  }

  stop() {
    const run = this._active;
    if (run) {
      this._active = null;
      run.cancelled = true;
      for (const cancel of Array.from(run.timers)) {
        try {
          cancel();
        } catch (_) {
          // Ignore cancellation errors.
        }
      }
      run.timers.clear();
      for (const reject of Array.from(run.rejecters)) {
        try {
          reject();
        } catch (_) {
          // Ignore cancellation errors.
        }
      }
      run.rejecters.clear();
      if (run.audio) {
        this._resetAudio(run.audio);
        run.audio = null;
      }
      this._releaseRun(run);
    }
    if (this._startAudio) {
      this._resetAudio(this._startAudio);
    }
  }

  _createRun() {
    this.stop();
    const run = {
      id: ++this._sequence,
      cancelled: false,
      timers: new Set(),
      rejecters: new Set(),
      audio: null,
      audios: new Map(),
    };
    this._active = run;
    return run;
  }

  _ensureActive(run) {
    if (run.cancelled || this._active !== run) {
      throw CANCELLED;
    }
  }

  _resetAudio(audio) {
    try {
      audio.pause();
      audio.currentTime = 0;
    } catch (_) {
      // Audio may not have loaded yet; nothing else to reset.
    }
  }

  _releaseRun(run) {
    for (const audio of run.audios.values()) {
      this._resetAudio(audio);
      try {
        audio.removeAttribute("src");
        audio.load();
      } catch (_) {
        // Ignore cleanup errors.
      }
    }
    run.audios.clear();
  }

  _preloadItems(items, run) {
    if (!Array.isArray(items)) return;
    for (let index = 0; index < items.length; index += 1) {
      const item = items[index];
      if (!item || typeof item.audio_url !== "string" || !item.audio_url) continue;
      if (run.audios.has(index)) continue;
      const audio = new Audio();
      audio.preload = "auto";
      audio.src = item.audio_url;
      try {
        audio.load();
      } catch (_) {
        // The play step will surface a clear error if loading fails.
      }
      run.audios.set(index, audio);
    }
  }

  _itemAudio(item, index, run) {
    let audio = run.audios.get(index);
    if (!audio) {
      audio = new Audio();
      audio.preload = "auto";
      audio.src = item.audio_url;
      run.audios.set(index, audio);
    }
    return audio;
  }

  _wrapPlayError(error) {
    if (error && error.name === "NotAllowedError") {
      return playerError(
        "浏览器阻止了自动播放，请点击“开始默写”重试，并允许本页面播放声音。",
        "playback_blocked"
      );
    }
    if (error && error.name === "AbortError") {
      return playerError("音频播放被中断，请重试。", "audio_playback_failed");
    }
    return playerError("音频无法播放，请检查扬声器与本地语音文件。", "audio_playback_failed");
  }

  _playAudio(audio, run) {
    return new Promise((resolve, reject) => {
      if (run.cancelled || this._active !== run) {
        reject(CANCELLED);
        return;
      }

      let settled = false;
      let cancelPlay = null;

      const finish = (fn, value) => {
        if (settled) return;
        settled = true;
        audio.removeEventListener("ended", handleEnded);
        audio.removeEventListener("error", handleError);
        if (run.audio === audio) run.audio = null;
        if (cancelPlay) run.rejecters.delete(cancelPlay);
        fn(value);
      };

      const handleEnded = () => finish(resolve);
      const handleError = () =>
        finish(reject, playerError("音频播放失败，请检查本地语音文件是否完整。", "audio_playback_failed"));

      cancelPlay = () => finish(reject, CANCELLED);
      run.rejecters.add(cancelPlay);
      run.audio = audio;

      audio.addEventListener("ended", handleEnded);
      audio.addEventListener("error", handleError);

      try {
        audio.currentTime = 0;
      } catch (_) {
        // Some browsers throw before metadata is available.
      }

      let playResult;
      try {
        playResult = audio.play();
      } catch (error) {
        finish(reject, this._wrapPlayError(error));
        return;
      }

      if (playResult && typeof playResult.then === "function") {
        playResult.then(
          () => {},
          (error) => {
            if (run.cancelled || this._active !== run) {
              finish(reject, CANCELLED);
              return;
            }
            finish(reject, this._wrapPlayError(error));
          }
        );
      }
    });
  }

  _delay(ms, run, onTick) {
    return new Promise((resolve, reject) => {
      if (run.cancelled || this._active !== run) {
        reject(CANCELLED);
        return;
      }

      const duration = Math.max(0, Number(ms) || 0);
      const end = performance.now() + duration;
      let timeoutId = null;
      let intervalId = null;
      let settled = false;
      let cancelDelay = null;

      const cleanup = () => {
        if (timeoutId !== null) window.clearTimeout(timeoutId);
        if (intervalId !== null) window.clearInterval(intervalId);
        if (cancelDelay) run.timers.delete(cancelDelay);
      };

      const finish = (fn, value) => {
        if (settled) return;
        settled = true;
        cleanup();
        fn(value);
      };

      cancelDelay = () => finish(reject, CANCELLED);
      run.timers.add(cancelDelay);

      if (typeof onTick === "function") onTick(duration);

      if (duration > 0) {
        intervalId = window.setInterval(() => {
          const remaining = Math.max(0, end - performance.now());
          if (typeof onTick === "function") onTick(remaining);
        }, 100);
      }

      timeoutId = window.setTimeout(() => finish(resolve), duration);
    });
  }

  _fail(run, error) {
    if (error === CANCELLED || (run && run.cancelled) || this._active !== run) return;
    this._releaseRun(run);
    this._active = null;
    const normalized =
      error instanceof Error
        ? error
        : playerError("音频播放失败，请检查本地语音引擎与音量后重试。", "audio_playback_failed");
    this.onError(normalized);
  }
}
