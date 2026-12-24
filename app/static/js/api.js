export class ApiError extends Error {
  constructor(message, { status = 0, code = "request_failed" } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

async function requestJson(url, options = {}) {
  const { headers = {}, ...rest } = options;
  let response;
  try {
    response = await fetch(url, {
      ...rest,
      headers: { Accept: "application/json", ...headers },
    });
  } catch (error) {
    if (error && error.name === "AbortError") throw error;
    throw new ApiError("无法连接到本地服务，请确认程序仍在运行后重试。", {
      code: "network_error",
    });
  }

  let payload = null;
  try {
    payload = await response.json();
  } catch (_) {
    payload = null;
  }

  if (!response.ok) {
    const detail =
      payload && payload.detail && typeof payload.detail === "object" ? payload.detail : {};
    const message =
      typeof detail.message === "string" && detail.message
        ? detail.message
        : `请求失败（HTTP ${response.status}），请稍后重试。`;
    throw new ApiError(message, {
      status: response.status,
      code: typeof detail.code === "string" ? detail.code : "http_error",
    });
  }

  if (payload === null || typeof payload !== "object") {
    throw new ApiError("服务返回的数据格式异常，请稍后重试。", {
      status: response.status,
      code: "invalid_response",
    });
  }
  return payload;
}

export function getHealth() {
  return requestJson("/api/health", { cache: "no-store" });
}

export function getWordBanks() {
  return requestJson("/api/word-banks", { cache: "no-store" });
}

export function createDictationSession(bankId, count, { signal } = {}) {
  return requestJson("/api/dictation-sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ bank_id: bankId, count }),
    signal,
  });
}

export function gradeDictation(sessionId, file, { signal } = {}) {
  const form = new FormData();
  form.append("file", file, file.name || "answer.jpg");
  return requestJson(`/api/dictation-sessions/${encodeURIComponent(sessionId)}/grade`, {
    method: "POST",
    body: form,
    signal,
  });
}

export function recognizeOcr(file, { signal } = {}) {
  const form = new FormData();
  form.append("file", file, file.name || "image.png");
  return requestJson("/api/ocr", { method: "POST", body: form, signal });
}
