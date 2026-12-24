import { formatBytes, formatElapsed } from "./utils.js";

function describeStatus(item) {
  if (item.correct) return { text: "正确", className: "is-correct" };
  if (typeof item.recognized === "string" && item.recognized.trim()) {
    return { text: "错误", className: "is-wrong" };
  }
  return { text: "漏写", className: "is-missing" };
}

export function createResultView({ imageModal, announce } = {}) {
  const byId = (id) => document.getElementById(id);
  const els = {
    root: byId("gradeResultView"),
    scoreValue: byId("scoreValue"),
    scoreSub: byId("scoreSub"),
    time: byId("gradeTime"),
    confidenceChip: byId("gradeConfidenceChip"),
    confidence: byId("gradeConfidence"),
    dims: byId("gradeDims"),
    body: byId("gradeResultsBody"),
    rawDetails: byId("rawTextDetails"),
    rawText: byId("rawOcrText"),
    photo: byId("gradePhotoPreview"),
    zoomButton: byId("zoomResultPhotoBtn"),
  };

  let previewUrl = null;
  let previewFile = null;

  function revokePreview() {
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl);
      previewUrl = null;
    }
  }

  function clear() {
    revokePreview();
    previewFile = null;
    if (!els.root) return;
    els.root.dataset.level = "high";
    els.scoreValue.textContent = "0";
    els.scoreSub.textContent = "正确 0 / 0";
    els.time.textContent = "—";
    els.confidence.textContent = "—";
    els.confidenceChip.classList.remove("is-low");
    els.dims.textContent = "—";
    els.body.replaceChildren();
    els.rawText.textContent = "";
    els.rawDetails.open = false;
    els.photo.removeAttribute("src");
    if (els.zoomButton) els.zoomButton.disabled = true;
  }

  function buildRow(item, index) {
    const tr = document.createElement("tr");
    const correct = Boolean(item.correct);
    const recognized = typeof item.recognized === "string" ? item.recognized : "";
    const expected = typeof item.expected === "string" ? item.expected : "";
    const status = describeStatus({ correct, recognized });
    tr.className = correct ? "is-correct" : recognized ? "is-wrong" : "is-missing";

    const indexCell = document.createElement("td");
    indexCell.className = "cell-index";
    indexCell.textContent = String(index + 1);

    const expectedCell = document.createElement("td");
    expectedCell.className = "cell-word";
    expectedCell.textContent = expected;

    const recognizedCell = document.createElement("td");
    recognizedCell.className = recognized ? "cell-word" : "cell-word is-empty";
    recognizedCell.textContent = recognized || "—";

    const statusCell = document.createElement("td");
    const badge = document.createElement("span");
    badge.className = `status-badge ${status.className}`;
    badge.textContent = status.text;
    statusCell.appendChild(badge);

    const similarityCell = document.createElement("td");
    similarityCell.className = "cell-similarity";
    if (correct) {
      similarityCell.textContent = "100%";
    } else if (recognized) {
      const similarity = Number(item.similarity);
      similarityCell.textContent = `${Number.isFinite(similarity) ? Math.round(similarity) : 0}%`;
    } else {
      similarityCell.textContent = "—";
    }

    tr.append(indexCell, expectedCell, recognizedCell, statusCell, similarityCell);
    return tr;
  }

  function show(data, { file = null } = {}) {
    if (!els.root) return;
    const results = Array.isArray(data.results) ? data.results : [];
    const total = Number.isFinite(Number(data.total)) ? Number(data.total) : results.length;
    const correct = Number.isFinite(Number(data.correct)) ? Number(data.correct) : 0;
    const score = Number.isFinite(Number(data.score)) ? Number(data.score) : 0;

    els.scoreValue.textContent = String(score);
    els.scoreSub.textContent = `正确 ${correct} / ${total}`;
    els.root.dataset.level = score >= 90 ? "high" : score >= 60 ? "mid" : "low";

    const fragments = results.map((item, index) => buildRow(item || {}, index));
    els.body.replaceChildren(...fragments);

    els.rawText.textContent = typeof data.ocr_text === "string" ? data.ocr_text : "";
    els.rawDetails.open = false;

    const meta = data.meta && typeof data.meta === "object" ? data.meta : {};
    els.time.textContent = formatElapsed(meta.elapsed_ms);

    const confidence = Number(meta.average_confidence);
    if (Number.isFinite(confidence)) {
      els.confidence.textContent = `${confidence.toFixed(1)}%`;
      els.confidenceChip.classList.toggle("is-low", confidence < 80);
    } else {
      els.confidence.textContent = "—";
      els.confidenceChip.classList.remove("is-low");
    }

    const width = Number(meta.image_width);
    const height = Number(meta.image_height);
    els.dims.textContent =
      Number.isFinite(width) && width > 0 && Number.isFinite(height) && height > 0
        ? `${Math.round(width)} × ${Math.round(height)}`
        : "—";

    revokePreview();
    previewFile = file || null;
    if (file) {
      previewUrl = URL.createObjectURL(file);
      els.photo.src = previewUrl;
      els.zoomButton.disabled = false;
    } else {
      els.photo.removeAttribute("src");
      els.zoomButton.disabled = true;
    }
  }

  function openZoom() {
    if (!previewUrl || !imageModal) return;
    const name = previewFile && previewFile.name ? previewFile.name : "批改照片";
    const size =
      previewFile && typeof previewFile.size === "number" ? formatBytes(previewFile.size) : "";
    imageModal.open({ src: previewUrl, name, size });
    if (typeof announce === "function") announce("已打开原图预览");
  }

  if (els.zoomButton) {
    els.zoomButton.addEventListener("click", openZoom);
  }

  clear();
  return {
    root: els.root,
    show,
    clear,
    openZoom,
  };
}
