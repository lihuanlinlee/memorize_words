---
name: build-dictation-ocr-app
description: "开发、扩展、修复与验证本地离线“英语单词默写 + 拍照 OCR 批改”Web 应用（FastAPI + Tesseract + Piper TTS + 原生 HTML/CSS/ES Modules + 手机原生相机 input capture）。在修改 E:\\project\\memorize_words 或构建同类离线默写/OCR 工具时使用：词库与内存会话、TTS 音频缓存与每词 3 遍/间隔 3 秒播放调度、手机系统相机拍照/相册选图、仅识别英文的 OCR 过滤、逐词批改评分、原图放大、pytest 回归与手机视口 CDP 端到端验证。"
---

# 英语默写与 OCR 工具开发

## 项目定位与红线

- 项目根：`E:\project\memorize_words`；Python 3.15.2 + `.venv`；Windows 10/11。
- 完全本地离线：OCR 用 `tools/tesseract/`，TTS 用 `tools/piper/piper.exe` + `en_US-ljspeech-medium`；禁止引入云端 OCR/TTS 或 CDN 资源。
- 产品**仅面向手机**：拍照用 `<input type="file" accept="image/*" capture="environment">` + 相册 `accept="image/*"`；**不要**实现桌面浏览器 `getUserMedia`。
- 默写时默认显示当前正在朗读的单词，可点击“隐藏单词 / 显示单词”切换；隐藏时 `#liveWord` 不保留单词文本。音频 URL 与 TTS 缓存文件名仍不得泄露单词（只用序号/哈希）。
- 朗读节奏固定：开始提示 → 每词 3 遍，遍间 3 秒 → 词后 3 秒缓冲 → 完成提示 → 才显示“开始批改”。
- OCR 仅识别英文：过滤中文/CJK，保留阿拉伯数字、撇号、连字符/破折号、英文标点、空格、换行与空行；不纠正拼写与大小写。
- 批改不落库：会话与成绩仅内存保存，重启清空；无数据库、无历史文件。
- 保留原 OCR 工具标签页及 `/api/ocr` 行为；所有既有测试必须继续通过。
- 面向用户的文档为中文：`README.md`（使用说明）、`DEVELOPMENT_PLAN.md`（方案与实施记录），行为变更后同步更新。

## 按任务定位

| 任务 | 先看 | 关键文件 | 详细参考 |
| --- | --- | --- | --- |
| 改配置/超时/节奏/路径 | `app/config.py`、`README.md` | `app/config.py` | `references/architecture.md` |
| 词库格式/加载/新词库 | `data/word_banks/basic_100.json` | `app/word_banks.py`、`tests/test_word_banks.py` | `references/architecture.md` |
| TTS/Piper/缓存/提示音 | `scripts/build_audio.py` | `app/tts.py`、`tests/test_tts.py`、`data/prompts/` | `references/architecture.md` |
| 会话/抽词/TTL/音频接口 | `app/sessions.py` | `app/main.py`、`tests/test_sessions.py` | `references/architecture.md` |
| 批改/对齐/评分/OCR 过滤 | `app/grading.py`、`app/ocr.py` | `tests/test_grading.py`、`tests/test_ocr.py` | `references/architecture.md` |
| 前端默写/播放/结果/相机 | `app/static/index.html`、`js/dictation.js` | `js/player.js`、`js/camera.js`、`js/result.js`、`style.css` | `references/architecture.md`、`references/lessons-learned.md` |
| 回归测试/手机 E2E/清理 | `tests/` | `tests/test_api.py`、CDP 脚本流程 | `references/verification.md` |
| 排查踩过的坑 | — | — | `references/lessons-learned.md` |

## 修改流程

1. 先读 `DEVELOPMENT_PLAN.md` 对应章节与目标模块；确认改动属于哪条红线（离线、手机相机、当前单词显示与隐藏、OCR 过滤、批改规则、不落库）。
2. 后端改动：保持现有分层 `config / errors / word_banks / tts / sessions / grading / main`；新增业务错误继承 `OcrToolError`（带稳定 `code`、`status_code`、中文 `message`）；保持错误响应 `{"detail":{"code":"...","message":"..."}}`。
3. 前端改动：原生 ES Modules，无构建步骤；按现有模块职责修改（`app.js` 壳/标签/健康状态、`dictation.js` 状态机、`player.js` 调度、`camera.js` 手机拍照弹窗、`result.js` 结果、`ocr.js` OCR 页、`image-modal.js` 放大弹窗、`api.js`、`utils.js`）。不要改回单文件 `/static/app.js`（静态资源测试会检查）。
4. 行为或参数变化：同步修改 `README.md`、`DEVELOPMENT_PLAN.md`、`tests/` 中相关断言。
5. 验证：先跑目标测试再跑全量 pytest；涉及页面/音频/相机/批改流程时按 `references/verification.md` 做手机视口（390×844）CDP 端到端回归。
6. 收尾：停止本地服务与 headless Chrome，删除 `.tmp/`、`__pycache__`，确认 `git status` 无测试产物。

## 必须保持的核心不变量

### 会话与 API

- `POST /api/dictation-sessions` 请求 `{"bank_id":"basic-100","count":N}`；响应包含 `session_id`、`bank{id,name}`、`total`、`repeats`、`repeat_gap_ms`、`word_gap_ms`、`announcements{start_url,finish_url}`、`items[{index,word,audio_url}]`；`word` 用于朗读时页面显示，音频 URL 仍只含序号。
- 抽词：每轮从词库随机、不重复，`count` 必须在 `1..词库总数`（布尔/非整数/越界返回 `invalid_count` 422）。
- 会话 TTL 默认 7200 秒；过期返回 `session_expired` 404，未知返回 `session_not_found` 404；`GET .../audio/{index}` 越界返回 404。
- 监听默认 `127.0.0.1:8000`；`run.py --host 0.0.0.0` 供手机局域网访问；端口占用自动向后尝试 20 个端口。
- 其他主要错误码：`invalid_image` 400、`unsupported_image` 415、`image_too_large` 413、`engine_unavailable` 503、`ocr_timeout` 504、`no_text` 422、`word_bank_not_found` 404、`tts_unavailable` 503。

### TTS 与播放调度

- Python 3.15 无法安装 `piper-tts`/`onnxruntime` 轮子，保持独立 `tools/piper/piper.exe` 子进程调用（`--json-input`、`--length_scale`、`--sentence_silence 0`、`creationflags=CREATE_NO_WINDOW`），输出先写临时文件、校验有效 WAV 后 `os.replace`。
- 音频缓存路径按 `sha256(voice|word)` 哈希命名，避免 URL 泄露单词；缓存缺失时按需生成；`scripts/build_audio.py [--force]` 可批量重建。
- 提示音为 Piper 英文预生成 WAV（`data/prompts/start.wav`、`finish.wav`），缺失时用 `PROMPT_FALLBACK_TEXT` 自动重新合成。
- 播放顺序必须由 `player.js` 用 `<audio>` 的 `ended` 事件 + `setTimeout` 驱动：开始提示在用户点击“开始默写”的用户手势内启动（规避自动播放限制）；每词 3 遍、遍间 `repeat_gap_ms`（3000）、词后 `word_gap_ms`（3000）；最后播放完成提示后回调 `onDone`。不要用单一 `setInterval` 估算播放完成。
- 默写中切换标签页要停止本轮（`handleTabHidden`）；离开页面/重新开始需清理定时器与音频。

### OCR 过滤

- 只用 Tesseract 英文识别；过滤中文/CJK 字符，但保留英文、数字、撇号、连字符/破折号及英文标点；尽量保留单词间多个空格、换行与空行；不做拼写与大小写纠正。
- 批改接口调用 `ocr.recognize(prepared, psm_hint=6)`，避免自动版面分析把短列表分成乱序列。
- 图像上传统一走 `imaging.prepare_image`（格式 PNG/JPG/BMP/WEBP/TIFF，默认 ≤20 MB、≤40MP、EXIF 方向处理）。

### 批改评分

- 解析：按行处理，去掉行首编号（`1.` `1)` `1、` `1:` `1 ` 等）；一行可含多个词；纯数字/纯符号 token 忽略；必须存在 ASCII 字母 token，否则抛 `NoTextError`（422 `no_text`）。
- 归一化：NFKC、统一弯撇号/各种破折号为直撇号/连字符、转小写、压缩空白、去词首尾非字母数字标点；撇号严格保留；连字符与空格等价。
- 对齐：动态规划（匹配 0、替换/删除/插入 1），支持多个识别 token 合并匹配一个连字符词；多识别出的额外词忽略不扣分；漏写/写错逐词标错。
- 得分：`round(correct / total * 100)`；`similarity` 用 `difflib.SequenceMatcher` 比例取整，仅展示用。
- 响应：`score, correct, total, ocr_text, results[{index,expected,recognized,correct,similarity}], meta{elapsed_ms,average_confidence,image_width,image_height}`。

### 手机相机与前端

- 仅用隐藏文件输入：`#cameraCaptureInput`（`accept="image/*" capture="environment"`）与 `#cameraFileInput`（`accept="image/*"`）；`camera.js` 中不得出现 `getUserMedia`。
- 弹窗 `#cameraModal` 提供“拍照 / 从相册选择 / 取消”；支持 Esc、点击遮罩、关闭按钮、焦点陷阱与焦点恢复；取消不改变当前会话；`change` 选到文件后关闭弹窗并直接上传批改。
- 状态机：`idle → creating → dictating → dictation_done → capturing → grading → graded`；异常回到可重试状态；`重新拍照批改` 保留同一会话，`再来一轮` 回 `idle`。
- 当前单词显示：`dictation.js` 维护 `currentWord` 与 `wordsVisible`（默认 `true`）。`#liveWord` 在 `speak` / `repeat_gap` / `word_gap` 显示 `session.items[wordIndex].word`，开始/完成提示不显示新词，进入 done 或重置时清空；`#toggleWordBtn` 切换可见性并同步 `aria-pressed`、`#toggleWordText`（“隐藏单词”/“显示单词”）与 `aria-label`。隐藏时 `#liveWord` 仅显示“单词已隐藏”或“准备中（已隐藏）”，不能把当前词留在 DOM 或其它朗读文案中；隐藏偏好跨轮保持。
- 结果页缺词行用 `is-missing`，错词用 `is-wrong`；上传照片用 Blob URL 展示并支持“放大原图”复用 `image-modal.js`。
- CSS 断点 920px / 560px；移动端结果页 `.grade-summary` 在纵向 flex 下要保持 `flex: none`（见 lessons-learned）；`.live-card .card-head .ghost-btn` 保持 `flex: 0 0 auto; white-space: nowrap`（避免“停止本轮”折行）；`.live-word-panel` 宽 `min(560px, 100%)`，单词 `clamp(30px, 8.5vw, 44px)` 且可换行；新增布局需在 390×844 下检查无横向溢出与异常留白。
- 静态资源测试会断言 JS 模块清单、`index.html` 含 `capture="environment"`、`id="liveWord"`/`id="toggleWordBtn"`、`camera.js` 不含 `getUserMedia`、旧 `/static/app.js` 不存在——改前端时同步维护这些测试。

## 常用命令

```powershell
# 全量测试（.venv Python 3.15.2；不要额外再加 -q，pyproject 已有 addopts="-q"）
$env:PYTHONUTF8='1'; $env:PYTHONPATH='E:\project\memorize_words'
$env:PYTHONDONTWRITEBYTECODE='1'
& 'E:\project\memorize_words\.venv\Scripts\python.exe' -m pytest tests -p no:cacheprovider

# 批量重建语音缓存
& 'E:\project\memorize_words\.venv\Scripts\python.exe' scripts\build_audio.py

# 启动服务（本地/手机）
start.bat
start.bat --host 0.0.0.0
```

环境注意事项（Windows 本机）：

- 若 Python/pytest 因沙箱被拒，使用 `dangerouslyDisableSandbox: true`；必要时把 `TEMP/TMP` 指到项目内 `.tmp/temp`（测试结束清理）。
- 本环境 `Grep` 工具可能因 Windows 沙箱失败，用 PowerShell `Select-String -Encoding UTF8` 代替；读中文文件注意编码。
- 修改 JS 后逐个 `node --check app/static/js/*.js`；修改 CSS 后检查花括号数量平衡。

## 参考文件

- `references/architecture.md`：模块职责、配置项、数据结构、API 契约、批改算法与前端细节。
- `references/verification.md`：pytest 测试矩阵、手机视口 CDP 端到端验证方法、清理步骤与人工验收项。
- `references/lessons-learned.md`：本项目已踩过的坑、修复方式与不可回退的设计决策。
