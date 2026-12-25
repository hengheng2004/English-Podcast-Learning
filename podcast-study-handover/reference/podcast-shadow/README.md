# podcast-shadow

播客影子跟读（shadowing）素材生成流水线：**音频 → 带时间戳的转写 → 跟读句 → SRT / VTT / Markdown**。

设计目标是**模块化**和**效率**：

- 转写后端可替换（Apple Speech / Qwen3-ASR / 以后接 Whisper 或云端 API）；后端之间只通过一份版本化 JSON 合约（`shadow.transcript.v1`）解耦。
- 切句、导出等后处理不依赖任何模型库（纯 Python 标准库），可单测、可离线运行。
- 系统自带能力优先：
  - **Apple Speech**（macOS 26+ 的 `SpeechAnalyzer` / `SpeechTranscriber`）：零模型下载、本机运行、**词级毫秒时间戳**；实测 22.5 秒英文音频约 0.8 秒完成（含进程启动），约 50× 实时。
  - **`afconvert`**：Qwen3 后端遇到非 WAV 音频时，若没装 ffmpeg 会自动用系统 `afconvert` 转 16 kHz 单声道 WAV。

## 快速开始

```sh
# 1. Python 侧（uv 会按 .python-version 使用 3.12）
uv sync --dev --extra qwen

# 2. 编译原生 Apple Speech helper（首次调用也会自动编译；需要 Xcode CLT）
./scripts/build-native.sh

# 3. 一条命令：转写 + 切跟读句 + 导出
uv run shadow run episode.mp3 --backend apple --locale en-US
```

输出到 `episode.shadow/`（可用 `--out-dir` 指定）：

| 文件 | 内容 |
| --- | --- |
| `transcript.json` | 后端原始转写（schema `shadow.transcript.v1`，词级时间戳） |
| `cues.json` | 切好的跟读句（schema `shadow.cues.v1`，每句含起止毫秒与词时间戳） |
| `shadow.srt` | 字幕（每句一个 cue） |
| `shadow.vtt` | WebVTT 字幕 |
| `shadow.md` | 影子跟读文本稿 |

也可以拆开跑（便于换后端 / 调切句参数）：

```sh
uv run shadow transcribe episode.mp3 --backend apple --locale en-US -o transcript.json
uv run shadow build transcript.json --out-dir out --max-units 16 --pause-ms 600
uv run shadow backends          # 查看可用后端
```

## 后端

### `apple` — macOS 26+ 系统语音（默认）

- 位置：`native/apple_speech.swift`（编译为 `bin/shadow-apple-speech`），由 `src/shadow/backends/apple.py` 调用。
- 用 `AVAudioFile` 直接解码 mp3 / m4a / wav / aiff 等，**不需要 ffmpeg**。
- 用 `SpeechTranscriber` 的 `.audioTimeRange`、`.transcriptionConfidence` 属性：每个词/字都有 `start_ms`、`end_ms` 和置信度。
- 语言资源由系统 `AssetInventory` 管理：首次使用某 locale 会自动下载（如 en-US 约 20 秒），之后完全离线。支持 `en-US`、`en-GB`、`zh-CN`、`zh-TW`、`yue-CN` 等（以 `SpeechTranscriber.supportedLocales` 为准）。
- 实测（Apple M6 / 16 GB / macOS 27）：22.5 秒英文音频 **0.8 秒**完成（含进程启动与模型加载），约 50× 实时。
- **关键限制**：一个 locale 一次只能识别一种语言。`en-US` 下夹中文、或 `zh-CN` 下夹英文（中英混说）会明显退化，甚至把英文词音译成汉字。**纯英文播客或纯中文内容用 Apple 后端最划算；中英混说请用 `qwen3` 后端。**
- 要求 macOS 26+、Apple Silicon；首次编译需要 Xcode Command Line Tools。

### `qwen3` — Qwen3-ASR + Qwen3-ForcedAligner（中英双语）

```sh
uv sync --extra qwen
uv run shadow run episode.mp3 --backend qwen3 --locale auto
# 更高精度（更慢、占内存更多）：
uv run shadow run episode.mp3 --backend qwen3 --locale auto --model Qwen/Qwen3-ASR-1.7B
```

- 基于社区 MLX 实现 [`mlx-qwen3-asr`](https://pypi.org/project/mlx-qwen3-asr/)：原生跑在 Apple Silicon GPU 上，不依赖 PyTorch/CUDA。
- 默认模型 `Qwen/Qwen3-ASR-0.6B`（fp16，约 1.2 GB 内存）；`--model` 或环境变量 `SHADOW_QWEN_MODEL` 可换成 `Qwen/Qwen3-ASR-1.7B`（约 3.4 GB 内存，精度更高，速度约慢 2.4×）。
- 时间戳由 `Qwen3-ForcedAligner-0.6B` 做**词/字级强制对齐**；对齐器返回裸词，本后端会把 `result.text` 里的标点、大小写和缩写重新贴回词上，并按句末标点/停顿合并成 `segments`。
- 首次运行会从 Hugging Face 下载 0.6B 模型与对齐器（合计约 3.5 GB，缓存在 `~/.cache/huggingface`）；之后完全离线。
- 语言：`--locale en-US` 提示英文、`zh-CN` 提示中文、`yue-CN` 粤语；**`--locale auto`（或省略）让模型自动检测，混说/双语内容建议用 auto**。
- 音频：16 kHz 单声道 WAV 走原生快速路径；其他音频（含非 16 kHz 的 WAV）优先用 `ffmpeg`，没有 ffmpeg 就用系统 `afconvert` 转 16 kHz 单声道 WAV（常见 mp3/m4a/aiff 可用；视频提取音轨需要 ffmpeg）。
- 实测（同上机器，0.6B，模型已缓存）：22.5 秒英文音频，纯推理约 **2.4 秒**；完整 CLI（加载模型 + 对齐 + 切句导出）约 **4.5 秒**。中英混说的真实播客准确度还需要用真实样本验证。

### 增加新后端

1. 在 `src/shadow/backends/` 新建模块，返回 `Transcript`（或按 `shadow.transcript.v1` 构造字典）。
2. 在 `src/shadow/backends/__init__.py` 的 `BACKENDS` 注册名字、函数和说明。
3. 后端函数签名：`(audio: Path, locale: str | None, model: str | None) -> Transcript`。

## 后端合约 (`shadow.transcript.v1`)

任何后端只要产出如下 JSON，就能接入本流水线（`shadow build` 及其后的全部步骤与模型无关）：

```json
{
  "schema": "shadow.transcript.v1",
  "backend": "apple",
  "model": "SpeechTranscriber",
  "locale": "en_US",
  "audio_path": "/abs/path/episode.mp3",
  "duration_ms": 22564,
  "segments": [
    {
      "start_ms": 0,
      "end_ms": 2400,
      "text": "Welcome back to the Daily English podcast.",
      "words": [
        { "text": "Welcome", "start_ms": 0, "end_ms": 480, "confidence": 0.998 }
      ]
    }
  ],
  "metadata": {}
}
```

- 时间单位全部是毫秒整数；`end_ms >= start_ms >= 0`。`words` 可缺省（按 `text` 生成整段 cue）。
- `confidence` 可缺省；`metadata` 可放任意后端附加信息（如 Qwen3 的 `detected_language`、原始全文）。
- `schema` 不匹配会被 `SchemaError` 拒绝。

## 切句规则（cues）

`src/shadow/cues.py` 中的 `CueOptions` 控制跟读句拆分：

| 参数 | 默认 | 含义 |
| --- | --- | --- |
| `--max-units` | 16 | 句长上限；英文单词 = 1，CJK 字符 = 0.5（16 ≈ 16 个英文词或 32 个汉字） |
| `--max-duration-ms` | 9000 | 单句时长上限 |
| `--pause-ms` | 600 | 词间停顿超过该值就断句 |
| `--clause-break-min-units` | 8 | 句子已有这么长时，在逗号/分号处可断开 |

规则按优先级：停顿断句 → 句末标点断句 → 超长断句 → 从句标点断句。标点自动吸附到前一个词；中英文混排自动处理空格（CJK 之间、全角标点旁不加空格）。

## 演示样例

`examples/audio/sample-en.aiff` 是用系统 `say` 生成的 22.5 秒合成英文播客片段（smoke test 用，非真实人声）。同一段音频的两个后端输出：

- `examples/demo-apple-en/`：Apple Speech，7 句 / 65 词 / 9 个跟读句。
- `examples/demo-qwen3-en/`：Qwen3-ASR-0.6B + ForcedAligner，7 句 / 64 词 / 9 个跟读句。

两者的词边界差值（仅说明两个后端都能给出词级时间戳，不代表准确度）：中位数约 80 ms。真实播客的准确度与性能需要拿真实剧集评测。

## 目录

```
podcast-shadow/
├── native/apple_speech.swift      # macOS 原生 SpeechAnalyzer helper
├── scripts/build-native.sh        # 编译 helper -> bin/shadow-apple-speech
├── src/shadow/
│   ├── schema.py                  # shadow.transcript.v1 数据模型与校验
│   ├── cues.py                    # 跟读句切分（CueOptions）
│   ├── exporters.py               # SRT / VTT / Markdown
│   ├── cli.py                     # shadow 命令
│   └── backends/
│       ├── __init__.py            # 后端注册表
│       ├── apple.py               # Apple Speech 后端
│       └── qwen3.py               # Qwen3-ASR + ForcedAligner（MLX）
├── tests/                         # pytest 单元测试（23 个）
└── examples/                      # 合成英文样例与两端输出
```

## 开发与测试

```sh
uv run pytest -q
```

## 已知限制 / 下一步

- Apple 后端不支持中英混说；Qwen3 后端已接好，但还没有真实双语播客的准确度评测。
- 两个后端目前都按整文件离线转写；实时/流式字幕、说话人分离（diarization）尚未接入。
- Qwen3 对齐器在静音后紧接的第一个词可能偏早；长播客需要配合 VAD 裁掉长静音（`mlx-qwen3-asr` 内部已按低能量点分块，真实数据仍建议实测）。
- 下一步建议：用一段真实英文播客（最好含中英混说）分别跑两个后端，人工抽查词边界误差、耗时和内存，再决定默认后端和模型规格。
