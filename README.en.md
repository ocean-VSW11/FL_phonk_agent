# Phonk MIDI Kit Agent

[![中文](https://img.shields.io/badge/语言-中文-64748b)](./README.md)
[![English](https://img.shields.io/badge/Language-English-0f766e)](./README.en.md)

Phonk MIDI Kit Agent is a local AI / LangGraph production assistant for FL Studio producers. It generates phonk / drift phonk MIDI sketches, scans your local sample packs, and recommends LLM-reviewed sample kits.

It has two main jobs:

- Generate, preview, and download MIDI sketches in the browser.
- Build a sample kit from your local library, let the LLM review it, and automatically create a second-pass `kit_revision_2/`.

Your audio files are not uploaded. The LLM review only receives filenames, roles, scores, and selection reasons.

## GitHub Repository Setup

| Item | Recommended Value |
| --- | --- |
| Repository name | `phonk-midi-kit-agent` |
| GitHub description | `AI MIDI generator and sample-kit selector for phonk / drift phonk producers using FL Studio.` |
| Topics | `phonk`, `drift-phonk`, `fl-studio`, `midi-generator`, `sample-pack`, `sample-kit`, `langgraph`, `ai-agent`, `music-ai`, `beatmaking` |
| Positioning | A local MIDI sketch generator and sample-kit selection agent for phonk producers. |

## What You Use

| Goal | Where |
| --- | --- |
| Generate and preview MIDI | `phonk_midi_agent.html` |
| Download combined or stem MIDI | `导出 MIDI` / Export MIDI section |
| Rescan new sample packs | `重新识别采样` / Rescan samples |
| Run the full agent workflow | `运行 Agent 工作流` / Run Agent workflow |
| Understand why samples were chosen | `phonk_agent_session_report.html` |
| Use the final kit in FL Studio | `output/sessions/<session-id>/kit_revision_2/` |

## Quick Start

### 1. Add Your Sample Packs

Put your sample packs in:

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

Folder names do not need to be perfectly standardized. Names such as `Kick`, `A_kick`, `heavy_kick`, `Hi hat`, and `Cowbells` are handled by the scanner as best as possible.

### 2. Start The Web App

Run this from the project root:

```bash
python3 ./tools/phonk_agent_server.py
```

It opens:

```text
http://127.0.0.1:8765/phonk_midi_agent.html
```

This server listens only on local `127.0.0.1`. It lets the browser call local Python workflows.

### 3. Generate MIDI In The Browser

Start with the `生成参数` / Generation Parameters section.

| Control | Meaning |
| --- | --- |
| `风格预设` | Style preset: dark drift, club phonk, aggressive, etc. |
| `主音` | Root key for MIDI and kit matching. |
| `音阶` | Scale color, usually Natural Minor. |
| `长度` | Sketch length. Start with 8 bars. |
| `BPM` | Project tempo. |
| `Seed` | Same seed reproduces the same sketch and kit session. |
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

### 4. Export MIDI

In `导出 MIDI` / Export MIDI:

| Button | Meaning |
| --- | --- |
| `下载 combined MIDI` | Download one MIDI file containing all tracks. |
| `下载 5 个分轨 MIDI` | Download Drums, Bass, Cowbell, Lead, and Chord Stab separately. |
| `复制生成摘要` | Copy the current generation settings. |

Use combined MIDI for quick listening. Use stem MIDI when arranging seriously in FL Studio.

### 5. Build A Sample Kit

Go to `Sample Kit 推荐` / Sample Kit Recommendations.

There are two layers:

| Area | Meaning |
| --- | --- |
| Recommendation cards | Browser-side sample suggestions based on key, BPM, preset, and tags. |
| Agent workflow | Python + LLM workflow that creates a reviewed and revised session kit. |

Main buttons:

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

## Output Files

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

## Recommended FL Studio Workflow

1. Generate MIDI in the browser.
2. Preview it.
3. Download stem MIDI.
4. Run the Agent workflow.
5. Open the session report.
6. Drag samples from `kit_revision_2/` into FL Studio.
7. Test `kick + bass + cowbell` first.
8. Add snare/clap, hats, lead, and FX after the core works.
9. If a sample is clearly bad, add its source path to `output/sample_preferences.json` under `banned_paths`.

## LLM Setup

If `.env` is configured, the browser's `运行 Agent 工作流` button will use it automatically.

Example `.env`:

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

Notes:

- Do not commit real API keys.
- The LLM does not receive audio files.
- Without LLM configuration, the workflow still runs, but skips LLM review and automatic second-pass reselect.

## Developer Notes: Architecture

```text
phonk_midi_agent.html
  ├─ browser MIDI generation
  ├─ browser preview playback
  ├─ combined / stem MIDI export
  ├─ browser-side recommendation from output/sample_index.json
  └─ localhost API calls into local Python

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
  ├─ scan sample/
  ├─ classify kick / cowbell / bass / lead / vocal / fx, etc.
  ├─ score samples with lightweight features from audio_analyzer.py
  └─ copy selected samples into kit folders

tools/audio_analyzer.py
  └─ read WAV/AIFF duration, brightness, low-end weight, punch, and tail features
```

## Developer Notes: Local API

### Start The Server

```bash
python3 ./tools/phonk_agent_server.py
```

Default port is `8765`. You can also pass another port:

```bash
python3 ./tools/phonk_agent_server.py 8777
```

### Check Status

```bash
curl http://127.0.0.1:8765/api/status
```

### Rescan Samples

```bash
curl -X POST http://127.0.0.1:8765/api/rescan
```

This runs:

```bash
python3 ./tools/sample_indexer.py \
  --root ./sample \
  --json ./output/sample_index.json \
  --html ./output/sample_scan_report.html
```

### Run The Full Workflow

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

The response includes:

| Field | Meaning |
| --- | --- |
| `report` | Session HTML report path. |
| `kit` | First-pass kit path. |
| `revision_kit` | Second-pass kit path. |
| `llm_review` | LLM review JSON path. |
| `auto_reselect_plan` | Auto-reselect plan JSON path. |

## Developer Notes: Workflow Nodes

| Node | Input | Output | Job |
| --- | --- | --- | --- |
| `interpret_brief` | brief, key, BPM, tags | normalized target parameters | Convert user intent into workflow state. |
| `ensure_sample_index` | `sample/` | session-local `sample_index.json` | Scan samples and write scan report. |
| `select_sample_kit` | records, key, BPM, tags | `kit/manifest.json` | First-pass algorithmic kit selection. |
| `quality_review` | manifest | risk metrics | Check low scores, key mismatch, missing waveform features, and missing roles. |
| `llm_sample_review` | manifest, algorithm reasons | `llm_sample_review.json` | Ask the LLM whether the selected sounds feel like one phonk kit. |
| `auto_reselect_kit` | LLM review result | `kit_revision_2/` | Convert weak sections into temporary bans and select again. |
| `write_session_report` | full workflow state | `phonk_agent_session_report.html` | Generate a human-readable review report. |

If LangGraph is installed, `tools/phonk_workflow.py` uses `StateGraph`. If not, it runs the same nodes through a linear fallback.

Optional install:

```bash
python3 -m pip install -r requirements-agent.txt
```

## Troubleshooting

### The page says the local Agent service is not connected

Start the app with:

```bash
python3 ./tools/phonk_agent_server.py
```

If you only double-click the HTML file, it cannot execute local Python scripts.

### New sample packs do not show up

Make sure they are inside:

```text
sample/
```

Then click:

```text
重新识别采样
```

### LLM calls fail

Check `.env`:

- `PHONK_LLM_BASE_URL` should usually include `/v1`.
- `PHONK_LLM_API_KEY` must be valid.
- `PHONK_LLM_MODEL` must be the exact model ID supported by your provider/account.

### Should I use `kit/` or `kit_revision_2/`?

Use:

```text
kit_revision_2/
```

If second-pass reselect was skipped, use:

```text
kit/
```

## Git And Local Files

The default `.gitignore` ignores:

- real sample packs under `sample/`
- generated reports, sessions, and kits under `output/`
- API keys in `.env`
- exported MIDI files

This helps prevent accidentally committing commercial sample packs, generated artifacts, or secrets.
