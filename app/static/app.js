(() => {
  "use strict";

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
  const MAX_MODAL_ZOOM = 6;
  const MODAL_ZOOM_STEP = 1.5;
  const MAX_FIT_UPSCALE = 3;
  const MODAL_WHEEL_STEP = 40;

  const byId = (id) => document.getElementById(id);
  const els = {
    engineBadge: byId("engineBadge"),
    engineText: byId("engineText"),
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
    imageModal: byId("imageModal"),
    imageModalMeta: byId("imageModalMeta"),
    imageModalBody: byId("imageModalBody"),
    imageModalStage: byId("imageModalStage"),
    modalImage: byId("modalImage"),
    imageModalDims: byId("imageModalDims"),
    zoomLevel: byId("zoomLevel"),
    zoomOutBtn: byId("zoomOutBtn"),
    zoomInBtn: byId("zoomInBtn"),
    fitBtn: byId("fitBtn"),
    modalCloseBtn: byId("modalCloseBtn"),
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
    liveRegion: byId("liveRegion"),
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
    modalOpen: false,
    modalZoom: null,
    modalReturnFocus: null,
    modalResizeFrame: null,
    modalWheelDelta: 0,
  };

  // ---------- small helpers ----------

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes) || bytes < 0) return "";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function formatElapsed(ms) {
    if (typeof ms !== "number" || !Number.isFinite(ms) || ms < 0) return "—";
    if (ms < 1000) return `${Math.round(ms)} ms`;
    return `${(ms / 1000).toFixed(2)} s`;
  }

  function formatCount(value) {
    return typeof value === "number" && Number.isFinite(value) ? String(value) : "—";
  }

  function announce(message) {
    els.liveRegion.textContent = "";
    window.setTimeout(() => {
      els.liveRegion.textContent = message;
    }, 30);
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

  // ---------- copy feedback ----------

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

  // ---------- UI state ----------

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
    closeImageModal(false);
    clearModalImageSource();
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
    closeImageModal(false);
    clearModalImageSource();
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
    announce("已清空图片和识别结果");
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

  // ---------- upload / recognition ----------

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
    announce(message);
  }

  function handleFile(file) {
    const message = validateFile(file);
    if (message) {
      showError(message);
      announce(message);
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

    const form = new FormData();
    form.append("file", file, file.name || "image.png");

    try {
      let response;
      try {
        response = await fetch("/api/ocr", {
          method: "POST",
          body: form,
          signal: controller.signal,
          headers: { Accept: "application/json" },
        });
      } catch (error) {
        if (error && error.name === "AbortError") return;
        if (seq !== state.requestSeq) return;
        showFailure("无法连接到本地服务，请确认程序仍在运行后重试。");
        return;
      }
      if (seq !== state.requestSeq) return;

      let payload = null;
      try {
        payload = await response.json();
      } catch (_) {
        payload = null;
      }
      if (seq !== state.requestSeq) return;

      if (!response.ok) {
        let message = `识别失败（HTTP ${response.status}），请稍后重试。`;
        if (
          payload &&
          payload.detail &&
          typeof payload.detail.message === "string" &&
          payload.detail.message
        ) {
          message = payload.detail.message;
        }
        showFailure(message);
        return;
      }

      if (!payload || typeof payload.text !== "string") {
        showFailure("服务返回的数据格式异常，请稍后重试。");
        return;
      }

      setResult(payload);
      setStatus("识别完成");
      announce("识别完成");
    } catch (error) {
      if (seq !== state.requestSeq) return;
      if (error && error.name === "AbortError") return;
      showFailure("识别失败，请稍后重试。");
    } finally {
      if (seq === state.requestSeq) {
        state.controller = null;
        setLoading(false);
        els.resultText.placeholder = "识别结果将显示在这里…";
        updateButtons();
      }
    }
  }

  // ---------- copy ----------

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
      announce("识别结果已复制到剪贴板");
    } else {
      els.resultText.focus();
      els.resultText.select();
      showError("无法自动复制，已选中文本，请按 Ctrl+C 手动复制。");
      announce("无法自动复制，已选中文本");
    }
  }

  // ---------- engine health ----------

  async function loadHealth() {
    els.engineBadge.dataset.state = "loading";
    els.engineBadge.title = "正在检查本地 OCR 引擎";
    els.engineText.textContent = "正在检查本地引擎…";

    try {
      const response = await fetch("/api/health", {
        headers: { Accept: "application/json" },
        cache: "no-store",
      });
      let payload = null;
      try {
        payload = await response.json();
      } catch (_) {
        payload = null;
      }

      if (!response.ok) {
        let message = "OCR 引擎不可用";
        if (
          payload &&
          payload.detail &&
          typeof payload.detail.message === "string" &&
          payload.detail.message
        ) {
          message = payload.detail.message;
        }
        throw new Error(message);
      }
      if (!payload || typeof payload !== "object") {
        throw new Error("服务返回的数据格式异常。");
      }

      const engine =
        typeof payload.engine === "string" && payload.engine ? payload.engine : "Tesseract";
      els.engineBadge.dataset.state = "ok";
      els.engineBadge.title = `本地 OCR 引擎就绪：${engine}`;
      els.engineText.textContent = `引擎就绪：${engine}`;

      const maxMb = Number(payload.max_upload_mb);
      if (Number.isFinite(maxMb) && maxMb > 0) {
        state.maxUploadMb = maxMb;
        state.maxUploadBytes = maxMb * 1024 * 1024;
        els.uploadHint.textContent = `支持 PNG、JPG、BMP、WEBP、TIFF，最大 ${maxMb} MB`;
      }
    } catch (error) {
      const message =
        error instanceof TypeError
          ? "无法连接到本地服务，请确认程序仍在运行。"
          : error instanceof Error && error.message
            ? error.message
            : "OCR 引擎不可用";
      els.engineBadge.dataset.state = "error";
      els.engineBadge.title = message;
      els.engineText.textContent = "引擎不可用";
      if (!state.loading && !state.hasText) showError(message);
    }
  }

  // ---------- image modal ----------

  function isModalImageReady() {
    return state.modalOpen && els.modalImage.naturalWidth > 0 && els.modalImage.naturalHeight > 0;
  }

  function fitModalScale() {
    const nw = els.modalImage.naturalWidth;
    const nh = els.modalImage.naturalHeight;
    if (!nw || !nh) return 1;

    const stageStyle = window.getComputedStyle(els.imageModalStage);
    const padX =
      (parseFloat(stageStyle.paddingLeft) || 0) + (parseFloat(stageStyle.paddingRight) || 0);
    const padY =
      (parseFloat(stageStyle.paddingTop) || 0) + (parseFloat(stageStyle.paddingBottom) || 0);
    const availW = Math.max(1, els.imageModalBody.offsetWidth - padX);
    const availH = Math.max(1, els.imageModalBody.offsetHeight - padY);
    return Math.min(availW / nw, availH / nh, MAX_FIT_UPSCALE);
  }

  function resetModalControls() {
    els.zoomOutBtn.disabled = true;
    els.fitBtn.disabled = true;
    els.zoomInBtn.disabled = true;
    els.zoomLevel.textContent = "适应窗口";
    els.zoomLevel.title = "";
  }

  function setModalControls(zoom, fit) {
    const atFit = zoom === null;
    const atMax = !atFit && zoom >= MAX_MODAL_ZOOM - 0.0001;
    els.zoomOutBtn.disabled = atFit;
    els.fitBtn.disabled = atFit;
    els.zoomInBtn.disabled = atMax;
    els.modalImage.classList.toggle("is-zoomed", !atFit);
    if (atFit) {
      els.zoomLevel.textContent = "适应窗口";
      els.zoomLevel.title = `适应窗口（${Math.round(fit * 100)}%）`;
    } else {
      els.zoomLevel.textContent = `${Math.round(zoom * 100)}%`;
      els.zoomLevel.title = `当前缩放 ${Math.round(zoom * 100)}%`;
    }
  }

  function clearModalImageSource() {
    els.modalImage.classList.remove("is-zoomed");
    els.modalImage.style.width = "";
    els.modalImage.style.height = "";
    els.modalImage.removeAttribute("src");
    els.imageModalDims.textContent = "";
    els.imageModalBody.scrollLeft = 0;
    els.imageModalBody.scrollTop = 0;
    resetModalControls();
  }

  function applyModalZoom(nextZoom) {
    if (!state.modalOpen) return;
    const nw = els.modalImage.naturalWidth;
    const nh = els.modalImage.naturalHeight;
    if (!nw || !nh) {
      resetModalControls();
      return;
    }

    const body = els.imageModalBody;
    const fit = fitModalScale();
    let zoom = null;
    if (typeof nextZoom === "number" && Number.isFinite(nextZoom)) {
      const clamped = Math.min(MAX_MODAL_ZOOM, Math.max(fit, nextZoom));
      zoom = clamped <= fit * 1.02 ? null : clamped;
    }

    const prevContentW = body.scrollWidth;
    const prevContentH = body.scrollHeight;
    const centerX =
      prevContentW > 0 ? (body.scrollLeft + body.clientWidth / 2) / prevContentW : 0.5;
    const centerY =
      prevContentH > 0 ? (body.scrollTop + body.clientHeight / 2) / prevContentH : 0.5;

    const scale = zoom === null ? fit : zoom;
    const width = Math.max(1, Math.floor(nw * scale));
    const height = Math.max(1, Math.floor(nh * scale));

    state.modalZoom = zoom;
    els.modalImage.style.width = `${width}px`;
    els.modalImage.style.height = `${height}px`;
    setModalControls(zoom, fit);

    if (zoom === null) {
      body.scrollLeft = 0;
      body.scrollTop = 0;
      return;
    }

    const maxLeft = Math.max(0, body.scrollWidth - body.clientWidth);
    const maxTop = Math.max(0, body.scrollHeight - body.clientHeight);
    body.scrollLeft = Math.max(
      0,
      Math.min(maxLeft, centerX * body.scrollWidth - body.clientWidth / 2)
    );
    body.scrollTop = Math.max(
      0,
      Math.min(maxTop, centerY * body.scrollHeight - body.clientHeight / 2)
    );
  }

  function zoomInModal() {
    if (!isModalImageReady()) return;
    const fit = fitModalScale();
    const current = state.modalZoom === null ? fit : state.modalZoom;
    const next = Math.min(MAX_MODAL_ZOOM, Math.max(1, current * MODAL_ZOOM_STEP));
    if (next <= current + 0.001) return;
    applyModalZoom(next);
  }

  function zoomOutModal() {
    if (!isModalImageReady() || state.modalZoom === null) return;
    applyModalZoom(state.modalZoom / MODAL_ZOOM_STEP);
  }

  function toggleModalZoom() {
    if (!isModalImageReady()) return;
    if (state.modalZoom === null) zoomInModal();
    else applyModalZoom(null);
  }

  function onModalImageLoaded() {
    if (!state.modalOpen) return;
    const nw = els.modalImage.naturalWidth;
    const nh = els.modalImage.naturalHeight;
    if (!nw || !nh) {
      els.imageModalDims.textContent = "原图加载失败";
      resetModalControls();
      return;
    }
    els.imageModalDims.textContent = `${nw} × ${nh} 像素`;
    applyModalZoom(null);
  }

  function onModalImageError() {
    if (!state.modalOpen) return;
    els.imageModalDims.textContent = "原图加载失败";
    resetModalControls();
  }

  function openImageModal() {
    if (!state.previewUrl || state.modalOpen) return;
    state.modalOpen = true;
    state.modalZoom = null;
    state.modalWheelDelta = 0;
    state.modalReturnFocus =
      document.activeElement && typeof document.activeElement.focus === "function"
        ? document.activeElement
        : els.zoomBtn;

    els.modalImage.classList.remove("is-zoomed");
    els.modalImage.style.width = "";
    els.modalImage.style.height = "";
    els.imageModalDims.textContent = "";
    els.imageModalBody.scrollLeft = 0;
    els.imageModalBody.scrollTop = 0;
    resetModalControls();

    const name = els.fileName.textContent || "图片";
    const size = els.fileSize.textContent || "";
    els.imageModalMeta.textContent = size ? `${name} · ${size}` : name;
    els.modalImage.alt = `原图预览：${name}`;

    els.imageModal.hidden = false;
    document.body.classList.add("modal-open");

    if (els.modalImage.getAttribute("src") !== state.previewUrl) {
      els.modalImage.src = state.previewUrl;
    }
    if (els.modalImage.complete && els.modalImage.naturalWidth > 0) {
      onModalImageLoaded();
    }
    els.modalCloseBtn.focus({ preventScroll: true });
  }

  function closeImageModal(restoreFocus = true) {
    if (!state.modalOpen) return;
    state.modalOpen = false;
    state.modalZoom = null;
    state.modalWheelDelta = 0;
    els.imageModal.hidden = true;
    document.body.classList.remove("modal-open");
    resetModalStage();
    resetModalControls();

    const target = state.modalReturnFocus;
    state.modalReturnFocus = null;
    if (!restoreFocus) return;

    if (
      target &&
      target !== document.body &&
      target !== document.documentElement &&
      target.isConnected &&
      typeof target.focus === "function" &&
      target.getClientRects().length > 0
    ) {
      target.focus({ preventScroll: true });
    } else if (!els.zoomBtn.disabled && els.zoomBtn.getClientRects().length > 0) {
      els.zoomBtn.focus({ preventScroll: true });
    }
  }

  function resetModalStage() {
    els.modalImage.classList.remove("is-zoomed");
    els.modalImage.style.width = "";
    els.modalImage.style.height = "";
    els.imageModalBody.scrollLeft = 0;
    els.imageModalBody.scrollTop = 0;
  }

  function getModalFocusable() {
    const selector =
      'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), ' +
      'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    return Array.from(els.imageModal.querySelectorAll(selector)).filter(
      (element) => element.getClientRects().length > 0
    );
  }

  function handleWindowKeydown(event) {
    if (!state.modalOpen) return;

    if (event.key === "Escape") {
      event.preventDefault();
      closeImageModal();
      return;
    }

    if (event.key === "Tab") {
      const focusable = getModalFocusable();
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const active = document.activeElement;
      if (!els.imageModal.contains(active)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      } else if (event.shiftKey && active === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && active === last) {
        event.preventDefault();
        first.focus();
      }
      return;
    }

    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === "+" || event.key === "=" || event.key === "Add") {
      event.preventDefault();
      zoomInModal();
    } else if (event.key === "-" || event.key === "_" || event.key === "Subtract") {
      event.preventDefault();
      zoomOutModal();
    } else if (event.key === "0") {
      event.preventDefault();
      applyModalZoom(null);
    }
  }

  function handleModalWheel(event) {
    if (!state.modalOpen || !(event.ctrlKey || event.metaKey) || event.deltaY === 0) return;
    event.preventDefault();
    const unit = event.deltaMode === 1 ? 32 : event.deltaMode === 2 ? 320 : 1;
    state.modalWheelDelta += event.deltaY * unit;
    if (Math.abs(state.modalWheelDelta) < MODAL_WHEEL_STEP) return;
    const direction = state.modalWheelDelta < 0 ? -1 : 1;
    state.modalWheelDelta = 0;
    if (direction < 0) zoomInModal();
    else zoomOutModal();
  }

  function handleWindowResize() {
    if (!state.modalOpen) return;
    if (state.modalResizeFrame !== null) {
      window.cancelAnimationFrame(state.modalResizeFrame);
    }
    state.modalResizeFrame = window.requestAnimationFrame(() => {
      state.modalResizeFrame = null;
      if (state.modalOpen) applyModalZoom(state.modalZoom);
    });
  }

  // ---------- event wiring ----------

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

    els.zoomBtn.addEventListener("click", openImageModal);
    els.modalCloseBtn.addEventListener("click", () => closeImageModal());
    els.imageModal.addEventListener("click", (event) => {
      if (event.target === els.imageModal) closeImageModal();
    });
    els.zoomInBtn.addEventListener("click", zoomInModal);
    els.zoomOutBtn.addEventListener("click", zoomOutModal);
    els.fitBtn.addEventListener("click", () => applyModalZoom(null));
    els.modalImage.addEventListener("dblclick", toggleModalZoom);
    els.modalImage.addEventListener("load", onModalImageLoaded);
    els.modalImage.addEventListener("error", onModalImageError);
    els.imageModalBody.addEventListener("wheel", handleModalWheel, { passive: false });
    window.addEventListener("keydown", handleWindowKeydown);
    window.addEventListener("resize", handleWindowResize);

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
        announce("一次只能识别一张图片");
        return;
      }
      handleFile(files[0]);
    });

    // Dropping a file outside the dropzone should not navigate away from the page.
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

  bindEvents();
  updateButtons();
  void loadHealth();
})();
