import { recognizeOcr } from "./api.js";
import { formatBytes, formatCount, formatElapsed } from "./utils.js";

const ALLOWED_EXTENSIONS = new Set(["png", "jpg", "jpeg", "bmp", "webp", "tif", "tiff"]);
const ALLOWED_MIME_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/jpg",
  "image/bmp",
  "image/webp",
  "image/tiff",
]);
const CONFIDENCE_THRESHOLD = 80;
const COPY_RESET_MS = 1600;

export function initOcrTool({ announce, imageModal }) {
  const byId = (id) => document.getElementById(id);
  const els = {
    uploadHint: byId("uploadHint"),
    changeBtn: byId("changeBtn"),
    fileInput: byId("fileInput"),
    dropZone: byId("dropZone"),
    dropPrompt: byId("dropPrompt"),
    previewWrap: byId("previewWrap"),
    previewImage: byId("previewImage"),
    loadingOverlay: byId("loadingOverlay"),
    fileRow: byId("fileRow"),
    fileName: byId("fileName"),
    fileSize: byId("fileSize"),
    zoomBtn: byId("zoomBtn"),
    clearBtn: byId("clearBtn"),
    errorBar: byId("errorBar"),
    errorText: byId("errorText"),
    errorCloseBtn: byId("errorCloseBtn"),
    resultStatus: byId("resultStatus"),
    retryBtn: byId("retryBtn"),
    copyBtn: byId("copyBtn"),
    copyLabel: byId("copyLabel"),
    metaBar: byId("metaBar"),
    metaTime: byId("metaTime"),
    metaConfidence: byId("metaConfidence"),
    confidenceChip: byId("confidenceChip"),
    metaWords: byId("metaWords"),
    metaLines: byId("metaLines"),
    confidenceWarning: byId("confidenceWarning"),
    resultText: byId("resultText"),
  };

  const state = {
    controller: null,
    requestSeq: 0,
    previewUrl: null,
    lastFile: null,
    loading: false,
    hasText: false,
    maxUploadMb: 20,
    maxUploadBytes: 20 * 1024 * 1024,
    copyResetTimer: null,
  };

  function notify(message) {
    if (typeof announce === "function") announce(message);
  }

  function showError(message) {
    els.errorText.textContent = message;
    els.errorBar.hidden = false;
  }

  function hideError() {
    els.errorBar.hidden = true;
    els.errorText.textContent = "";
  }

  function setStatus(text) {
    els.resultStatus.textContent = text;
  }

  function clearCopyTimer() {
    if (state.copyResetTimer !== null) {
      window.clearTimeout(state.copyResetTimer);
      state.copyResetTimer = null;
    }
  }

  function resetCopyFeedback() {
    clearCopyTimer();
    els.copyBtn.classList.remove("is-copied");
    els.copyLabel.textContent = "复制文本";
  }

  function updateButtons() {
    const hasFile = Boolean(state.lastFile);
    els.copyBtn.disabled = state.loading || !state.hasText;
    els.retryBtn.hidden = !hasFile;
    els.retryBtn.disabled = state.loading || !hasFile;
    els.changeBtn.hidden = !hasFile;
    els.zoomBtn.disabled = !hasFile;
    els.clearBtn.disabled = false;
  }

  function setLoading(loading) {
    state.loading = loading;
    els.loadingOverlay.hidden = !loading;
    els.dropZone.classList.toggle("is-loading", loading);
    els.dropZone.setAttribute("aria-busy", loading ? "true" : "false");
    if (loading) resetCopyFeedback();
    updateButtons();
  }

  function resetResult() {
    state.hasText = false;
    els.resultText.value = "";
    els.metaBar.hidden = true;
    els.confidenceWarning.hidden = true;
    els.confidenceChip.classList.remove("is-low");
    resetCopyFeedback();
    updateButtons();
  }

  function revokePreview() {
    if (state.previewUrl) {
      URL.revokeObjectURL(state.previewUrl);
      state.previewUrl = null;
    }
  }

  function setPreview(file) {
    if (imageModal) imageModal.reset();
    revokePreview();
    const url = URL.createObjectURL(file);
    state.previewUrl = url;
    els.previewImage.src = url;
    els.previewWrap.hidden = false;
    els.dropPrompt.hidden = true;
    els.dropZone.classList.add("has-preview");
    els.fileName.textContent = file.name || "未命名图片";
    els.fileSize.textContent = formatBytes(file.size);
    els.fileRow.hidden = false;
  }

  function clearPreview() {
    if (imageModal) imageModal.reset();
    revokePreview();
    els.previewImage.removeAttribute("src");
    els.previewWrap.hidden = true;
    els.dropPrompt.hidden = false;
    els.dropZone.classList.remove("has-preview");
    els.fileName.textContent = "";
    els.fileSize.textContent = "";
    els.fileRow.hidden = true;
  }

  function clearAll() {
    if (state.controller) {
      state.controller.abort();
      state.controller = null;
    }
    state.requestSeq += 1;
    state.lastFile = null;
    hideError();
    clearPreview();
    els.fileInput.value = "";
    resetResult();
    els.resultText.placeholder = "识别结果将显示在这里…";
    setStatus("等待上传图片");
    setLoading(false);
    updateButtons();
    notify("已清空图片和识别结果");
  }

  function setResult(data) {
    const text = typeof data.text === "string" ? data.text : "";
    const meta = data.meta && typeof data.meta === "object" ? data.meta : {};

    els.resultText.value = text;
    state.hasText = text.length > 0;

    els.metaTime.textContent = formatElapsed(meta.elapsed_ms);

    const confidence = meta.average_confidence;
    const hasConfidence = typeof confidence === "number" && Number.isFinite(confidence);
    if (hasConfidence) {
      els.metaConfidence.textContent = `${confidence.toFixed(1)}%`;
      const low = confidence < CONFIDENCE_THRESHOLD;
      els.confidenceChip.classList.toggle("is-low", low);
      els.confidenceWarning.hidden = !low;
    } else {
      els.metaConfidence.textContent = "—";
      els.confidenceChip.classList.remove("is-low");
      els.confidenceWarning.hidden = true;
    }

    els.metaWords.textContent = formatCount(meta.word_count);
    els.metaLines.textContent = formatCount(meta.line_count);
    els.metaBar.hidden = false;
    updateButtons();
  }

  function validateFile(file) {
    if (!file || typeof file.size !== "number") {
      return "未选择有效的图片文件。";
    }
    if (file.size === 0) {
      return "图片内容为空，请重新选择图片。";
    }

    const name = typeof file.name === "string" ? file.name : "";
    const dotIndex = name.lastIndexOf(".");
    const extension = dotIndex >= 0 ? name.slice(dotIndex + 1).toLowerCase() : "";
    const mime = typeof file.type === "string" ? file.type.toLowerCase() : "";
    if (!ALLOWED_EXTENSIONS.has(extension) && !ALLOWED_MIME_TYPES.has(mime)) {
      return "暂不支持该图片格式，请选择 PNG、JPG、BMP、WEBP 或 TIFF 图片。";
    }
    if (file.size > state.maxUploadBytes) {
      return `图片大小超过 ${state.maxUploadMb} MB 限制，请压缩或裁剪后重试。`;
    }
    return null;
  }

  function showFailure(message) {
    showError(message);
    setStatus("识别失败");
    notify(message);
  }

  function handleFile(file) {
    const message = validateFile(file);
    if (message) {
      showError(message);
      notify(message);
      return;
    }
    hideError();
    state.lastFile = file;
    setPreview(file);
    updateButtons();
    void recognizeCurrent();
  }

  async function recognizeCurrent() {
    const file = state.lastFile;
    if (!file) return;

    if (state.controller) {
      state.controller.abort();
    }
    const controller = new AbortController();
    state.controller = controller;
    const seq = ++state.requestSeq;

    hideError();
    state.hasText = false;
    els.resultText.value = "";
    els.resultText.placeholder = "正在识别图片中的英文…";
    els.metaBar.hidden = true;
    els.confidenceWarning.hidden = true;
    els.confidenceChip.classList.remove("is-low");
    setStatus("正在识别图片中的英文…");
    setLoading(true);

    try {
      const payload = await recognizeOcr(file, { signal: controller.signal });
      if (seq !== state.requestSeq) return;
      if (!payload || typeof payload.text !== "string") {
        showFailure("服务返回的数据格式异常，请稍后重试。");
        return;
      }
      setResult(payload);
      setStatus("识别完成");
      notify("识别完成");
    } catch (error) {
      if (seq !== state.requestSeq) return;
      if (error && error.name === "AbortError") return;
      showFailure(error && error.message ? error.message : "识别失败，请稍后重试。");
    } finally {
      if (seq === state.requestSeq) {
        state.controller = null;
        setLoading(false);
        els.resultText.placeholder = "识别结果将显示在这里…";
        updateButtons();
      }
    }
  }

  async function handleCopy() {
    const text = els.resultText.value;
    if (!text || els.copyBtn.disabled) return;

    const seq = state.requestSeq;
    resetCopyFeedback();

    let copied = false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch (_) {
      copied = false;
    }
    if (seq !== state.requestSeq) return;

    if (!copied) {
      const helper = document.createElement("textarea");
      helper.value = text;
      helper.setAttribute("readonly", "");
      helper.style.position = "fixed";
      helper.style.top = "0";
      helper.style.left = "-9999px";
      helper.style.opacity = "0";
      document.body.appendChild(helper);
      helper.focus();
      helper.select();
      helper.setSelectionRange(0, helper.value.length);
      try {
        copied = document.execCommand("copy");
      } catch (_) {
        copied = false;
      }
      helper.remove();
    }

    if (copied) {
      els.copyBtn.classList.add("is-copied");
      els.copyLabel.textContent = "已复制";
      state.copyResetTimer = window.setTimeout(() => {
        resetCopyFeedback();
      }, COPY_RESET_MS);
      notify("识别结果已复制到剪贴板");
    } else {
      els.resultText.focus();
      els.resultText.select();
      showError("无法自动复制，已选中文本，请按 Ctrl+C 手动复制。");
      notify("无法自动复制，已选中文本");
    }
  }

  function openPreviewModal() {
    if (!state.previewUrl || !imageModal) return;
    imageModal.open({
      src: state.previewUrl,
      name: els.fileName.textContent || "图片",
      size: els.fileSize.textContent || "",
    });
  }

  function bindEvents() {
    els.fileInput.addEventListener("change", () => {
      const file = els.fileInput.files && els.fileInput.files[0];
      els.fileInput.value = "";
      if (file) handleFile(file);
    });

    const openPicker = () => {
      els.fileInput.click();
    };

    els.dropZone.addEventListener("click", openPicker);
    els.dropZone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openPicker();
      }
    });
    els.changeBtn.addEventListener("click", openPicker);
    els.retryBtn.addEventListener("click", () => {
      if (state.lastFile && !state.loading) {
        hideError();
        void recognizeCurrent();
      }
    });
    els.clearBtn.addEventListener("click", clearAll);
    els.copyBtn.addEventListener("click", () => {
      void handleCopy();
    });
    els.errorCloseBtn.addEventListener("click", hideError);
    els.zoomBtn.addEventListener("click", openPreviewModal);

    let dragDepth = 0;
    els.dropZone.addEventListener("dragenter", (event) => {
      event.preventDefault();
      event.stopPropagation();
      dragDepth += 1;
      els.dropZone.classList.add("is-dragover");
    });
    els.dropZone.addEventListener("dragover", (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
    });
    els.dropZone.addEventListener("dragleave", (event) => {
      event.preventDefault();
      event.stopPropagation();
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) els.dropZone.classList.remove("is-dragover");
    });
    els.dropZone.addEventListener("drop", (event) => {
      event.preventDefault();
      event.stopPropagation();
      dragDepth = 0;
      els.dropZone.classList.remove("is-dragover");
      const files = event.dataTransfer && event.dataTransfer.files;
      if (!files || files.length === 0) return;
      if (files.length > 1) {
        showError("一次只能识别一张图片，请只拖入一张图片。");
        notify("一次只能识别一张图片");
        return;
      }
      handleFile(files[0]);
    });

    window.addEventListener("dragover", (event) => {
      const types = event.dataTransfer && event.dataTransfer.types;
      if (types && Array.from(types).includes("Files")) event.preventDefault();
    });
    window.addEventListener("drop", (event) => {
      if (els.dropZone.contains(event.target)) return;
      const types = event.dataTransfer && event.dataTransfer.types;
      if (types && Array.from(types).includes("Files")) event.preventDefault();
    });
    window.addEventListener("beforeunload", revokePreview);
  }

  function applyHealth(payload) {
    if (!payload || typeof payload !== "object") return;
    const maxMb = Number(payload.max_upload_mb);
    if (Number.isFinite(maxMb) && maxMb > 0) {
      state.maxUploadMb = maxMb;
      state.maxUploadBytes = maxMb * 1024 * 1024;
      els.uploadHint.textContent = `支持 PNG、JPG、BMP、WEBP、TIFF，最大 ${maxMb} MB`;
    }
  }

  function showHealthError(message) {
    if (!state.loading && !state.hasText) {
      showError(message);
    }
  }

  bindEvents();
  updateButtons();

  return {
    applyHealth,
    showHealthError,
  };
}
