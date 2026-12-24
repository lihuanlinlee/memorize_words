# 经验与踩坑记录

本文件记录本项目已踩过的坑、修复方式与不可回退的设计决策。修改前先读，避免重复犯错。

## 1. 不可回退的设计决策

- **Python 3.15.2 无法安装 `piper-tts`/`onnxruntime` 轮子**：改为调用独立 `tools/piper/piper.exe` 子进程（`--json-input`），输出先写临时文件、校验为有效 WAV 后 `os.replace`。不要尝试在代码里 import `piper` 或降级 Python 绕过。
- **离线提示音只能用英文**：当前没有合适的纯离线开源中文 TTS；开始/完成提示音为 Piper 英文预生成 WAV（`data/prompts/start.wav`、`finish.wav`），界面文案仍是中文。缺失时按 `PROMPT_FALLBACK_TEXT` 自动重新合成。不要引入云端 TTS/CDN。
- **产品只面向手机相机**：手机通过局域网 HTTP 访问时不是安全上下文，`getUserMedia` 不可用；且用户明确不需要兼容电脑浏览器相机。因此只用 `<input type="file" accept="image/*" capture="environment">`（拍照）与 `accept="image/*"`（相册），不引入 `<video>`、Canvas 截帧或 `getUserMedia`。
- **当前单词显示与隐藏（2026-12-24 需求调整）**：默写时页面默认展示当前朗读单词（`items[].word` → `#liveWord`），并提供 `#toggleWordBtn` 一键隐藏/显示；隐藏时只渲染“单词已隐藏”，不把当前词留在 DOM，偏好跨轮保持。音频 URL 与 TTS 缓存文件名仍用序号/哈希，不保存 `apple.wav` 这类可读文件名（原“页面绝不显示单词”的要求已被本次调整取代）。
- **OCR 过滤规则**：只过滤中文/CJK 字符，保留英文、阿拉伯数字、撇号、连字符/破折号、英文标点、空格、换行与空行；不纠正拼写/大小写。曾按用户要求从“过滤数字与标点”改为“保留数字、撇号、分隔符”，不要再改回去。归一化属于批改阶段，不应污染 OCR 输出。
- **批改不落库**：会话、成绩仅在内存，重启清空。无数据库、无历史文件；不要为“方便排查”擅自把单词/成绩写入磁盘。
- **词库只读且进程级缓存**：新增或修改 `data/word_banks/*.json` 后需重启服务；非法词库记录 warning 并跳过，同 id 取排序后第一个文件。离线、开源，不引入在线词库接口。

## 2. 后端踩坑

| 问题 | 修复/结论 |
| --- | --- |
| Piper 输出无声音或半截文件 | 子进程超时、检查返回码，临时文件校验 WAV 头/大小后再原子替换；避免并发写同一缓存，用线程锁 |
| Windows 下子进程弹黑窗 | `subprocess` 加 `creationflags=CREATE_NO_WINDOW`（仅 Windows） |
| 批量合成慢 | 用 `--json-input` 一次处理多个词，超时按任务数放宽但设上限（180s） |
| 错误响应格式不统一 | 所有业务错误继承 `OcrToolError`（`code`、`status_code`、中文 `message`），在 `main.py` 统一转 `{"detail":{"code","message"}}`；前端 `api.js` 按此解析 |
| `session_expired` 与 `session_not_found` 混淆 | 过期会话记录 id 集合，先判过期（404 `session_expired`），否则未知（404 `session_not_found`） |
| 批改接口 OCR 顺序乱 | `recognize(..., psm_hint=6)` 按统一文本块识别，避免自动版面分析把短列表拆成乱序 |
| 识别为空仍返回 0 分 | 没有有效英文 token 时抛 `NoTextError`（422 `no_text`），提示用户重拍 |
| 词库校验过严/过松 | 词项 `strip().lower()` 后须匹配 `^[a-z]+(?:['-][a-z]+)*(?: [a-z]+(?:['-][a-z]+)*)*$`，长度 ≤64；重复自动去重；去重后为空报错 |

## 3. 批改算法踩坑

- **编号/纯数字/纯符号**：OCR 可能把题号、横线识别成 token。按行去掉首个编号前缀，`normalize_token` 后不含 ASCII 字母的 token 丢弃；避免 `1.`、`-` 被当作答案。
- **撇号严格、连字符宽松**：`apostrophe`/`apples` 的撇号必须匹配；`well-known` 与 `well known` 等价（`canonicalize` 把连字符与空白统一为单空格）。弯撇号/重音符号统一成直撇号，各种破折号统一成 `-`。
- **多识别出的词不扣分**：DP 对齐中额外 token 用插入跳过；漏写/写错才算错。支持多个识别 token 合并匹配一个期望的连字符/空格词。
- **DP 平局顺序**：match < substitute < delete < insert，避免同一输入因平局随机改变 `recognized` 展示。
- **不要做拼写模糊匹配**：`similarity` 只是展示，判分要求归一化后精确匹配，否则会“算对”用户实际写错的词。

## 4. 前端与移动端踩坑

- **结果页异常大留白**：`<=560px` 时 `.grade-result-card` 为纵向 flex，`.grade-summary { flex: 1 1 300px }` 被拉伸造成巨大空白。修复为 `flex: none`；手机 E2E 用 `headGap = 37px`（断言 `<=80`）监控回归。
- **相机弹窗关闭按钮换行**：移动端弹窗头部允许换行后，关闭按钮被挤到左侧。给 `.camera-modal .image-modal-head` 设置 `flex-wrap: nowrap` 等规则，保持标题与关闭按钮同一行。
- **默写页“停止本轮”被挤成两行**：卡片头部提示文案较长时，`.ghost-btn` 会在 flex 中被压缩折行；给 `.live-card .card-head .ghost-btn` 加 `flex: 0 0 auto; white-space: nowrap`。
- **隐藏单词不能只靠 CSS**：`#toggleWordBtn` 隐藏时必须把 `#liveWord.textContent` 改为占位文案（“单词已隐藏”/“准备中（已隐藏）”），不能保留单词再套 `visibility:hidden`；切词时 `renderLiveWord()` 必须继续尊重 `wordsVisible=false`，完成/重置时清空 `currentWord`。
- **截图“半透明”假象**：弹窗/卡片有 CSS 过渡，刚打开就截图会截到中间帧；等待约 350 ms 再截图，不要误判为样式 bug。
- **缺词与错词要区分样式**：漏写行 `is-missing`（无 `recognized`），错词行 `is-wrong`，正确 `is-correct`；早期缺词复用错词样式导致信息误导。
- **不要恢复单文件 `/static/app.js`**：已拆为 `app/static/js/` ES Modules（`app.js`、`api.js`、`dictation.js`、`player.js`、`camera.js`、`result.js`、`ocr.js`、`image-modal.js`、`utils.js`）。静态资源测试断言模块清单、`index.html` 含 `capture="environment"`、`camera.js` 不含 `getUserMedia`、旧 `/static/app.js` 不存在；新增/重命名模块必须同步测试与 `index.html`。
- **播放调度不要用 `setInterval`**：用 `<audio>` 的 `ended` 事件 + `setTimeout` 驱动“开始提示 → 每词 3 遍 → 遍间 3 秒 → 词后 3 秒 → 完成提示 → `onDone`”。`setInterval` 按固定时长估算会在加载慢/卡顿时抢跑，导致音频重叠或提前结束。
- **自动播放限制**：开始提示必须在“开始默写”的点击回调内同步调用播放；E2E 点击需带 `userGesture:true`，否则被浏览器拦截。
- **切换标签页泄题/继续播**：默写中 `visibilitychange` 隐藏页面要停止本轮并清理定时器与音频；切走再回来不能自动继续。取消相机弹窗不改变当前会话，结果页“重新拍照批改”保留会话，“再来一轮”才清空回 `idle`。
- **状态机要覆盖失败分支**：`idle → creating → dictating → dictation_done → capturing → grading → graded`；失败时若有旧成绩回 `graded`，否则回 `dictation_done`；会话过期/不存在回 `idle` 并提示，不能卡在 loading。
- **相册/拍照选择文件后**：关闭弹窗并直接调用批改上传；用户取消系统文件选择器可能不触发 `change`，不要留下半开状态；弹窗取消要恢复之前的状态与焦点。

## 5. 测试与 Windows 环境踩坑

- **`.bat` 必须是 CRLF + 纯 ASCII**：`start.bat` 若用 LF 换行且含 UTF-8 中文（配 `chcp 65001`），cmd 会解析错位（报 `'TF8' is not recognized`、找不到路径），双击表现为闪退或无反应。已改为纯 ASCII + CRLF，修改批处理时保持该格式。
- **`-q` 不能重复**：`pyproject.toml` 的 `addopts` 已有 `-q`；命令行再加 `-q` 会隐藏 `215 passed` 汇总。直接 `pytest tests -p no:cacheprovider`。
- **Grep 工具有时在 Windows 沙箱失败**：改用 PowerShell `Select-String -Encoding UTF8` 搜索；读中文文件明确 UTF-8。
- **pytest 临时目录/字节码**：设置 `PYTHONDONTWRITEBYTECODE=1`、`-p no:cacheprovider`、`--basetemp`，并把 `TEMP/TMP` 指到 `.tmp/temp`；必要时 `dangerouslyDisableSandbox: true`。结束后删 `.tmp/` 与 `__pycache__`。
- **`.tmp/` 不要提交**：历史上 `.tmp` 下曾被跟踪过下载包与测试 WAV（git status 显示删除），现已在 `.gitignore` 忽略 `.tmp/` 与 `data/tts_cache/`；不要把测试图片、截图、Chrome profile、音频缓存提交。
- **进程清理**：E2E 后按 PID 停掉 Python 服务与 headless Chrome；Chrome 用独立 `--user-data-dir`，避免占用或污染日常配置。端口异常时先查监听进程再换端口。
- **CDP 节奏采集**：每约 80 ms 轮询 DOM，记录时间差，断言 2700–3600 ms 范围；实测约 3000/2999 ms。不要让测试依赖精确毫秒。
- **`data/tts_cache` 可重建**：它被忽略，新的环境首次运行会按需合成（或运行 `scripts/build_audio.py`）；若测试依赖缓存存在，应先预热而不是提交缓存文件。

## 6. 需求边界提醒

以下均为当前阶段的明确非目标，用户后续另行提出时再设计：词库导入/远程接口、成绩入库与历史记录、中文提示音、桌面浏览器相机、中文 OCR、拼写/大小写自动纠正、用户系统/鉴权/HTTPS、云端 OCR/TTS。任何改动不得破坏原有 OCR 工具标签页与 `/api/ocr` 行为。
