const DEFAULT_META = "请将纸张放平，光线充足，字迹清晰";

export function createCameraController({ onFile, onCancel, announce } = {}) {
  const byId = (id) => document.getElementById(id);
  const els = {
    modal: byId("cameraModal"),
    meta: byId("cameraModalMeta"),
    captureBtn: byId("cameraCaptureBtn"),
    fileBtn: byId("cameraFileBtn"),
    cancelBtn: byId("cameraCancelBtn"),
    closeBtn: byId("cameraCloseBtn"),
    captureInput: byId("cameraCaptureInput"),
    fileInput: byId("cameraFileInput"),
    error: byId("cameraError"),
  };

  if (!els.modal) {
    return {
      open() {},
      close() {},
      cancel() {},
      isOpen: () => false,
    };
  }

  let opened = false;
  let returnFocus = null;

  function notify(message) {
    if (typeof announce === "function" && message) announce(message);
  }

  function clearError() {
    els.error.hidden = true;
    els.error.textContent = "";
  }

  function showError(message) {
    els.error.textContent = message;
    els.error.hidden = false;
  }

  function resetInputs() {
    els.captureInput.value = "";
    els.fileInput.value = "";
  }

  function focusReturnTarget() {
    const target = returnFocus;
    returnFocus = null;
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

  function resetForOpen() {
    clearError();
    resetInputs();
    els.meta.textContent = DEFAULT_META;
  }

  function open() {
    const active = document.activeElement;
    returnFocus =
      active && typeof active.focus === "function" && active !== document.body ? active : null;
    opened = true;
    resetForOpen();
    els.modal.hidden = false;
    document.body.classList.add("modal-open");
    els.captureBtn.focus({ preventScroll: true });
    notify("请选择拍照或从相册选择");
  }

  function close(restoreFocus = true) {
    if (!opened && els.modal.hidden) {
      resetInputs();
      return;
    }
    opened = false;
    els.modal.hidden = true;
    document.body.classList.remove("modal-open");
    clearError();
    resetInputs();
    if (restoreFocus) focusReturnTarget();
    else returnFocus = null;
  }

  function cancel() {
    const wasOpen = opened;
    close(true);
    if (wasOpen && typeof onCancel === "function") onCancel();
  }

  function triggerInput(input) {
    if (!opened) return;
    clearError();
    try {
      input.click();
    } catch (_) {
      showError("无法打开相机或文件选择，请重试。");
    }
  }

  function handleInputChange(input) {
    const files = input.files;
    const file = files && files[0];
    input.value = "";
    if (!file) return;
    close(false);
    if (typeof onFile === "function") onFile(file);
  }

  function focusableElements() {
    const selector = 'button:not([disabled]):not([hidden]), [tabindex]:not([tabindex="-1"])';
    return Array.from(els.modal.querySelectorAll(selector)).filter(
      (element) => element.getClientRects().length > 0 && !element.hidden
    );
  }

  function trapFocus(event) {
    const focusable = focusableElements();
    if (focusable.length === 0) {
      event.preventDefault();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    const active = document.activeElement;
    if (!els.modal.contains(active)) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    } else if (event.shiftKey && active === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function onWindowKeydown(event) {
    if (!opened) return;
    if (event.key === "Escape") {
      event.preventDefault();
      cancel();
      return;
    }
    if (event.key === "Tab") trapFocus(event);
  }

  els.captureBtn.addEventListener("click", () => triggerInput(els.captureInput));
  els.fileBtn.addEventListener("click", () => triggerInput(els.fileInput));
  els.captureInput.addEventListener("change", () => handleInputChange(els.captureInput));
  els.fileInput.addEventListener("change", () => handleInputChange(els.fileInput));
  els.cancelBtn.addEventListener("click", cancel);
  els.closeBtn.addEventListener("click", cancel);
  els.modal.addEventListener("click", (event) => {
    if (event.target === els.modal) cancel();
  });
  window.addEventListener("keydown", onWindowKeydown);

  return {
    open,
    close,
    cancel,
    isOpen: () => opened,
  };
}
