# 验证与回归参考

## 1. 验证分层

| 层 | 内容 | 通过标准 |
| --- | --- | --- |
| 单元/接口测试 | `.venv` 下 `pytest tests` | 基线 `215 passed, 1 warning`（约 12 秒）；改动后不得回退 |
| 前端静态检查 | 每个 JS 模块 `node --check`；CSS 花括号配对 | 无语法错误；资源清单测试通过 |
| 手机视口 E2E | 390×844 headless Chrome + CDP 跑完整默写/拍照/批改流程 | 节奏、布局、弹窗、结果、无 console error 全部满足 |
| 人工验收 | 真机手机通过局域网访问，调用系统相机/相册 | 见第 6 节；自动化环境无法替代真机相机验证 |

## 2. Windows 测试环境与命令

项目虚拟环境是 `E:\project\memorize_words\.venv`（Python 3.15.2）。不要用系统 Python；本机沙箱可能阻止 Python 写临时目录或启动子进程，必要时对工具调用使用 `dangerouslyDisableSandbox: true`。

```powershell
$root = 'E:\project\memorize_words'
New-Item -ItemType Directory -Force -Path "$root\.tmp\temp", "$root\.tmp\pytest" | Out-Null
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = $root
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:TEMP = "$root\.tmp\temp"
$env:TMP = "$root\.tmp\temp"

# 全量测试（pyproject 已有 addopts="-q"，不要再额外加 -q，否则变成 -qq 隐藏汇总行）
& "$root\.venv\Scripts\python.exe" -m pytest "$root\tests" -p no:cacheprovider --basetemp "$root\.tmp\pytest"

# 只跑目标测试
& "$root\.venv\Scripts\python.exe" -m pytest "$root\tests\test_grading.py" -p no:cacheprovider --basetemp "$root\.tmp\pytest"
```

JS/CSS 静态检查：

```powershell
Get-ChildItem "$root\app\static\js\*.js" | ForEach-Object { node --check $_.FullName }
$css = Get-Content "$root\app\static\style.css" -Raw -Encoding UTF8
($css.ToCharArray() | Where-Object { $_ -eq '{' }).Count
($css.ToCharArray() | Where-Object { $_ -eq '}' }).Count
```

## 3. pytest 测试矩阵

| 文件 | 主要覆盖 |
| --- | --- |
| `tests/test_ocr.py`、`test_hocr.py`、`test_imaging.py` | OCR 过滤只去中文/CJK，保留英文、数字、撇号、连字符/破折号、英文标点、空格与换行；hOCR 行/词重建；图片格式/大小/像素校验、EXIF 方向、错误码 |
| `tests/test_word_banks.py` | 词库 JSON 字段与单词正则校验、去重、非法文件跳过、重复 id 处理、缓存与查询 |
| `tests/test_tts.py` | Piper 子进程调用、哈希缓存路径不泄露单词、缓存命中/缺失、WAV 校验与原子替换、英文提示音 fallback、`tts_unavailable` |
| `tests/test_sessions.py` | 随机不重复抽词、`count` 边界（0、负数、布尔、字符串、小数、越界）、TTL 过期 vs 未知会话、音频索引越界、播放计划按顺序包含 `word` 与仅含序号的 `audio_url` |
| `tests/test_grading.py` | 去编号、大小写与标点、撇号严格、连字符与空格等价、漏写/错写/多写、DP 对齐、得分四舍五入、无有效 token 抛 `no_text` |
| `tests/test_api.py` | 全部路由与错误契约、`/api/ocr` 回归、会话音频、批改 multipart、静态资源与前端红线（模块清单、`index.html` 含 `capture="environment"`、`id="liveWord"`、`id="toggleWordBtn"`、`camera.js` 不含 `getUserMedia`、旧 `/static/app.js` 不存在） |

改动前端模块、DOM ID、文案或错误码时，先检查 `test_api.py` 与相关测试断言，避免只改实现导致回归失败。

## 4. 手机视口 CDP 端到端验证

目标：在 390×844、DPR 3、`mobile:true` 下验证真实交互链路。建议用**临时词库**让结果可复现：把 `WORD_BANKS_DIR` 指到 `.tmp/e2e_word_banks`，写入只含少量已知单词（如 `apple`、`banana`）的合法词库；用 PIL 生成一张内容确定的图片（例如只写 `apple`，或故意写错成 `aple`）作为批改照片。

### 4.1 启动服务与 headless Chrome

```powershell
$root = 'E:\project\memorize_words'
$env:OCR_HOST = '127.0.0.1'; $env:OCR_PORT = '8011'; $env:OCR_OPEN_BROWSER = '0'
$env:WORD_BANKS_DIR = "$root\.tmp\e2e_word_banks"
# 用 Start-Process 在后台启动 .venv\Scripts\python.exe run.py，记录 PID 与日志
# Chrome 路径按本机实际位置选择（Chrome 或 Edge）：
# chrome.exe --headless=new --remote-debugging-port=9333 --user-data-dir="$root\.tmp\chrome-profile" --no-first-run --disable-gpu about:blank
```

Node 22 内置全局 `WebSocket`，可用它连接 `http://127.0.0.1:9333/json/list` 返回页面的 `webSocketDebuggerUrl`；新开页面用 `PUT http://127.0.0.1:9333/json/new?about:blank`。给每个 CDP 请求加 `id` 并按 `id` 匹配响应。

### 4.2 设备模拟与导航

1. `Emulation.setDeviceMetricsOverride {width:390, height:844, deviceScaleFactor:3, mobile:true}`。
2. 开启 `Runtime.enable`、`Page.enable`、`Log.enable`、`Network.enable`，记录 `Runtime.exceptionThrown`、`Runtime.consoleAPICalled`（error）、`Log.entryAdded`（error）和失败请求。
3. `Page.navigate {url: "http://127.0.0.1:8011/"}`，等待 `document.readyState === 'complete'` 与健康徽章就绪。
4. 断言无横向溢出：`document.documentElement.scrollWidth <= window.innerWidth + 1`。

### 4.3 默写流程与节奏断言

1. 选择词库与数量（如 1 或 2 个词），用 `Runtime.evaluate` 点击 `#startDictationBtn`，并传 `userGesture: true`，保证开始提示音能在用户手势内启动。
2. 每约 80 ms 轮询 `#livePhase`、`#liveProgress`、`#livePosition`、`#liveCountdown`、`#liveWord`、`#toggleWordBtn`、`#startGradingBtn` 的可见性，记录变化时间线：
   - 首先进入开始提示阶段，再进入逐词朗读；
   - 每个词出现 3 遍（第 1/3、2/3、3/3 遍）；
   - 两次遍间停顿约 3000 ms、词后缓冲约 3000 ms（实测 `3000/2999/2999`，断言用范围如 2700–3600 ms，不做严格相等）；
   - 全部读完后播放完成提示，随后才显示 `#startGradingBtn`。
3. 当前单词断言：
   - 创建会话响应 `items` 每项为 `{index, word, audio_url}`，`word` 顺序与音频对应，`audio_url` 仍只含 `/audio/<index>`；
   - 进入朗读时 `#liveWord` 的 `data-state="visible"` 且文本等于当前 `items[wordIndex].word`，按钮文本“隐藏单词”、`aria-pressed="true"`；
   - 点击 `#toggleWordBtn` 后 `data-state="hidden"`、文本为“单词已隐藏”、按钮文本“显示单词”、`aria-pressed="false"`，朗读区域 `innerText` 不包含任何已选单词；推进到下一个词仍保持隐藏，点击“显示单词”后显示新词且不含旧词；
   - 朗读期间 `#startGradingBtn` 不可见；完成后 live 视图隐藏、`#liveWord` 清空、`#startGradingBtn` 才可见。
4. 完成后断言 `#startGradingBtn` 可见，再点击进入拍照弹窗。

### 4.4 相机弹窗、文件上传与结果页

1. 弹窗可见后断言：`#cameraCaptureInput` 的 `accept === "image/*"` 且 `capture === "environment"`；`#cameraFileInput` 的 `accept === "image/*"`；`camera.js` 无 `getUserMedia`（静态测试已覆盖）。再断言弹窗头部不换行、关闭按钮位于同一行右侧。
2. 用 `DOM.getDocument` + `DOM.querySelector` 找到 `#cameraCaptureInput` 节点，调用 `DOM.setFileInputFiles {files:[绝对路径]}` 注入测试图片（必要时补发 `change` 事件）；等待弹窗关闭并进入 `grading`，最终 `#gradeResultView` 可见。
3. 断言 `#scoreValue` 与预期一致（如全对 100、错词/缺词对应分数），`#gradeResultsBody` 行数与词数一致，缺词行带 `is-missing`、错词行带 `is-wrong`；`#rawOcrText` 保留识别出的原始英文内容。
4. 点击 `#zoomResultPhotoBtn` 打开原图放大：`#imageModal` 可见且 `#modalImage.naturalWidth > 0`；按 `Escape`（或点关闭按钮）后弹窗关闭。
5. 布局断言：结果页 `.grade-summary` 与下方内容之间没有异常留白（实测 `headGap = 37px`，断言 `headGap <= 80`）；页面无横向溢出；按钮均在视口内可点。
6. 交互回路：`#retakeGradeBtn` 重新打开相机弹窗，取消后保留原成绩；`#newRoundBtn` 清空结果回到配置页（`idle`）；若再跑一轮，重复以上校验。
7. 截图前等待约 350 ms（CSS 过渡/动画结束后再 `Page.captureScreenshot`），否则可能截到半透明中间态而误判为样式 bug。
8. 结束断言：console/exception/失败请求列表为空（已知无害的 favicon 404 不应出现，如有则修复）。

### 4.5 清理

- 停止测试服务器与 headless Chrome（按记录的 PID `Stop-Process`），确认端口释放。
- 删除 `.tmp/`、`app/__pycache__/`、`tests/__pycache__/` 等测试产物；确认 `git status` 不含测试截图、图片、日志或缓存。
- 若改过 `data/tts_cache/` 或 `data/prompts/`，确认它们要么是预期产物，要么被 `.gitignore` 忽略。

## 5. 常见验证故障排查

| 现象 | 原因与处理 |
| --- | --- |
| pytest 输出只有点、没有汇总行 | `pyproject.toml` 已有 `-q`，命令行再传 `-q` 变成 `-qq`；去掉额外 `-q` |
| Python 启动/写文件被拒 | 沙箱限制；用 `dangerouslyDisableSandbox: true`，并把 `TEMP/TMP` 指到 `.tmp/temp` |
| 测试报 `engine_unavailable` / 找不到工具 | 确认 `tools/tesseract/`、`tools/piper/` 与 `data/prompts/{start,finish}.wav` 存在；未设置 `TTS_*` 覆盖路径 |
| 开始按钮点了没声音 | `Runtime.evaluate` 未传 `userGesture:true`，或 `player.js` 未在点击回调内同步启动第一段音频 |
| 节奏断言偶尔差几十毫秒 | 轮询粒度与系统调度导致；用范围断言，不比较毫秒相等 |
| 截图发灰/半透明 | 过渡动画未结束；等待约 350 ms 重截 |
| 改词库后接口仍是旧数据 | 词库扫描结果有进程级缓存；重启服务 |
| CSS 改了不生效 | 浏览器缓存；E2E 用全新 `user-data-dir`，或 `Network.setCacheDisabled {cacheDisabled:true}` |

## 6. 真机人工验收与已知限制

自动化只能模拟手机视口和文件注入，以下项目必须在真实手机上人工验收：

- `start.bat --host 0.0.0.0` 启动后，同一 Wi-Fi 下手机访问 `http://<电脑IP>:<端口>/`；Windows 防火墙放行 Python。
- 点“拍照”应直接调起手机系统相机，拍完确认后回到页面自动上传；点“从相册选择”能打开相册选图。不同手机浏览器对 `capture` 的实现可能有差异，但都走系统文件选择器，不需要 HTTPS 或 `getUserMedia`。
- 默写全程声音清晰、提示音为英文、每词 3 遍且间隔约 3 秒；锁屏或切后台后应停止本轮而不是继续在后台播放。
- 用真实纸笔书写样本拍照批改：打印体/工整手写通常较好；潦草连笔、阴影、倾斜、强反光会降低 Tesseract 准确率，这是离线 OCR 的已知能力边界，不应通过引入云端 OCR 规避。
- 已知非目标：无数据库/历史记录（重启或刷新后会话丢失）、无登录与多用户、无 HTTPS、不兼容桌面浏览器相机、暂不支持词库导入或远程接口、不识别中文、不做拼写纠正。
