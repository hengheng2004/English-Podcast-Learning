# 回声跟读 · Podcast Study

> 本地单用户播客精听与影子跟读应用：上传音视频 → 本机转写带词级时间戳的字幕 → AI 生成锚定原文的 7 模块学习笔记 + 个人摘抄 → 滚动字幕播放器 + 跟读模式 → 划词添加到笔记 → 历史记录与收藏复习。

- 依据交接包 `podcast-study-handover/ARCHITECTURE.md` 实施（方案、接口、DDL、提示词与验收标准以该文档为准）。
- 形态：Mac 后台进程 + 浏览器访问 `http://127.0.0.1:8000`，只监听本机，无登录；数据全部在项目内 `data/`，模型全部在项目内 `models/hf-cache/`，整个文件夹可拷走。
- 技术栈：React 19 + TypeScript + Vite + Tailwind CSS v4（自定义 shadcn 风格组件）；Python 3.12 + FastAPI + Pydantic v2 + SQLite(WAL) + `uv` + 独立 Worker；ffmpeg；SSE；`mlx-qwen3-asr`。

![首页](docs/screenshots/home.jpg)
![详情页](docs/screenshots/episode.jpg)

---

## 1. 当前进度

| 里程碑 | 状态 | 说明 |
|---|---|---|
| **P1 核心闭环** | ✅ 完成 | 上传/处理管线（ffmpeg → Qwen3-ASR + ForcedAligner → 切句 → 7 模块笔记）、首页历史、详情页（滚动字幕 + 播放/seek/倍速/单句循环/A-B/自动暂停跟读 + 7 模块笔记 + 目录 + 锚点跳转）、SQLite 持久化、设置页（多 LLM Profile + 测试连接 + 转写后端 + 笔记偏好 + 存储） |
| **P2 体验完善** | ✅ 基本完成 | SSE 实时进度与断线重连、失败阶段重试、单模块重新生成（保留手动条目）、导出原稿 Markdown（`.md`）与 TXT（带时间戳 / 纯文本）、SRT / VTT / Markdown 笔记 / ZIP、标题搜索与排序、逐词高亮、快捷键、双语切换、单句/A-B 循环次数、收藏、长播客压缩策略、封面抽帧、**播放器选择模式**（划词生成/追加单词、词组、地道表达、长难句、摘抄）、**个人摘抄**（划词或手动新增/编辑/删除）、条目复制与删除 |
| **P3 学习闭环** | ◐ 部分 | 复习页已做「收藏汇总 + 按模块筛选 + 回到原句」；SRS 间隔重复、录音对比跟读、说话人分离、PWA 未做 |

**实测记录（本机 Apple M6 / 16 GB / macOS 27）**

- 后端测试：`125 passed`（含从参考实现迁入的 schema/cues/exporters/qwen3-helper 单测、缩写不误断句、选择模式/摘抄/手动条目保留测试）。
- 前端单测：`28 passed`（字幕二分查找、逐词 token 重建、划词解析、卡片/闪卡复制文本等）；`tsc --noEmit` 与 `vite build` 通过。
- 端到端（真实 ffmpeg + 真实 Qwen3-ASR-0.6B + ForcedAligner + Mock LLM）：22.5 秒示例 mp3 从上传到 7 个模块全部就绪约 **6 秒**；9 个跟读句、7 段，与参考实现一致。
- 浏览器冒烟（headless Chrome via CDP）：基础流程覆盖上传 → 自动处理 → 点击歌词跳转 → 播放/暂停 → 倍速 → 逐词高亮 → 单句循环 / A-B → 键盘快捷键 → 跟读模式自动暂停并推进下一句 → 笔记时间戳跳转/闪烁 → 语言切换 → 收藏 → 单模块重生成 → 复习页回到原句 → 设置页 → 删除 → 移动端布局；**选择模式流程**（`scripts/selection_smoke.py`）覆盖进入模式自动暂停、禁点击跳句、滚轮滚动、跨句拦截、单词/词组/地道表达/长难句（整句）/摘抄划词添加、手动摘抄增改删、整卡/摘抄复制、重新生成保留手动条目、删除条目、Esc/播放退出恢复原模式，全部通过且无 console error / JS 异常。
- **1.7B 冷启动实测**：22.5 秒示例音频可正确产出 9 个跟读句，但在 16 GB 机器上首次加载触发大量内存换页（swap 约 9 GB、总耗时约 289 秒、系统卡顿）。因此**本实现默认使用轻量 0.6B**（见下方「与架构书的差异」）；1.7B 保留为设置页可选项，建议 32 GB 以上内存或关闭其他大内存应用时使用。

---

## 2. 与架构书的差异（重要）

| 项 | 架构书 | 本实现 | 原因 |
|---|---|---|---|
| 默认转写后端 | `qwen3-1.7b` | **`qwen3-0.6b`**（默认，设置页实时可切换 `qwen3-1.7b` / `apple-en`） | 用户确认「能用轻量模型就用轻量模型」；16 GB 机器上 1.7B 加载峰值约 10 GB+ 且项目在外接盘，冷加载会拖垮系统。0.6B + ForcedAligner 离线权重已自带，质量与速度平衡好。 |
| `/api/system/models` 等 | 标为 P2 | 已实现 `GET /api/system/models`、`GET /api/system/storage` | 设置页展示模型下载状态与磁盘占用 |
| SSE 事件 | `phase/transcript_ready/note_ready/done/error` | 额外增加 `note_status`（`{module, status:"generating"}`） | 模块开始生成时即时更新 UI；`note_ready` 带 `status` 与 `error` 字段，失败也通过它通知 |
| `auto_generate_all=false` 语义 | 「是否自动生成全部模块」 | 关闭后转写只出字幕，7 个模块在详情页逐个点击「生成该模块」按需生成 | 给用户省 API 费用的实际开关；开启时自动生成全部已启用模块 |
| 单模块重新生成 | 期间状态 `generating` | 立即置 `generating`、保留旧内容直到成功覆盖；失败保留旧内容并在模块内提示 | 不丢已有笔记 |
| 源文件位置 | 新项目 | 本项目根目录（交接包作为 `podcast-study-handover/` 保留） | 工作目录即项目根目录 |

其余字段、提示词骨架、锚点校验算法、缓存键 `sha256(transcript_hash + module + prompt_version + model)`、SQLite 表、REST 路径、SSE 语义均按架构书实现。

---

## 3. 快速开始

### 3.1 环境

- Apple Silicon Mac（MLX 需要），macOS 26+ 可选 Apple Speech 后端
- [uv](https://docs.astral.sh/uv/)、Python 3.12（`uv sync` 自动处理）、Node ≥ 20 + pnpm、Chrome/Safari
- ffmpeg：`brew install ffmpeg`

### 3.2 安装依赖

```sh
uv sync
(cd web && pnpm install && pnpm build)
```

> 本仓库所在工作区已经完成上述安装、构建与模型下载，可直接跳到 3.4 启动。

### 3.3 模型权重（`models/hf-cache/`，约 8 GB，已 gitignore）

运行期只读本地缓存（`HF_HOME=<项目>/models/hf-cache`，默认 `HF_HUB_OFFLINE=1`）。

```sh
uv run python scripts/setup_models.py --check          # 校验已下载模型（含 sha256）
uv run python scripts/setup_models.py                  # 默认轻量：Qwen3-ASR-0.6B + ForcedAligner（约 3.5 GB）
uv run python scripts/setup_models.py --size 1.7b      # 可选：高精度 1.7B + ForcedAligner
```

- 下载源默认 `auto`：优先 ModelScope（国内快），失败自动回退 Hugging Face；可强制 `--source hf` 或 `--source modelscope`。脚本可重复执行、断点续传。
- 本机 1.7B 的两个分片已按 `models/README.md` 的 revision、文件大小与 sha256 核对一致。
- `Qwen/Qwen3-ASR-1.7B`、`Qwen/Qwen3-ASR-0.6B`、`Qwen/Qwen3-ForcedAligner-0.6B` 均为 Apache-2.0。

### 3.4 启动

**方式一：双击启动（推荐）**

在访达中双击项目根目录的 **`启动回声跟读.command`**：自动检查依赖、启动 API + Worker + 演示 Mock LLM，并在默认浏览器打开 `http://127.0.0.1:8000`。首次运行若缺依赖或前端产物会自动补齐；之后再次双击只负责打开页面。后台服务独立于终端窗口运行，关掉终端也不会停。需要停止时双击 **`停止回声跟读.command`**。运行日志在 `data/logs/`，PID 在 `data/run/`。

> 若系统提示无法打开（例如脚本是拷贝来的），右键该文件 →「打开」一次，或在终端执行 `chmod +x 启动回声跟读.command 停止回声跟读.command`。也可以把脚本拖到程序坞。

**方式二：命令行**

```sh
uv run python scripts/run.py            # API + Worker，同时托管 web/dist
# 打开 http://127.0.0.1:8000
```

- `--no-worker` 只起 API；`--no-reload` 关闭热重载。
- 开发模式（API 热重载 + Worker + Vite dev server `http://127.0.0.1:5173`，自动代理 `/api`）：`./scripts/dev.sh`
- 其他脚本：`./scripts/build.sh`（重建前端，`--with-native` 同时编译 Apple Speech helper）、`./scripts/build-native.sh`。

首次使用：
1. 首页上传一段音/视频（或直接体验 `data/` 里已准备好的示例剧集）。
2. 转写与跟读播放器不需要 LLM；**7 个笔记模块**需要在「设置 → LLM 笔记模型」添加一个 OpenAI 兼容 Profile（DeepSeek / 通义千问 / OpenRouter / OpenAI / 本地 Ollama 等）并测试连接。API Key 只存本机 SQLite，接口返回时脱敏。

### 3.5 不填 API Key 也能体验笔记：演示用 Mock LLM

```sh
uv run python scripts/mock_llm_server.py --port 18081
```

然后在设置页新建 Profile：Base URL `http://127.0.0.1:18081/v1`、模型名 `mock-demo`、API Key 任意非空。Mock LLM 会读取 `data/library/` 最新一期的 `cues.json`，用真实字幕拼出结构合法的 7 模块笔记（锚点校验、跳转、收藏等全部照常工作），**仅用于演示，不产生真实 AI 内容**。

> 当前工作区的 `data/` 里已有这样一组演示数据（示例剧集 + 指向本机 18081 的 `Mock Demo LLM` Profile）。配置真实 LLM 后，编辑该/新增 Profile 并「设为当前」即可，之后在详情页对任意模块点「重新生成」或重新上传新剧集。`data/` 已 gitignore，删除它即可从零开始。

---

## 4. 功能清单

**首页 `/`**
- 拖拽 / 选择上传（mp3 / m4a / wav / aac / flac / ogg / mp4 / mov / webm / mkv），填写可选标题，XHR 上传进度；大小与时长上限可在设置页调整并即时生效。
- 历史卡片：视频抽封面或确定性生成封面图、时长、状态徽标、处理阶段与进度条、就绪模块数、上次听到位置与进度、失败原因 + 重试、标题内联重命名、删除确认、搜索（防抖）、排序（最新/最早/标题/时长/最近更新）。

**详情页 `/episodes/:id`**
- 左侧播放器（Apple Music 风格深色舞台）：当前句居中放大、已播变暗、未播半透明、上下渐隐遮罩；`requestAnimationFrame` + 二分查找驱动，逐词高亮直接改 DOM class；手动滚轮/拖拽后暂停跟随并出现「回到当前播放」；点击任意句跳到句首并闪烁高亮。
- 控制：播放/暂停、上一句/下一句、±5s、倍速 `0.5/0.75/1/1.25/1.5/2×`（pitch 保持）、自绘进度条（缓冲/已播/跟读句刻度/A-B 标记/hover 时间/拖拽）、重播本句、**单句循环**、**A-B 循环**（默认当前句，播放中可「设 A / 设 B」）、循环次数 1 / 3 / ∞、**跟读模式**（每句播完自动暂停 N 秒或句长比例，每句可播 1/2/3 遍后自动进入下一句；空格可跳过停顿；界面实时倒计时）、**选择模式**。
- **选择模式**（桌面鼠标）：底部模式栏开关；进入时自动暂停、禁用点击跳句/拖拽（保留滚轮滚动），再次点击或按 `Esc` 退出，点击播放也会退出并继续播放。鼠标划选**同一句内**的文字后，操作条提供 `＋单词 / ＋词组 / ＋地道表达 / ＋长难句 / ＋摘抄`：前四个入口调用当前 LLM 生成单条笔记并追加到对应模块，其中「长难句」使用所在**完整句子**作为 `quote`，其余使用选中片段；跨句选择提示「请在同一句内选择」。生成失败保留选区可重试；成功后右侧对应模块自动定位并短暂高亮新卡片。
- 快捷键（输入框/弹窗聚焦时不触发）：`Space` 播放暂停、`←/→` ±5s、`↑/↓` 上/下一句、`R` 重播本句、`L` 单句循环、`S` 跟读模式、`[` / `]` 减速/加速一档；`Esc` 关闭弹窗/退出选择模式。
- 进度保存：`localStorage` 每秒写 + 服务端节流 PATCH（每 5 秒 / 暂停时 / 页面隐藏或离开时 `keepalive`）；再次进入自动定位到上次所在句附近；支持 `?cue=c012` 直接定位。
- 右侧笔记：粘性目录（7 个 AI 模块 + 第 8 项「个人摘抄」，数量/生成中/失败状态，scrollspy 高亮，平滑滚动）、`双语 | 仅中文 | 仅英文` 全局切换；`overview` 摘要/标签/难度估计（注明「AI 估计，仅供参考」）/章节跳转；`vocabulary / phrases / expressions / hard_sentences / culture / practice` 卡片按模块专门排版；每条都有原文引用、`▶ 0:07` 时间戳、循环此句、收藏星标、**复制整张卡片**、**删除**（行内二次确认，同时清掉收藏；删除不记录墓碑，也不影响重新生成逻辑）；手动添加的条目带「手动」标记；已校验锚点才显示跳转。
- **个人摘抄**（第 8 区块，独立于 7 个 AI 模块）：每条只展示**英文原文 + 中文翻译**；可由选择模式 `＋摘抄` 添加（选中片段 + LLM 生成中文翻译，带原文锚点/时间戳；翻译失败或无 Profile 时先保存原文、译文留空可稍后编辑），也可点「添加摘抄」手动填写（无时间戳）；支持编辑原文/译文、复制、删除；不参与自动生成、不计入 7 模块进度、不显示收藏星标。
- 手动条目与重新生成：模块「重新生成」时保留当前所有 `source=manual` 条目及其原 `id`（AI 新条目避开其 id 并跳过重复项），按时间顺序合并；已删除的条目不会复活，也不会被特殊处理。重新切句会同步重映射手动条目与摘抄的原文锚点。
- 处理过程：右侧步骤进度卡（音频提取 → 转写 → 对齐与切句 → 生成笔记 x/7）、各模块就绪后逐个出现、单模块失败只在模块内显示错误 + 重试；顶部「重新切句」可按当前切句方案只重分字幕与跟读句（不重新转写、不调用 LLM，笔记锚点自动重映射）；「重新生成笔记」下拉可指定任意模块重生成；「导出」下拉含 **原稿 Markdown（`.md`）**、**原稿 TXT（带时间戳 / 纯文本，按句整理）**、SRT / WebVTT / Markdown 学习笔记（含个人摘抄）、ZIP（音频 + 原稿 TXT/MD + 字幕 + 笔记 JSON（含 `excerpts`）+ 转写/跟读句）。
- 移动端：顶部「字幕 / 笔记」切换，笔记视图底部常驻迷你播放条。

**设置页 `/settings`**
- LLM Profile 列表：新增/编辑/删除/设为当前/测试连接；快速预设（DeepSeek、通义千问、OpenRouter、OpenAI、本地 Ollama）；字段 `name / base_url / api_key / model / temperature / json_mode(auto|json_schema|json_object|text) / timeout_s / max_output_tokens`；Profile 操作立即保存生效。
- 转写：`qwen3-0.6b`（推荐/默认）、`qwen3-1.7b`（标注内存占用）、`apple-en`（仅纯英文）；就绪状态、模型文件清单与大小、安装/校验命令一键复制；语言提示；切句方案（`sentence-v2` / `classic-v1`）与参数。
- 笔记偏好：自动生成开关、7 模块开关、每模块数量上限（默认 20 / 15 / 12 / 8 / 6 / 5）。
- 上传与存储：大小/时长上限、保留原始上传、保留 ASR 中间 WAV；`data/ library/ models/` 占用与磁盘剩余（`du` 统计）；隐私与版权提示。
- 未保存修改有底部悬浮保存条。

**复习页 `/review`**
- 收藏的词汇 / 短语 / 表达 / 长难句 / 文化点 / 口语练习 / 跟读句汇总，可按模块筛选，每张闪卡支持一键复制到剪贴板（正面 + 背面），点「回到原句」跳回对应剧集与句子。

---

## 5. 目录结构

```text
podcast-shadow/                   # 项目根（git 仓库）
├── server/
│   ├── app/{config,constants,db,settings_store,jobs,events,serializers,main}.py
│   ├── api/{episodes,media,settings,exports,system,favorites,excerpts}.py
│   ├── pipeline/{ingest,transcribe,postprocess,notes,resegment}.py
│   ├── transcription/{schema,cues,exporters,backends/{qwen3,apple,__init__}}.py
│   ├── llm/{provider,schemas,prompts,validate,generate,custom}.py
│   ├── media/ffmpeg.py
│   └── worker.py
├── web/                          # React 19 + TS + Vite + Tailwind v4
│   └── src/{pages,features/{player,notes,settings},components/ui,lib,hooks}
├── scripts/{setup_models.py,mock_llm_server.py,run.py,dev.sh,build.sh,build-native.sh,browser_smoke.py,selection_smoke.py,cdp_client.py}
├── native/apple_speech.swift     # 可选 Apple Speech helper（二进制 bin/ 已 gitignore）
├── tests/                        # pytest：125 个用例
├── models/hf-cache/              # 本地模型缓存（gitignore）
├── data/                         # app.sqlite3 + library/<episode-id>/（gitignore）
├── docs/screenshots/             # README 截图
└── podcast-study-handover/       # 交接包（架构书、参考实现、说明文档；模型缓存已忽略）
```

### 数据流与状态机

```
上传 POST /api/episodes → episodes(queued) + jobs(process)
Worker: extracting → transcribing → aligning → generating_notes → done
         │              │            │              │
         └──────────────┴────────────┴──────────────┴─► failed（记录 failed_phase / error）
```

- **API 进程**只做 CRUD、上传写盘、Range 音频、SSE、导出；**Worker 进程**单并发消费 `jobs`（`process` / `regenerate_note`），模型懒加载并常驻，启动时把 `running` 任务重排回 `queued`。
- 每个阶段可续跑：`audio.m4a` + `meta.json` 存在则跳提取；`transcript.json` + `cues.json` 存在则跳转写与对齐；模块 `ready` 且 `cache_key` 一致则跳过；只重试失败/过期模块；`practice` 总在其余模块之后并带上已生成的词汇/短语/表达列表。
- 事件表 `events` 推送 SSE：首帧 `snapshot`，随后 `id:` 递增的 `phase` / `transcript_ready` / `note_status` / `note_ready` / `error` / `done`；支持 `Last-Event-ID` 续传；终态且无活跃任务时服务端主动关闭流，前端在发起重试/重生成时重新连接。
- 长内容：`asr16k.wav` 超过 280 秒时用 ffmpeg `silencedetect` 在低能量停顿处切块（每块 ≤280 s，加回 `offset_ms` 合并）；转写文本超过约 6k 句字符或时长 >90 分钟时先分段生成「摘要 + 经校验的关键引用」形成压缩稿，再生成各模块（`condensed-<key>.json` 缓存复用）。
- 文件产物：`data/library/<id>/` 下 `audio.m4a`、`cover.jpg`（视频抽帧）、`transcript.json`（`shadow.transcript.v1`）、`cues.json`（`shadow.cues.v1`，稳定句编号 `c001…`）；默认不保留 `original.*` 与 `asr16k.wav`。

### 切句方案 v2（分支 `feat/cue-segmentation-v2` 默认）

`sentence-v2`（默认）把**完整句子作为一行跟读句**，只有超长句才在自然半句处拆分；旧的固定长度算法保留为 `classic-v1`，可在设置页随时切换并用「重新切句」对比。

- 分句：句末标点 `. ! ? … 。 ！ ？`（含收尾引号/括号）为硬边界；无标点时停顿 ≥ `sentence_pause_ms`（默认 1200 ms）作软边界。
- 超长判定：句子权重 > `max_sentence_units`（默认 30；英文词=1、汉字=0.5、标点=0）或时长 > `max_sentence_duration_ms`（默认 12000 ms）才拆。
- 拆分优先级：从句标点（`, ; : ， 、 ； ： — – -`）→ 并列/从属连词前（and / but / so / because / when / which / although …，以及中文连词）→ 停顿 ≥ `clause_pause_ms`（默认 300 ms）→ 无自然边界时按权重均衡硬拆。禁止在纯标点前起段，尽量保证每段 ≥ `min_piece_units`（默认 5）。
- 缩写保护（v1 / v2 共用）：`Dr. / Mr. / Mrs. / Ms. / Prof. / St. / Jr. / Sr.` 等头衔以及 `e.g. / i.e. / vs. / cf.` 等行内缩写的句点不当作句末（例如 `Dr. Smith went home.` 保持一行；也兼容 `Dr` 与 `.` 分成两个 token 的转写）；`U.S. / p.m. / Ph.D.` 等点号缩写在后词为小写/数字/全大写缩写时视为句中、在后词像新句首时仍断句（`It is nine p.m. She left.` 仍拆成两句）。旧剧集重新点一次「重新切句」即可应用该补丁，不需要重新转写。
- 实测这期 18:51 英文播客：385 句 → **279 行**（269 个整句 + 仅 10 个超长句拆成两段），句中截断的碎行只来自这 10 个自然拆点；`classic-v1` 原为 30% 的碎行。
- 已有剧集不自动重切：在详情页点 **「重新切句」**（`POST /api/episodes/{id}/resegment`）按当前设置重算 `cues.json`（秒级，不重新转写、不调用 LLM）。旧笔记锚点按 `quote` 逐字在新句中重定位、定位不到再按时间回退（此时隐藏跳转按钮并计入 `items_unverified`）；`overview` 章节按时间重映射；收藏与播放进度按毫秒时间对齐；`transcripts.transcript_hash` 更新为新字幕的哈希。
- 相关设置字段（`settings.transcription.cue`）：`version`、`max_sentence_units`、`max_sentence_duration_ms`、`min_piece_units`、`sentence_pause_ms`、`clause_pause_ms`；`classic-v1` 仍用 `max_units / max_duration_ms / pause_ms / clause_break_min_units`。
- **对齐重贴标点修复（同分支）**：`attach_display_text` 改为在归一化文本（小写字母数字 + 词边界）上匹配对齐 token：
  - 拼接 token 正确还原：`onif` → `on—if`、`20` → `2.0`、`TwentyOne` → `Twenty-One`、`twentysecond` → `twenty-second`；
  - 每个 token 只取自己原本的字符区间（不再从旧 cursor 把中间整段文字吞进一个 token），并用原文归一化重建校验；
  - `20` 这类数字不会误匹配到 `2028` 内部；对齐器漏掉的词按时间插值补成独立 token；对齐器多余 token（原文不存在）丢弃并记日志。
  - 效果：用 BBC 那期 279 秒原始 chunk 回放，826 个对齐 token → 826 个显示 token，最长 token 20 字符（修复前出现 951 字符巨型 token）；还原文本与 `result.text` 归一化完全一致，不再有重复行。
  - 已有剧集需要**重新转写**才会刷新已保存的 `transcript.json`（「重新切句」只重算切句，不重跑 ASR）。

### REST API

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/episodes` | multipart 上传（`file`，可选 `title`），入队并返回 `{id}` |
| GET | `/api/episodes?q=&sort=` | 历史列表（`newest/oldest/title/duration/updated`） |
| GET / PATCH / DELETE | `/api/episodes/{id}` | 详情 / 改标题与 `last_played_ms` / 删除记录+文件 |
| POST | `/api/episodes/{id}/retry` | 从失败或未完成阶段重试 |
| POST | `/api/episodes/{id}/resegment` | 按当前切句方案重分字幕/跟读句（不重新转写、不调用 LLM；笔记锚点、收藏按原文/时间重映射） |
| GET | `/api/episodes/{id}/events` | SSE 进度流（`Last-Event-ID`） |
| GET | `/api/episodes/{id}/transcript` | transcript 元数据 + cues（含词级时间戳） |
| GET | `/api/episodes/{id}/notes` | 7 个模块的状态、内容、模型、错误 |
| POST | `/api/episodes/{id}/notes/{module}/regenerate` | 单模块重新生成（保留 `source=manual` 手动条目及其 id） |
| POST | `/api/episodes/{id}/notes/{module}/items` | 选择模式：从 `{cue_id, quote}` 生成单条笔记并追加（支持 `vocabulary/phrases/expressions/hard_sentences`；校验 quote 逐字来自该 cue；去重；同步调用 LLM） |
| DELETE | `/api/episodes/{id}/notes/{module}/items/{item_id}` | 删除单个笔记条目并清除其收藏（不记录墓碑，不影响重新生成） |
| GET / POST | `/api/episodes/{id}/excerpts` | 个人摘抄列表 / 新增（可带 `cue_id` 锚点并自动翻译；也可手动填原文+译文） |
| PATCH / DELETE | `/api/episodes/{id}/excerpts/{excerpt_id}` | 编辑摘抄原文/译文 / 删除摘抄 |
| GET | `/api/episodes/{id}/audio` / `cover` | 支持 `Range`/`206` 的音频 / 封面 |
| GET | `/api/episodes/{id}/export/{srt,vtt,md,zip,txt,plain,transcript-md}` | 导出：SRT / WebVTT / Markdown 学习笔记（`md`，含个人摘抄）/ ZIP（含 `transcript.txt`、`transcript.md` 原稿、`notes.json` 的 `excerpts`）/ **原稿 TXT**（`txt` 带 `[mm:ss]` 时间戳、`plain` 纯文本）/ **原稿 Markdown**（`transcript-md`：`# 标题` + 元信息引用 + 每句一条带时间戳的列表项）；原稿均把被切碎的跟读句按标点合并回完整句子 |
| GET / PUT | `/api/settings` | 设置（API Key 脱敏；PUT 时脱敏占位/留空表示保留原 Key） |
| POST | `/api/settings/llm/test` | 用草稿或已存 Profile 做最小连通性测试 |
| GET | `/api/system/models` / `storage` | 模型就绪状态、后端可用性、存储占用 |
| GET / POST / DELETE | `/api/favorites`、`/api/episodes/{id}/favorites…` | 收藏列表 / 新增更新 / 删除 |

错误统一 `{"detail": "..."}`。

### LLM 调用链

1. `provider.py`：仅 `POST {base_url}/chat/completions`；`auto` 模式按 `json_schema → json_object → text` 降级，并按 `base_url+model` 缓存探测结果；网络错误 / 408 / 429 / 5xx 指数退避重试 2 次并尊重 `Retry-After`；401/404 等不重试并给出可读提示。
2. `schemas.py` / `prompts.py`：严格 JSON Schema（`additionalProperties:false`）+ 每模块中文任务说明 + 带 `[c001 00:00:01.200–00:00:02.400]` 的转写稿；prompt 版本 `v1`。
3. JSON 解析失败（`generate.py`）：提取代码块 / 首个 `{` 到末尾 → 仍失败则把解析错误回喂模型重试一次。
4. `validate.py`：Pydantic 结构校验 → 规范化文本（NFKC、小写、折叠空白、弯引号/破折号归一）后检查 `quote` 是否为 `cue` 子串；否则在相邻 ±2 cue 中找唯一匹配并改写锚点；无效条目丢弃并记录日志；单模块无效比例 >30% 触发一次「修正这些条目」的重试（`prompts.build_repair_messages`），合并两轮有效条目，按首次出现顺序去重、截断、重新编号 `vocab_001… / phrase_001… / expr_001… / hard_001… / culture_001… / practice_001…`。`overview.sections` 校验 cue 存在、颠倒自动交换、无效删除、最多 8 段。

---

## 6. 测试与验证

```sh
# 后端（125 passed）
uv run pytest -q

# 前端单测 + 类型检查 + 构建（28 passed）
(cd web && pnpm test && pnpm build)

# 浏览器端到端冒烟（需要 API+worker 运行、mock LLM 运行、Chrome 已安装）
uv run python scripts/mock_llm_server.py --port 18081 &
uv run python scripts/run.py --no-reload &
uv run python scripts/browser_smoke.py --shots /tmp/podcast-study-shots

# 选择模式/摘抄/删除/复制/重生成保留 专项冒烟（建议用隔离的 PODCAST_STUDY_DATA_DIR + 独立端口）
uv run python scripts/selection_smoke.py --base http://127.0.0.1:8010 --episode ep_845b7364cfb9
```

后端测试重点覆盖：锚点校验（原句、归一化、相邻迁移、多匹配、缺失、去重、截断、排序编号、practice 仅 cue、overview 章节交换/丢弃）、Provider（降级与缓存、显式模式不降级、429/5xx 重试与 Retry-After、401 不重试、JSON 修复轮、测试连接）、模块生成（无效比例触发修复、合并、截断、overview 修复、practice 上下文、text 模式、长播客分段压缩）、API（上传校验与限额、搜索排序、PATCH、重试、Range 206/416、封面、配置脱敏与保留 Key、测试连接用已存 Key、模块重生成冲突、四种导出、SSE 快照/Last-Event-ID、收藏、系统状态、**选择模式单条生成与锚点/去重、条目删除与收藏清理、重生成保留手动条目、个人摘抄增删改与导出、重新切句重映射摘抄**）以及完整管线（mock ASR + mock LLM：ready/partial、无 Profile、失败重试续跑、单模块失败隔离、单模块重生成、手动按需生成模式）。

---

## 7. 跟读播放器规则速查

- **单句循环**：开启后对当前播放句循环；剩余次数 = 预设（`1 次` = 该句共播 2 遍；`3 次` = 共 4 遍；`∞` 无限），用完自动关闭并继续播放。手动跳转会把次数重置为预设。
- **A-B 循环**：开启时 A/B 默认为当前句起止；循环中可用「设 A」「设 B」用当前播放位置重设；次数逻辑同单句循环；手动跳到区间外自动退出循环。
- **跟读模式**：每句播完立即暂停，等待 N 秒（固定 1–10 s，默认 3 s；或句长 × 0.6/0.8/1.0/1.2 倍，至少 0.8 s、最多 12 s），期间可直接点「播放/暂停」或按空格跳过等待。每句可设 1/2/3 遍：未播满则从本句开头重播，播满后进入下一句；末句播完等待后停止。跟读模式与单句循环 / A-B 互斥；手动点歌词、点笔记时间戳或跳转会把当前句的播放计数归零。
- **逐词高亮（Aa）**：默认关闭（句级高亮）；开启后当前句未唱到的词变淡、已唱过的词变暖金色；前端重建词 token 时会校验与 `cue.text` 一致，不一致自动回退整句文本。
- **选择模式**：仅桌面鼠标；进入时暂停播放并禁用歌词点击跳句/拖拽，歌词变为可选中文本，滚轮仍可滚动；同一句内划选后操作条提供 5 个入口；跨句选择提示「请在同一句内选择」；`Esc` 或再次点击模式按钮/点击播放退出。
- **个人摘抄**：独立 `excerpts` 表，不混入 7 个 AI 模块的 `note_modules`；划词摘抄带 `cue_id/start_ms/end_ms` 锚点（`resegment` 同步重映射），手动摘抄无时间戳；导出 Markdown/ZIP 时包含全部摘抄。
- **进度恢复**：取 `localStorage` 与服务端 `last_played_ms` 较大值；距结尾 1.5 s 内视为已听完不恢复；恢复到包含该毫秒的句子开头。
- **播放容错**：音频加载/解码出错或播放时钟卡住超过 4 秒时，播放器会自动重载同一音频并从当前位置续播（最多连续自动恢复 2 次）；仍失败时在控制条上方显示原因与「重新加载音频」按钮，不再静默失败。损坏/不支持的音频会直接提示格式或解码错误。

---

## 8. 已知限制与后续

- **转写准确度**：只在合成英文样例与少量本地片段上验证，真实播客（口音、音乐、笑声）与中英混说尚未系统评测；切句默认 `sentence-v2`（可在设置页切回 `classic-v1` 并调参）。
- **1.7B 内存**：见第 1、2 节；如需最高精度建议 32 GB 以上内存，或先关闭其他大内存应用。
- **Apple Speech**：只适用于纯英文，且需要 macOS 26+ 与 Xcode 命令行工具；`bin/shadow-apple-speech` 已在本机拷贝好，换机后运行 `./scripts/build-native.sh`。
- **未实现（P3）**：SRS 间隔重复调度、录音对比跟读、说话人分离、实时字幕、PWA 离线；`review_items` 表已预留。LLM 不参与发音点评（仅基于时间戳的语速/停顿提示可按需后续加）。
- **Mock LLM** 只为演示与测试，内容由模板拼出，不具备真实模型的理解与生成质量。
- 应用无鉴权，请保持仅监听 `127.0.0.1`；API Key 明文存于本机 `data/app.sqlite3`，请勿把 `data/` 分享给他人。
- 上传通过 Starlette multipart 解析后落盘（大文件会先进入系统临时目录再拷贝到 `data/library/<id>/original.*`），超大文件需要预留约 2 倍磁盘空间。

---

## 9. 隐私与版权

- 默认只在本机处理音视频；只有转写文本（及提示词）会发送给你在设置页配置的 LLM 服务商，音频/视频不会上传。
- 不做任何站外抓取/下载功能；请只处理你本人上传或已获授权使用的内容。
- 模型许可：Qwen3-ASR-0.6B / 1.7B、Qwen3-ForcedAligner-0.6B 均为 Apache-2.0（© Qwen / Alibaba），运行时通过 [`mlx-qwen3-asr`](https://pypi.org/project/mlx-qwen3-asr/)（MIT）在 Apple Silicon 上本地推理；模型卡与许可随权重保留在 `models/hf-cache/`。

---

## 10. 参考

- 架构书与交接说明：`podcast-study-handover/ARCHITECTURE.md`、`podcast-study-handover/README.md`、`podcast-study-handover/models/README.md`
- 参考转写原型：`podcast-study-handover/reference/podcast-shadow/`（`server/transcription/` 由其 `schema / cues / exporters / backends` 迁入并扩展）
- 截图：`docs/screenshots/`
