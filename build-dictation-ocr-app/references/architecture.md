# 架构与实现参考

## 目录

1. 运行环境与资源
2. 后端模块
3. 前端模块
4. 配置项
5. 数据结构与 API 契约
6. 批改算法细节
7. 播放调度与相机细节
8. 运行与部署

## 1. 运行环境与资源

- 平台：Windows 10/11；Python **3.15.2**（`.python-version`）；项目虚拟环境 `.venv`。
- 依赖：`fastapi>=0.168.0`、`uvicorn>=0.58.0`、`pillow>=13.0.0`、`python-multipart>=0.0.20`；开发依赖 `httpx`、`pytest`。
- 本地工具：
  - `tools/tesseract/`：Tesseract OCR（带 tessdata），调用见 `app/ocr.py`。
  - `tools/piper/piper.exe` + DLL + `espeak-ng-data/` + `voices/en_US-ljspeech-medium.onnx(.json)`；许可证 `tools/piper/LICENSE`、`voices/en_US-ljspeech-medium.MODEL_CARD`。
  - `data/prompts/start.wav`、`finish.wav`：英文提示音（Piper 预生成）。
  - `data/tts_cache/`：单词音频缓存（哈希命名，已 `.gitignore`，可按需重建）。
- 启动入口：`run.py`（默认 `127.0.0.1:8000`，自动尝试后续端口，`--no-browser` 禁止自动开浏览器，设置 `OCR_HOST/OCR_PORT/OCR_OPEN_BROWSER` 后启动 uvicorn）；`start.bat` 调用它。

## 2. 后端模块

| 文件 | 职责 | 关键点 |
| --- | --- | --- |
| `app/config.py` | 版本、路径、限制、默写节奏、环境变量解析 | 数值环境变量通过 `_env_number` 容错；`APP_VERSION="0.2.0"` |
| `app/errors.py` | 业务错误基类 `OcrToolError` 与子类 | 每个子类带 `code`、`status_code`、默认中文消息；`main.py` 统一转为 `{"detail":{"code","message"}}` |
| `app/imaging.py` | 图片解码、格式/大小/像素校验、EXIF 方向、预处理 | 输出 `PreparedImage`（含 `original_width/height`） |
| `app/ocr.py` / `app/hocr.py` | Tesseract 调用、hOCR 解析、英文文本重建与过滤 | 过滤中文/CJK；保留英文、数字、撇号、连字符/破折号、英文标点、空格与换行；不纠错 |
| `app/word_banks.py` | 词库扫描、校验、缓存、查询 | 抽象 `WordBankSource` 协议预留导入/远程词库；默认 `LocalJsonWordBankSource` 懒加载一次，**新增/修改词库后需重启**；非法文件记日志并跳过；重复 id 跳过 |
| `app/tts.py` | Piper 子进程封装与 WAV 缓存 | 批量 `--json-input`；线程锁；超时；临时文件 + WAV 校验 + `os.replace`；`ensure_bank_audio` 为 `ensure_words_audio` 别名 |
| `app/sessions.py` | 内存会话、随机抽词、TTL、音频索引映射 | 线程安全；记录过期 id 以区分 `session_expired` 与 `session_not_found`；`build_playback_plan` 按顺序返回 `word` 供页面显示，音频 URL 仍只含 `index` |
| `app/grading.py` | 答案解析、归一化、DP 对齐、评分 | `grade_words(expected_words, ocr_text)`；空/无有效 token 抛 `NoTextError` |
| `app/main.py` | FastAPI 应用、路由、异常处理、静态文件 | 启动 lifespan 校验/准备 TTS 提示音并调度浏览器打开；`/` 返回 `index.html`；`/static` 由 FastAPI 静态目录提供（见应用装配） |

## 3. 前端模块

无构建工具，`index.html` 以 `<script type="module" src="/static/js/app.js">` 加载。

| 文件 | 职责 |
| --- | --- |
| `app/static/js/app.js` | 入口：标签页切换（点击/方向键/Home/End）、`/api/health` 徽章与 TTS 状态广播、`announce()` 写入 `#liveRegion` |
| `js/api.js` | `getHealth`、`getWordBanks`、`createDictationSession`、`gradeDictation`、`recognizeImage` 等 fetch 封装与错误解析 |
| `js/dictation.js` | 默写状态机与页面控制：词库/数量校验、创建会话、播放、完成页、打开相机、上传批改、结果展示、重拍/再来一轮、标签隐藏处理；维护 `currentWord`/`wordsVisible` 并驱动当前单词显示与隐藏切换 |
| `js/player.js` | `DictationPlayer`：预加载音频、用户手势内启动开始提示、按词播放 3 遍、`setTimeout` 停顿、完成提示与 `onDone`、`stop()` |
| `js/camera.js` | `createCameraController({onFile,onCancel,announce})`：手机拍照/相册两个文件输入、弹窗焦点陷阱、Esc/遮罩/关闭、取消与焦点恢复 |
| `js/result.js` | `createResultView`：分数、`data-level`（high/mid/low）、逐词表（`is-correct/is-wrong/is-missing`）、原始 OCR 折叠、照片预览与 `openZoom()` |
| `js/ocr.js` | 原 OCR 工具：上传/拖拽、识别、复制、清空、预览、放大 |
| `js/image-modal.js` | 共享原图放大弹窗：缩放、适应窗口、双击、Ctrl+滚轮、键盘、尺寸展示 |
| `js/utils.js` | `formatBytes`、`formatElapsed` 等 |
| `app/static/style.css` | 全部样式；响应式断点 920px、560px；含 `.grade-result-card`、`.camera-modal` 等 |

### 关键 DOM ID

- 默写：`#panelDictation`、`#dictationSetupView`、`#dictationLiveView`、`#dictationDoneView`、`#gradingView`、`#gradeResultView`、`#startDictationBtn`、`#stopDictationBtn`、`#startGradingBtn`、`#restartDictationBtn`、`#retakeGradeBtn`、`#newRoundBtn`。
- 状态显示：`#livePhase`、`#liveSub`、`#liveProgress`、`#livePosition`、`#liveCountdown`、`#dictationErrorBar`、`#dictationErrorText`。
- 当前单词：`#liveWord`、`#liveWordLabel`、`#toggleWordBtn`、`#toggleWordText`；按钮 `aria-pressed=true` 表示当前单词可见，`false` 表示隐藏。
- 结果：`#scoreValue`、`#scoreSub`、`#gradeTime`、`#gradeConfidence`、`#gradeDims`、`#gradeResultsBody`、`#rawOcrText`、`#gradePhotoPreview`、`#zoomResultPhotoBtn`。
- 相机弹窗：`#cameraModal`、`#cameraCaptureBtn`、`#cameraFileBtn`、`#cameraCancelBtn`、`#cameraCloseBtn`、`#cameraCaptureInput`、`#cameraFileInput`、`#cameraError`。
- 原图放大：`#imageModal`、`#modalImage`、`#zoomInBtn`、`#zoomOutBtn`、`#fitBtn`、`#modalCloseBtn`、`#zoomLevel`。
- OCR 页：`#panelOcr`、`#fileInput`、`#dropZone`、`#resultText`、`#resultStatus`、`#copyBtn`、`#retryBtn`、`#zoomBtn`、`#clearBtn`、`#metaBar`。

## 4. 配置项

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `OCR_HOST` | `127.0.0.1` | 监听地址；手机访问用 `0.0.0.0` |
| `OCR_PORT` | `8000` | 监听端口 |
| `OCR_OPEN_BROWSER` | 由 `run.py` 设置（默认 `1`，`--no-browser` 为 `0`） | 是否打开浏览器 |
| `OCR_MAX_UPLOAD_MB` | `20` | 上传大小上限 |
| `OCR_MAX_PIXELS` | `40000000` | 最大像素数 |
| `OCR_TIMEOUT_SECONDS` | `30` | OCR 超时 |
| `WORD_BANKS_DIR` | `data/word_banks` | 词库目录 |
| `TTS_PIPER_EXE` | `tools/piper/piper.exe` | Piper 路径 |
| `TTS_VOICE_EN` | `tools/piper/voices/en_US-ljspeech-medium.onnx` | 英文模型 |
| `TTS_CACHE_DIR` | `data/tts_cache` | 单词音频缓存 |
| `TTS_PROMPT_DIR` | `data/prompts` | 提示音目录 |
| `TTS_TIMEOUT_SECONDS` | `20` | Piper 超时（批量时按任务数放宽，上限 180s） |
| `TTS_LENGTH_SCALE` | `1.0` | 语速（越小越快） |
| `DICTATION_REPEATS` | `3` | 每词遍数 |
| `DICTATION_REPEAT_GAP_MS` | `3000` | 遍间停顿 |
| `DICTATION_WORD_GAP_MS` | `3000` | 词后缓冲 |
| `SESSION_TTL_SECONDS` | `7200` | 会话 TTL |

## 5. 数据结构与 API 契约

### 词库 JSON

```json
{
  "id": "basic-100",
  "name": "小学基础 100 词",
  "description": "第一阶段验证词库，共 100 个常用基础英文单词",
  "language": "en",
  "version": 1,
  "words": ["apple", "banana", "orange"]
}
```

校验规则（`word_banks.py`）：

- `id`：`^[a-z0-9]+(?:-[a-z0-9]+)*$`
- `name` 非空 ≤120；`description` ≤500；`language` 默认 `en`；`version` 正整数。
- `words` 非空字符串数组，每项 `strip().lower()` 后必须匹配 `^[a-z]+(?:['-][a-z]+)*(?: [a-z]+(?:['-][a-z]+)*)*$`，长度 ≤64；重复项自动去重；去重后为空报错。
- 非法词库不会让服务崩溃：扫描时记录 warning 并跳过；同 id 只取排序后第一个文件。

### 接口

| 方法 | 路径 | 请求 | 响应/说明 |
| --- | --- | --- | --- |
| GET | `/api/health` | — | `{status:"ok", engine, language, max_upload_mb, max_image_pixels, accepted_formats:["PNG","JPG","BMP","WEBP","TIFF"], app_version, tts_engine:"Piper", tts_ready, tts_voice, tts_message}` |
| GET | `/api/word-banks` | — | `{banks:[{id,name,description,language,version,word_count}]}` |
| POST | `/api/dictation-sessions` | JSON `{"bank_id":"basic-100","count":10}` | 见下方播放计划；`invalid_request` 422 / `word_bank_not_found` 404 / `invalid_count` 422 / `tts_unavailable` 503 |
| GET | `/api/dictation-sessions/{id}/audio/{index}` | — | `audio/wav`；索引越界或会话失效 404 |
| GET | `/api/tts/prompts/{kind}` | `kind=start\|finish` | `audio/wav`；其他 kind 404 |
| POST | `/api/dictation-sessions/{id}/grade` | multipart `file` | 见下方批改响应；先校验会话再 OCR；空文本 `no_text` 422 |
| POST | `/api/ocr` | multipart `file` | `{text, meta:{elapsed_ms, average_confidence, engine, image_width, image_height, line_count, word_count}}` |

播放计划响应：

```json
{
  "session_id": "…",
  "bank": {"id": "basic-100", "name": "小学基础 100 词"},
  "total": 10,
  "repeats": 3,
  "repeat_gap_ms": 3000,
  "word_gap_ms": 3000,
  "announcements": {"start_url": "/api/tts/prompts/start", "finish_url": "/api/tts/prompts/finish"},
  "items": [{"index": 0, "word": "apple", "audio_url": "/api/dictation-sessions/<id>/audio/0"}]
}
```

`items` 按朗读顺序返回 `index`、`word`、`audio_url`；`word` 仅用于朗读时页面显示当前单词（默认可见，可点击按钮隐藏），音频 URL 与 TTS 缓存文件名仍不包含单词。

批改响应：

```json
{
  "score": 80,
  "correct": 8,
  "total": 10,
  "ocr_text": "…",
  "results": [{"index": 0, "expected": "apple", "recognized": "apple", "correct": true, "similarity": 100}],
  "meta": {"elapsed_ms": 270, "average_confidence": 96.0, "image_width": 296, "image_height": 248}
}
```

错误响应统一为 `{"detail":{"code":"...","message":"..."}}`。常见错误码：`invalid_image` 400、`unsupported_image` 415、`image_too_large` 413、`engine_unavailable` 503、`ocr_timeout` 504、`no_text` 422、`invalid_count` 422、`word_bank_not_found` 404、`session_not_found`/`session_expired` 404、`tts_unavailable` 503。

## 6. 批改算法细节

`app/grading.py`：

1. **特殊字符归一化**：`unicodedata.normalize("NFKC")`；弯撇号/反引号/重音符号 → `'`；各种连字符与破折号 → `-`。
2. **解析**（`extract_recognized_tokens`）：逐行去除首个编号前缀（`(1)`、`1.`、`1)`、`1、`、`1:`、`1 `），按空白拆 token，`normalize_token` 后若不含 ASCII 字母（纯数字/纯符号）则丢弃。无 token 时抛 `NoTextError`。
3. **归一化 token**：转小写、压缩空白、去首尾非 `[a-z0-9]` 标点，保留词内撇号/连字符；`canonicalize` 将 `[\s-]+` 归一为单空格（连字符与空格等价）。
4. **对齐**：DP 编辑距离（匹配 0，替换/删除/插入 1）；`_span_matches` 允许识别出的多个 token 合并匹配一个期望词（如 `well known` ↔ `well-known`）；额外识别 token 通过 insert 跳过且不计分；平局优先级 rank：match < substitute < delete < insert。
5. **输出**：每项 `expected` 为原始词库形式，`recognized` 为空表示漏写；`similarity` 为 `SequenceMatcher(...).ratio()` 四舍五入整数（正确固定 100）；`score = round(correct / total * 100)`。

注意：`word_banks.py` 中期望词本身允许连字符/撇号/空格组合；测试覆盖大小写、标点、撇号、连字符、漏写、多写、编号、全对/全错与舍入。

## 7. 播放调度、当前单词显示与相机细节

### 当前单词显示与隐藏（`dictation.js` + `index.html` + `style.css`）

- `index.html` 在 `#liveSub` 与 `#liveProgress` 之间提供 `.live-word-panel`：标签“当前单词”、`#liveWord` 显示区、`#toggleWordBtn`（含 `#toggleWordText`）。
- `dictation.js` 维护 `currentWord` 与 `wordsVisible`（默认 `true`）。`handlePlayerUpdate` 在 `speak` / `repeat_gap` / `word_gap` 通过 `session.items[update.wordIndex].word` 调用 `setCurrentWord`；`start`、`handlePlayerDone`、`handlePlayerError`、`resetToIdle` 清空当前词。
- `renderLiveWord()` 统一渲染：可见且有词时显示大字单词（`data-state="visible"`）；无词显示“准备中…”（`empty`）；隐藏时显示“单词已隐藏”或“准备中（已隐藏）”（`hidden`），且不把当前词写入 DOM。按钮同步 `aria-pressed`、`aria-label`（隐藏当前单词 / 显示当前单词）与文本（隐藏单词 / 显示单词）。
- 隐藏偏好跨轮保持，直到再次点击显示；点击隐藏后新词开始也不显示。手机 390×844 下 `.live-word-panel` 宽 `min(560px, 100%)`，单词 `clamp(30px, 8.5vw, 44px)`、`overflow-wrap:anywhere`；`#stopDictationBtn` 用 `.live-card .card-head .ghost-btn { flex: 0 0 auto; white-space: nowrap; }` 保持单行。

### 音频播放（`player.js`）

- 页面加载/创建会话后预加载开始提示与各词音频。
- `startDictation` 点击回调内同步调用 `startPromptNow()` 启动第一段音频，规避浏览器自动播放限制；失败则展示错误并停止队列。
- 流程：`start prompt ended` → 对每个 item：第 1 遍 → 等 `repeat_gap_ms` → 第 2 遍 → 等 `repeat_gap_ms` → 第 3 遍 → 等 `word_gap_ms` → 下一个；所有单词后等最后 `word_gap_ms` → `finish prompt ended` → `onDone`。
- 状态更新到 `#livePhase`（如“开始提示：请准备纸和笔”“正在朗读（第 1 / 3 遍）”“停顿 3 秒”“单词间隔，停顿 3 秒”“完成提示：本轮朗读结束”）、`#liveProgress` 的 `aria-valuenow`、`#livePosition`、`#liveCountdown`。
- 后台标签页提示（`visibilitychange`）与离开默写标签停止本轮（`handleTabHidden`）；`stop()` 取消定时器、暂停并释放音频。
- 实测（CDP 390×844）：两次遍间停顿约 3000/2999 ms、词后停顿约 2999 ms。

### 手机相机（`camera.js` + `dictation.js`）

- 不使用 `getUserMedia`、无 `<video>`、无 Canvas 截帧、无网页内预览/重拍。
- 点击 `#cameraCaptureBtn` 调 `captureInput.click()`；点击 `#cameraFileBtn` 调 `fileInput.click()`；`change` 后取 `files[0]`，关闭弹窗并调用 `onFile(file)` → `gradeCapture(file)`。
- 打开弹窗时记录 `captureReturnState`（`dictation_done` 或 `graded`），取消时恢复；任务进行中返回状态正确。
- 上传时 `setState("grading")` 展示 loading 卡片；成功后 `resultView.show(data,{file})` 并 `setState("graded")`；失败时若有上次结果回 `graded`，否则回 `dictation_done`，错误通过 `#dictationErrorBar` 显示；会话过期/不存在回到 `idle` 并提示。
- 结果页“重新拍照批改” = `openCameraForGrading`（保留同一会话）；“再来一轮” = `handleNewRoundClick`（清空会话/结果回 `idle`）。

## 8. 运行与部署

- 电脑本地：`start.bat` 或 `.venv\Scripts\python.exe run.py`（默认打开浏览器）。
- 手机局域网：`start.bat --host 0.0.0.0`，手机访问 `http://<电脑IP>:<port>/`；需同一 Wi-Fi、Windows 防火墙允许 Python。无需 HTTPS（系统相机文件输入不要求安全上下文）。
- 语音缓存重建：`.venv\Scripts\python.exe scripts\build_audio.py [--force]`。
- 无数据库、无持久化历史；重启后会话清空。
- 原有 OCR 标签页/接口与过滤规则保留；`app/static/app.js` 已删除，不要恢复。
