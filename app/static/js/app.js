import { getHealth } from "./api.js";
import { initDictation } from "./dictation.js";
import { createImageModal } from "./image-modal.js";
import { initOcrTool } from "./ocr.js";

const liveRegion = document.getElementById("liveRegion");
let announceTimer = null;

function announce(message) {
  if (!liveRegion || typeof message !== "string" || !message) return;
  if (announceTimer !== null) {
    window.clearTimeout(announceTimer);
    announceTimer = null;
  }
  liveRegion.textContent = "";
  announceTimer = window.setTimeout(() => {
    announceTimer = null;
    liveRegion.textContent = message;
  }, 30);
}

function initTabs({ onLeaveDictation } = {}) {
  const tabs = Array.from(document.querySelectorAll(".tool-tab"));
  const panels = {
    dictation: document.getElementById("panelDictation"),
    ocr: document.getElementById("panelOcr"),
  };
  if (!tabs.length) return;

  function activateTab(tab, { focus = false } = {}) {
    if (!tab || !panels[tab.dataset.panel]) return;
    const previous = tabs.find((item) => item.getAttribute("aria-selected") === "true");
    if (previous === tab) {
      if (focus) tab.focus({ preventScroll: true });
      return;
    }

    for (const item of tabs) {
      const selected = item === tab;
      item.classList.toggle("is-active", selected);
      item.setAttribute("aria-selected", selected ? "true" : "false");
      item.tabIndex = selected ? 0 : -1;
    }
    for (const [name, panel] of Object.entries(panels)) {
      if (panel) panel.hidden = name !== tab.dataset.panel;
    }
    if (focus) tab.focus({ preventScroll: true });
    if (
      previous &&
      previous.dataset.panel === "dictation" &&
      tab.dataset.panel !== "dictation" &&
      typeof onLeaveDictation === "function"
    ) {
      onLeaveDictation();
    }
  }

  for (const tab of tabs) {
    tab.addEventListener("click", () => activateTab(tab));
  }

  const tabList = tabs[0].parentElement;
  if (tabList) {
    tabList.addEventListener("keydown", (event) => {
      const current = event.target.closest(".tool-tab");
      if (!current) return;
      const index = tabs.indexOf(current);
      if (index < 0) return;

      let nextIndex = null;
      if (event.key === "ArrowRight" || event.key === "ArrowDown") {
        nextIndex = (index + 1) % tabs.length;
      } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
        nextIndex = (index - 1 + tabs.length) % tabs.length;
      } else if (event.key === "Home") {
        nextIndex = 0;
      } else if (event.key === "End") {
        nextIndex = tabs.length - 1;
      }
      if (nextIndex === null) return;
      event.preventDefault();
      activateTab(tabs[nextIndex], { focus: true });
    });
  }
}

function setBadge(badge, textEl, state, text, title) {
  if (!badge || !textEl) return;
  badge.dataset.state = state;
  textEl.textContent = text;
  if (title) badge.title = title;
}

function initHealth({ ocrTool, dictationTool }) {
  const engineBadge = document.getElementById("engineBadge");
  const engineText = document.getElementById("engineText");
  const ttsBadge = document.getElementById("ttsBadge");
  const ttsText = document.getElementById("ttsText");

  async function refreshHealth() {
    setBadge(engineBadge, engineText, "loading", "正在检查本地引擎…", "正在检查本地 OCR 引擎");
    setBadge(ttsBadge, ttsText, "loading", "正在检查语音引擎…", "正在检查本地语音引擎");
    try {
      const payload = await getHealth();
      const engine = typeof payload.engine === "string" && payload.engine ? payload.engine : "Tesseract";
      setBadge(engineBadge, engineText, "ok", `引擎就绪：${engine}`, `本地 OCR 引擎：${engine}`);

      if (payload.tts_ready === true) {
        const ttsEngine =
          typeof payload.tts_engine === "string" && payload.tts_engine ? payload.tts_engine : "Piper";
        const voice = typeof payload.tts_voice === "string" ? payload.tts_voice : "";
        setBadge(
          ttsBadge,
          ttsText,
          "ok",
          `语音就绪：${ttsEngine}`,
          voice ? `本地语音引擎：${ttsEngine} · ${voice}` : `本地语音引擎：${ttsEngine}`
        );
      } else {
        const reason =
          typeof payload.tts_message === "string" && payload.tts_message
            ? payload.tts_message
            : "本地语音引擎未就绪";
        setBadge(ttsBadge, ttsText, "error", "语音引擎未就绪", reason);
      }

      if (ocrTool) ocrTool.applyHealth(payload);
      if (dictationTool) dictationTool.applyHealth(payload, null);
    } catch (error) {
      const message =
        error && error.message
          ? error.message
          : "无法连接到本地服务，请确认程序仍在运行。";
      setBadge(engineBadge, engineText, "error", "OCR 引擎连接失败", message);
      setBadge(ttsBadge, ttsText, "error", "语音引擎连接失败", message);
      if (ocrTool) ocrTool.showHealthError(message);
      if (dictationTool) dictationTool.applyHealth(null, message);
    }
  }

  void refreshHealth();
}

const imageModal = createImageModal();
const ocrTool = initOcrTool({ announce, imageModal });
const dictationTool = initDictation({ announce, imageModal });

initTabs({
  onLeaveDictation: () => dictationTool.handleTabHidden(),
});
initHealth({ ocrTool, dictationTool });
