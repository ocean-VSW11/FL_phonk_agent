# Phonk House MIDI Agent

这是一个本地运行的 phonk / drift phonk 编曲辅助工具。

它主要做两件事：

- 在网页里生成、试听、下载 MIDI 草稿。
- 根据当前 MIDI 参数，为你的采样包生成一套经过 LLM 审查和二次筛选的 sample kit。

项目不会上传你的音频文件。LLM 节点只会看到文件名、分类、算法评分和选样理由，不会读取或上传真实音频。

## 你会用到什么

| 你想做什么 | 用哪个入口 |
| --- | --- |
| 生成和试听 MIDI | `phonk_midi_agent.html` 网页 |
| 下载 combined / 分轨 MIDI | 网页里的 `导出 MIDI` |
| 新增采样包后重新识别 | 网页里的 `重新识别采样` |
| 生成 LLM 审查后的 kit | 网页里的 `运行 Agent 工作流` |
| 看 agent 为什么这么选 | `phonk_agent_session_report.html` |
| 给 FL Studio 用最终采样 | `output/sessions/<session-id>/kit_revision_2/` |

## 最快上手

### 1. 放入采样包

把你的采样包放进项目根目录的：

```text
sample/
```

可以是多层文件夹，例如：

```text
sample/
└─ Lunak Phonk Sample Vol.2/
   ├─ One Shots/
   ├─ Loops/
   └─ Drums/
```

文件夹名字不需要完全统一。比如 `Kick`、`A_kick`、`heavy_kick`、`Hi hat`、`Cowbells` 这类命名，扫描器会尽量识别。

### 2. 启动网页服务

在项目根目录运行：

```bash
python3 ./tools/phonk_agent_server.py
```

它会打开：

```text
http://127.0.0.1:8765/phonk_midi_agent.html
```

这个服务只监听本机 `127.0.0.1`，作用是让网页按钮可以调用本地 Python 工作流。

### 3. 在网页里生成 MIDI

打开网页后，先看 `生成参数` 区：

| 控件 | 作用 |
| --- | --- |
| `风格预设` | 快速切换 dark drift、club phonk、aggressive 等大方向。 |
| `主音` | MIDI 和 kit 推荐会围绕这个 key。 |
| `音阶` | 控制旋律色彩，默认 Natural Minor。 |
| `长度` | 建议先用 8 小节快速试方向。 |
| `BPM` | 当前草稿速度。 |
| `Seed` | 固定 seed 可以复现同一版 MIDI 和 kit session。 |
| `能量` | 影响鼓、力度和填充。 |
| `暗度` | 影响音区和旋律倾向。 |
| `Cowbell 密度` | 控制 cowbell hook 的音符数量。 |
| `Bass 运动` | 控制 bass 是否更活跃。 |
| `Lead 密度` | 控制 lead 回应句多少。 |
| `Swing` | 控制 16 分推拉感。 |

常用按钮：

| 按钮 | 什么时候点 |
| --- | --- |
| `生成 MIDI 草稿` | 改完参数后生成一版新 MIDI。 |
| `换一个 seed` | 当前方向可以，但旋律/节奏想换一版。 |
| `播放浏览器预览` | 先在网页里粗听，判断值不值得进 FL。 |
| `停止` | 停止网页预览声音。 |

### 4. 下载 MIDI

到 `导出 MIDI` 区：

| 按钮 | 作用 |
| --- | --- |
| `下载 combined MIDI` | 下载一个包含所有轨道的 MIDI，适合快速拖进 FL 听整体。 |
| `下载 5 个分轨 MIDI` | 分别下载 Drums、Bass、Cowbell、Lead、Chord Stab，适合在 FL 里分轨挂音源。 |
| `复制生成摘要` | 复制当前参数，方便记录这版 MIDI。 |

建议：

- 快速试想法时，用 `combined MIDI`。
- 真正进 FL 编曲时，用 `5 个分轨 MIDI`。
- Cowbell、Bass、Lead 进 FL 后要挂你自己的采样器或插件。

### 5. 生成 sample kit

到 `Sample Kit 推荐` 区。

这里分两层：

| 区域 | 作用 |
| --- | --- |
| 上方推荐卡片 | 网页根据当前 key、BPM、preset、tags 先给你看候选采样。 |
| Agent 工作流 | 让 Python + LLM 生成最终 session，并自动二次选样。 |

常用按钮：

| 按钮 | 作用 |
| --- | --- |
| `刷新推荐` | 只刷新网页里的推荐列表，不重新扫描硬盘。 |
| `复制 kit 生成命令` | 兜底用。如果不启动本地服务，可以复制命令手动跑。 |
| `重新识别采样` | 新加采样包后点击，会重新扫描 `sample/` 并生成 `output/sample_index.json`。 |
| `运行 Agent 工作流` | 最重要。根据当前 MIDI 参数运行完整 agent：扫描、选 kit、LLM 审查、二次选样、生成报告。 |
| `复制工作流命令` | 兜底用。复制当前参数对应的 `phonk_workflow.py` 命令。 |

推荐使用方式：

1. 网页里先生成 MIDI。
2. 播放预览，觉得方向可以。
3. 点 `运行 Agent 工作流`。
4. 等 30-60 秒。
5. 网页会出现几个链接，优先打开 `Session 报告`。
6. 最终给 FL 用的采样优先看 `kit_revision_2/`。

## 输出文件怎么看

每次运行 Agent 工作流，会生成一个 session：

```text
output/sessions/<session-id>/
├─ sample_index.json
├─ sample_scan_report.html
├─ llm_sample_review.json
├─ auto_reselect_plan.json
├─ phonk_agent_session_report.html
├─ kit/
│  ├─ manifest.json
│  ├─ kit_selection_report.html
│  └─ ...
└─ kit_revision_2/
   ├─ manifest.json
   ├─ kit_selection_report.html
   └─ ...
```

| 文件/文件夹 | 用途 |
| --- | --- |
| `phonk_agent_session_report.html` | 最重要的报告。先打开它，看 LLM 判断和二次选样结果。 |
| `kit/` | 第一轮算法选出的 kit。 |
| `kit_revision_2/` | LLM 判断后自动二次筛选出的 kit，优先拖进 FL。 |
| `llm_sample_review.json` | LLM 原始审查结果。 |
| `auto_reselect_plan.json` | 哪些素材被临时 ban、哪些 section 被替换。 |
| `sample_scan_report.html` | 当前 sample 包扫描报告，用来检查分类是否准确。 |

## 推荐 FL Studio 流程

1. 网页生成 MIDI。
2. 试听浏览器预览。
3. 下载 `5 个分轨 MIDI`。
4. 点 `运行 Agent 工作流` 生成 kit。
5. 打开 session 报告，确认 LLM 有没有提示风险。
6. 把 `kit_revision_2/` 里的采样拖进 FL。
7. 先只试 `kick + bass + cowbell`。
8. 三件套合适后，再加 snare/clap、hat、lead、FX。
9. 如果某个声音明显不合适，把报告里的 source 路径加入 `output/sample_preferences.json` 的 `banned_paths`，下次就会避开。

## LLM 配置

如果你已经在 `.env` 里配置了模型，网页里的 `运行 Agent 工作流` 会自动使用它。

`.env` 示例：

```bash
PHONK_LLM_ENABLED=auto
PHONK_LLM_PROVIDER=custom
PHONK_LLM_BASE_URL=https://your-openai-compatible-provider/v1
PHONK_LLM_API_KEY=your_api_key_here
PHONK_LLM_MODEL=your_model_name
PHONK_LLM_TEMPERATURE=0.2
PHONK_LLM_TIMEOUT=60
PHONK_LLM_MAX_TOKENS=1400
```

当前项目按 OpenAI-compatible Chat Completions 接口调用模型。只要你的平台兼容 `/chat/completions`，通常都可以接。

注意：

- `.env` 已被 `.gitignore` 忽略，不要提交真实 API key。
- LLM 不会看到音频文件，只会看到 manifest、文件名、分类、评分和原因。
- 如果没有配置 LLM，工作流仍能跑，只是会跳过 LLM 审查和二次选样。

## 二开人员：整体架构

```text
phonk_midi_agent.html
  ├─ 浏览器生成 MIDI
  ├─ 浏览器播放预览
  ├─ 下载 combined / stems MIDI
  ├─ 读取 output/sample_index.json 做前端推荐
  └─ 通过 localhost API 调用本地 Python

tools/phonk_agent_server.py
  ├─ GET  /api/status
  ├─ POST /api/rescan
  └─ POST /api/workflow

tools/phonk_workflow.py
  ├─ interpret_brief
  ├─ ensure_sample_index
  ├─ select_sample_kit
  ├─ quality_review
  ├─ llm_sample_review
  ├─ auto_reselect_kit
  └─ write_session_report

tools/sample_indexer.py
  ├─ 扫描 sample/
  ├─ 分类 kick / cowbell / bass / lead / vocal / fx 等
  ├─ 结合 audio_analyzer.py 的轻量波形特征打分
  └─ 复制 sample 到 kit 文件夹

tools/audio_analyzer.py
  └─ 读取 WAV/AIFF 的时长、亮度、低频、punch、tail 等特征
```

## 二开人员：本地 API

### 启动服务

```bash
python3 ./tools/phonk_agent_server.py
```

默认端口是 `8765`。也可以指定端口：

```bash
python3 ./tools/phonk_agent_server.py 8777
```

### 检查服务

```bash
curl http://127.0.0.1:8765/api/status
```

### 重新扫描采样

```bash
curl -X POST http://127.0.0.1:8765/api/rescan
```

它会运行：

```bash
python3 ./tools/sample_indexer.py \
  --root ./sample \
  --json ./output/sample_index.json \
  --html ./output/sample_scan_report.html
```

### 运行完整工作流

```bash
curl -X POST http://127.0.0.1:8765/api/workflow \
  -H "Content-Type: application/json" \
  -d '{
    "brief": "dark drift phonk E minor 128 bpm hard kick cutting cowbell",
    "preset": "dark_drift",
    "key": "E",
    "scale": "minor",
    "bpm": 128,
    "bars": 8,
    "seed": "web-test",
    "tags": "dark,dirty,drift,hard",
    "session_id": "web_test"
  }'
```

返回里会包含：

| 字段 | 含义 |
| --- | --- |
| `report` | session HTML 报告路径 |
| `kit` | 第一轮 kit 路径 |
| `revision_kit` | 二次选样 kit 路径 |
| `llm_review` | LLM 审查 JSON 路径 |
| `auto_reselect_plan` | 二次选样计划 JSON 路径 |

## 二开人员：工作流节点说明

| 节点 | 输入 | 输出 | 作用 |
| --- | --- | --- | --- |
| `interpret_brief` | brief、key、BPM、tags | 标准化后的目标参数 | 把用户意图变成 workflow state。 |
| `ensure_sample_index` | `sample/` | session 内的 `sample_index.json` | 扫描采样并生成扫描报告。 |
| `select_sample_kit` | records、key、BPM、tags | `kit/manifest.json` | 第一轮算法选样。 |
| `quality_review` | manifest | 风险指标 | 检查低分、缺 key、缺波形特征等问题。 |
| `llm_sample_review` | manifest、算法理由 | `llm_sample_review.json` | 让 LLM 判断声音是否像一套。 |
| `auto_reselect_kit` | LLM 审查结果 | `kit_revision_2/` | 把弱项转成临时 ban list，再选一轮。 |
| `write_session_report` | 全部 state | `phonk_agent_session_report.html` | 生成人能快速审查的报告。 |

如果安装了 LangGraph，`tools/phonk_workflow.py` 会用 `StateGraph` 执行；没安装时会自动走同样节点的线性 fallback。

安装可选依赖：

```bash
python3 -m pip install -r requirements-agent.txt
```

## 常见问题

### 网页显示没有连接本地 Agent 服务

确认你是用下面命令打开的：

```bash
python3 ./tools/phonk_agent_server.py
```

如果只是双击 HTML，网页不能执行本地 Python，只能生成和下载 MIDI。

### 新采样包没有出现在推荐里

先确认文件放在：

```text
sample/
```

然后在网页里点：

```text
重新识别采样
```

### LLM 调用失败

检查 `.env`：

- `PHONK_LLM_BASE_URL` 是否带 `/v1`
- `PHONK_LLM_API_KEY` 是否正确
- `PHONK_LLM_MODEL` 是否是平台真实可用的模型 ID

### 最终应该用 `kit/` 还是 `kit_revision_2/`

优先用：

```text
kit_revision_2/
```

如果报告里显示二次选样被跳过，再用：

```text
kit/
```

## English Guide

Phonk House MIDI Agent is a local tool for quickly sketching phonk / drift phonk ideas and matching them with your own sample packs.

It has two main jobs:

- Generate, preview, and download MIDI sketches in the browser.
- Build a sample kit from your local library, then let the LLM review it and automatically create a second-pass `kit_revision_2/`.

Your audio files are not uploaded. The LLM review only receives filenames, roles, scores, and selection reasons.

### What You Use

| Goal | Where |
| --- | --- |
| Generate and preview MIDI | `phonk_midi_agent.html` |
| Download combined or stem MIDI | `导出 MIDI` / Export MIDI section |
| Rescan new sample packs | `重新识别采样` / Rescan samples |
| Run the full agent workflow | `运行 Agent 工作流` / Run Agent workflow |
| Understand why samples were chosen | `phonk_agent_session_report.html` |
| Use the final kit in FL Studio | `output/sessions/<session-id>/kit_revision_2/` |

### Quick Start

1. Put your sample packs in:

```text
sample/
```

Example:

```text
sample/
└─ My Phonk Pack/
   ├─ One Shots/
   ├─ Loops/
   └─ Drums/
```

2. Start the local web bridge:

```bash
python3 ./tools/phonk_agent_server.py
```

It opens:

```text
http://127.0.0.1:8765/phonk_midi_agent.html
```

This localhost bridge lets the HTML page call local Python scripts. If you only double-click the HTML file, MIDI generation still works, but Python actions such as rescanning samples and running the workflow will not work.

### Browser Workflow

Use the `生成参数` / Generation Parameters section first.

| Control | Meaning |
| --- | --- |
| `风格预设` | Style preset: dark drift, club phonk, aggressive, etc. |
| `主音` | Root key for MIDI and kit matching. |
| `音阶` | Scale color, usually Natural Minor. |
| `长度` | Sketch length. Start with 8 bars. |
| `BPM` | Project tempo. |
| `Seed` | Same seed reproduces the same sketch/session. |
| `能量` | Drum energy, velocity, and fills. |
| `暗度` | Darker or brighter melodic behavior. |
| `Cowbell 密度` | Cowbell hook note density. |
| `Bass 运动` | Bass movement amount. |
| `Lead 密度` | Lead answer phrase density. |
| `Swing` | 16th-note timing push/pull. |

Main buttons:

| Button | Use it when |
| --- | --- |
| `生成 MIDI 草稿` | Generate a new MIDI sketch. |
| `换一个 seed` | Keep the direction but try a new variation. |
| `播放浏览器预览` | Preview the MIDI in the browser before opening FL Studio. |
| `停止` | Stop browser playback. |

### Export MIDI

In `导出 MIDI` / Export MIDI:

| Button | Meaning |
| --- | --- |
| `下载 combined MIDI` | Download one MIDI file containing all tracks. |
| `下载 5 个分轨 MIDI` | Download Drums, Bass, Cowbell, Lead, and Chord Stab separately. |
| `复制生成摘要` | Copy the current generation settings. |

Use combined MIDI for quick listening. Use stem MIDI when arranging seriously in FL Studio.

### Build A Sample Kit

Go to `Sample Kit 推荐` / Sample Kit Recommendations.

| Button | Meaning |
| --- | --- |
| `刷新推荐` | Refresh browser-side recommendations only. |
| `复制 kit 生成命令` | Copy the old command-line kit command as a fallback. |
| `重新识别采样` | Rescan `sample/` and rebuild `output/sample_index.json`. |
| `运行 Agent 工作流` | Run the full agent: scan, select kit, LLM review, auto-reselect, report. |
| `复制工作流命令` | Copy the equivalent `phonk_workflow.py` command. |

Recommended flow:

1. Generate MIDI in the browser.
2. Preview it.
3. If the idea works, click `运行 Agent 工作流`.
4. Wait around 30-60 seconds.
5. Open the generated Session Report.
6. Use `kit_revision_2/` in FL Studio first.

### Output Files

Each workflow run creates:

```text
output/sessions/<session-id>/
├─ sample_index.json
├─ sample_scan_report.html
├─ llm_sample_review.json
├─ auto_reselect_plan.json
├─ phonk_agent_session_report.html
├─ kit/
│  ├─ manifest.json
│  ├─ kit_selection_report.html
│  └─ ...
└─ kit_revision_2/
   ├─ manifest.json
   ├─ kit_selection_report.html
   └─ ...
```

| File or folder | Purpose |
| --- | --- |
| `phonk_agent_session_report.html` | Main review report. Open this first. |
| `kit/` | First algorithmic kit selection. |
| `kit_revision_2/` | LLM-guided second-pass kit. Use this first in FL Studio. |
| `llm_sample_review.json` | Raw LLM review. |
| `auto_reselect_plan.json` | What was protected, temporarily banned, and replaced. |
| `sample_scan_report.html` | Sample scanning/classification report. |

### FL Studio Workflow

1. Generate MIDI in the browser.
2. Preview it.
3. Download stem MIDI.
4. Run the Agent workflow.
5. Open the session report.
6. Drag samples from `kit_revision_2/` into FL Studio.
7. Test `kick + bass + cowbell` first.
8. Add snare/clap, hats, lead, and FX after the core works.
9. If a sample is clearly bad, add its source path to `output/sample_preferences.json` under `banned_paths`.

### LLM Setup

Create or edit `.env`:

```bash
PHONK_LLM_ENABLED=auto
PHONK_LLM_PROVIDER=custom
PHONK_LLM_BASE_URL=https://your-openai-compatible-provider/v1
PHONK_LLM_API_KEY=your_api_key_here
PHONK_LLM_MODEL=your_model_name
PHONK_LLM_TEMPERATURE=0.2
PHONK_LLM_TIMEOUT=60
PHONK_LLM_MAX_TOKENS=1400
```

The provider must support OpenAI-compatible Chat Completions. The `.env` file is ignored by git.

### Developer Notes

Local architecture:

```text
phonk_midi_agent.html
  -> browser MIDI generation, preview, export, and UI

tools/phonk_agent_server.py
  -> localhost bridge for the HTML page
  -> GET  /api/status
  -> POST /api/rescan
  -> POST /api/workflow

tools/phonk_workflow.py
  -> graph-style agent workflow

tools/sample_indexer.py
  -> sample scanning, classification, scoring, and kit copying

tools/audio_analyzer.py
  -> lightweight WAV/AIFF feature extraction
```

Workflow nodes:

| Node | Job |
| --- | --- |
| `interpret_brief` | Convert browser/user intent into normalized workflow state. |
| `ensure_sample_index` | Scan `sample/` and write session-local index/report. |
| `select_sample_kit` | Build the first kit from algorithmic scoring. |
| `quality_review` | Flag low scores, key mismatch, missing waveform features, and missing roles. |
| `llm_sample_review` | Ask the model whether the selected samples feel like one phonk kit. |
| `auto_reselect_kit` | Turn weak sections into temporary bans and build `kit_revision_2/`. |
| `write_session_report` | Generate the final HTML report. |

Run the full API manually:

```bash
curl -X POST http://127.0.0.1:8765/api/workflow \
  -H "Content-Type: application/json" \
  -d '{
    "brief": "dark drift phonk E minor 128 bpm hard kick cutting cowbell",
    "preset": "dark_drift",
    "key": "E",
    "scale": "minor",
    "bpm": 128,
    "bars": 8,
    "seed": "web-test",
    "tags": "dark,dirty,drift,hard",
    "session_id": "web_test"
  }'
```

## Git 与本地文件

默认 `.gitignore` 会忽略：

- `sample/` 里的真实采样包
- `output/` 里的扫描报告、session、kit
- `.env` 里的 API key
- MIDI 导出文件

这样可以避免误提交商业采样包、生成产物和密钥。
