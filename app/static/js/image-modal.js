const MAX_MODAL_ZOOM = 6;
const MODAL_ZOOM_STEP = 1.5;
const MAX_FIT_UPSCALE = 3;
const MODAL_WHEEL_STEP = 40;

export function createImageModal() {
  const byId = (id) => document.getElementById(id);
  const els = {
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
  };

  const state = {
    open: false,
    zoom: null,
    returnFocus: null,
    resizeFrame: null,
    wheelDelta: 0,
  };

  function isImageReady() {
    return state.open && els.modalImage.naturalWidth > 0 && els.modalImage.naturalHeight > 0;
  }

  function fitScale() {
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

  function resetControls() {
    els.zoomOutBtn.disabled = true;
    els.fitBtn.disabled = true;
    els.zoomInBtn.disabled = true;
    els.zoomLevel.textContent = "适应窗口";
    els.zoomLevel.title = "";
  }

  function setControls(zoom, fit) {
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

  function resetStage() {
    els.modalImage.classList.remove("is-zoomed");
    els.modalImage.style.width = "";
    els.modalImage.style.height = "";
    els.imageModalBody.scrollLeft = 0;
    els.imageModalBody.scrollTop = 0;
  }

  function clearSource() {
    resetStage();
    els.modalImage.removeAttribute("src");
    els.imageModalDims.textContent = "";
    resetControls();
  }

  function applyZoom(nextZoom) {
    if (!state.open) return;
    const nw = els.modalImage.naturalWidth;
    const nh = els.modalImage.naturalHeight;
    if (!nw || !nh) {
      resetControls();
      return;
    }

    const body = els.imageModalBody;
    const fit = fitScale();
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

    state.zoom = zoom;
    els.modalImage.style.width = `${width}px`;
    els.modalImage.style.height = `${height}px`;
    setControls(zoom, fit);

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

  function zoomIn() {
    if (!isImageReady()) return;
    const fit = fitScale();
    const current = state.zoom === null ? fit : state.zoom;
    const next = Math.min(MAX_MODAL_ZOOM, Math.max(1, current * MODAL_ZOOM_STEP));
    if (next <= current + 0.001) return;
    applyZoom(next);
  }

  function zoomOut() {
    if (!isImageReady() || state.zoom === null) return;
    applyZoom(state.zoom / MODAL_ZOOM_STEP);
  }

  function toggleZoom() {
    if (!isImageReady()) return;
    if (state.zoom === null) zoomIn();
    else applyZoom(null);
  }

  function onImageLoaded() {
    if (!state.open) return;
    const nw = els.modalImage.naturalWidth;
    const nh = els.modalImage.naturalHeight;
    if (!nw || !nh) {
      els.imageModalDims.textContent = "原图加载失败";
      resetControls();
      return;
    }
    els.imageModalDims.textContent = `${nw} × ${nh} 像素`;
    applyZoom(null);
  }

  function onImageError() {
    if (!state.open) return;
    els.imageModalDims.textContent = "原图加载失败";
    resetControls();
  }

  function open({ src, name = "图片", size = "", returnFocus = null } = {}) {
    if (!src) return;
    if (state.open) close(false);
    state.open = true;
    state.zoom = null;
    state.wheelDelta = 0;
    state.returnFocus =
      returnFocus ||
      (document.activeElement && typeof document.activeElement.focus === "function"
        ? document.activeElement
        : null);

    els.modalImage.classList.remove("is-zoomed");
    els.modalImage.style.width = "";
    els.modalImage.style.height = "";
    els.imageModalDims.textContent = "";
    els.imageModalBody.scrollLeft = 0;
    els.imageModalBody.scrollTop = 0;
    resetControls();

    els.imageModalMeta.textContent = size ? `${name} · ${size}` : name;
    els.modalImage.alt = `原图预览：${name}`;

    els.imageModal.hidden = false;
    document.body.classList.add("modal-open");

    if (els.modalImage.getAttribute("src") !== src) {
      els.modalImage.src = src;
    }
    if (els.modalImage.complete && els.modalImage.naturalWidth > 0) {
      onImageLoaded();
    }
    els.modalCloseBtn.focus({ preventScroll: true });
  }

  function close(restoreFocus = true) {
    if (!state.open) return;
    state.open = false;
    state.zoom = null;
    state.wheelDelta = 0;
    els.imageModal.hidden = true;
    document.body.classList.remove("modal-open");
    resetStage();
    resetControls();

    const target = state.returnFocus;
    state.returnFocus = null;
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
    }
  }

  function reset() {
    if (state.open) close(false);
    clearSource();
  }

  function focusableElements() {
    const selector =
      'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), ' +
      'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    return Array.from(els.imageModal.querySelectorAll(selector)).filter(
      (element) => element.getClientRects().length > 0
    );
  }

  function onWindowKeydown(event) {
    if (!state.open) return;

    if (event.key === "Escape") {
      event.preventDefault();
      close();
      return;
    }

    if (event.key === "Tab") {
      const focusable = focusableElements();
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
      zoomIn();
    } else if (event.key === "-" || event.key === "_" || event.key === "Subtract") {
      event.preventDefault();
      zoomOut();
    } else if (event.key === "0") {
      event.preventDefault();
      applyZoom(null);
    }
  }

  function onWheel(event) {
    if (!state.open || !(event.ctrlKey || event.metaKey) || event.deltaY === 0) return;
    event.preventDefault();
    const unit = event.deltaMode === 1 ? 32 : event.deltaMode === 2 ? 320 : 1;
    state.wheelDelta += event.deltaY * unit;
    if (Math.abs(state.wheelDelta) < MODAL_WHEEL_STEP) return;
    const direction = state.wheelDelta < 0 ? -1 : 1;
    state.wheelDelta = 0;
    if (direction < 0) zoomIn();
    else zoomOut();
  }

  function onWindowResize() {
    if (!state.open) return;
    if (state.resizeFrame !== null) {
      window.cancelAnimationFrame(state.resizeFrame);
    }
    state.resizeFrame = window.requestAnimationFrame(() => {
      state.resizeFrame = null;
      if (state.open) applyZoom(state.zoom);
    });
  }

  els.modalCloseBtn.addEventListener("click", () => close());
  els.imageModal.addEventListener("click", (event) => {
    if (event.target === els.imageModal) close();
  });
  els.zoomInBtn.addEventListener("click", zoomIn);
  els.zoomOutBtn.addEventListener("click", zoomOut);
  els.fitBtn.addEventListener("click", () => applyZoom(null));
  els.modalImage.addEventListener("dblclick", toggleZoom);
  els.modalImage.addEventListener("load", onImageLoaded);
  els.modalImage.addEventListener("error", onImageError);
  els.imageModalBody.addEventListener("wheel", onWheel, { passive: false });
  window.addEventListener("keydown", onWindowKeydown);
  window.addEventListener("resize", onWindowResize);

  return {
    open,
    close,
    reset,
    isOpen: () => state.open,
  };
}
