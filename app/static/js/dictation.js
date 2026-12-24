import * as api from "./api.js";
import { createCameraController } from "./camera.js";
import { DictationPlayer } from "./player.js";
import { createResultView } from "./result.js";

const START_PROMPT_URL = "/api/tts/prompts/start";
const DEFAULT_TTS_ERROR = "本地语音引擎未就绪，请检查 tools/piper 目录与英文语音模型。";

export function initDictation({ announce, imageModal }) {
  const byId = (id) => document.getElementById(id);
  const els = {
    errorBar: byId("dictationErrorBar"),
    errorText: byId("dictationErrorText"),
    errorCloseBtn: byId("dictationErrorCloseBtn"),
    setupView: byId("dictationSetupView"),
    bankList: byId("bankList"),
    bankEmpty: byId("bankEmpty"),
    quickCounts: byId("quickCounts"),
    countInput: byId("countInput"),
    countHint: byId("countHint"),
    ttsStatus: byId("ttsStatus"),
    ttsStatusText: byId("ttsStatusText"),
    startBtn: byId("startDictationBtn"),
    liveView: byId("dictationLiveView"),
    liveOrb: byId("liveOrb"),
    livePhase: byId("livePhase"),
    liveSub: byId("liveSub"),
    liveWord: byId("liveWord"),
    toggleWordBtn: byId("toggleWordBtn"),
    toggleWordText: byId("toggleWordText"),
    liveProgress: byId("liveProgress"),
    liveProgressFill: byId("liveProgressFill"),
    livePosition: byId("livePosition"),
    liveCountdown: byId("liveCountdown"),
    liveTabTip: byId("liveTabTip"),
    stopBtn: byId("stopDictationBtn"),
    doneView: byId("dictationDoneView"),
    startGradingBtn: byId("startGradingBtn"),
    restartBtn: byId("restartDictationBtn"),
    gradingView: byId("gradingView"),
    retakeGradeBtn: byId("retakeGradeBtn"),
    newRoundBtn: byId("newRoundBtn"),
  };

  let state = "idle";
  let banks = [];
  let banksLoading = true;
  let banksError = "";
  let selectedBankId = null;

  let healthLoaded = false;
  let ttsReady = false;
  let ttsMessage = "";
  let ttsVoice = null;

  let session = null;
  let lastGrade = null;
  let captureReturnState = null;
  let activeRun = 0;
  let createController = null;
  let gradeController = null;
  let currentWord = "";
  let wordsVisible = true;

  function notify(message) {
    if (typeof announce === "function" && message) announce(message);
  }

  function showError(message) {
    els.errorText.textContent = message;
    els.errorBar.hidden = false;
  }

  function hideError() {
    els.errorBar.hidden = true;
    els.errorText.textContent = "";
  }

  const player = new DictationPlayer({
    onUpdate: handlePlayerUpdate,
    onDone: handlePlayerDone,
    onError: handlePlayerError,
  });
  player.prepareStartPrompt(START_PROMPT_URL);

  const camera = createCameraController({
    onFile: handleCameraFile,
    onCancel: handleCameraCancel,
    announce,
  });

  const resultView = createResultView({ imageModal, announce });

  // ---------- views & setup state ----------

  function syncView() {
    const view = state === "capturing" ? captureReturnState || "dictation_done" : state;
    els.setupView.hidden = view !== "idle";
    els.liveView.hidden = !(view === "creating" || view === "dictating");
    els.doneView.hidden = view !== "dictation_done";
    els.gradingView.hidden = view !== "grading";
    resultView.root.hidden = view !== "graded";
  }

  function setState(next) {
    state = next;
    syncView();
    updateSetupControls();
  }

  function getSelectedBank() {
    return banks.find((bank) => bank.id === selectedBankId) || null;
  }

  function getTotalWords() {
    const bank = getSelectedBank();
    const total = bank ? Number(bank.word_count) : 0;
    return Number.isFinite(total) && total > 0 ? total : 0;
  }

  function readCount() {
    const raw = String(els.countInput.value).trim();
    if (!/^\d+$/.test(raw)) return null;
    const value = Number(raw);
    const total = getTotalWords();
    if (!Number.isInteger(value) || value < 1 || value > total) return null;
    return value;
  }

  function updateSetupControls() {
    const bank = getSelectedBank();
    const count = readCount();
    const canStart = state === "idle" && !banksLoading && Boolean(bank) && count !== null && ttsReady;
    els.startBtn.disabled = !canStart;

    let reason = "";
    if (banksLoading) reason = "正在加载词库…";
    else if (!bank) reason = banksError || "请先选择词库。";
    else if (!ttsReady) reason = healthLoaded ? ttsMessage || DEFAULT_TTS_ERROR : "正在检查本地语音引擎…";
    else if (count === null) reason = "请填写有效的背诵数量。";
    els.startBtn.title = reason;
  }

  function syncBankSelectionStyles() {
    for (const label of els.bankList.querySelectorAll(".bank-option")) {
      label.classList.toggle("is-selected", label.dataset.bankId === selectedBankId);
    }
  }

  function renderBanks() {
    els.bankList.replaceChildren();
    if (!banks.length) {
      els.bankEmpty.hidden = false;
      els.bankEmpty.textContent = banksError || "暂无可用词库，请检查 data/word_banks 目录。";
      return;
    }
    els.bankEmpty.hidden = true;

    for (const bank of banks) {
      const label = document.createElement("label");
      label.className = "bank-option";
      label.dataset.bankId = String(bank.id);

      const input = document.createElement("input");
      input.type = "radio";
      input.name = "wordBank";
      input.value = String(bank.id);
      input.checked = bank.id === selectedBankId;
      input.addEventListener("change", () => {
        if (!input.checked) return;
        selectBank(bank.id);
      });

      const body = document.createElement("span");
      body.className = "bank-option-body";

      const top = document.createElement("span");
      top.className = "bank-option-top";

      const name = document.createElement("strong");
      name.className = "bank-name";
      name.textContent = bank.name || bank.id;

      const count = document.createElement("span");
      count.className = "bank-count";
      count.textContent = `${Number(bank.word_count) || 0} 词`;

      top.append(name, count);

      const desc = document.createElement("span");
      desc.className = "bank-desc";
      desc.textContent = bank.description || "英文单词词库";

      body.append(top, desc);
      label.append(input, body);
      els.bankList.appendChild(label);
    }
    syncBankSelectionStyles();
  }

  function selectBank(bankId) {
    if (selectedBankId === bankId) return;
    selectedBankId = bankId;
    syncBankSelectionStyles();
    const total = getTotalWords();
    els.countInput.value = String(Math.max(1, Math.min(10, total || 1)));
    syncCountUI();
  }

  function syncCountUI() {
    const total = getTotalWords();
    const value = readCount();

    for (const chip of els.quickCounts.querySelectorAll(".count-chip")) {
      const marker = chip.dataset.count;
      if (marker === "all") {
        chip.textContent = total > 0 ? `全部 (${total})` : "全部";
        chip.disabled = total < 1;
        chip.classList.toggle("is-active", value !== null && value === total);
      } else {
        const number = Number(marker);
        chip.textContent = String(number);
        chip.disabled = total < 1 || number > total;
        chip.classList.toggle("is-active", value !== null && value === number);
      }
    }

    if (total > 0) els.countInput.max = String(total);
    else els.countInput.removeAttribute("max");

    let hint = "";
    let invalid = false;
    if (banksLoading) {
      hint = "正在加载词库…";
    } else if (!getSelectedBank()) {
      hint = banksError || "请先选择词库。";
      invalid = true;
    } else if (value === null) {
      const raw = String(els.countInput.value).trim();
      hint =
        raw === ""
          ? `请输入 1 到 ${total} 之间的整数。`
          : `背诵数量需为 1 到 ${total} 之间的整数。`;
      invalid = true;
    } else {
      hint = `将从该词库随机抽取 ${value} 个不重复单词（可输入 1–${total}）。`;
    }

    els.countHint.textContent = hint;
    els.countInput.classList.toggle("is-invalid", invalid);
    els.countInput.setAttribute("aria-invalid", invalid ? "true" : "false");
    updateSetupControls();
  }

  async function loadBanks() {
    banksLoading = true;
    banksError = "";
    els.bankEmpty.hidden = false;
    els.bankEmpty.textContent = "正在加载词库…";
    syncCountUI();

    try {
      const payload = await api.getWordBanks();
      const raw = Array.isArray(payload.banks) ? payload.banks : [];
      banks = raw.filter(
        (bank) =>
          bank &&
          typeof bank.id === "string" &&
          Number.isFinite(Number(bank.word_count)) &&
          Number(bank.word_count) > 0
      );
      if (!banks.length) banksError = "暂无可用词库，请检查 data/word_banks 目录。";
    } catch (error) {
      banks = [];
      banksError = error && error.message ? error.message : "词库加载失败，请刷新页面后重试。";
    }

    banksLoading = false;
    if (banks.length && !banks.some((bank) => bank.id === selectedBankId)) {
      selectedBankId = banks[0].id;
      const total = getTotalWords();
      els.countInput.value = String(Math.max(1, Math.min(10, total)));
    }
    renderBanks();
    syncCountUI();
    if (!banks.length && banksError) {
      showError(banksError);
    }
  }

  // ---------- TTS status / health ----------

  function renderTtsStatus() {
    if (!healthLoaded) {
      els.ttsStatus.dataset.state = "loading";
      els.ttsStatusText.textContent = "正在检查本地语音引擎…";
      return;
    }
    if (ttsReady) {
      els.ttsStatus.dataset.state = "ok";
      els.ttsStatusText.textContent = ttsVoice
        ? `语音引擎就绪：Piper · ${ttsVoice}`
        : "语音引擎就绪：Piper";
    } else {
      els.ttsStatus.dataset.state = "error";
      els.ttsStatusText.textContent = ttsMessage || DEFAULT_TTS_ERROR;
    }
  }

  function applyHealth(payload, errorMessage = null) {
    healthLoaded = true;
    if (!payload || typeof payload !== "object") {
      ttsReady = false;
      ttsVoice = null;
      ttsMessage = errorMessage || "无法连接到本地服务，请确认程序仍在运行。";
    } else {
      ttsReady = payload.tts_ready === true;
      ttsVoice = typeof payload.tts_voice === "string" ? payload.tts_voice : null;
      ttsMessage = typeof payload.tts_message === "string" ? payload.tts_message : "";
      if (!ttsReady && !ttsMessage) ttsMessage = DEFAULT_TTS_ERROR;
    }
    renderTtsStatus();
    updateSetupControls();
  }

  // ---------- live playback UI ----------

  function setProgress(percent) {
    const value = Math.max(0, Math.min(100, Number(percent) || 0));
    els.liveProgressFill.style.width = `${value}%`;
    els.liveProgress.setAttribute("aria-valuenow", String(Math.round(value)));
  }

  function renderLiveWord() {
    els.toggleWordBtn.setAttribute("aria-pressed", wordsVisible ? "true" : "false");
    els.toggleWordBtn.setAttribute(
      "aria-label",
      wordsVisible ? "隐藏当前单词" : "显示当前单词"
    );
    els.toggleWordText.textContent = wordsVisible ? "隐藏单词" : "显示单词";

    if (!wordsVisible) {
      els.liveWord.textContent = currentWord ? "单词已隐藏" : "准备中（已隐藏）";
      els.liveWord.dataset.state = "hidden";
      return;
    }
    if (currentWord) {
      els.liveWord.textContent = currentWord;
      els.liveWord.dataset.state = "visible";
      return;
    }
    els.liveWord.textContent = "准备中…";
    els.liveWord.dataset.state = "empty";
  }

  function setCurrentWord(word) {
    const next = typeof word === "string" ? word : "";
    if (next === currentWord) return;
    currentWord = next;
    renderLiveWord();
  }

  function handleToggleWordClick() {
    wordsVisible = !wordsVisible;
    renderLiveWord();
    notify(wordsVisible ? "已显示单词" : "已隐藏单词");
  }

  function resolveCurrentWord(update) {
    if (!session || !Array.isArray(session.items)) return "";
    const item = session.items[update.wordIndex];
    return item && typeof item.word === "string" ? item.word : "";
  }

  function resetLiveUI(total) {
    els.livePhase.textContent = "正在准备语音…";
    els.liveSub.textContent = total
      ? `本轮共 ${total} 个单词，请调大音量并准备好纸和笔`
      : "请调大音量，准备好纸和笔";
    els.livePosition.textContent = "准备开始";
    els.liveCountdown.textContent = "";
    els.liveTabTip.textContent = "请保持当前页面在前台，直到全部单词朗读完成。";
    els.liveTabTip.classList.remove("is-warning");
    els.liveOrb.dataset.state = "idle";
    els.stopBtn.disabled = false;
    currentWord = "";
    renderLiveWord();
    setProgress(0);
  }

  function handlePlayerUpdate(update) {
    if (!update || (state !== "creating" && state !== "dictating")) return;

    const total = Math.max(1, Number(update.total) || (session ? Number(session.total) : 1));
    const repeats = Math.max(1, Number(update.repeats) || 3);
    const wordNumber = Math.min(total, Math.max(0, Number(update.wordIndex) || 0) + 1);

    if (update.phase === "start") {
      els.livePhase.textContent = "开始提示：请准备纸和笔";
      els.liveSub.textContent = "听完提示后将逐个朗读单词，每个单词读 3 遍。";
      els.livePosition.textContent = "准备开始";
      els.liveCountdown.textContent = "";
      els.liveOrb.dataset.state = "speaking";
      setCurrentWord("");
      setProgress(0);
      return;
    }

    if (update.phase === "speak") {
      els.livePhase.textContent = `正在朗读（第 ${update.repeat} / ${repeats} 遍）`;
      els.liveSub.textContent = "请仔细听，并在纸上写下听到的单词";
      els.livePosition.textContent = `第 ${wordNumber} / ${total} 个单词`;
      els.liveCountdown.textContent = "";
      els.liveOrb.dataset.state = "speaking";
      setCurrentWord(resolveCurrentWord(update));
      const completed = update.wordIndex * repeats + (update.repeat - 1);
      setProgress((completed / (total * repeats)) * 100);
      return;
    }

    if (update.phase === "repeat_gap" || update.phase === "word_gap") {
      setCurrentWord(resolveCurrentWord(update));
      const gapSeconds = Math.round((Number(update.gapMs) || 0) / 100) / 10;
      const remainingSeconds = Math.max(0, Math.ceil((Number(update.gapRemainingMs) || 0) / 1000));
      if (update.phase === "repeat_gap") {
        els.livePhase.textContent = `停顿 ${gapSeconds} 秒`;
        els.liveSub.textContent = "稍作停顿，下一遍马上开始";
        els.livePosition.textContent = `第 ${wordNumber} / ${total} 个单词`;
        const completed = update.wordIndex * repeats + update.repeat;
        setProgress((completed / (total * repeats)) * 100);
      } else {
        els.livePhase.textContent = `单词间隔，停顿 ${gapSeconds} 秒`;
        els.liveSub.textContent =
          wordNumber >= total ? "本轮朗读即将结束，请准备检查答案" : "准备下一个单词";
        els.livePosition.textContent =
          wordNumber >= total ? `共 ${total} 个单词` : `第 ${wordNumber} / ${total} 个单词`;
        const completed = (update.wordIndex + 1) * repeats;
        setProgress((completed / (total * repeats)) * 100);
      }
      els.liveCountdown.textContent =
        remainingSeconds > 0 ? `还需等待 ${remainingSeconds} 秒` : "即将继续…";
      els.liveOrb.dataset.state = "waiting";
      return;
    }

    if (update.phase === "finish") {
      els.livePhase.textContent = "完成提示：本轮朗读结束";
      els.liveSub.textContent = "请检查纸上的答案，准备好后点击“开始批改”。";
      els.livePosition.textContent = `共 ${total} 个单词`;
      els.liveCountdown.textContent = "";
      els.liveOrb.dataset.state = "speaking";
      setProgress(100);
    }
  }

  function handlePlayerDone() {
    if (state !== "creating" && state !== "dictating") return;
    setCurrentWord("");
    setState("dictation_done");
    notify("默写完成，请点击开始批改");
    window.setTimeout(() => {
      if (state === "dictation_done") els.startGradingBtn.focus({ preventScroll: true });
    }, 0);
  }

  function handlePlayerError(error) {
    if (state !== "creating" && state !== "dictating") return;
    activeRun += 1;
    player.stop();
    session = null;
    setCurrentWord("");
    setState("idle");
    const message =
      error && error.message
        ? error.message
        : "音频播放失败，请检查本地语音引擎与音量后重试。";
    showError(message);
    notify("音频播放失败，请返回准备页重试");
  }

  // ---------- dictation actions ----------

  function handleStart() {
    if (state !== "idle") return;
    const bank = getSelectedBank();
    const count = readCount();
    if (!bank || count === null) return;
    if (!ttsReady) {
      showError(healthLoaded ? ttsMessage || DEFAULT_TTS_ERROR : "正在检查本地语音引擎，请稍候再试。");
      return;
    }

    hideError();
    activeRun += 1;
    const runId = activeRun;
    if (createController) createController.abort();
    createController = new AbortController();
    session = null;
    lastGrade = null;
    resultView.clear();

    setState("creating");
    resetLiveUI(count);

    let startHandle;
    try {
      startHandle = player.startPromptNow();
    } catch (error) {
      createController = null;
      setState("idle");
      showError(error && error.message ? error.message : "无法播放开始提示音，请重试。");
      return;
    }

    const bankId = bank.id;
    (async () => {
      try {
        const plan = await api.createDictationSession(bankId, count, {
          signal: createController.signal,
        });
        if (runId !== activeRun || state !== "creating") return;
        if (!plan || typeof plan.session_id !== "string" || !Array.isArray(plan.items)) {
          throw new Error("服务返回的会话数据不完整，请重试。");
        }
        createController = null;
        session = plan;
        syncSessionPlan(plan);
        setState("dictating");
        void player.run(plan, startHandle);
      } catch (error) {
        if (runId !== activeRun || state !== "creating") return;
        createController = null;
        player.stop();
        session = null;
        setState("idle");
        const message =
          error && error.name === "AbortError"
            ? "已停止本轮默写。"
            : error && error.message
              ? error.message
              : "创建默写会话失败，请稍后重试。";
        showError(message);
        notify("创建默写会话失败");
      }
    })();
  }

  function syncSessionPlan(plan) {
    // Session creation may adjust TTS plan parameters; timings are consumed by
    // the player directly, so this hook exists for future UI needs.
    if (!plan) return;
    if (!Array.isArray(plan.items)) plan.items = [];
  }

  function resetToIdle({ errorMessage = "", notice = "" } = {}) {
    activeRun += 1;
    player.stop();
    if (createController) {
      createController.abort();
      createController = null;
    }
    if (gradeController) {
      gradeController.abort();
      gradeController = null;
    }
    if (camera.isOpen()) camera.close(false);
    session = null;
    lastGrade = null;
    captureReturnState = null;
    currentWord = "";
    renderLiveWord();
    resultView.clear();
    hideError();
    setState("idle");
    if (errorMessage) showError(errorMessage);
    if (notice) notify(notice);
  }

  function handleStopClick() {
    if (state !== "creating" && state !== "dictating") return;
    if (!window.confirm("确定要停止本轮默写吗？当前进度不会保留。")) return;
    resetToIdle({ notice: "已停止本轮默写" });
  }

  function handleRestartClick() {
    if (state !== "dictation_done") return;
    if (!window.confirm("确定要重新开始一轮默写吗？将创建新的默写会话。")) return;
    activeRun += 1;
    player.stop();
    session = null;
    lastGrade = null;
    resultView.clear();
    hideError();
    setState("idle");
    handleStart();
  }

  // ---------- camera & grading ----------

  function openCameraForGrading() {
    if (state !== "dictation_done" && state !== "graded") return;
    if (!session) {
      resetToIdle({
        errorMessage: "默写会话不存在，请重新开始一轮。",
        notice: "请重新开始一轮默写",
      });
      return;
    }
    hideError();
    captureReturnState = state;
    setState("capturing");
    camera.open();
  }

  function handleCameraCancel() {
    const back = captureReturnState || "dictation_done";
    captureReturnState = null;
    if (state === "capturing") setState(back);
    notify("已取消拍照");
  }

  function handleCameraFile(file) {
    captureReturnState = null;
    void gradeCapture(file);
  }

  async function gradeCapture(file) {
    if (!session || typeof session.session_id !== "string") {
      resetToIdle({ errorMessage: "默写会话不存在，请重新开始一轮。" });
      return;
    }
    const sessionId = session.session_id;
    activeRun += 1;
    const runId = activeRun;
    if (gradeController) gradeController.abort();
    gradeController = new AbortController();

    hideError();
    setState("grading");
    notify("正在识别并批改");

    try {
      const data = await api.gradeDictation(sessionId, file, {
        signal: gradeController.signal,
      });
      if (runId !== activeRun) return;
      gradeController = null;
      if (
        !data ||
        !Array.isArray(data.results) ||
        typeof data.score !== "number" ||
        typeof data.total !== "number"
      ) {
        throw new Error("服务返回的批改结果格式异常，请重试。");
      }
      lastGrade = data;
      resultView.show(data, { file });
      setState("graded");
      notify(
        `批改完成，得分 ${data.score} 分，正确 ${data.correct} / ${data.total}`
      );
      window.setTimeout(() => {
        if (state === "graded") els.newRoundBtn.focus({ preventScroll: true });
      }, 0);
    } catch (error) {
      if (error && error.name === "AbortError") return;
      if (runId !== activeRun) return;
      gradeController = null;
      if (error && (error.code === "session_expired" || error.code === "session_not_found")) {
        session = null;
        lastGrade = null;
        resultView.clear();
        setState("idle");
        showError(error.message || "默写会话已过期，请重新开始一轮。");
        notify("会话已失效，请重新开始一轮");
        return;
      }
      const message = error && error.message ? error.message : "批改失败，请重新拍照上传。";
      if (lastGrade) setState("graded");
      else setState("dictation_done");
      showError(message);
      notify("批改失败，请重试");
    }
  }

  function handleNewRoundClick() {
    if (state !== "graded") return;
    resetToIdle({ notice: "已返回准备页，可重新选择词库和数量" });
    window.setTimeout(() => {
      if (state === "idle") els.startBtn.focus({ preventScroll: true });
    }, 0);
  }

  // ---------- tab / lifecycle ----------

  function handleTabHidden() {
    if (state === "creating" || state === "dictating") {
      resetToIdle({ notice: "已切换标签页，本轮默写已停止" });
    } else if (state === "capturing") {
      camera.close(false);
      const back = captureReturnState || "dictation_done";
      captureReturnState = null;
      if (state === "capturing") setState(back);
    }
  }

  function handleVisibilityChange() {
    if (state !== "creating" && state !== "dictating") return;
    if (document.hidden) {
      els.liveTabTip.textContent =
        "页面已切换到后台，浏览器可能降低计时精度；请尽快返回当前标签页。";
      els.liveTabTip.classList.add("is-warning");
    } else {
      els.liveTabTip.textContent = "请保持当前页面在前台，直到全部单词朗读完成。";
      els.liveTabTip.classList.remove("is-warning");
    }
  }

  function bindEvents() {
    els.startBtn.addEventListener("click", handleStart);
    els.stopBtn.addEventListener("click", handleStopClick);
    els.toggleWordBtn.addEventListener("click", handleToggleWordClick);
    els.startGradingBtn.addEventListener("click", openCameraForGrading);
    els.restartBtn.addEventListener("click", handleRestartClick);
    els.retakeGradeBtn.addEventListener("click", openCameraForGrading);
    els.newRoundBtn.addEventListener("click", handleNewRoundClick);
    els.errorCloseBtn.addEventListener("click", hideError);

    els.quickCounts.addEventListener("click", (event) => {
      const chip = event.target.closest(".count-chip");
      if (!chip || chip.disabled || state !== "idle") return;
      const total = getTotalWords();
      if (total < 1) return;
      const marker = chip.dataset.count;
      const value = marker === "all" ? total : Number(marker);
      if (!Number.isFinite(value) || value < 1) return;
      els.countInput.value = String(Math.min(total, value));
      syncCountUI();
    });

    els.countInput.addEventListener("input", syncCountUI);
    els.countInput.addEventListener("blur", () => {
      if (state !== "idle") return;
      const value = readCount();
      if (value !== null) {
        els.countInput.value = String(value);
        syncCountUI();
      }
    });

    document.addEventListener("visibilitychange", handleVisibilityChange);
    window.addEventListener("beforeunload", () => {
      player.stop();
      camera.close(false);
      resultView.clear();
    });
  }

  bindEvents();
  renderTtsStatus();
  renderLiveWord();
  syncCountUI();
  void loadBanks();

  return {
    applyHealth,
    handleTabHidden,
  };
}
