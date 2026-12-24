# 英语背单词（默写）工具开发方案

> 版本：v1.0（方案稿）  
> 日期：2026-12-24  
> 适用范围：第一阶段 MVP（单词库选择 + 语音默写 + 拍照 OCR 批改）  
> 技术基线：Python 3.15.2、uv（`D:\python_env`）、FastAPI、原生 HTML/CSS/JS、本地 Tesseract、本地开源 TTS

---

## 1. 产品目标与范围

### 1.1 产品目标

在现有本地 OCR 小工具的基础上，扩展为一个**本地离线英语背单词/默写工具**：

1. 工具维护单词库，第一期预设 100 个基础英文单词。
2. 用户选择单词库和背诵数量，点击开始。
3. 系统语音提示开始默写，然后逐词朗读；每个单词重复朗读 3 遍，每遍之间停顿 3 秒，全部读完后语音提示完成。
4. 用户在纸上手写默写。
5. 默写完成后，界面出现“开始批改”按钮；用户调用相机拍照或选择图片上传。
6. 后端调用现有 OCR 模块识别手写英文，与本次默写单词逐词比对并给出分数、逐词对照结果。
7. 第一阶段不把单词库、默写记录、成绩等写入数据库，不做持久化存储。

### 1.2 本期要做 / 后续再做

| 模块 | 第一期 MVP | 后续扩展（本期不实现） |
| --- | --- | --- |
| 单词库 | 预设 100 词 JSON 词库，读取并选择 | 导入 JSON/CSV/Excel、接口拉取雅思/小学词库、词库管理界面 |
| 默写任务 | 选择词库与数量，随机抽词，语音播报 | 顺序/随机模式、错词本、复习计划、历史记录 |
| 语音朗读 | Piper 本地离线 TTS，开始/完成播报，单词重复 3 遍、间隔 3 秒 | 语速/口音选择、英式/美式切换、后台播放控制 |
| 默写交互 | 显示当前单词（可一键隐藏/显示）、进度提示、完成提示、出现批改按钮 | 暂停/继续、重听当前词、倒计时可视化增强 |
| 拍照批改 | 手机系统相机拍照 / 相册选图上传，OCR 识别并评分 | 图片自动裁剪/透视矫正、多张照片、错词解析讲解 |
| 批改结果 | 总分、正确数、逐词对照、原始识别文本、原图放大 | 结果入库、导出、错题本、学习统计 |
| 数据存储 | 仅内存会话 + 文件缓存（TTS 音频），不写数据库 | SQLite/MySQL 持久化、用户体系 |
| 现有 OCR 工具 | 保留 `/api/ocr` 与独立 OCR 标签页 | 与默写模块进一步融合 |

### 1.3 核心用户流程

1. 打开本地 Web 页面（默认 `http://127.0.0.1:8000/`）。
2. 在“开始默写”页选择词库（预设 100 词）和默写数量（如 5 / 10 / 20 / 全部或自定义）。
3. 点击“开始默写”，系统播放开始提示音，按随机顺序逐词朗读。
4. 每个单词朗读 3 遍，遍与遍之间停顿 3 秒；单词之间额外留出书写缓冲时间（可配置）。
5. 全部单词读完并缓冲结束后，播放完成提示音，页面显示“开始批改”按钮。
6. 点击“开始批改”，通过手机系统相机拍照或从相册选择图片，拍完/选好后自动上传。
7. 后端调用现有 OCR 模块识别图片，与本次默写的单词列表逐词比对。
8. 页面展示分数、正确数、逐词对照表、原始 OCR 文本，并可点击“放大原图”查看照片进行比对。
9. 支持“重新拍照批改”和“再来一轮”；本次会话数据仅保存在内存，服务重启后清空。

---

## 2. 现有项目基础与复用

### 2.1 现有模块

| 文件/目录 | 现有职责 | 本次如何使用 |
| --- | --- | --- |
| `app/ocr.py` | 调用 Tesseract，返回文本与元数据 | 直接作为批改的 OCR 引擎，不改核心逻辑 |
| `app/hocr.py` | hOCR 解析、空格/换行/缩进还原、过滤中文 | 直接复用；批改层在其输出上再做归一化与对齐 |
| `app/imaging.py` | 图片格式校验、EXIF 方向修正、尺寸/像素限制 | 相机上传图片继续复用 |
| `app/errors.py` | 统一错误码与 HTTP 状态码 | 扩展 TTS、词库、会话相关错误 |
| `app/main.py` | FastAPI 路由与静态资源服务 | 增加词库、会话、音频、批改接口 |
| `app/config.py` | 环境变量配置 | 增加 TTS、默写节奏、会话 TTL 配置 |
| `app/static/index.html` | 当前 OCR 单页界面 | 改造成应用壳：默写主流程 + OCR 工具标签页 |
| `app/static/app.js` | 当前 OCR 前端逻辑 | 拆分/迁移到模块化 JS，保留原 OCR 功能 |
| `app/static/style.css` | 当前界面样式 | 延续现有视觉风格并新增默写、相机、结果样式 |
| `tests/` | 88 项 OCR/接口测试 | 保持旧功能测试通过，新增词库/TTS/会话/批改测试 |
| `tools/tesseract/` | 本地 Tesseract 引擎与英文模型 | 保持不变 |

### 2.2 复用原则

- **OCR 能力只维护一份**：批改接口内部调用 `prepare_image()` + `ocr.recognize()`，不复制 OCR 代码。
- **保留现有 OCR 页面**：现有“上传图片识别英文并放大原图”的功能作为独立标签页保留，便于调试与单独使用。
- **离线优先**：TTS、OCR 全部本地运行，不调用云端服务。
- **不引入前端构建链**：继续使用原生 HTML/CSS/ES Modules，保持启动简单、Python 3.15 环境无额外前端依赖。
- **不引入 Python 3.15 兼容风险高的二进制依赖**：TTS 通过本地可执行文件子进程调用，与 Tesseract 的集成方式一致。

---

## 3. 总体架构与技术选型

### 3.1 架构图

```mermaid
flowchart LR
    subgraph Browser["浏览器（本地页面）"]
        UI["默写/OCR 页面"]
        PLAYER["音频播放调度器"]
        CAMERA["相机弹窗 / 文件回退"]
    end

    subgraph Server["FastAPI 后端"]
        API["app/main.py 路由层"]
        WB["word_banks.py<br/>词库加载与校验"]
        SES["sessions.py<br/>内存默写会话"]
        TTS["tts.py<br/>Piper TTS 封装"]
        GRD["grading.py<br/>归一化/对齐/评分"]
        OCR["ocr.py + hocr.py<br/>现有 Tesseract OCR"]
    end

    subgraph Storage["本地文件"]
        BANKS["data/word_banks/*.json"]
        CACHE["data/tts_cache/*.wav"]
        TOOLS["tools/piper/"]
        TESS["tools/tesseract/"]
    end

    UI --> API
    UI --> PLAYER
    CAMERA -->|"拍照图片"| API
    PLAYER -->|"按索引请求音频"| API
    API --> WB --> BANKS
    API --> SES
    API --> TTS --> TOOLS
    TTS --> CACHE
    API --> GRD --> OCR --> TESS
```

### 3.2 技术选型

| 领域 | 选型 | 说明 |
| --- | --- | --- |
| 后端 | FastAPI + uvicorn | 现有技术栈，保持不变 |
| 前端 | 原生 HTML + CSS + ES Modules | 无构建工具，降低环境复杂度 |
| OCR | Tesseract（现有） | 开源免费，已集成并验证识别效果 |
| 英语单词 TTS | **Piper TTS**（MIT 许可） | 本地离线、CPU 可运行、音质清晰；使用独立可执行文件，避免 Python 3.15 wheel 兼容问题 |
| 开始/完成提示音 | Piper 预生成英文 WAV 文件 | 离线开源约束下选用英文提示音（无合适纯离线中文 TTS）；缺失时后端自动重新合成 |
| 音频播放 | 浏览器 `HTMLAudioElement` + `setTimeout` 状态机 | 无需服务端推流；开始按钮点击触发，规避自动播放限制 |
| 相机 | 手机原生系统相机 `<input type="file" accept="image/*" capture="environment">` + 相册选择 | 产品仅面向手机，局域网 HTTP 可用；不使用 `getUserMedia`，不兼容桌面浏览器相机 |
| 存储 | JSON 词库 + 内存会话 + WAV 缓存 | 按要求本期不做数据库入库 |

### 3.3 TTS 选型说明

- 选择 **Piper** 的原因：
  - 开源免费（MIT），可完全离线运行。
  - 提供 Windows 独立可执行文件，只需调用 `piper.exe`，不依赖 Python 包对 Python 3.15 的支持情况。
  - 英文音色自然，适合朗读单个单词；生成 WAV 文件快，便于缓存。
- 关键约束：
  - 需要在开发阶段确认所选 `voice` 模型的开源许可证与分发许可，并在 `tools/piper/` 中保留许可证文件。
  - 实际选用 `en_US-ljspeech-medium`（随 Piper Windows 发布包提供，许可证已保存在 `tools/piper/`），音质清晰、适合单词朗读。
  - 开始/完成提示音由同一英文语音预生成到 `data/prompts/start.wav`、`finish.wav`；运行时不依赖中文 TTS 模型。

---

## 4. 目标目录结构

```text
E:\project\memorize_words
├─ app/
│  ├─ main.py                 # FastAPI 路由：OCR + 词库 + 会话 + 音频 + 批改
│  ├─ config.py               # 新增 TTS/默写节奏/会话配置
│  ├─ errors.py               # 新增 TTS/词库/会话错误类型
│  ├─ imaging.py              # 图片预处理（复用）
│  ├─ ocr.py                  # Tesseract 调用（复用）
│  ├─ hocr.py                 # hOCR 解析与文本重建（复用）
│  ├─ word_banks.py           # 新增：词库加载/校验/查询
│  ├─ tts.py                  # 新增：Piper 子进程封装与 WAV 缓存
│  ├─ sessions.py             # 新增：内存默写会话管理
│  ├─ grading.py              # 新增：答案解析、对齐、评分
│  └─ static/
│     ├─ index.html           # 应用壳：默写流程 + OCR 工具
│     ├─ style.css
│     └─ js/
│        ├─ app.js            # 入口与视图切换
│        ├─ api.js            # 后端 API 封装
│        ├─ ocr.js            # 原 OCR 功能迁移
│        ├─ dictation.js      # 词库选择、默写流程、进度
│        ├─ player.js         # 音频队列与 3 次/3 秒节奏控制
│        ├─ camera.js         # 手机拍照/相册选图弹窗（capture="environment"）
│        ├─ image-modal.js    # 原图放大弹窗（OCR 与批改共用）
│        ├─ utils.js          # 通用格式化与工具函数
│        └─ result.js         # 批改结果展示与原图放大
├─ data/
│  ├─ word_banks/
│  │  └─ basic_100.json       # 新增：预设 100 词
│  ├─ prompts/                # 预生成开始/完成提示音 WAV
│  └─ tts_cache/              # 生成音频缓存（哈希命名，已加入 .gitignore，可清理重建）
├─ scripts/
│  └─ build_audio.py          # 新增：批量预生成词库音频与提示音
├─ tools/
│  ├─ tesseract/              # 现有
│  └─ piper/                  # 新增：Piper 可执行文件、英文模型、提示音生成配置
├─ tests/
│  ├─ conftest.py
│  ├─ test_hocr.py
│  ├─ test_ocr.py
│  ├─ test_api.py
│  ├─ test_word_banks.py      # 新增
│  ├─ test_tts.py             # 新增
│  ├─ test_sessions.py        # 新增
│  └─ test_grading.py         # 新增
├─ run.py
├─ start.bat
├─ pyproject.toml
└─ DEVELOPMENT_PLAN.md
```

---

## 5. 数据设计

### 5.1 单词库 JSON 格式

每个词库一个 JSON 文件，放在 `data/word_banks/` 下：

```json
{
  "id": "basic-100",
  "name": "小学基础 100 词",
  "description": "第一阶段验证词库，共 100 个常用基础英文单词",
  "language": "en",
  "version": 1,
  "words": [
    "apple",
    "banana",
    "book",
    "cat"
  ]
}
```

字段说明：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 词库唯一标识，仅允许小写字母、数字、连字符；与文件名保持一致 |
| `name` | 是 | 显示名称 |
| `description` | 否 | 词库说明 |
| `language` | 否 | 默认 `en`，为后续多语言预留 |
| `version` | 否 | 词库版本号，默认 1 |
| `words` | 是 | 单词字符串数组 |

校验规则（加载时执行）：

- `words` 非空，去重（忽略大小写）后保持不变。
- 单词为英文词条，允许字母、撇号 `'`、连字符 `-` 和空格，例如 `don't`、`well-known`；不允许中文、数字和标点混入。
- 单词长度上限 64 字符；建议统一小写存储。
- `id` 不重复；坏文件在开发期直接报错，运行期记录日志并跳过，避免单个坏词库拖垮服务。

> 扩展预留：后续做导入/接口同步时，可在不改 `words` 主结构的前提下扩展可选字段（音标、释义、标签），或引入 `WordBankRepository` 接口替换本地 JSON 数据源。本期不实现。

### 5.2 预设 100 词

- 文件：`data/word_banks/basic_100.json`。
- 词表选取原则：
  - 常用小学基础词汇，具体、易理解。
  - 避免同形异音词造成 TTS 歧义（如 `read`、`live`、`wind`、`lead`、`tear` 等本期不选）。
  - 避免专有名词；以全小写存储。
  - 避免单字母词（如 `a`、`I`）在 TTS 中发音不够清晰。
  - 可包含少量常见撇号/连字符词（如 `don't`）用于验证 OCR 保留规则，但以简单词为主。
- 生成后运行校验：总数必须为 100、无重复、符合字符规则。

### 5.3 默写会话（内存）

不写数据库，使用进程内字典保存：

```text
DictationSession:
  id: str                    # secrets.token_urlsafe(16)
  bank_id: str
  bank_name: str
  expected_words: list[str]  # 本次抽中的单词（未归一化原文）
  created_at: monotonic 时间戳
  graded_count: int          # 可选，记录是否批改过
```

- 生成时机：`POST /api/dictation-sessions`。
- 抽词规则：从所选词库中**随机、不重复**抽取 `count` 个单词；`count` 必须在 `1 .. len(bank.words)` 之间。
- TTL：默认 2 小时，过期会话删除；每次创建/访问时顺带清理过期会话。
- 并发：使用 `threading.Lock` 保护，符合本地单人使用场景。
- 重启丢失：服务重启后会话清空，前端收到 `session_expired` 时提示用户重新开始。
- 当前单词展示（2026-12-24 需求调整）：会话创建响应按朗读顺序返回 `items[].word`，页面朗读时默认显示当前单词，并提供“隐藏单词 / 显示单词”按钮；隐藏时单词文本不保留在 DOM 中。音频 URL 与 TTS 缓存文件名仍不暴露单词（只用序号/哈希）。

### 5.4 TTS 音频缓存

- 目录：`data/tts_cache/`。
- 单词音频文件名：`sha256(f"{voice_id}|{word}")[:32] + ".wav"`，不直接暴露单词。
- 提示音：`prompts/start.wav`、`prompts/finish.wav`。
- 格式：Piper 输出的 WAV（单声道 16-bit），浏览器可直接播放，不需要额外 ffmpeg。
- 生成策略：
  1. 开发/部署阶段运行 `scripts/build_audio.py` 预生成 100 个单词音频与提示音。
  2. 运行时如果缓存缺失，在创建会话时补生成（带锁、超时控制），避免播放过程中才生成造成卡顿。
- 缓存清理不影响功能，下一次会话会重新生成。

---

## 6. 后端模块设计

### 6.1 配置项（`app/config.py`）

新增环境变量与默认值：

| 配置 | 默认值 | 说明 |
| --- | --- | --- |
| `DICTATION_REPEATS` | `3` | 每个单词朗读次数（需求固定 3） |
| `DICTATION_REPEAT_GAP_MS` | `3000` | 同一单词两遍朗读之间的停顿（需求固定 3 秒） |
| `DICTATION_WORD_GAP_MS` | `3000` | 一个单词读完后到下一个单词的书写缓冲（可配置） |
| `SESSION_TTL_SECONDS` | `7200` | 会话有效期 |
| `TTS_PIPER_EXE` | `tools/piper/piper.exe` | Piper 可执行文件路径 |
| `TTS_VOICE_EN` | `tools/piper/voices/<英文模型>.onnx` | 英文单词朗读模型 |
| `TTS_CACHE_DIR` | `data/tts_cache` | 音频缓存目录 |
| `TTS_TIMEOUT_SECONDS` | `20` | 单次 TTS 子进程超时 |

`/api/health` 在保留现有字段的基础上增加 TTS 状态（如 `tts_engine`、`tts_ready`），便于前端提示。

### 6.2 词库模块（`app/word_banks.py`）

职责：

- 启动/首次访问时扫描 `data/word_banks/*.json` 并缓存。
- 校验结构与单词规则；计算 `word_count`。
- 提供 `list_banks()`（只返回元数据，不返回完整单词列表）与 `get_bank(bank_id)`。
- 词库文件不存在、格式错误时给出明确错误日志与异常。
- 为未来导入/接口同步预留数据源抽象（当前仅本地 JSON 实现）。

### 6.3 TTS 模块（`app/tts.py`）

职责：

- 解析 Piper 路径与模型路径；提供 `check_ready()`。
- 调用 Piper 子进程生成 WAV：
  - 使用 `subprocess.run`，通过 stdin 传入要朗读的文本，输出到临时文件，再原子移动/写入缓存。
  - 设置超时与 `CREATE_NO_WINDOW`（Windows 下不弹黑窗）。
  - 使用与 OCR 类似的全局锁，避免并发调用同一可执行文件产生问题。
- 提供：
  - `get_word_audio_path(word) -> Path`：命中缓存直接返回，否则生成。
  - `ensure_bank_audio(words) -> None`：批量确保音频存在（创建会话时调用）。
  - `get_prompt_audio_path(kind) -> Path`：`start` / `finish` 提示音；若配置了中文模型可实时/预生成，否则读取预生成 WAV。
- 校验 WAV 有效性（文件存在、大小 > 0，可用 `wave` 模块检查帧数 > 0）。
- 模型/可执行文件缺失时抛出 `TtsUnavailableError`（HTTP 503，明确提示检查 `tools/piper`）。
- 注意：Piper 的命令行参数以实际下载版本 `--help` 为准，封装在模块内部，不散落到路由层。

### 6.4 会话模块（`app/sessions.py`）

职责：

- `create_session(bank, count)`：
  - 校验 `count`；`random.sample(bank.words, count)` 随机不重复抽词。
  - 确保所有选中单词的音频已生成。
  - 返回会话对象与播放描述（重复次数、间隔、音频 URL 索引）。
- `get_session(session_id)`：不存在或过期时抛 `SessionNotFoundError`。
- `cleanup_expired()`：清理 TTL 过期会话。
- 会话对象不持久化，服务重启即清空。

### 6.5 批改模块（`app/grading.py`）

批改输入：本次会话的 `expected_words`、OCR 识别出的 `text`。输出：总分、正确数、逐词明细。

#### 6.5.1 答案解析

建议页面提示用户“**按顺序每行写一个单词**”，解析器同时兼容一行多个单词：

1. 按换行切分 OCR 文本；丢弃空行。
2. 去除行首编号前缀（如 `1.`、`1)`、`1、`、`1:`、`1 `），避免用户给单词编号导致错位。
3. 按空白拆成 token。
4. 过滤掉完全不含字母的 token（例如纯数字、纯符号）。
5. 对每个 token 做归一化（见下）。

#### 6.5.2 归一化规则

- Unicode NFKC 归一化，去除首尾空白与首尾标点（`.` `,` `;` `:` `!` `?` `(` `)` `"` 等）。
- 统一小写（大小写不敏感）。
- 弯撇号统一为 ASCII 撇号 `'`。
- 保留词内撇号与连字符；比较时把连字符与空格视为等价分隔符（`well-known` 与 `well known` 均判对；`wellknown` 判错）。
- 不把数字当作答案的一部分；OCR 输出里的中文已在 OCR 层被过滤。

#### 6.5.3 词序对齐与评分

- 使用词序列对齐（`difflib.SequenceMatcher` 或等价动态规划）将“期望单词列表”和“识别 token 列表”对齐：
  - 相等块：判对。
  - 替换块：按位置逐词判错，并记录识别到的内容；多出的识别词忽略。
  - 删除块（期望有、识别无）：判漏写。
  - 插入块（识别多出）：忽略为多余 token，不额外扣分（容忍编号、乱码）。
- 每个期望单词分值相同：**得分 = round(正确数 / 总数 × 100)**，返回整数 0–100，同时返回 `correct`、`total`。
- 对每个期望词返回 `expected`、`recognized`、`correct`、`similarity`（字符相似度 0–100，仅用于展示，不参与得分）。
- 若 OCR 无有效文本，抛出 `NoTextError`（422），前端提示重拍。

> 示例：期望 10 词，识别顺序中漏掉第 3 题、其余正确 → 对齐后正确 9，得分 90，第 3 题为“漏写”。

### 6.6 API 设计

#### 接口列表

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查，增加 TTS 状态（兼容原字段） |
| GET | `/api/word-banks` | 返回词库元数据列表 |
| POST | `/api/dictation-sessions` | 创建默写会话，抽词并返回播放计划（按序包含单词文本，仅供朗读时展示） |
| GET | `/api/dictation-sessions/{session_id}/audio/{index}` | 返回第 `index` 个单词的 WAV 音频 |
| GET | `/api/tts/prompts/{kind}` | 返回开始/完成提示音，`kind` 为 `start` / `finish` |
| POST | `/api/dictation-sessions/{session_id}/grade` | 上传照片，OCR 识别并批改评分 |
| POST | `/api/ocr` | 现有接口，保持不变，供 OCR 工具标签页使用 |
| GET | `/`、`/static/*` | 页面与静态资源 |

#### 6.6.1 `GET /api/word-banks`

```json
{
  "banks": [
    {
      "id": "basic-100",
      "name": "小学基础 100 词",
      "description": "第一阶段验证词库",
      "word_count": 100
    }
  ]
}
```

#### 6.6.2 `POST /api/dictation-sessions`

请求：

```json
{
  "bank_id": "basic-100",
  "count": 10
}
```

响应：

```json
{
  "session_id": "V1abc...",
  "bank": { "id": "basic-100", "name": "小学基础 100 词" },
  "total": 10,
  "repeats": 3,
  "repeat_gap_ms": 3000,
  "word_gap_ms": 3000,
  "announcements": {
    "start_url": "/api/tts/prompts/start",
    "finish_url": "/api/tts/prompts/finish"
  },
  "items": [
    { "index": 0, "word": "apple", "audio_url": "/api/dictation-sessions/V1abc.../audio/0" },
    { "index": 1, "word": "banana", "audio_url": "/api/dictation-sessions/V1abc.../audio/1" }
  ]
}
```

说明：响应按顺序返回单词文本（`items[].word`）用于朗读时在页面显示当前单词；页面默认显示，可点击“隐藏单词 / 显示单词”按钮切换。音频 URL 仍只包含序号，TTS 缓存文件名保持哈希，不因页面显示需求而暴露可读文件名。

#### 6.6.3 `POST /api/dictation-sessions/{session_id}/grade`

请求：`multipart/form-data`，字段名 `file`，支持现有图片格式与大小限制。

响应：

```json
{
  "score": 80,
  "correct": 8,
  "total": 10,
  "ocr_text": "apple\nbanana\n...",
  "results": [
    {
      "index": 0,
      "expected": "apple",
      "recognized": "apple",
      "correct": true,
      "similarity": 100
    },
    {
      "index": 1,
      "expected": "banana",
      "recognized": "banan",
      "correct": false,
      "similarity": 91
    }
  ],
  "meta": {
    "elapsed_ms": 1320,
    "average_confidence": 92.5,
    "image_width": 1920,
    "image_height": 1080
  }
}
```

说明：允许同一会话多次批改（重新拍照后再次上传），不修改期望答案；结果不写入磁盘/数据库。

#### 6.6.4 错误码扩展

| 错误码 | HTTP | 场景 |
| --- | --- | --- |
| `word_bank_not_found` | 404 | 词库 id 不存在 |
| `invalid_count` | 422 | 背诵数量越界或非法 |
| `session_expired` / `session_not_found` | 404 | 会话不存在或已过期 |
| `tts_unavailable` | 503 | Piper 可执行文件/模型缺失或生成失败 |
| `no_text` | 422 | 照片中未识别到英文（沿用现有错误） |
| `invalid_image` / `unsupported_image` / `image_too_large` | 400/415/413 | 复用现有图片校验错误 |

### 6.7 路由层注意事项

- 复用现有上传大小限制逻辑（`MAX_UPLOAD_BYTES`），批改上传同样做限制后再交给 `prepare_image()`。
- 音频接口校验会话与索引，只允许服务端已生成/缓存的音频；返回 `audio/wav` 与正确的 `Content-Length`。
- 提示音接口使用白名单 `start` / `finish`，避免路径穿越。
- 批改接口的 OCR 调用与现有 `/api/ocr` 共用全局 OCR 锁，保持线程安全。
- 日志不记录完整单词答案与图片内容，只记录错误码、耗时等必要信息。

---

## 7. 前端界面与交互设计

### 7.1 页面结构与状态机

同一页面使用顶部导航切换：

- **默写**（默认标签）：核心流程。
- **OCR 工具**（保留现有功能）：上传图片、显示英文识别结果、复制、放大原图。

默写状态机：

```text
idle（选择词库和数量）
  -> creating（创建会话/加载音频）
  -> dictating（播放提示音 + 逐词朗读）
  -> dictation_done（完成提示音结束，显示“开始批改”）
  -> capturing（相机/图片选择）
  -> grading（上传并等待 OCR 批改）
  -> graded（显示分数与逐词结果）
  -> idle / capturing（再来一轮 / 重新拍照）
异常：error（TTS 不可用、取消选择、OCR 无文本等，可重试）
```

### 7.2 准备页（idle）

- 词库下拉或卡片列表：显示词库名称、描述、词数。
- 背诵数量：
  - 快捷选项：5 / 10 / 20 / 全部（不超过词库总数）。
  - 自定义输入：1 到词库总词数，超界时禁用开始按钮并提示。
- “开始默写”按钮。
- 提示文案：请准备纸和笔；朗读过程中页面会显示当前单词，可点击“隐藏单词”随时隐藏；建议按听到的顺序每行写一个单词。
- 音频权限提示：浏览器需要用户点击后才能播放声音，因此必须由“开始默写”按钮的点击启动音频。

### 7.3 默写页（dictating）

**关键：默写阶段默认显示当前正在朗读的单词，并支持一键隐藏**（2026-12-24 需求调整）：

- 创建会话后按 `items[index].word` 获取当前词；进入朗读或停顿阶段时在 `#liveWord` 显示当前词（`speak` / `repeat_gap` / `word_gap`），开始/完成提示阶段不显示新词，进入完成视图时清空。
- 提供“隐藏单词 / 显示单词”按钮（`#toggleWordBtn`，`aria-pressed` 同步切换，`aria-label` 随之更新）；隐藏时 `#liveWord` 仅显示“单词已隐藏”，不保留当前单词文本。
- 隐藏状态在当前轮及后续轮次保持，直到再次点击显示；朗读新单词时不会因隐藏而泄露文本。

界面元素：

- 当前单词卡片：标签“当前单词”、单词显示区、隐藏/显示按钮。
- 进度：`第 3 / 10 个单词`，进度条。
- 当前状态：`开始提示` / `正在朗读（第 2 / 3 遍）` / `停顿 3 秒` / `完成提示`。
- 倒计时/剩余停顿提示（可选，但建议显示，让用户知道节奏）。
- 音量为系统/浏览器音量，页面上可给出“请调大音量”的提示。
- 不提供跳过当前词的按钮，避免破坏默写节奏。

完成后：

- 完成提示音播放结束，显示“开始批改”按钮，状态切换为 `dictation_done`。
- “开始批改”是进入下一步的唯一主按钮；可提供“重新开始默写”（需确认，会创建新会话）。

### 7.4 音频播放调度器（`player.js`）

播放规则（与后端返回参数一致）：

```text
播放 start 提示音
for 每个单词 item:
    播放该词音频 3 遍
      第 1 遍结束 -> 等 3 秒 -> 第 2 遍
      第 2 遍结束 -> 等 3 秒 -> 第 3 遍
    第 3 遍结束 -> 等 word_gap_ms（默认 3 秒）-> 下一个单词
全部单词结束 -> 等最后一个 word_gap_ms -> 播放 finish 提示音
finish 提示音结束 -> 触发“默写完成”事件
```

实现要点：

- 使用 `new Audio(url)`；在点击“开始默写”的用户手势后创建/播放第一个音频，规避浏览器自动播放限制。
- 创建会话后、开始前预加载所有音频（`audio.preload = "auto"`，或逐个 `fetch` 后缓存 Blob URL），避免播放中途网络/生成延迟。
- 用 `audio.onended` 驱动状态推进，停顿用 `setTimeout`；用 `performance.now()` 记录时间，保证进度显示准确。
- 任何音频加载/播放失败：停止队列，提示“音频播放失败，请检查本地 TTS 与音量”，并提供重试/返回。
- 切换标签页或点击“重新开始”时停止当前音频并清理定时器，避免多个队列同时播放。
- 后台标签页的定时器可能被浏览器节流，页面提示用户默写时保持当前标签页处于激活状态；验收时检查 3 秒停顿误差在可接受范围（建议 ±0.3 秒，实际以浏览器计时为准）。

### 7.5 相机拍照与上传（`camera.js`）

**产品定位为手机专用，不做桌面浏览器相机 `getUserMedia` 兼容**（2026-12-24 需求确认）。采用手机原生系统相机 / 相册选择，天然规避局域网 HTTP 下 `getUserMedia` 需要 HTTPS 安全上下文的限制，也不需要在页面内维护视频流、Canvas 截帧与重拍状态。

1. **拍照批改弹窗**：
   - 点击“开始批改”打开弹窗，展示拍摄提示（纸张放平、光线充足、字迹清晰、每行一个英文单词）。
   - “拍照”按钮触发隐藏的 `<input type="file" accept="image/*" capture="environment">`，由手机浏览器直接调起后置摄像头；拍完确认后系统返回图片，弹窗自动关闭并开始上传批改。
   - “从相册选择”按钮触发隐藏的 `<input type="file" accept="image/*">`，用于选择已拍好的答题照片；桌面浏览器点击同一入口会自然表现为普通文件选择。
2. **上传与校验**：
   - 上传字段与现有 `/api/ocr` 相同，后端复用 `prepare_image()` 校验格式/大小/EXIF 方向并做尺寸归一化。
   - 上传中显示“正在识别并批改…”状态，禁止重复提交；失败时在页面错误条展示后端返回的中文错误信息，可重新拍照。

注意事项：

- 弹窗支持 Esc 关闭、点击遮罩关闭、焦点陷阱与关闭后的焦点恢复；取消不会改变当前默写会话。
- 仅依赖 `<input type="file">` 的 `capture` 属性，iOS Safari / Android Chrome 等现代手机浏览器均支持；不支持时按普通相册/文件选择处理。
- 相机拍到的照片可能带阴影/倾斜，界面固定给出拍摄提示；后续如接入真实手写场景可增加图片预处理增强（本期不做）。

### 7.6 批改结果页（`result.js`）

- 大号分数展示：`85 分`，下方 `正确 17 / 20`。
- 逐词对照表：
  - 序号、期望单词、识别结果、判定（正确/错误/漏写）、相似度（可选）。
  - 正确项高亮绿色，错误项高亮红色，漏写显示“—”。
- 原始识别文本可折叠查看（`ocr_text`），便于排查 OCR 问题。
- 照片预览 + “放大原图”按钮：复用现有原图放大弹窗（缩放、适应窗口、双击放大、Ctrl+滚轮），方便用户比对识别是否正确。
- 操作按钮：
  - “重新拍照批改”：回到 `capturing`，保留同一会话（同一组单词）再次上传，适合照片模糊时重试。
  - “再来一轮”：回到 `idle`，可重新选词库和数量。
- 不显示/不保存历史记录（按需求暂不入库）。

### 7.7 现有 OCR 页面迁移

- 现有 `index.html` 的 OCR 上传、预览、结果、原图放大弹窗整体移入“OCR 工具”标签页，保持原功能与元素 ID，便于复用现有 CSS 与测试。
- 现有 `app.js` 中 OCR 相关逻辑迁移到 `js/ocr.js`；`js/app.js` 只负责初始化与标签切换。
- 更新 `tests/test_api.py` 中依赖页面文案/脚本路径的断言（例如 `/static/app.js` 改为模块路径，文案改为新副标题）。

---

## 8. 实施阶段与任务清单

总工期估计：**5–8 个开发日**（不含后续扩展；取决于 Piper 模型准备与真机相机联调）。

### 阶段 0：技术预研与资源准备（0.5–1 天）

- [x] 下载 Piper Windows 发布包到 `tools/piper/`，确认可执行文件与依赖 DLL 完整。
- [x] 选择并下载英文 voice 模型（`en_US-ljspeech-medium`，随 Piper 发布包附带许可证），本地离线生成测试 WAV，验证音质与单词发音。
- [x] 准备开始/完成提示音：无合适的纯离线开源中文 TTS，改用同一 Piper 英文语音预生成 `start.wav` / `finish.wav`（缺失时自动回退重新合成）。
- [x] 确认手机端相机方案：产品仅面向手机，采用系统相机 `<input type="file" accept="image/*" capture="environment">` + 相册文件选择，不实现桌面 `getUserMedia`，局域网 HTTP 下可用。
- [x] 批量生成 100 个单词音频，确认浏览器 `<audio>` 可播放、时长与间隔控制可行。
- [x] 确认本方案中的默认约定（见第 11 节）。

**交付物**：可用的 `tools/piper/`、提示音 WAV、验证记录、确定的默认参数。

### 阶段 1：词库模块与预设 100 词（0.5 天）

- [x] 编写 `data/word_banks/basic_100.json`（100 个基础词，校验通过）。
- [x] 实现 `app/word_banks.py`（加载、校验、缓存、元数据查询）。
- [x] 增加 `GET /api/word-banks` 路由。
- [x] 新增 `tests/test_word_banks.py`：加载成功、重复词校验、非法字符、未知词库。

**验收**：`GET /api/word-banks` 返回 1 个词库和 `word_count: 100`；词库内容不泄露到会话响应以外的接口。

### 阶段 2：TTS 模块与音频缓存（1–1.5 天）

- [x] 实现 `app/tts.py`：Piper 调用、路径校验、超时、锁、WAV 校验。
- [x] 实现缓存目录与哈希命名；支持按单词生成与批量确保（缺失时按需自动生成）。
- [x] 实现 `scripts/build_audio.py`：批量生成 100 词音频与提示音。
- [x] 增加提示音接口 `GET /api/tts/prompts/{kind}`。
- [x] 扩展 `/api/health` 返回 TTS 状态；新增 `TtsUnavailableError`。
- [x] 新增 `tests/test_tts.py`：缺失引擎报错、缓存命中、子进程 mock、WAV 有效性。

**验收**：断网状态下 100 个单词音频与 2 个提示音全部生成可播放；TTS 缺失时接口返回 503 且信息清晰。

### 阶段 3：会话与语音默写播放（1–1.5 天）

- [x] 实现 `app/sessions.py`：创建会话、随机抽词、TTL、清理。
- [x] 增加 `POST /api/dictation-sessions` 与 `GET /api/dictation-sessions/{id}/audio/{index}`。
- [x] 前端实现 `js/dictation.js` + `js/player.js`：词库选择、数量选择、开始按钮、音频播放队列、进度与状态展示、完成事件。
- [x] 前端在朗读阶段显示当前单词（`#liveWord`），并提供“隐藏单词/显示单词”按钮（`#toggleWordBtn`）；隐藏时单词文本从 DOM 移除，仅显示占位提示，偏好在本轮内跨单词保持。
- [x] 新增 `tests/test_sessions.py` 与接口测试：数量越界、抽词不重复、响应按序包含单词文本、音频 URL 不含单词、过期会话。

**验收**：选择 10 词开始后，先播开始提示；每词 3 遍、遍间 3 秒；全部读完播完成提示；只有完成后才显示“开始批改”。

### 阶段 4：批改后端（1 天）

- [x] 实现 `app/grading.py`：答案 token 解析、编号去除、归一化、序列对齐、评分、相似度。
- [x] 增加 `POST /api/dictation-sessions/{id}/grade`，复用 `prepare_image` + `ocr.recognize`。
- [x] 处理空文本/图片错误/会话过期，复用现有错误结构。
- [x] 新增 `tests/test_grading.py`：大小写、标点、撇号/连字符、漏写、多写、编号、全对/全错、分数舍入。
- [x] 扩展 `tests/test_api.py`：用 Pillow 渲染单词图片上传批改，验证返回分数与逐词明细；空白图返回 422。

**验收**：完美答案 100 分；漏写/错写按规则扣分；OCR 无文本返回 `no_text`；批改不落盘。

### 阶段 5：相机拍照与批改结果前端（1–1.5 天）

- [x] 实现 `js/camera.js`：手机拍照/选图弹窗（`capture="environment"` 与相册 `image/*` 两个文件输入）、焦点陷阱、Esc/遮罩关闭、错误提示与 loading 状态，不使用 `getUserMedia`。
- [x] 实现 `js/result.js`：分数、逐词对照、原始文本折叠、原图放大复用。
- [x] 完成“开始批改”按钮与完成状态的联动；支持重新拍照批改与再来一轮。
- [x] 移动端/窄屏适配（390×844 视口验证无横向溢出、结果页无异常留白）。
- [x] 将原 OCR 工具迁移到“OCR 工具”标签页，保持原功能与放大原图交互。

**验收**：手机浏览器通过系统相机（`capture="environment"`）拍照或从相册选图；上传后展示分数、逐词对照、原图放大；不支持 `capture` 的浏览器自然回退为文件选择。

### 阶段 6：整体联调与验收（0.5–1 天）

- [x] 自动化端到端走查（headless Chrome 手机视口 390×844）：OCR 标签上传识别/放大、默写时间线、拍照弹窗、选图批改、结果放大、再来一轮全部通过；真实纸笔默写与真机系统相机留待人工在手机上确认。
- [x] 测量朗读节奏：CDP 实测两次遍间停顿 3000 / 2999 ms、词后缓冲 2999 ms（误差 < 5 ms）；每个单词 3 遍；完成提示在最后缓冲结束后播放。
- [x] 确认离线运行：前端资源全部本地（无 CDN/外链字体），OCR 为本地 Tesseract、TTS 为本地 Piper 子进程，无外部网络依赖。
- [x] 回归全部 pytest 测试（215 项全部通过，含原 OCR 测试与新增模块/接口/静态资源测试）。
- [x] 清理临时文件，检查 `start.bat` / `run.py` 启动流程与缓存生成脚本 `scripts/build_audio.py`。
- [x] 更新本方案中的默认参数/已知限制（见第 11、13 节）。

---

## 9. 测试与验收方案

### 9.1 自动化测试（pytest）

| 测试文件 | 覆盖内容 |
| --- | --- |
| 现有 `tests/test_hocr.py`、`test_ocr.py` | OCR 原有 88 项测试必须继续通过 |
| `tests/test_word_banks.py` | 词库加载、字段校验、重复词、未知 id |
| `tests/test_sessions.py` | 抽取数量边界、无重复、TTL、播放计划包含顺序单词与音频 URL |
| `tests/test_tts.py` | mock Piper 子进程、缓存复用、缺失文件 503、WAV 校验 |
| `tests/test_grading.py` | 归一化、编号、删除/替换/插入对齐、得分计算、相似度 |
| `tests/test_api.py`（扩展） | 词库接口、会话接口、音频接口、批改接口、原有 OCR 接口回归 |

说明：TTS 真实生成测试可通过环境变量标记为集成测试（无 `tools/piper` 时跳过），避免无模型环境阻塞单元测试。

### 9.2 手动验收清单

- [x] 首页可选择预设 100 词词库；数量选 5/10/20/全部均正常；数量越界被阻止。（手机视口自动化已验证 5 / 1 / 999 越界）
- [x] 点击开始后先听到开始提示音；每个单词恰好读 3 遍，遍间停顿约 3 秒。（自动化时间线已验证）
- [x] 默写页面默认显示当前朗读单词，可点击“隐藏单词 / 显示单词”按钮隐藏或恢复；进度显示正确，隐藏时页面不保留该单词文本。（2026-12-24 需求调整；手机视口自动化已验证）
- [x] 最后一个单词后播放完成提示音，结束后出现“开始批改”按钮。（自动化已验证）
- [ ] 真机（手机）点击“开始批改”→“拍照”直接调起系统相机，拍完自动返回并批改（无网页内预览/重拍步骤）。
- [x] “从相册选择”可直接选图上传；不支持 `capture` 时自然回退文件选择。（自动化已验证文件输入上传）
- [x] 上传照片后显示分数、正确数、逐词对照、原始 OCR 文本。（自动化已验证）
- [x] 点击“放大原图”可与识别结果对照；关闭弹窗后状态正常。（自动化已验证 OCR 页与结果页）
- [x] 全部写对得 100 分；故意写错/漏写/大小写/标点/连字符/撇号场景符合第 6.5 节规则。（单元测试覆盖）
- [x] 同一会话“重新拍照批改”不会改变期望答案。（同一 `session_id` 重复批改接口测试覆盖；前端保留会话）
- [x] 不产生数据库文件或答题历史文件；重启服务后会话清空并给出友好提示。（过期/未知会话返回 404 并有中文提示）
- [x] 原 OCR 工具标签页上传图片识别与放大原图功能正常。（自动化已验证）

---

## 10. 风险与应对

| 风险 | 影响 | 应对方案 |
| --- | --- | --- |
| Piper 与 Python 3.15 wheel 兼容性不确定 | 安装依赖失败 | 使用 Piper 独立可执行文件 + 子进程调用，不引入 Python TTS 包 |
| 所选 voice 模型许可证/分发限制 | 不能合规分发 | 选择明确开源许可的 voice，保留 LICENSE；必要时改用其他开源离线 TTS |
| 中文提示音缺少离线开源方案 | 无法中文播报 | 已改用 Piper 英文预生成提示音（用户可接受），界面提示全部中文 |
| 浏览器禁止自动播放音频 | 开始后无声 | 必须由“开始默写”按钮点击触发；预加载音频；失败时给出明确提示 |
| 后台标签页定时器节流 | 3 秒停顿不准 | 提示保持页面激活；用音频 `ended` 事件驱动，时间戳计算进度；验收测量误差 |
| 手机通过局域网 HTTP 访问时网页相机不可用 | `getUserMedia` 需要 HTTPS 安全上下文 | 产品仅面向手机：改用系统原生相机 `<input type="file" accept="image/*" capture="environment">` + 相册选择，无需 HTTPS，也不使用 `getUserMedia`（已确认，见 7.5） |
| 手机窄屏布局溢出/留白异常 | 操作按钮或结果表被挤出屏幕 | 以 390×844 手机视口做 CDP 端到端走查，CSS 断点 920px / 560px；已修复结果页 `.grade-summary` 纵向 flex-basis 产生的异常留白并加入布局断言 |
| 手写体 OCR 准确率有限（Tesseract 英文模型主要面向印刷体） | 批改分数偏差 | 界面提示“字迹清楚、每行一个词、光线充足、纸张放平”；后续可增加灰度/对比度/裁剪预处理；必要时评估开源手写 OCR 方案（本期不做） |
| TTS 对同形异义词发音不确定 | 听错单词 | 预设词库避开 `read`/`live`/`wind` 等歧义词；词库规范中记录发音注意项 |
| 用户书写顺序与识别顺序不一致 | 对齐错误 | 页面明确“按听到顺序每行写一个词”；采用序列对齐容忍漏写/多写，不因一项错位导致整页错位 |
| 新增前端模块影响原 OCR 页面 | 旧功能回归 | 保留原 DOM/逻辑迁移，回归现有测试与手动检查原 OCR 功能 |
| 音频缓存占用磁盘 | 存储增长 | 单词 WAV 体积小；提供清理缓存目录说明，缓存缺失可自动重建 |

---

## 11. 默认约定与待确认项

以下为方案默认约定，开发前如需调整可直接修改实现参数：

| 项目 | 默认约定 |
| --- | --- |
| 抽词方式 | 每轮从所选词库随机、不重复抽取；数量 1..词库总数 |
| 单词朗读 | 每词 3 遍；同一词两遍之间停 3 秒（需求固定） |
| 词间停顿 | 第 3 遍读完后额外停 3 秒（`DICTATION_WORD_GAP_MS`，可配置） |
| 开始/完成提示 | 英文语音（Piper `en_US-ljspeech-medium` 预生成 WAV）；缺失时自动重新合成；未采用中文提示音（无合适纯离线开源中文 TTS） |
| 完成提示时机 | 最后一个单词的第 3 遍 + 词间缓冲结束后播放 |
| 批改评分 | 每词等分；`round(正确数 / 总数 × 100)`；大小写不敏感；去除词首尾标点；撇号严格；连字符与空格等价 |
| 答案排版 | 提示用户每行一个单词，兼容一行多词与行首编号 |
| 拍照方式 | 手机原生系统相机 `<input type="file" accept="image/*" capture="environment">` + 相册选择 `<input type="file" accept="image/*">`；**不使用 `getUserMedia`，不兼容桌面浏览器相机** |
| 批改重试 | 同一会话可多次上传照片批改 |
| 数据存储 | 本期无数据库、无答题记录持久化；仅内存会话与音频文件缓存 |
| 运行环境 | Python 3.15.2 `.venv`；开始命令仍为 `start.bat` / `run.py` |

阶段 0 确认结果：

1. 开始/完成提示音：采用 Piper 英文提示音（`Start dictation. Please get your paper and pen ready.` / `Dictation finished. Please click Start Grading.`），不做数量动态播报。
2. 词间书写缓冲时间：保持默认 3 秒（`DICTATION_WORD_GAP_MS=3000`），后续可加配置。
3. 默写顺序：每轮随机、不重复抽取；“顺序模式”后续再做。
4. 历史成绩/错词：本期不保存（无数据库、无答题历史文件）。
5. 目标设备：**仅手机**；通过系统相机 `input capture="environment"` 与相册选图工作，局域网 HTTP 即可，无需 HTTPS；桌面浏览器仅作为普通文件选择可用，不做网页相机兼容。

---

## 12. 最终验收标准（MVP Definition of Done）

1. 词库模块可加载预设 100 词，并支持选择词库与背诵数量。
2. 点击开始后完整播放开始提示、每词 3 遍（遍间 3 秒）、完成提示；默写期间显示当前单词并支持一键隐藏。
3. 默写结束后才出现“开始批改”按钮，手机端支持系统相机拍照（`capture="environment"`）与相册选图上传，上传后自动批改。
4. 后端复用现有 OCR 识别照片，返回总分、正确数、逐词对照与原始识别文本。
5. 批改结果支持放大原图比对；支持同会话重新拍照批改和重新开始一轮。
6. 全流程本地离线运行，无云端调用；本期不写数据库、不保存历史结果。
7. 原 OCR 工具及原有 OCR 测试保持通过，新增模块/接口测试与手机视口自动化端到端验收全部通过（pytest 共 215 项）。

---

## 13. 实施记录与验收结果（2026-12-24）

### 13.1 实际代码结构（关键文件）

- 后端：`app/config.py`、`app/word_banks.py`、`app/tts.py`、`app/sessions.py`、`app/grading.py`、`app/main.py`，沿用 `app/ocr.py`、`app/imaging.py`、`app/errors.py`。
- 前端（原生 ES Modules，无构建步骤）：`app/static/js/app.js`（应用壳/标签页/健康状态）、`dictation.js`（默写状态机）、`player.js`（音频播放调度）、`camera.js`（手机拍照/选图弹窗）、`result.js`（批改结果）、`ocr.js`（原 OCR 工具）、`image-modal.js`、`api.js`、`utils.js`；样式 `app/static/style.css`；原 `app/static/app.js` 已删除。
- 数据与资源：`data/word_banks/basic_100.json`、`data/prompts/{start,finish}.wav`、`data/tts_cache/*.wav`（100 词，SHA-256 哈希文件名，避免 URL 泄露单词）、`tools/piper/`（`piper.exe` + `en_US-ljspeech-medium` 模型与许可证）、`scripts/build_audio.py`。
- 测试：`tests/test_word_banks.py`、`test_tts.py`、`test_sessions.py`、`test_grading.py`、重写的 `tests/test_api.py`，以及原有 OCR/过滤测试。

### 13.2 关键实现决策与偏差

- Python 3.15.2 暂无 `piper-tts` / `onnxruntime` 预编译轮子 → 使用独立 `tools/piper/piper.exe` 子进程，`--json-input` 批量合成，写临时文件校验有效 WAV 后原子替换。
- 词音频按需生成（首次访问该词时调用 Piper），并可用 `scripts/build_audio.py` 预生成全部缓存；会话播放计划按顺序返回 `word` 用于页面展示当前单词（默认可见、可一键隐藏），音频 URL 仍只暴露序号，TTS 缓存文件名为哈希。
- 开始/完成提示音使用英文 Piper 语音预生成（离线开源约束下未采用中文 TTS），界面文案全部为中文。
- 手机相机：按需求确认放弃 `getUserMedia`，改为系统原生 `<input type="file" accept="image/*" capture="environment">` + 相册 `<input type="file" accept="image/*">`；局域网 HTTP 可直接使用，不做桌面浏览器相机兼容。
- 批改：`grading.py` 解析 OCR 文本并去除行首编号，归一化采用大小写不敏感、去词首尾标点、撇号严格、连字符与空格等价；使用序列对齐容忍漏写/多写；逐词相似度与得分 `round(correct / total × 100)`。OCR 沿用“过滤中文/CJK、保留英文、数字、撇号、连字符/破折号及英文标点、保留多空格与空行”的规则。
- 联调修复：移除桌面视频流逻辑；修复手机端结果页 `.grade-summary` 在纵向 flex 下 `flex-basis: 300px` 导致的异常留白（加入布局断言）；漏写行独立 `is-missing` 样式；相机弹窗移动端关闭按钮固定右上角。

### 13.3 验证结果

- 自动化单元/接口测试：`pytest tests` → **215 passed**（`.venv` Python 3.15.2；`pyproject.toml` 已配置 `-q`，命令行勿重复加 `-q`）。
- 手机视口端到端（headless Chrome 159，390×844，CDP 自动化）：
  - 首页状态徽章、词库加载、快捷数量/越界校验；OCR 标签页上传识别 `Hello world / Second line`、元数据与原图放大、Esc 关闭；
  - 默写时间线：开始提示 → 第 1/3 遍 → 停顿 3000 ms → 第 2/3 遍 → 停顿 2999 ms → 第 3/3 遍 → 词后停顿 2999 ms → 完成提示 → 显示“开始批改”；
  - 拍照弹窗：`capture="environment"`、`accept="image/*"`、拍照/相册按钮与焦点正常；
  - 通过 `#cameraFileInput` 上传图片批改成功：分数、正确数、逐词对照、原始 OCR 文本、照片预览、放大原图均正常，结果页无异常留白；
  - “再来一轮”返回准备页；页面控制台/运行时错误 0。
  - 单词显示与隐藏（2026-12-24 需求调整）：朗读时 `#liveWord` 显示当前单词，点击 `#toggleWordBtn` 后显示“单词已隐藏”且当前词文本从朗读区域移除，切换下一词仍保持隐藏，点击“显示单词”恢复显示；完成后 `#startGradingBtn` 才出现，390×844 下无横向溢出、无 console error。

### 13.4 已知限制与人工确认项

- **真机系统相机**：无实体手机测试环境，自动化仅验证 `capture="environment"` 文件输入属性与选图上传流程；请在手机浏览器打开局域网地址（如 `http://<电脑IP>:8000`）实拍确认系统相机调起与返回。
- **手写识别准确率**：Tesseract 英文模型主要面向印刷体，真实手写批改效果取决于字迹与拍摄质量；界面已给出拍摄提示，后续可增加图像预处理或评估开源手写 OCR（本期不做）。
- **会话/成绩不落盘**：仅内存会话，服务重启后清空并提示重新开始（符合本期需求）。
- **桌面相机**：不实现、不兼容桌面浏览器网页相机；桌面仅可作为普通文件选择使用。
