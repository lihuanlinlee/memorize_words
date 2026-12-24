# 英语默写与 OCR 工具

一个完全本地离线运行的英语背单词默写小工具：选择词库和数量后，系统用语音朗读单词，用户在纸上默写，完成后用手机拍照（或从相册选图）上传，经过本地 OCR 识别并逐词批改、给出分数。

- OCR：Tesseract（开源免费，本地离线）
- 语音合成：Piper（开源免费，本地离线）
- 前端：原生 HTML + CSS + ES Modules（无构建步骤）
- 后端：Python 3.15.2 + FastAPI + uvicorn
- 产品定位：**手机使用**，拍照直接调起手机系统相机，不依赖 HTTPS

图片与语音只在本机处理，不会上传到网络。

---

## 功能特性

- **词库默写**
  - 内置预设 100 词词库（`小学基础 100 词`）
  - 可选择词库与背诵数量（快捷 5 / 10 / 20 / 全部，或自定义 1 ~ 词库总数）
  - 每轮随机、不重复抽词
- **语音朗读**
  - 点击“开始默写”先播放开始提示音
  - 每个单词朗读 **3 遍**，每遍之间停顿 **3 秒**
  - 每个单词读完后再留 3 秒书写缓冲
  - 最后一个单词结束后播放完成提示音，随后才出现“开始批改”按钮
  - 朗读时页面同步显示当前单词；点击“隐藏单词 / 显示单词”按钮可随时隐藏或恢复显示
- **手机拍照批改**
  - “拍照”直接调起手机系统后置摄像头（`<input type="file" accept="image/*" capture="environment">`）
  - “从相册选择”选择已拍好的照片
  - 通过 OCR 识别英文，逐词比对并给出分数、正确数、逐词对照、原始识别文本
  - 支持“重新拍照批改”和“再来一轮”
- **原图放大**
  - OCR 工具页与批改结果页均可放大原图，支持缩放、适应窗口、双击放大、Esc 关闭，方便比对识别是否正确
- **OCR 工具页**
  - 保留独立的上传 / 识别 / 复制 / 放大原图功能
  - 仅识别英文：自动过滤中文等非英文内容，保留英文、数字、撇号、连字符/破折号及英文标点，尽量保留空格、换行与空行，不做拼写或大小写纠正

---

## 快速开始

### 环境要求

- Windows 10 / 11
- Python 3.15.2（项目已配置 `.venv` 虚拟环境）
- 本地 OCR 与语音资源已随项目提供：`tools/tesseract/`、`tools/piper/`
- 无需联网，无需额外安装 TTS / OCR 服务

如果 `.venv` 不存在，可在项目目录执行（需要 uv）：

```bat
uv sync
```

### 启动（电脑本地）

双击 `start.bat`，或在项目目录执行：

```bat
.venv\Scripts\python.exe run.py
```

启动后会自动打开浏览器访问 `http://127.0.0.1:8000/`（端口被占用时会自动尝试后续端口，以控制台输出地址为准）。

常用参数：

```bat
.venv\Scripts\python.exe run.py --host 127.0.0.1 --port 8000 --no-browser
```

### 手机访问（推荐）

确保电脑与手机连接同一个 Wi-Fi，在项目目录执行：

```bat
start.bat --host 0.0.0.0
```

1. 查看控制台输出的端口（默认 `8000`）
2. 查看电脑的局域网 IP（命令行执行 `ipconfig`，找 IPv4 地址）
3. 手机浏览器打开 `http://<电脑局域网IP>:8000/`
4. 若 Windows 防火墙提示，请允许 Python 访问局域网

> 手机拍照使用系统原生相机输入，不需要 HTTPS，也不需要电脑浏览器相机权限。

---

## 使用说明

### 默写流程

1. 在“默写”标签页选择词库和背诵数量。
2. 点击“开始默写”，准备好纸和笔。
3. 听语音在纸上默写：每个单词读 3 遍，遍间停顿 3 秒；建议每行写一个英文单词。
4. 全部朗读结束后点击“开始批改”。
5. 在弹窗中选择“拍照”或“从相册选择”，上传答题照片。
6. 查看得分、逐词对照和原始 OCR 文本，可点击“放大原图”核对照片。
7. 可点击“重新拍照批改”（同一组词重拍）或“再来一轮”（重新抽取单词）。

### 批改评分规则

- 每词等分，总分 = `round(正确数 / 总数 × 100)`。
- 大小写不敏感；自动去除词首尾标点及行首编号（如 `1.`、`1)`、`1、`）。
- 支持一行一个词，也支持一行多个词。
- 撇号按原样严格比对（会统一弯撇号/直撇号）。
- 连字符与空格等价（例如 `well-known` 与 `well known` 均视为正确）。
- 通过序列对齐容忍漏写、多写和顺序偏移；多识别出的额外词不扣分，漏写/写错按词扣分。
- 相似度用于辅助展示（基于字符序列相似度），不影响得分。

### OCR 工具页

在“OCR 工具”标签页上传图片后自动识别，可复制识别文本、查看耗时/置信度/单词数/行数，并放大原图对照。

识别规则：

- 过滤中文（CJK）等非英文内容
- 保留英文、数字、撇号、连字符/破折号和其他英文标点
- 保留空格、换行与空行
- 不做拼写纠正、不做大小写转换

---

## 词库说明

词库为 `data/word_banks/` 下的 JSON 文件，服务启动时扫描加载；**新增或修改词库后需重启服务生效**。

格式示例：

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

字段约束：

| 字段 | 说明 |
| --- | --- |
| `id` | 必填，小写字母/数字/连字符，如 `basic-100` |
| `name` | 必填，词库显示名称（最长 120 字符） |
| `description` | 可选，词库说明（最长 500 字符） |
| `language` | 可选，默认 `en` |
| `version` | 可选，大于等于 1 的整数，默认 `1` |
| `words` | 必填，非空字符串数组；支持小写英文、词内撇号/连字符与空格；加载时自动转小写并去重 |

说明：当前仅内置 `basic-100`；后续可通过继续放置 JSON 文件或扩展 `app/word_banks.py` 的数据源接口接入导入/远程词库。格式不合法的词库文件会在日志中警告并被跳过，不影响服务启动。

---

## 语音与缓存

- 语音引擎：`tools/piper/piper.exe` + 英文语音模型 `en_US-ljspeech-medium`
- 单词音频按需生成并缓存到 `data/tts_cache/`，文件名为哈希，不泄露单词内容
- 开始 / 完成提示音：`data/prompts/start.wav`、`data/prompts/finish.wav`（Piper 英文提示音）
- 批量预生成所有词库音频与提示音：

```bat
.venv\Scripts\python.exe scripts\build_audio.py
.venv\Scripts\python.exe scripts\build_audio.py --force
```

`data/tts_cache/` 可随时删除，删除后首次播放会自动重新生成。

---

## 配置项（环境变量）

以下环境变量均为可选，未设置时使用默认值；`--host` / `--port` 参数会覆盖对应的监听配置。

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `OCR_HOST` | `127.0.0.1` | 监听地址，手机访问设为 `0.0.0.0` |
| `OCR_PORT` | `8000` | 监听端口 |
| `OCR_OPEN_BROWSER` | `0`/`1`（由 `run.py` 控制） | 启动后是否自动打开浏览器 |
| `OCR_MAX_UPLOAD_MB` | `20` | 单张图片最大体积（MB） |
| `OCR_MAX_PIXELS` | `40000000` | 图片最大像素数 |
| `OCR_TIMEOUT_SECONDS` | `30` | 单次 OCR 超时时间（秒） |
| `WORD_BANKS_DIR` | `data/word_banks` | 词库目录 |
| `TTS_PIPER_EXE` | `tools/piper/piper.exe` | Piper 可执行文件路径 |
| `TTS_VOICE_EN` | `tools/piper/voices/en_US-ljspeech-medium.onnx` | 英文语音模型路径 |
| `TTS_CACHE_DIR` | `data/tts_cache` | 单词音频缓存目录 |
| `TTS_PROMPT_DIR` | `data/prompts` | 提示音目录 |
| `TTS_TIMEOUT_SECONDS` | `20` | 单次 TTS 合成超时时间（秒） |
| `TTS_LENGTH_SCALE` | `1.0` | 语速调节（数值越小越快） |
| `DICTATION_REPEATS` | `3` | 每个单词朗读遍数 |
| `DICTATION_REPEAT_GAP_MS` | `3000` | 同一单词遍间停顿（毫秒） |
| `DICTATION_WORD_GAP_MS` | `3000` | 单词之间的书写缓冲（毫秒） |
| `SESSION_TTL_SECONDS` | `7200` | 默写会话有效期（秒） |

---

## API 概览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/` | 前端页面 |
| `GET` | `/api/health` | 服务状态、OCR 引擎与 TTS 就绪状态 |
| `GET` | `/api/word-banks` | 词库列表（含名称、描述、词数） |
| `POST` | `/api/dictation-sessions` | 创建默写会话，JSON：`{"bank_id": "basic-100", "count": 10}` |
| `GET` | `/api/dictation-sessions/{session_id}/audio/{index}` | 获取会话中第 `index` 个单词的 WAV 音频 |
| `GET` | `/api/tts/prompts/{kind}` | 获取提示音，`kind` 为 `start` 或 `finish` |
| `POST` | `/api/dictation-sessions/{session_id}/grade` | 上传图片（multipart 字段 `file`）批改并返回分数与逐词明细 |
| `POST` | `/api/ocr` | 上传图片（multipart 字段 `file`）返回英文 OCR 结果与元数据 |

说明：

- 创建会话的响应包含 `session_id`、词库信息、朗读参数、提示音 URL，以及按顺序排列的 `items`（每项含 `index`、`word`、`audio_url`）；其中 `word` 用于朗读时在页面显示当前单词，可一键隐藏。音频 URL 仍只使用序号，语音缓存文件名为哈希。
- 支持图片格式：PNG、JPG、BMP、WEBP、TIFF；默认最大 20 MB。
- 错误响应统一为 `{"detail": {"code": "...", "message": "..."}}`。
- 会话与批改结果仅保存在内存中，不写数据库、不保存历史记录；服务重启后会话清空。

---

## 项目结构

```text
E:\project\memorize_words
├─ app/
│  ├─ main.py              # FastAPI 路由：OCR、词库、会话、音频、批改
│  ├─ config.py            # 配置项与默认参数
│  ├─ errors.py            # 统一业务错误
│  ├─ imaging.py           # 图片校验与预处理
│  ├─ ocr.py / hocr.py     # Tesseract 调用与英文文本过滤
│  ├─ word_banks.py        # 词库加载、校验、查询
│  ├─ tts.py               # Piper 子进程封装与 WAV 缓存
│  ├─ sessions.py          # 内存默写会话、抽词、TTL
│  ├─ grading.py           # 答案解析、归一化、对齐、评分
│  └─ static/
│     ├─ index.html
│     ├─ style.css
│     └─ js/               # app / api / ocr / dictation / player / camera / result / image-modal / utils
├─ data/
│  ├─ word_banks/basic_100.json
│  ├─ prompts/             # start.wav / finish.wav
│  └─ tts_cache/           # 生成的单词音频缓存（已加入 .gitignore）
├─ scripts/
│  └─ build_audio.py       # 批量预生成词库音频与提示音
├─ tools/
│  ├─ tesseract/           # 本地 Tesseract OCR
│  └─ piper/               # Piper 可执行文件、英文语音模型与许可证
├─ tests/                  # pytest 单元/接口/静态资源测试
├─ run.py                  # 启动脚本（--host / --port / --no-browser）
├─ start.bat               # Windows 一键启动
├─ pyproject.toml
├─ DEVELOPMENT_PLAN.md     # 开发方案与实施记录
└─ README.md
```

---

## 测试

运行全部自动化测试：

```bat
.venv\Scripts\python.exe -m pytest tests
```

2026-12-24 验证结果：**215 passed**（包含 OCR 过滤规则、词库、TTS、会话、批改评分、API 与前端静态资源检查；另用 390×844 手机视口完成端到端流程验证）。

---

## 常见问题

- **手机打不开页面**：确认使用 `--host 0.0.0.0` 启动、电脑与手机处于同一 Wi-Fi、Windows 防火墙允许 Python 访问局域网。
- **手机点“拍照”没有弹出相机**：部分浏览器/系统不支持 `capture` 属性时会退化为文件选择，可使用“从相册选择”。
- **页面提示语音未就绪**：确认 `tools/piper/piper.exe` 与 `tools/piper/voices/en_US-ljspeech-medium.onnx`（及其 `.onnx.json`）存在。
- **识别不到内容或分数很低**：纸张放平、光线充足、字迹清晰，尽量让答题区域占满画面，每个单词单独一行；也可在结果页放大原图核对 OCR 识别结果。
- **端口被占用**：`run.py` 会自动尝试后续端口，以控制台打印的地址为准，或使用 `--port` 指定其他端口。

---

## 已知限制

- 相机为**手机专用方案**（系统相机 `input capture`），不做桌面浏览器网页相机（`getUserMedia`）兼容；桌面端可使用普通文件选择。
- Tesseract 英文模型主要面向印刷体，真实手写批改准确率取决于字迹与拍摄质量。
- 开始 / 完成提示音为英文 Piper 语音（离线开源约束下未引入中文 TTS），界面提示均为中文。
- 会话、成绩仅内存保存，不落库；重启服务后需要重新开始一轮。
- 词库导入、远程词库接口、历史成绩、错词本、自动裁剪/透视矫正等暂未实现。

---

## 更多文档

- `DEVELOPMENT_PLAN.md`：完整产品方案、技术选型、接口设计、实施记录与验收结果
- 第三方组件许可：`tools/piper/LICENSE`、`tools/piper/voices/en_US-ljspeech-medium.MODEL_CARD`、`tools/tesseract/` 随附许可文件
