# Podcast Study 架构书

> 本地单用户播客学习应用：上传音频/视频 → 带词级时间戳的转写 → AI 生成锚定原文的 7 模块学习笔记 → 滚动字幕 + 跟读播放器 → 历史记录持久化复习。
>
> - 版本：v1.0（交接版，方案已定稿，P1 尚未开工）
> - 配套参考实现：`reference/podcast-shadow/`
> - 配套模型包：`models/`（离线可用的 0.6B + 对齐器；1.7B 的下载方式见 `models/README.md`）
> - 面向：接手实施的新对话 / 开发者

---

## 0. 一句话定位

这是一个**本地单用户 Web 应用**（Mac 后台进程 + 浏览器访问 `127.0.0.1`）：用户上传一期英文或中英混说的播客音视频，本机开源语音模型产出带词级毫秒时间戳的文稿；再调用用户自己配置的 OpenAI 兼容 LLM，生成带原文锚点的 7 个学习笔记模块；在详情页左侧用 Apple Music 风格的滚动字幕播放和影子跟读，右侧按目录浏览笔记，点任意时间戳跳回原句；历史记录与进度全部保存在本机，随时回来复习。

---

## 1. 已锁定决策

以下为与用户确认过的决策，实施时直接采用：

| 项 | 决策 |
|---|---|
| 形态 | 本地单用户 Web 应用（只监听 `127.0.0.1`，无登录/多用户），浏览器访问；以后可再包成 Tauri 桌面应用，MVP 不做 |
| 默认转写 | **Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B**（MLX，Apache-2.0，词/字级时间戳） |
| 可选转写 | Qwen3-ASR-0.6B（更快更省内存）、Apple Speech（仅纯英文快速模式，系统能力、零下载） |
| 模型存放 | 全部放**新项目内** `models/`（用 `HF_HOME` 指向），脚本一键下载，可完全离线，整个项目文件夹可拷走 |
| LLM | **只做 OpenAI 兼容协议** `/chat/completions`；设置页可维护多个 Profile 并随时切换，不绑定任何厂商 |
| 笔记模块 | 7 个：`overview` 内容概览、`vocabulary` 核心词汇、`phrases` 短语/词组、`expressions` 地道表达、`hard_sentences` 长难句、`culture` 文化背景、`practice` 口语迁移练习 |
| 界面语言 | 中文界面；笔记默认中英双语展示，可切“仅中文 / 仅英文” |
| 存储 | 项目内 `data/app.sqlite3` + `data/library/<episode-id>/` 文件；备份 = 复制 `data/` |
| 处理方式 | 上传后后台异步处理，可离开页面；SSE 推送进度；失败可重试，已完成阶段跳过 |
| 用户任务 | 影子跟读（shadowing）学习：滚动字幕 + 点击跳转 + 进度条拖动 + 倍速 + 单句循环/重播 + 自动暂停跟读模式 |

---

## 2. 产品范围

### 2.1 MVP 必须包含

- 上传音视频（拖拽 / 选择），显示进度与失败重试
- 转写：带词级时间戳的文稿 + 句子级 cue（跟读基本单元）
- 7 个笔记模块，带原文锚点，可跳转
- 播放器：滚动字幕、点击歌词跳转、进度条、倍速、单句循环/重播、自动暂停跟读模式
- 首页历史记录：封面、标题、时长、状态、进度、上次播放位置、搜索、删除
- 设置：OpenAI 兼容 LLM Profile 管理 + 测试连接；转写后端/模型选择
- 数据持久化：刷新/重启后历史、进度、笔记都在

### 2.2 明确不在 MVP（后续阶段）

- 多用户/账号/云端部署、分享链接
- 内置播客/视频网站抓取（只处理用户本地上传且有权使用的内容）
- 手机 App（先做响应式 Web）
- 说话人分离（diarization）— P3
- 间隔重复（SRS）复习系统 — P3 先做收藏 + 简单复习页
- 录音对比跟读、实时字幕 — P3
- 让 LLM 做“语音/发音点评”（LLM 听不到音频，容易编造；语音提示只从时间戳派生）

---

## 3. 用户流程

1. **首次使用**：打开首页 → 设置页 → 填 LLM 的 Base URL / API Key / 模型名 → 测试连接。模型脚本预先把权重下载到项目内 `models/`（或设置页按提示运行）。
2. **上传处理**：首页拖入视频/音频 → 创建记录并立即进入详情页 → 左侧先出现播放器（音频预处理完成后即可播放），右侧展示步骤进度：`音频提取 → 转写 → 对齐 → 生成笔记`；各笔记模块就绪后逐个出现。
3. **学习**：左侧看滚动字幕听/跟读，点击任意句跳转；右侧按粘性目录浏览笔记；点笔记里的时间跳回原句；离开时自动保存播放位置。
4. **复习**：首页看到历史记录（封面、时长、状态、上次播放进度、生成时间）→ 点进详情页回到上次位置。
5. **重生成**：对某个笔记模块不满意可单模块“重新生成”，不影响其他模块与播放。

---

## 4. 页面与交互设计

### 4.1 首页 `/`

- 顶部：标题、上传按钮、设置入口。
- 上传区：大拖拽区 + 点击选择；接受 `mp3 / m4a / wav / aac / flac / ogg / mp4 / mov / webm / mkv`；显示大小/时长限制提示。
- 历史卡片列表：封面（视频抽帧或默认图）、标题（可编辑）、时长、上传时间、状态徽标、处理进度、上次播放到 `mm:ss`、操作（删除）。
- 状态：
  - 处理中：显示当前阶段 + 百分比，点击进入详情
  - 失败：显示原因 + 重试按钮
  - 完成：显示各笔记模块完成情况
- 支持搜索（标题）、按时间排序；P2 加状态筛选。

### 4.2 上传与处理中状态

- 拖拽/选择文件后可选填标题，提交即 `POST /api/episodes`，返回 `id` 后前端跳 `/episodes/:id`。
- 处理中示例进度文案：

```
episode 处理中
✓ 音频提取
✓ 转写（Qwen3-ASR-1.7B）
● 对齐（ForcedAligner）  或  ● 生成笔记（3/7）
```

- SSE 断线自动重连；刷新页面后从 `GET /api/episodes/{id}` 恢复当前状态；离开页面任务继续。

### 4.3 详情页 `/episodes/:id`

桌面两栏（左 ≈ 55–60%，右 ≈ 40–45%），左侧粘性全高、右侧独立滚动：

```
┌─────────────────────────────────────────────────────────────┐
│ ← 返回   [标题]  ⏱ 32:10   [重新生成笔记▾] [导出▾] [删除]      │
├──────────────────────────────┬──────────────────────────────┤
│                              │ 目录（粘性）                  │
│    Apple Music 风格滚动歌词    │  · 内容概览    5              │
│    · 当前句居中高亮放大        │  · 核心词汇    18             │
│    · 已播句变暗、未播句半透明   │  · 短语词组    12             │
│    · 点击任意句 seek 到句首    │  · 地道表达    10             │
│    · 词级高亮（P2 可选开关）   │  · 长难句      6              │
│                              │  · 文化背景    4              │
│  ──────────────────────────  │  · 口语练习    4              │
│  ▶  ⏮  ⏭  1.0×  ↻  🔁  ⭐   │                              │
│  ▬▬▬▬▬▬▬●────────── 12:34/32:10│  内容概览                     │
│  [跟读模式] [单句循环] [A-B]   │  中英摘要、章节（点击跳转）     │
│                              │  ...                         │
└──────────────────────────────┴──────────────────────────────┘
```

**左侧播放器**（细节见 §5）

- 滚动字幕区：当前句居中、已播变暗、未播半透明；点击任意句 seek；手动滚动时暂停自动跟随并显示“回到当前播放”。
- 控制条：播放/暂停、上一句/下一句、±5 秒、倍速 `0.5/0.75/1/1.25/1.5/2×`、进度条（含缓冲、cue 刻度、hover 时间预览）。
- 跟读相关：单句重播、单句循环、A-B 循环（默认当前句）、跟读模式（播完当前句自动暂停 N 秒，可选重复 k 次后进入下一句）。

**右侧笔记**

- 顶部粘性小目录（TOC）：各模块名 + 条目数；点击平滑滚动到模块；滚动时用 `IntersectionObserver`/scrollspy 高亮当前模块。
- 全局开关：`双语 | 仅中文 | 仅英文`；P2 加“仅看重点/收藏”。
- 模块可折叠；默认展开 `overview`。
- 每个条目：原文引用（英文）+ 中文讲解/释义 + 标签（IELTS/TOEFL 等）+ `▶ 0:07` 跳转按钮（点击后左侧 seek 并高亮该句，可加“循环此句”小图标）+ 收藏星标（P2）。
- 处理中：右侧显示步骤进度；转写完成即出字幕；笔记模块按模块逐个出现；单个模块失败只在该模块显示“重试”，不影响其他模块与播放。

**移动端**：顶部切换“字幕 / 笔记”，底部常驻迷你播放条。

### 4.4 设置页 `/settings`

- **LLM Profile**：列表 + 新增/编辑/删除；字段 `name / base_url / api_key / model / temperature / json_mode`；`测试连接` 按钮；选择当前启用的 Profile（例如 `deepseek`、`qwen`、`openrouter`）。API Key 只存本地服务端，接口返回时脱敏。
- **转写**：默认 `qwen3-1.7b`，可选 `qwen3-0.6b`、`apple-en`（仅纯英文）；显示各模型是否已下载、占用空间；`下载/校验` 按钮（调用 `scripts/setup_models.py` 或提示终端命令）。
- **笔记偏好**：模块开关、每模块数量上限（默认 20/15/12/8/6/5）、是否自动生成全部模块。
- **存储**：数据目录占用；是否保留原始文件/原视频；清理中间 WAV。

### 4.5 复习页 `/review`（P3）

收藏的词汇/短语/表达卡片，可按集筛选或简单间隔复习（SRS）。MVP 只保留收藏字段与按钮。

---

## 5. 播放器 / 滚动字幕 / 跟读

**数据**：`cues`（句级：`id/start_ms/end_ms/text/words[]`）与词时间戳都在 `transcript.json`。

**渲染**

- 纵向歌词列表，当前句居中。用 `requestAnimationFrame` 读取 `<audio>.currentTime`，二分查找当前 cue/词；不要用 `timeupdate`（约 4 Hz，会卡顿）。
- 当前句高亮放大，切换用 `translateY` + CSS transition（约 300–450 ms cubic-bezier）；列表首尾补空白行保证首尾句也能居中。
- 词级高亮只更新当前词节点（通过 ref/class 操作 DOM），避免整棵 React 树每帧重渲染。
- 点击任意句 → seek 到该句开头并高亮；手动滚动时暂停自动跟随，出现“回到当前播放”按钮（Apple Music 同款行为）。

**播放控制**

- 播放/暂停、上一句/下一句、±5 秒；
- 进度条：已播放/缓冲/总长、cue 刻度、hover 预览时间；
- 倍速：`0.5× / 0.75× / 1× / 1.25× / 1.5× / 2×`，设置 `audio.preservesPitch = true`（带 `webkitPreservesPitch` 兜底）；
- 单句循环 / A-B 循环；循环次数（1 / 3 / ∞）；
- **跟读模式**：播放当前句 → 自动暂停 N 秒（可设固定秒数或按句长比例）→ 可选自动重复 k 次 → 自动进入下一句。这是影子跟读的核心交互。

**快捷键**（输入框聚焦时不触发）

| 键 | 动作 |
|---|---|
| Space | 播放/暂停 |
| ← / → | 快退/快进 5 秒 |
| ↑ / ↓ | 上一句/下一句 |
| R | 重播当前句 |
| L | 单句循环开关 |
| `[` / `]` | 减速/加速一档 |

**进度保存**

- 前端即时写 `localStorage`（防抖），并节流回写 `PATCH /api/episodes/{id}` 的 `last_played_ms`（每 5–10 秒、暂停时、`pagehide`/`visibilitychange` 时）。
- 再次进入详情页自动定位到上次位置（或从当前句附近开始）。

**与笔记联动**

- 每个笔记条目带校验过的 `cue_id`（天然带 `start_ms/end_ms`），点击时间 / “▶” → seek 到该句并短暂高亮；带小循环按钮。
- 可选反向联动：点击歌词行时右侧滚动到含该 `cue_id` 的笔记条目（P2）。

**语音/跟读提示（P2，不交给 LLM）**

- 从时间戳直接派生：每句语速（words per minute）、停顿位置与时长、长词占比；例如“本句语速约 150 wpm，可在逗号处换气”。
- 不生成具体音素/发音对错判断（无音频分析时容易编造）。

---

## 6. 笔记模块规格（共 7 个）

### 6.1 通用条目与锚点规范

- LLM 看到的转写稿是带 cue 编号的文本：

```text
[c001 00:00:00.000–00:00:02.340] Welcome back to the Daily English Podcast.
[c002 00:00:02.520–00:00:06.660] Today we're talking about how to practice shadowing with real conversations.
```

- 每个条目必须带：
  - `cue_id`：如 `c012`
  - `quote`：从该 cue 文本中**逐字复制**的连续片段（不改大小写、拼写、标点）
- 后端校验通过后写入 `start_ms`、`end_ms`、`anchor_verified: true`；未校验的条目不显示跳转按钮。
- 每个条目有稳定 `id`（如 `vocab_001`），用于前端 key 与收藏。

### 6.2 模块清单与默认数量上限

| # | `key` | 内容 | 默认上限 | 设置键 |
|---|---|---|---|---|
| 1 | `overview` | 内容概览：中英双语摘要、主题标签、难度估计、章节分段 | 1 份 + 3–8 章节 | — |
| 2 | `vocabulary` | 核心词汇：雅思/托福及以上级别词汇，排除过于基础的词 | 20 | `max_vocabulary` |
| 3 | `phrases` | 短语/词组：高频/日常短语、固定搭配、动词短语（phrasal verbs） | 15 | `max_phrases` |
| 4 | `expressions` | 地道表达：有意思/高效/地道的句型与口语表达 | 12 | `max_expressions` |
| 5 | `hard_sentences` | 长难句：复杂句拆解、翻译、可复用句型 | 8 | `max_hard_sentences` |
| 6 | `culture` | 文化背景：文中出现的人物、事件、节日、习俗、典故、地名/品牌、社会语境 | 6 | `max_culture` |
| 7 | `practice` | 口语迁移练习：雅思口语 Part 1/2/3 或复述任务，配参考回答 | 5 | `max_practice` |

列表模块的 LLM 输出与库内 `content` 形状为 `{"items": [...]}`；`overview` 为单个对象。

### 6.3 各模块字段

**`overview`（content 对象）**

```json
{
  "summary_zh": "本期节目讨论……",
  "summary_en": "In this episode, ...",
  "tags": ["English learning", "shadowing"],
  "difficulty": {
    "cefr": "B2",
    "ielts_band": "6.5-7.0",
    "toefl": "80-95",
    "rationale_zh": "语速中等，句式以……为主"
  },
  "sections": [
    {"title_zh": "开场与主题", "title_en": "Welcome & topic", "cue_id_start": "c001", "cue_id_end": "c012"}
  ]
}
```

`difficulty` 是定性估计，注“AI 估计，仅供参考”。`sections` 3–8 个，`cue_id_start/end` 必须存在且 `start` 不晚于 `end`，用于点击跳到章节起点。

**`vocabulary` item**

```json
{
  "id": "vocab_001",
  "word": "fluency",
  "phonetic": "/ˈfluːənsi/",
  "pos": "n.",
  "meaning_zh": "流利；流畅",
  "meaning_en": "the ability to speak or write a language easily and well",
  "quote": "I used to think that fluency was about speed...",
  "cue_id": "c006",
  "usage_note": "常见搭配：oral fluency / fluency in English",
  "exam_tag": "IELTS/TOEFL 高频"
}
```

**`phrases` item**

```json
{
  "id": "phrase_001",
  "phrase": "get the hang of",
  "meaning_zh": "掌握……的窍门；熟练起来",
  "meaning_en": "to learn how to do something well",
  "quote": "...",
  "cue_id": "c009",
  "usage_note": "口语常用；后接名词或动名词"
}
```

**`expressions` item**

```json
{
  "id": "expr_001",
  "expression": "That's exactly my point.",
  "literal": "这正是我的观点",
  "meaning_zh": "用来强烈赞同对方的观点",
  "meaning_en": "used to strongly agree that something is exactly right",
  "why_natural": "简短有力，口语中常放在对方发言后直接接话",
  "register": "neutral / spoken",
  "reuse_tip": "先复述对方观点，再说 That's exactly my point.",
  "quote": "...",
  "cue_id": "c013"
}
```

**`hard_sentences` item**

```json
{
  "id": "hard_001",
  "quote": "Not until I started shadowing did I realize how much I had been missing.",
  "cue_id": "c015",
  "translation_zh": "直到开始影子跟读，我才意识到自己以前漏掉了多少。",
  "structure": {
    "main_clause": "did I realize (倒装主句)",
    "clauses": ["Not until I started shadowing (时间状语从句，置于句首触发倒装)"],
    "modifiers": []
  },
  "breakdown_zh": "Not until + 从句 放句首时主句要部分倒装；did + 主语 + 动词原形。",
  "pattern_to_reuse": "Not until ... did + 主语 + 动词原形 ..."
}
```

`phrase/phrase` 之外的 `word/phrase/expression/quote` 必须逐字来自转写稿。`quote` 就是被拆解的整句（或关键片段）。

**`culture` item**

```json
{
  "id": "culture_001",
  "title": "Thanksgiving 感恩节",
  "quote": "...",
  "cue_id": "c020",
  "grounding": "in_transcript",
  "background_zh": "美国节日，每年 11 月第四个星期四……",
  "background_en": "...",
  "why_it_matters_zh": "理解主持人提到的家庭聚会议题需要这个背景。",
  "related_terms": ["turkey", "Black Friday"]
}
```

- `grounding` 取 `"in_transcript"`（文化点是转写稿中实际提到的）或 `"external_knowledge"`（讲解中用到的外部常识）。
- 只讲有依据的文化点，不做无法核实的断言；没有合适内容返回空数组（宁缺毋滥）。

**`practice` item**

```json
{
  "id": "practice_001",
  "kind": "ielts_part3",
  "cue_id": "c025",
  "question_en": "Why do some people find it hard to speak a language confidently?",
  "question_zh": "为什么有些人觉得自信地说一门外语很难？",
  "target_expressions": ["get the hang of", "That's exactly my point."],
  "sample_answer_en": "A lot of learners ... (60-120 words)",
  "tips_zh": "先正面回答，再用 because ... 展开，最后用一个个人例子收尾。"
}
```

- `kind` 取 `ielts_part1 | ielts_part2 | ielts_part3 | retell`。
- `cue_id` 指向题目所依托的话题原句（若无明确原句，可用相关内容里最接近的 cue）。
- `sample_answer_en` 60–120 词，尽量复用本期 `vocabulary / phrases / expressions` 中已生成的表达。
- `practice` 模块在其余模块之后生成（至少等 `vocabulary/phrases/expressions` 完成），把可用表达列表带进提示词。

### 6.4 生成规则

- 所有条目以原文为证据，宁缺毋滥；数量是上限不是指标。
- 去重：同一单词/短语/表达只保留一次。
- `vocabulary` 排除 a/the/of 等基础词与过于简单的中小学词；优先雅思/托福及以上级别、学术或高频口语词。
- `phrases` 优先高频日常短语、固定搭配、动词短语。
- `expressions` 优先“有意思、高效、地道”的口语句型/表达，而不是普通词汇的重复。
- `hard_sentences` 选结构复杂（倒装、从句嵌套、插入语、长修饰等）或对写作迁移有价值的句子。
- `culture` 必须区分 `in_transcript` / `external_knowledge`。
- 不向 LLM 要“发音点评”。

### 6.5 锚点校验算法（后端，必须实现）

1. 建立 `cues_by_id` 映射。
2. 对每个条目：
   - 取 `cue_id` 对应 cue；规范化（NFKC、小写、折叠空白、去掉首尾空白）后，检查规范化 `quote` 是否为规范化 cue 文本的子串。
   - 若是：记录该 cue 的 `start_ms/end_ms`，`anchor_verified=true`。
   - 若否：在相邻 cue（索引 ±2）中找唯一匹配；找到则改写 `cue_id/quote` 并绑定该 cue 的时间；找不到则视为无效条目。
3. 无效条目默认**丢弃并记录日志**；若单模块无效比例 > 30%，把无效条目与失败原因回喂模型做一次修复重试（不重复计费过多；仍失败则保留已验证部分）。
4. `overview.sections`：校验 `cue_id_start`、`cue_id_end` 存在；若顺序颠倒则交换；无效章节删除。
5. 截断超过上限的条目；按首次出现顺序保留 `id` 编号。
6. 校验前后做 Pydantic 结构验证；LLM 返回 JSON 缺失必要字段的条目丢弃。

---

## 7. AI 笔记生成机制

### 7.1 Provider 抽象与 Profile

- 仅实现 OpenAI 兼容：`POST {base_url}/chat/completions`，`Authorization: Bearer <api_key>`，`model` 来自 Profile；兼容 DeepSeek、Qwen（DashScope 兼容模式）、OpenRouter、OpenAI、Gemini 兼容层、本地 Ollama/vLLM 等。
- Profile 字段：

```json
{
  "id": "prof_xxx",
  "name": "DeepSeek",
  "base_url": "https://api.deepseek.com/v1",
  "api_key": "sk-...",
  "model": "deepseek-chat",
  "temperature": 0.3,
  "json_mode": "auto",
  "timeout_s": 120,
  "max_output_tokens": 8192
}
```

- `json_mode`: `auto | json_schema | json_object | text`。`auto` 策略：先尝试 `response_format: {"type":"json_schema", ...}`；若返回 400/422 不支持，则降级 `{"type":"json_object"}`；再不行降级纯文本提示。可将探测结果按 `base_url+model` 缓存。
- `api_key` 只存本地 SQLite（或 `.env`），接口返回时脱敏（如 `sk-...abcd`）；`POST /api/settings/llm/test` 用提交的草稿 Profile 发一次最小请求验证 URL/Key/模型名。
- Profile 列表与当前激活 Profile 作为一个 setting 存储；切换后立即生效（worker 每次任务读取最新配置）。

### 7.2 请求、JSON 修复与重试

- 每个模块一次独立 chat completion 请求；消息包含 system + 带 cue 编号的转写稿 + 模块任务说明 + 输出 JSON Schema。
- 输出解析：直接 `json.loads` → 失败则尝试提取 ```json 代码块或首个 `{`/`[` 到末尾 → 仍失败则把解析错误回喂模型重试一次。
- 网络/超时/429/5xx：指数退避重试 1–2 次（尊重 `Retry-After`，如 1s、4s）。
- 并发：不同模块可并行 2–3 个请求（避免限流）；`practice` 在其余模块之后。
- 所有 LLM 调用只发送转写文本与提示词，**不发音频/视频**。

### 7.3 提示词结构

System（示意，具体可按实现优化）：

```text
你是英语播客学习笔记助手。你会收到一期播客的带编号转写稿（cue 格式：[c001 00:00:00.000–00:00:02.340] 文本…）。
规则：
1. 只基于转写稿内容工作；不要编造转写稿中没有的词句。
2. 每个条目必须给出来自转写稿的 cue_id 和 quote；quote 必须是该 cue 中被逐字复制的连续片段，不修改大小写、拼写或标点。
3. 严格按给定 JSON Schema 输出，不要输出 JSON 以外的任何文字。
4. 数量上限是上限而不是指标；没有合适内容时返回空数组。
```

User（示意）：

```text
## 任务：核心词汇（vocabulary）
从以下转写稿中挑选最多 20 个雅思/托福及以上级别的核心词汇，给出音标、词性、中英释义、原文引用、用法说明与考试标签。

## 输出 JSON Schema
{ "type": "object", "properties": { "items": { "type": "array", "maxItems": 20, ... } }, "required": ["items"] }

## 转写稿
[c001 00:00:00.000–00:00:02.340] Welcome back to the Daily English Podcast.
...
```

- 把“转写稿 + 任务 + schema”放在同一 user 消息；不同模块只换任务与 schema 部分。
- Schema 严格限制字段与枚举，减少校验失败。

### 7.4 缓存与重生成

- `note_modules` 每个 `(episode_id, module)` 一行，记录 `model`、`prompt_version`、`cache_key = sha256(transcript_hash + module + prompt_version + model)`。
- 已有 `ready` 且 `cache_key` 相同则跳过；单模块失败只影响该模块。
- `POST /api/episodes/{id}/notes/{module}/regenerate` 强制重生成一个模块（重新调 LLM，覆盖 content），其它模块不动；重生成期间该模块状态为 `generating`。
- `prompt_version` 用常量（如 `"v1"`），改提示词时递增以失效缓存。

### 7.5 长播客策略

- 30–60 分钟播客约 6k–12k 英文词，主流模型（64k–128k 上下文）可直接整篇输入。
- 当预估输入 token 超过模型安全阈值（如上下文窗口 × 0.6，或默认 > 60k tokens）或时长 > 90 分钟：
  1. 按章节/cue 分组，先让模型生成每章“摘要 + 关键引用”；
  2. 再用章节摘要 + 关键原文段落生成各模块；
  3. 合并、去重、总数按上限截断。
- 实现上分两步：`compress_transcript()` → 生成模块；MVP 可先把阈值设高，只在超长时触发。

### 7.6 隐私与版权提示

- 默认只在本机处理音视频；只有转写文本发送给 LLM。
- 设置页提示“音频、转写稿发往所配置的 LLM 服务商”；不要内置任何抓取。
- 仅处理用户自己上传/获授权的内容。

---

## 8. 系统架构

### 8.1 组件图

```
┌──────────── 浏览器（React SPA，中文界面）────────────┐
│ 首页/历史   上传+处理进度   详情页(播放器|笔记)   设置 │
└───────▲───────────────────────────┬──────────────────┘
        │ REST + SSE                │ HTTP Range 音频/封面
┌───────┴───────────────────────────▼──────────────────┐
│              FastAPI（127.0.0.1:8000）                 │
│  上传/媒体/转写/笔记/历史 API · SQLite(WAL) · 静态页面   │
└───────┬───────────────────────────┬──────────────────┘
        │ jobs/events 轮询           │ OpenAI 兼容 API（外部）
┌───────▼──────────────────┐   ┌────▼─────────────────┐
│ Worker 进程（单并发、常驻）│   │ 可更换的 LLM Provider │
│ ffmpeg → Qwen3-ASR-1.7B   │   │ DeepSeek/Qwen/OpenAI/│
│ → ForcedAligner → cues    │   │ OpenRouter/本地兼容.. │
│ → 7 模块笔记              │   └──────────────────────┘
└───────┬──────────────────┘
        │
  data/library/<id>/  +  models/hf-cache/（项目内）
```

不选 Next.js 全栈（音频处理已是 Python），不选 Electron/Tauri 起步（先浏览器访问本机服务，后续可包壳）。

### 8.2 技术栈

| 层 | 选型 | 理由 |
|---|---|---|
| 前端 | React 19 + TypeScript + Vite + Tailwind CSS + shadcn/ui | 迭代快、生态成熟；歌词滚动自写，不依赖重型播放器 |
| 前端状态 | TanStack Query + Zustand | 服务端状态与播放器状态分离，60fps 更新不拖累整页 |
| 后端 | Python 3.12 + FastAPI + Pydantic v2 + SQLite（WAL）+ `uv` | MLX 音频栈在 Python；SSE 简单；单机零运维 |
| 媒体 | `ffmpeg` / `ffprobe`（必需，视频抽音轨、转码、封面帧）；macOS `afconvert` 仅作为音频兜底 | 视频输入必需 ffmpeg |
| 转写 | `mlx-qwen3-asr>=0.4.4`（MLX，Apple Silicon） | Qwen3-ASR 中英混说 + ForcedAligner 词/字级时间戳 |
| LLM | `httpx` 调用 OpenAI 兼容 `/chat/completions` | 换模型只改 Profile |
| 实时进度 | SSE（`/api/episodes/{id}/events`） | 上传处理进度、转写完成、各笔记模块完成逐个推送 |
| 测试 | pytest（后端单元/接口）、可加 vitest（前端） | 锚点校验、切句、Provider 解析重点覆盖 |

### 8.3 进程与任务模型

- **API 进程**：FastAPI + uvicorn；处理上传（流式写盘到 `data/library/<id>/original.<ext>`）、CRUD、SSE、媒体 Range。**不做重计算**。
- **Worker 进程**：独立进程（如 `python -m server.worker`），单并发循环消费 `jobs` 表；模型懒加载并常驻（ASR 1.7B + Aligner），空闲可配置卸载。单并发避免多任务抢 16 GB 统一内存。
- **任务表**：`POST /api/episodes` 写入 episode 与 job(kind=`process`)；Worker 领取 `status='queued'` 的 job，置 `running`。`regenerate_note` 也作为 job。
- **重启恢复**：服务启动时把 `running` 的 job 重新排回 `queued`；Worker 按阶段产物与模块状态跳过已完成部分（提取/转写/对齐/笔记逐阶段可续）。
- **事件表**：Worker 在阶段变化时插入 `events(episode_id, type, payload)`；SSE 端点每 ~300 ms 查询新事件并推送（`Last-Event-ID` 断点续传），并先推一次当前 snapshot。
- **开发**：两个终端分别起 API 和 Worker；**生产**：`server/run.py` 或脚本同时拉起 API + Worker，`web/dist` 由 FastAPI 托管。

### 8.4 建议目录结构

```text
podcast-study/
├── web/                       # React + Vite + TS
│   └── src/
│       ├── pages/{Home,Episode,Settings,Review}.tsx
│       ├── features/player/   # LyricsPlayer, Controls, ShadowingMode
│       ├── features/notes/    # NotesPane, Toc, item cards
│       ├── lib/{api.ts,sse.ts,audio.ts}
│       └── components/ui/     # shadcn
├── server/
│   ├── app/{main,config,db,models,jobs,events,deps}.py
│   ├── api/{episodes,media,notes,settings,exports}.py
│   ├── pipeline/{ingest,transcribe,notes,postprocess}.py
│   ├── transcription/         # 参考实现迁入：schema/cues/exporters/backends
│   ├── llm/{provider,prompts,schemas,validate}.py
│   ├── media/ffmpeg.py
│   └── worker.py
├── native/apple_speech.swift  # 可选 Apple 快速英文后端（从参考实现复制）
├── scripts/{setup_models.py,dev.sh,build.sh,run.py}
├── models/                    # HF_HOME 缓存（gitignore；随包提供 0.6B+Aligner，1.7B 脚本下载）
├── data/                      # app.sqlite3 + library/（gitignore）
├── tests/                     # server 单测
├── .env.example
├── pyproject.toml
└── README.md
```

### 8.5 状态机与阶段产物

```
queued → extracting → transcribing → aligning → generating_notes → ready
            │              │            │              │
            └──────────────┴────────────┴──────────────┴──► failed / partial
```

- `episodes.status`: `queued | processing | ready | partial | failed | cancelled`
- `episodes.phase`: `extracting | transcribing | aligning | generating_notes | done`
- `ready`：全部模块成功；`partial`：转写已完成但部分笔记模块失败/未完成（可播放、可看已有笔记、可重试）；`failed`：转写完成前失败（记 `failed_phase`、`error`），`POST /retry` 从失败阶段继续。

| 阶段 | 动作 | 产物 | 进入条件/跳过判断 |
|---|---|---|---|
| `extracting` | ffprobe 探测；ffmpeg 抽 16 kHz 单声道 WAV（ASR 用）+ AAC/M4A 播放音轨 + 封面帧 | `audio.m4a`、`asr16k.wav`、`cover.jpg`、元数据（时长） | `audio.m4a` 存在且元数据齐全则跳过；此阶段完成后即可响应 `/audio` |
| `transcribing` | 调用 ASR 后端（Qwen3-ASR + ForcedAligner），懒加载模型 | 原始 `transcript.json`（`shadow.transcript.v1`，含 segments/words） | 已存在且完整则跳过 |
| `aligning` | 回贴标点（若后端需要）、切句 `build_cues`、生成稳定 cue 编号 `c001…`、写 `cues.json`；推 `transcript_ready` | `transcript.json` + `cues.json` | `cues.json` 已存在则跳过 |
| `generating_notes` | 逐模块调用 LLM + 校验锚点，写 `note_modules`；每完成一个模块推 `note_ready` | `note_modules` 行（content JSON） | 模块状态 `ready` 且 cache_key 一致则跳过 |
| `done` | 汇总状态 `ready`/`partial`；推 `done` | — | — |

> 说明：转写与对齐在实现上由后端一次推理（ASR + Aligner）给出，`aligning` 阶段负责后处理与切句，通常毫秒级完成；保留该阶段便于失败定位与事件语义清晰。

---

## 9. 媒体与转写管线

### 9.1 上传与媒体预处理

1. **上传**：`multipart/form-data` 流式写盘到 `data/library/<id>/original.<ext>`；默认限制单文件 ≤ 1 GB、时长 ≤ 3 小时（可配置）；创建 episode（先 `queued`）并入队。
2. **ffmpeg 提取**（`extracting`）：
   - 探测时长与流：`ffprobe -v error -show_entries format=duration:stream=codec_type,width,height -of json`；
   - ASR 音轨：`ffmpeg -y -i original -vn -ac 1 -ar 16000 -c:a pcm_s16le asr16k.wav`；
   - 播放音轨：`ffmpeg -y -i original -vn -c:a aac -b:a 96k -movflags +faststart audio.m4a`（或保留通用 MP3，默认 M4A）；
   - 封面：`ffmpeg -y -i original -frames:v 1 -vf "scale='min(480,iw)':-2" cover.jpg`（视频；纯音频无封面用默认占位）。
   - 默认不保留原视频（`retain_original=false` 时 `original` 删除或只保留一段时间）；处理结束后可删 `asr16k.wav`（重转写可从 `audio.m4a` 再生成）。
3. 音频由 `GET /api/episodes/{id}/audio` 提供，必须支持 HTTP Range（拖动进度条与 seek 的前提）。

### 9.2 VAD 与分块

- Qwen3-ForcedAligner 单次约 ≤ 300 秒；长静音会让首词时间偏早。
- 默认对整个音频跑轻量 VAD/能量检测（如 Silero VAD；或先用 ffmpeg `silencedetect` 作为轻量起点）：裁掉长静音，把有声段合并为 ≤ 300 秒的块（块间可保留小缓冲），记录每块在原音频中的 `offset_ms`。
- 逐块 ASR + 对齐，时间戳加上 `offset_ms` 后合并；块边界优先落在停顿处。
- MVP 可以先用“整段 ≤ 280 秒不切；超过按低能量停顿切块”的简单实现，真实播客验证后再换 Silero VAD。

### 9.3 Qwen3 转写 + 对齐

- 依赖：`mlx-qwen3-asr>=0.4.4`（含 `mlx`、`numpy`、`huggingface_hub`）；入口 `Session(model=..., ...).transcribe(wav_path, language=None, return_timestamps=True, forced_aligner=...)`。
- 模型：
  - 识别：`Qwen/Qwen3-ASR-1.7B`（默认），或 `Qwen/Qwen3-ASR-0.6B`（可选）
  - 对齐：`Qwen/Qwen3-ForcedAligner-0.6B`（词/字级毫秒时间戳）
- `language=None` 走自动语言检测，支持中英混说；可传 `Chinese/English/...` 提示。
- 对齐输出为 token（英文词 / 中文字）及起止秒；`transcribe()` 返回全文 `text`（带标点、大小写）。参考实现的后处理：
  - `attach_display_text(full_text, tokens)`：把标点/大小写回贴到对齐 token 上（标点吸到相邻 token，不破坏时间）；
  - `group_tokens(tokens, pause_ms=800, max_tokens=60)`：按停顿/句末标点/长度合并成 segments（每段带 `words[]`）。
- 参考实现 `src/shadow/backends/qwen3.py` 可直接迁入（已支持：WAV 16 kHz 快速路径；其他格式用 ffmpeg，无 ffmpeg 时回退 `afconvert`；`--model` / `SHADOW_QWEN_MODEL` / `SHADOW_QWEN_ALIGNER` 可指定本地模型路径）。
- 预期精度（官方基准，朗读场景）：ForcedAligner 时间戳中位误差约 30–45 ms（80 ms 网格），真实播客（音乐、笑声、口音）会更大；真实素材上线前人工抽查。

### 9.4 切句（cue）与跟读单元

复用参考实现 `src/shadow/cues.py` 的 `CueOptions` 默认值，后续按真实播客调参：

| 参数 | 默认 | 含义 |
|---|---|---|
| `max_units` | 16 | 每句最大权重（英文词=1，CJK 字=0.5） |
| `max_duration_ms` | 9000 | 每句最长时长 |
| `pause_ms` | 600 | 停顿超过此值作为强切点 |
| `clause_break_min_units` | 8 | 从句标点断句的最小权重门槛 |

切句优先级：停顿 ＞ 句末标点 ＞ 超长 ＞ 从句标点。拼接文本时 CJK/全角标点不加空格、中英文之间按参考实现 `join_tokens` 处理。切出的每个 cue 带稳定编号 `c001, c002, …`。

### 9.5 `transcript.json` 接口合约（`shadow.transcript.v1`）

后端之间以及转写→切句之间统一通过版本化 JSON 解耦（校验与读写见参考实现 `schema.py`）：

```json
{
  "schema": "shadow.transcript.v1",
  "backend": "qwen3",
  "model": "Qwen/Qwen3-ASR-1.7B",
  "locale": "auto",
  "audio_path": "...",
  "duration_ms": 1923450,
  "segments": [
    {
      "start_ms": 0,
      "end_ms": 2340,
      "text": "Welcome back to the Daily English Podcast.",
      "words": [
        {"text": "Welcome", "start_ms": 120, "end_ms": 480}
      ]
    }
  ],
  "metadata": {"detected_language": "English", "aligner": "Qwen3-ForcedAligner-0.6B"}
}
```

新增后端只需在 `src/shadow/backends/__init__.py` 注册 `transcribe(audio, locale, model) -> Transcript`。参考实现已有 `apple` 与 `qwen3` 两个后端，CLI 入口为 `shadow run <audio> --backend ... --locale ... --out-dir ...`。

### 9.6 可选后端

- **Apple Speech（`apple-en`，仅纯英文）**：参考实现 `native/apple_speech.swift` 调 macOS 26+ `SpeechTranscriber`（`.audioTimeRange` + `.transcriptionConfidence`），Swift 编译为 `bin/shadow-apple-speech`，自动装语言资产；零模型下载、本机运行，合成测试约 50× 实时（109 秒音频约 1.2 秒）。**单 locale 只能识别一种语言，中英混说会退化**，所以只作纯英文快速选项，不作默认。
- **Qwen3 0.6B（`qwen3-0.6b`）**：内存更省（约 1.2 GB vs 1.7B 约 3.4 GB），精度略低但更快。`models/` 已带可离线使用。

### 9.7 已知限制与注意点

- 中英混说必须用 `qwen3` 后端（Apple 后端会退化）。
- 时间戳：长静音后首词可能偏早（用 VAD 裁剪）；块边界按偏移回加。
- 对齐 token 是无标点文本，需要回贴标点/大小写（参考实现已做）。
- 参考实现验证数据：22.5 秒合成英文样例，Qwen3 0.6B 全 CLI 约 4.5 秒（纯推理约 2.4 秒），Apple 约 0.8–0.9 秒；两个后端切出相同数量跟读句（9 句），词边界中位差约 80 ms（仅说明两端都能出词级时间戳，不代表准确度）。真实播客素材尚未评测。

---

## 10. 数据模型与 API

### 10.1 SQLite（WAL，`data/app.sqlite3`）

```sql
CREATE TABLE episodes (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  original_filename TEXT,
  source_path TEXT,               -- 可选保留的原始上传
  audio_path TEXT,                -- audio.m4a
  cover_path TEXT,
  duration_ms INTEGER DEFAULT 0,
  language TEXT,                  -- 检测/提示语言
  status TEXT NOT NULL,           -- queued|processing|ready|partial|failed|cancelled
  phase TEXT,                     -- extracting|transcribing|aligning|generating_notes|done
  progress REAL DEFAULT 0,
  failed_phase TEXT,
  error TEXT,
  backend TEXT,                   -- qwen3-1.7b|qwen3-0.6b|apple-en
  asr_model TEXT,
  last_played_ms INTEGER DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE transcripts (
  episode_id TEXT PRIMARY KEY REFERENCES episodes(id) ON DELETE CASCADE,
  schema_version TEXT NOT NULL,   -- shadow.transcript.v1
  data TEXT NOT NULL,             -- transcript JSON（cues 另存 cues.json 或并入 data）
  transcript_hash TEXT NOT NULL,  -- 用于笔记缓存 key
  created_at TEXT NOT NULL
);

CREATE TABLE note_modules (
  episode_id TEXT NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
  module TEXT NOT NULL,           -- overview|vocabulary|phrases|expressions|hard_sentences|culture|practice
  status TEXT NOT NULL,           -- pending|generating|ready|failed
  content TEXT,                   -- JSON（见 §6）
  model TEXT,
  prompt_version TEXT,
  cache_key TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (episode_id, module)
);

CREATE TABLE jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  episode_id TEXT NOT NULL,
  kind TEXT NOT NULL,             -- process|regenerate_note
  payload TEXT,
  status TEXT NOT NULL,           -- queued|running|done|failed
  attempts INTEGER DEFAULT 0,
  error TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);

CREATE TABLE events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  episode_id TEXT NOT NULL,
  type TEXT NOT NULL,             -- phase|transcript_ready|note_ready|done|error
  payload TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL             -- JSON
);

-- P3
CREATE TABLE review_items (
  id TEXT PRIMARY KEY,
  episode_id TEXT NOT NULL,
  kind TEXT NOT NULL,             -- vocab|phrase|expression|culture|practice...
  front TEXT NOT NULL,
  back TEXT NOT NULL,
  anchor_ms INTEGER,
  favorite INTEGER DEFAULT 0,
  srs TEXT,                       -- 简单复习调度 JSON
  created_at TEXT NOT NULL
);
```

文件目录：

```text
data/
├── app.sqlite3
└── library/<episode-id>/
    ├── original.<ext>      # 可选保留
    ├── audio.m4a           # 播放用（Range）
    ├── asr16k.wav          # ASR 用，对齐后可删
    ├── cover.jpg
    ├── transcript.json     # shadow.transcript.v1
    └── cues.json           # 跟读句（c001…）
```

### 10.2 REST API

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/api/episodes` | multipart 上传（`file`，可选 `title`），创建记录并入队，返回 `{id}` |
| GET | `/api/episodes?q=&sort=` | 历史列表（状态、进度、时长、封面、上次播放位置） |
| GET | `/api/episodes/{id}` | 详情元数据 + 当前 phase/progress/错误 |
| PATCH | `/api/episodes/{id}` | 改标题、保存 `last_played_ms` |
| DELETE | `/api/episodes/{id}` | 删除记录、任务与 `library/<id>/` |
| POST | `/api/episodes/{id}/retry` | 从失败阶段重试（入队 process job） |
| GET | `/api/episodes/{id}/events` | SSE 进度事件流（支持 `Last-Event-ID`） |
| GET | `/api/episodes/{id}/transcript` | 返回 transcript + cues（含 words） |
| GET | `/api/episodes/{id}/notes` | 返回各模块状态、content、模型 |
| POST | `/api/episodes/{id}/notes/{module}/regenerate` | 单模块重新生成 |
| GET | `/api/episodes/{id}/audio` | 播放音频，支持 `Range`/`206` |
| GET | `/api/episodes/{id}/cover` | 封面（无则 404/默认图） |
| GET | `/api/episodes/{id}/export/{fmt}` | P2：`srt` / `vtt` / `md` / `zip` |
| GET | `/api/settings` | 返回设置（API Key 脱敏） |
| PUT | `/api/settings` | 保存设置（LLM Profiles、当前 Profile、转写后端、模块上限等） |
| POST | `/api/settings/llm/test` | 用草稿/已存 Profile 做最小连通性测试 |
| GET | `/api/system/models` | P2：模型是否已下载、路径、占用空间 |

错误返回统一 `{"detail": "..."}`；上传超限、非法格式返回 4xx。

### 10.3 SSE 事件

`GET /api/episodes/{id}/events`（`text/event-stream`）：

```text
event: snapshot
data: {"id":"...","status":"processing","phase":"generating_notes","progress":0.86,"notes":{"overview":"ready","vocabulary":"ready",...}}

event: phase
data: {"phase":"aligning","progress":0.72}

event: transcript_ready
data: {"cues": 183, "duration_ms": 1923450}

event: note_ready
data: {"module":"vocabulary","status":"ready","count":18}

event: done
data: {"status":"ready"}        # 或 partial / failed

event: error
data: {"phase":"transcribing","message":"..."}
```

- 每个事件带 `id`（即 events 表自增 id），支持 `Last-Event-ID` 续传；无新事件时定时发 `: heartbeat` 注释行。
- 前端 `EventSource` 断线自动重连，重连后先收 snapshot 再收增量。

### 10.4 导出（P2）

- SRT / VTT：由 cues 生成（参考实现 `exporters.py` 可直接复用/改多行宽度）。
- Markdown：概览 + 各模块 + 时间戳（`[00:07]`）。
- ZIP：`audio.m4a` + `shadow.md` + `shadow.srt` + `notes.json`（+ transcript.json）。

---

## 11. 模型与资源

| 模型 | 角色 | 大小 | 许可 | 备注 |
|---|---|---|---|---|
| `Qwen/Qwen3-ASR-1.7B` | **默认识别模型** | 约 4.7 GB | Apache-2.0 | 2 个 safetensors 分片；效果优于 0.6B |
| `Qwen/Qwen3-ForcedAligner-0.6B` | **必需对齐器**（默认开启时间戳） | 约 1.8 GB | Apache-2.0 | 词/字级时间戳，80 ms 网格 |
| `Qwen/Qwen3-ASR-0.6B` | 可选快速识别 | 约 1.9 GB | Apache-2.0 | 更省内存/更快，精度略低 |
| Apple Speech | 可选纯英文后端 | 系统资产约 20 秒/语言 |  macOS 系统能力 | 不可随项目分发，纯英文专用 |

- **本交接包 `models/hf-cache/` 已带**：0.6B + ForcedAligner-0.6B（离线验证可用，见 `models/README.md`）。**1.7B 尚未下载进包**，下载命令、文件清单、sha256 见 `models/README.md`。
- 新项目把 `models/hf-cache` 放到 `<new-project>/models/hf-cache`；运行时设 `HF_HOME=<new-project>/models/hf-cache`，完全离线时加 `HF_HUB_OFFLINE=1`。也可在 `mlx-qwen3-asr` 中直接传本地 snapshot 目录路径。
- 许可证：Qwen3-ASR / ForcedAligner 为 Apache-2.0，项目 README/第三方声明保留出处与许可。
- 资源预算（16 GB 统一内存）：1.7B fp16 约 3.4 GB + Aligner 0.6B 约 1.2 GB + macOS/浏览器约 4–6 GB，单 Worker 单并发足够；转写时尽量不要同时加载多个大模型。模型常驻后同一 worker 连续处理多集。
- 环境事实（交接时点）：Apple M6、16 GB、macOS 27.0.1；`uv 0.13.5`、Python 3.12.16、Node v26.12.1、pnpm 12.28.0、Swift 6.4；**`ffmpeg` 尚未安装**（`brew install ffmpeg`）；磁盘剩余约 46 GB。

---

## 12. 里程碑与验收

| 阶段 | 范围 | 验收标准 |
|---|---|---|
| **P1 核心闭环** | 上传/处理管线（Qwen3 1.7B + Aligner + ffmpeg）、首页历史、详情页（滚动字幕 + 播放/seek/倍速/单句循环/自动暂停跟读；右侧 7 模块笔记 + 目录 + 锚点跳转）、SQLite 持久化、设置页（OpenAI 兼容 LLM Profile + 测试连接） | 一段 30 分钟播客（mp3 或 mp4）端到端生成全部 7 模块笔记；刷新/重启后历史、进度、笔记都在；点任一笔记时间戳能准确跳到对应句子；设置页切换两个 OpenAI 兼容 Profile 后无需重启即生效 |
| **P2 体验完善** | SSE 实时进度、失败/单模块重试、导出（SRT/VTT/Markdown/ZIP）、搜索、词级高亮、A-B 循环、快捷键、双语切换、收藏、基于时间戳的跟读提示、封面与波形进度条 | 处理中离开页面再回来仍看到进度；单模块失败不播影响播放；导出文件正确；快捷键与跟读模式可用 |
| **P3 学习闭环** | 复习页（收藏 + 简单 SRS）、录音对比跟读、说话人分离、PWA/移动端适配 | 收藏条目可跨集复习；录音可回放对比；手机浏览器完成播放/跟读/看笔记 |

### P1 建议实施顺序

1. 环境：`brew install ffmpeg`；初始化新项目（`uv` + FastAPI、Vite + React + Tailwind）。
2. 迁入参考实现：`src/shadow/{schema,cues,exporters}.py`、`backends/{__init__,qwen3}.py`（及可选 `apple.py` + `native/` + `scripts/build-native.sh`）。
3. `scripts/setup_models.py`：设置 `HF_HOME=<project>/models/hf-cache`，支持 `--size 0.6b|1.7b`（调用 `huggingface_hub.snapshot_download` 下载 1.7B 与 Aligner，或从交接包 `models/hf-cache` 复制后只补 1.7B）。
4. 后端：SQLite 表 + episodes/upload API + ffmpeg 提取 + Worker 跑通 `qwen3-1.7b` 转写/对齐/cues 落盘；先用 `reference/podcast-shadow/examples/audio/sample-en.aiff` 快速验证，再拿真实播客。
5. LLM Provider + 7 个模块提示词/schema + 锚点校验 + 单测（用手写假响应跑校验器）。
6. 前端：首页/上传 → 详情页（先静态数据跑播放器和歌词组件）→ 笔记面板 + TOC + 锚点跳转 → 设置页。
7. 端到端验收与 SSE 进度、重试。

---

## 13. 风险与对策

| 风险 | 对策 |
|---|---|
| LLM 编造原文没有的词句或乱给时间 | 条目强制 `cue_id + quote`，后端逐字校验后才写 `start_ms/end_ms`；失败丢弃并回喂错误重试一次；文化背景区分 `in_transcript` / `external_knowledge` |
| LLM JSON 不稳定 / 厂商接口差异 | `json_schema → json_object → text` 自动降级 + 解析修复 + 回喂重试；每模块独立状态，可单模块重生成；Profile 可切换 |
| 长播客慢 / 内存压力 | Worker 单并发 + 模型常驻；默认 1.7B，内存吃紧可切 0.6B；音频压缩为 M4A 96k、及时删中间 WAV；超过上下文走章节摘要压缩 |
| 时间戳不准（长静音/音乐/口音） | 对齐前 VAD 裁静音，块 ≤ 300 秒并回加偏移；cue 级跳转兜底；真实播客人工抽查后再调 `CueOptions` |
| 依赖/环境 | `uv` + `pnpm` 锁定版本；`ffmpeg` 用 Homebrew 安装（或项目内放静态二进制）；`scripts/setup_models.py` 可重复执行、断点续传 |
| LLM 输出/下载失败 | HTTP 重试与超时；下载用 `snapshot_download` 可断点续传；失败模块/阶段可单独重试 |
| 隐私 | 默认只在本机；只向 LLM 发送文本；API Key 仅服务端保存、接口脱敏；设置页明确提示 |
| 版权 | 仅处理用户上传/获授权内容；不做站外抓取 |
| 真实播客准确度未知 | 参考实现只用 `say` 合成样本验证过流程与速度；真实英文播客和中英混说样本上线前需实测，重点看词边界、切句、混说识别 |

---

## 14. 默认值清单

- UI 中文；笔记默认双语展示；播放器默认句级高亮（词级高亮 P2 可选开关）。
- 端口 `127.0.0.1:8000`；单用户无鉴权（仅本机监听）。
- 上传上限：单文件 1 GB、时长 3 小时（设置可改）；接受 mp3/m4a/wav/aac/flac/ogg/mp4/mov/webm/mkv。
- 默认 ASR：`qwen3-1.7b`（`Qwen/Qwen3-ASR-1.7B` + `Qwen/Qwen3-ForcedAligner-0.6B`，自动语言检测）；可选 `qwen3-0.6b`、`apple-en`。
- 切句默认：`max_units=16`、`max_duration_ms=9000`、`pause_ms=600`、`clause_break_min_units=8`。
- 音频产物：`audio.m4a`（AAC 96 kbps）、`cover.jpg`；默认不保留原视频；`asr16k.wav` 对齐后可删。
- 默认自动生成全部 7 个模块；上限 `vocabulary=20、phrases=15、expressions=12、hard_sentences=8、culture=6、practice=5`；`overview.sections` 3–8。
- LLM 默认温度 0.3、超时 120 秒、每模块最多重试 2 次、并行模块数 2；`practice` 最后生成。
- SSE 轮询间隔约 300 ms；播放进度 `localStorage` 即时 + 服务端最多每 5 秒写一次。
- 合集/自动清理：删除 episode 时删除其 `library/<id>/` 目录与相关行。

---

## 15. 交接提示

- **参考实现**：`reference/podcast-shadow/` 是已经跑通的转写/切句/导出原型（23 个单测通过；两个后端都能工作）。它只覆盖“音频 → 带时间戳文稿/跟读句/导出”，**不含 Web、数据库、LLM 笔记、播放器**。
- **已验证**：Qwen3 0.6B + ForcedAligner 在完全离线、`HF_HOME=<包>/models/hf-cache` 条件下可跑通；Apple Speech 纯英文后端已编译可用；合成英文样例 22.5 秒约 9 个跟读句。
- **未验证/未包含**：`Qwen3-ASR-1.7B` 未下载、未实跑（代码路径与 0.6B 相同，仅换 `model`）；`reference/podcast-shadow` 里没有真实播客样本的准确度评测；LLM 笔记模块尚未实现（无现成代码）。
- **下一步第一件事**：安装 ffmpeg，按 `models/README.md` 下载 1.7B 到新项目的 `models/hf-cache`，然后按 §12 的 P1 顺序开工。
