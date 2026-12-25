# Podcast Study 交接包

> 给下一个对话 / 新项目开发者：**先读本文件 → `ARCHITECTURE.md` → `models/README.md`**。

这个包把实现“本地播客学习应用”所需的全部输入放在了一起：

| 内容 | 路径 | 说明 |
|---|---|---|
| 完整独立架构书 | `ARCHITECTURE.md` | 定稿方案：已锁定决策、产品范围、页面交互、7 个笔记模块规格、AI 生成与锚点校验、系统架构、转写管线、数据模型/API、里程碑、风险、默认值 |
| 参考实现（源码） | `reference/podcast-shadow/` | 已验证的转写/切句/导出原型：`schema / cues / exporters / cli` + 两个后端（Apple Speech、Qwen3-ASR+ForcedAligner）+ 23 个单测 + 合成样例与 demo 输出 |
| 模型缓存 | `models/hf-cache/` | 离线可用的 `Qwen3-ASR-0.6B` + `Qwen3-ForcedAligner-0.6B`（约 3.5 GB） |
| 模型说明/下载 | `models/README.md` | 缓存布局、校验值、**1.7B 默认模型的下载命令**、离线用法 |

**没有包含**：`Qwen3-ASR-1.7B` 权重（4.7 GB，按 `models/README.md` 下载）、任何 LLM API Key、真实播客音频（参考实现只用 `say` 合成的英文样例做过验证）、Node/Python 依赖目录（`.venv`、`node_modules` 需在新项目重装）。

---

## 1. 已定稿的产品决策（一句话版）

- 本地单用户 Web 应用（`127.0.0.1`，无登录）；用户上传音/视频 → 本机转写 → AI 学习笔记 → 滚动字幕跟读播放器 → 历史记录复习。
- 默认转写：**Qwen3-ASR-1.7B + Qwen3-ForcedAligner-0.6B**（MLX，Apache-2.0，开源、可整体拷到新项目内离线运行）。可选 0.6B、Apple Speech（仅纯英文快速模式）。
- LLM 笔记：**只做 OpenAI 兼容 `/chat/completions`**，设置页维护多个 Profile 并随时切换。
- 笔记 7 个模块：`overview` 内容概览、`vocabulary` 核心词汇、`phrases` 短语/词组、`expressions` 地道表达、`hard_sentences` 长难句、`culture` 文化背景、`practice` 口语迁移练习；每条必须带 `cue_id + quote`，后端校验后才绑定时间戳。
- 技术栈：React 19 + TS + Vite + Tailwind/shadcn（前端）；Python 3.12 + FastAPI + SQLite + `uv` + 独立 Worker（后端）；ffmpeg（媒体）；SSE（进度）。
- 详细字段、接口、DDL、提示词骨架、验收标准全在 `ARCHITECTURE.md`。

---

## 2. 交接时已验证 / 未验证

**已验证（在本机实际跑通）**

- 参考实现 `pytest`：**23 passed**。
- `Qwen3-ASR-0.6B` + `Qwen3-ForcedAligner-0.6B` 在 **只用本包缓存离线运行**（`HF_HOME=<包>/models/hf-cache`、`HF_HUB_OFFLINE=1`）的情况下跑通：
  - 输入 `reference/podcast-shadow/examples/audio/sample-en.aiff`（`say -v Samantha -r 180` 合成，22.5 秒英文）
  - 输出 7 段 / 64 词 / **9 个跟读句**；首次模型加载约 4–5 秒，之后快很多。
- 离线加载只传 `HF_HOME` + `HF_HUB_OFFLINE=1`、不设本地路径环境变量时也能正确解析 0.6B 与默认 Aligner；两个权重 sha256 与 HF LFS oid 一致。
- Apple Speech 后端（`bin/shadow-apple-speech`，纯英文）可运行；Apple 后端与 Qwen3 后端在同一合成样例上都能切出 9 个跟读句。注意：**中英混说必须用 qwen3 后端，Apple 单 locale 会退化**。
- 缓存/导出：`shadow build <transcript.json>` 生成 `cues.json`、`shadow.srt`、`shadow.vtt`、`shadow.md`。

**未验证 / 未包含（接手后要做的）**

- `Qwen/Qwen3-ASR-1.7B` **未下载、未实跑**（代码路径与 0.6B 相同，只换 `--model`）；下载方式见 `models/README.md`。
- 没有用**真实播客**（英文/中英混说）测过准确度、耗时、内存，也没有调过 `CueOptions`；架构书 §9.7 已列出注意点，建议 P1 一开始先拿 1–2 段真实素材验证。
- 参考实现**只有转写/切句/导出**：没有 Web 前端、后端 API、数据库、LLM 笔记、播放器（这些由新项目按架构书实现）。
- LLM API Key 不在此包内，由用户在新项目设置页自行填入。
- 本机 **没有 `ffmpeg`**（需要 `brew install ffmpeg`）；`git` 仓库未初始化。
- `mlx-qwen3-asr` 等 Python 依赖不在包内，需要在新项目 `uv sync` 重装。

---

## 3. 本机环境快照（交接时）

| 项 | 值 |
|---|---|
| 机器 | Apple M6 / 16 GB RAM / macOS 27.0.1 |
| 磁盘 | 交接时剩余约 46 GB（包本体约 3.5 GB） |
| 工具 | `uv 0.13.5`、Python 3.12.16（uv 管理）、Node v26.12.1、pnpm 12.28.0、Swift 6.4；**无 ffmpeg**（可 `brew install ffmpeg`） |
| 原参考项目 | `/Users/hengheng/Documents/默认项目/podcast-shadow`（本包 `reference/podcast-shadow` 是其源码副本，不含 `.venv`） |
| 模型原始缓存 | `~/.cache/huggingface/hub`（其中 `Qwen3-ASR-1.7B` 有一次未完成的下载：仅分片 2 完成，分片 1 不完整；**不在包内**，建议按 `models/README.md` 下载到新项目自己的 `models/hf-cache`） |

---

## 4. 目录一览

```text
podcast-study-handover/
├── README.md                        # 本文件
├── ARCHITECTURE.md                  # 独立架构书（实施依据）
├── models/
│   ├── README.md                    # 模型清单、校验值、1.7B 下载与离线用法
│   └── hf-cache/                    # HF_HOME 缓存（0.6B + ForcedAligner，约 3.5 GB）
└── reference/
    └── podcast-shadow/              # 参考实现（不含 .venv）
        ├── README.md                # 参考实现用法/后端说明
        ├── pyproject.toml / uv.lock / .python-version
        ├── src/shadow/              # schema, cues, exporters, cli, backends/{apple,qwen3}
        ├── tests/                   # 23 个单测
        ├── native/apple_speech.swift
        ├── scripts/build-native.sh
        ├── bin/shadow-apple-speech  # 已编译（仅 macOS 26+）
        └── examples/                # sample-en.aiff + 两个后端的 demo 输出
```

---

## 5. 快速验证参考实现（可选）

```sh
cd podcast-study-handover/reference/podcast-shadow
uv sync --dev --extra qwen

# 纯离线跑 0.6B + 对齐器（模型用本包缓存，不联网）
HF_HOME="$(cd ../../models/hf-cache && pwd)" HF_HUB_OFFLINE=1 \
  uv run shadow run examples/audio/sample-en.aiff --backend qwen3 --locale en-US --out-dir /tmp/shadow-check

uv run pytest -q        # 23 passed
```

> 注意：`reference/podcast-shadow` 缺少 `.venv`，上面的 `uv sync` 会在该目录内新建一个（约几百 MB）。如果不想污染参考目录，可以先复制一份再跑。新项目应把 `src/shadow` 中 `schema.py / cues.py / exporters.py / backends/` 迁入 `server/transcription/` 再扩展。

---

## 6. 给下一个对话的开场提示词（可直接复制）

```text
请先阅读 /Users/hengheng/Documents/默认项目/podcast-study-handover/README.md、
同目录的 ARCHITECTURE.md 和 models/README.md。

目标：按 ARCHITECTURE.md 在新目录 <新项目目录，例如 /Users/hengheng/Documents/默认项目/podcast-study>
从零搭建“本地单用户播客学习应用”的 P1 核心闭环（React + TS + Vite 前端；FastAPI + SQLite + uv + 独立 Worker 后端）。
已确认的决策与默认值以架构书 §1、§14 为准，不要再改方案；参考转写代码在 reference/podcast-shadow/，
离线模型缓存在 models/hf-cache/（含 0.6B + Aligner，1.7B 请按 models/README.md 下载到新项目的 models/hf-cache）。

开始前先做环境检查（ffmpeg 是否安装、模型 1.7B 是否已下载），然后按 ARCHITECTURE.md §12 的 P1 顺序实施；
每完成一个可验证的里程碑就跑测试/手动验证并告诉我结果。LLM 笔记的 API Key 我稍后在设置页填。
```

---

## 7. 交接时已知的待办 / 风险

1. 新项目开始前：`brew install ffmpeg`；创建新目录；把 `reference/podcast-shadow` 的相关模块迁入；把 `models/hf-cache` 复制/移动到 `<新项目>/models/hf-cache` 并按 `models/README.md` 补下 1.7B。
2. 真实播客（英文 + 中英混说各一段）准确度/耗时/内存尚未评测；`CueOptions` 默认值可能需要按真实数据微调（架构书 §9.4）。
3. `mlx-qwen3-asr` 的长静音首词偏早问题：通过 VAD/低能量裁剪静音 + ≤300 秒分块 + 偏移回加缓解（架构书 §9.2）。
4. 1.7B 下载耗时取决于网络，可能因 CDN 中断，命令可重跑续传。
5. 参考实现里的 Apple 后端仅作纯英文可选项；默认和混说一律走 Qwen3 后端。
