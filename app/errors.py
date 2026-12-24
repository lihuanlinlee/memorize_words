from __future__ import annotations


class OcrToolError(Exception):
    """Error carrying an HTTP status, a stable code and a user-facing message."""

    code = "ocr_error"
    status_code = 500
    default_message = "OCR 工具发生错误，请稍后重试。"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class InvalidImageError(OcrToolError):
    code = "invalid_image"
    status_code = 400
    default_message = "图片无法读取或已损坏，请更换一张图片。"


class UnsupportedImageError(OcrToolError):
    code = "unsupported_image"
    status_code = 415
    default_message = "暂不支持该图片格式，请使用 PNG、JPG、BMP、WEBP 或 TIFF。"


class ImageTooLargeError(OcrToolError):
    code = "image_too_large"
    status_code = 413
    default_message = "图片过大，请压缩或裁剪后重试。"


class EngineUnavailableError(OcrToolError):
    code = "engine_unavailable"
    status_code = 503
    default_message = "OCR 引擎尚未就绪，请检查 Tesseract 是否已正确安装。"


class OcrTimeoutError(OcrToolError):
    code = "ocr_timeout"
    status_code = 504
    default_message = "识别超时，请尝试上传尺寸较小的图片。"


class OcrProcessingError(OcrToolError):
    code = "ocr_failed"
    status_code = 500
    default_message = "OCR 识别失败，请稍后重试。"


class NoTextError(OcrToolError):
    code = "no_text"
    status_code = 422
    default_message = "未检测到英文文字，请尝试更清晰的图片。"


class InvalidRequestError(OcrToolError):
    code = "invalid_request"
    status_code = 422
    default_message = "请求无效，请检查提交的字段与格式。"


class WordBankNotFoundError(OcrToolError):
    code = "word_bank_not_found"
    status_code = 404
    default_message = "未找到所选词库，请刷新页面后重试。"


class InvalidCountError(OcrToolError):
    code = "invalid_count"
    status_code = 422
    default_message = "背诵数量不合法，请选择词库范围内的整数。"


class SessionNotFoundError(OcrToolError):
    code = "session_not_found"
    status_code = 404
    default_message = "默写会话不存在，请重新开始一轮。"


class SessionExpiredError(OcrToolError):
    code = "session_expired"
    status_code = 404
    default_message = "默写会话已过期，请重新开始一轮。"


class AudioNotFoundError(OcrToolError):
    code = "not_found"
    status_code = 404
    default_message = "未找到对应的默写音频。"


class PromptNotFoundError(OcrToolError):
    code = "not_found"
    status_code = 404
    default_message = "未找到对应的语音提示。"


class TtsUnavailableError(OcrToolError):
    code = "tts_unavailable"
    status_code = 503
    default_message = "本地语音引擎未就绪，请检查 tools/piper 目录与英文语音模型。"

