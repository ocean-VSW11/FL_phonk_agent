#!/usr/bin/env python3
"""LangGraph-style workflow for building a phonk production session.

The workflow keeps the current dependency-free scanner usable. If LangGraph is
installed, nodes run through StateGraph. If not, the same nodes run linearly so
the local agent still works on a plain Python install.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, TypedDict

from sample_indexer import (
    SampleRecord,
    load_preferences,
    make_kit,
    render_report,
    role_stats,
    scan_samples,
    set_analysis_seconds,
    write_json,
)
from project_config import sample_root


DEFAULT_TAGS = {"dark", "dirty", "drift"}
DEFAULT_KEY = "E"
DEFAULT_BPM = 128
ENV_PATH = Path(".env")

STYLE_TAGS = {
    "dark": {"dark", "黑暗", "阴暗"},
    "dirty": {"dirty", "distorted", "dist", "脏", "失真"},
    "drift": {"drift", "漂移", "车"},
    "hard": {"hard", "heavy", "aggressive", "暴力", "硬", "重"},
    "clean": {"clean", "干净"},
    "memphis": {"memphis", "孟菲斯"},
    "brazilian": {"brazilian", "巴西"},
    "club": {"club", "house", "dance", "舞曲"},
    "vinyl": {"vinyl", "lofi", "唱片"},
}


class PhonkWorkflowState(TypedDict, total=False):
    brief: str
    root: str
    out_dir: str
    session_id: str
    session_dir: str
    key: str
    bpm: int
    preset: str
    tags: list[str]
    seed: str
    analysis_seconds: float
    use_audio: bool
    index_json: str
    scan_report: str
    cache_path: str
    preferences_path: str
    kit_dir: str
    kit_report: str
    total_samples: int
    role_counts: dict[str, int]
    manifest: list[dict[str, Any]]
    review: dict[str, Any]
    llm_review: dict[str, Any]
    llm_review_path: str
    reselect_plan: dict[str, Any]
    reselect_plan_path: str
    revised_kit_dir: str
    revised_kit_report: str
    revised_manifest: list[dict[str, Any]]
    report_path: str
    engine: str
    messages: list[str]
    _records: list[SampleRecord]


def html_escape(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def load_env_file(path: Path = ENV_PATH) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def env_bool_mode(name: str, default: str = "auto") -> str:
    value = os.environ.get(name, default).strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return "on"
    if value in {"0", "false", "no", "off"}:
        return "off"
    return "auto"


def provider_default_base_url(provider: str) -> str:
    defaults = {
        "openai": "https://api.openai.com/v1",
        "deepseek": "https://api.deepseek.com",
        "moonshot": "https://api.moonshot.cn/v1",
        "siliconflow": "https://api.siliconflow.cn/v1",
        "openrouter": "https://openrouter.ai/api/v1",
        "groq": "https://api.groq.com/openai/v1",
        "volcengine": "https://ark.cn-beijing.volces.com/api/v3",
        "zhipu": "https://open.bigmodel.cn/api/paas/v4",
    }
    return defaults.get(provider.lower(), "")


def llm_config_from_env() -> dict[str, Any]:
    provider = os.environ.get("PHONK_LLM_PROVIDER", "custom").strip().lower() or "custom"
    base_url = os.environ.get("PHONK_LLM_BASE_URL", "").strip() or provider_default_base_url(provider)
    api_key = os.environ.get("PHONK_LLM_API_KEY", "").strip()
    model = os.environ.get("PHONK_LLM_MODEL", "").strip()
    enabled = env_bool_mode("PHONK_LLM_ENABLED", "auto")
    try:
        temperature = float(os.environ.get("PHONK_LLM_TEMPERATURE", "0.2"))
    except ValueError:
        temperature = 0.2
    try:
        timeout = float(os.environ.get("PHONK_LLM_TIMEOUT", "60"))
    except ValueError:
        timeout = 60.0
    try:
        max_tokens = int(os.environ.get("PHONK_LLM_MAX_TOKENS", "1400"))
    except ValueError:
        max_tokens = 1400
    return {
        "enabled": enabled,
        "provider": provider,
        "base_url": base_url,
        "api_key": api_key,
        "model": model,
        "temperature": temperature,
        "timeout": timeout,
        "max_tokens": max_tokens,
    }


def should_use_llm(config: dict[str, Any]) -> tuple[bool, str]:
    if config["enabled"] == "off":
        return False, "PHONK_LLM_ENABLED=off"
    missing = [key for key in ("api_key", "base_url", "model") if not config.get(key)]
    if missing:
        reason = "missing " + ", ".join(f"PHONK_LLM_{key.upper()}" for key in missing)
        if config["enabled"] == "on":
            return True, reason
        return False, reason
    return True, "configured"


def slugify(text: str, fallback: str = "phonk-session") -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or fallback


def normalize_key(note: str, accidental: str | None = None) -> str:
    key = note.upper()
    if accidental:
        accidental = accidental.lower()
        if accidental in {"#", "sharp"}:
            key += "#"
        elif accidental in {"b", "flat"}:
            key += "b"
    aliases = {"DB": "C#", "EB": "D#", "GB": "F#", "AB": "G#", "BB": "A#"}
    return aliases.get(key.upper(), key)


def detect_tags(brief: str) -> set[str]:
    lowered = brief.lower()
    tags = set(DEFAULT_TAGS)
    for tag, aliases in STYLE_TAGS.items():
        if any(alias.lower() in lowered for alias in aliases):
            tags.add(tag)
    if "clean" in tags and "dirty" in tags:
        tags.discard("clean")
    return tags


def parse_brief(brief: str, key: str | None, bpm: int | None, preset: str | None, tags: set[str] | None) -> dict[str, Any]:
    parsed_tags = detect_tags(brief)
    if tags:
        parsed_tags.update(tag.strip().lower() for tag in tags if tag.strip())

    parsed_bpm = bpm or DEFAULT_BPM
    bpm_match = re.search(r"\b([89]\d|1[0-7]\d|180)\s*(?:bpm|拍|速度)?\b", brief, re.IGNORECASE)
    if bpm is None and bpm_match:
        parsed_bpm = int(bpm_match.group(1))

    parsed_key = normalize_key(key, None) if key else DEFAULT_KEY
    key_match = re.search(r"\b([A-Ga-g])\s*(#|b|sharp|flat)?\s*(?:minor|major|min|maj|m|小调|大调)?\b", brief)
    if key is None and key_match:
        parsed_key = normalize_key(key_match.group(1), key_match.group(2))

    lowered = brief.lower()
    parsed_preset = preset or "drift_phonk"
    if "house" in lowered or "club" in parsed_tags:
        parsed_preset = "phonk_house"
    elif "brazilian" in parsed_tags:
        parsed_preset = "brazilian_phonk"
    elif "memphis" in parsed_tags:
        parsed_preset = "memphis_phonk"

    return {
        "key": parsed_key,
        "bpm": parsed_bpm,
        "preset": parsed_preset,
        "tags": sorted(parsed_tags),
    }


def interpret_brief(state: PhonkWorkflowState) -> PhonkWorkflowState:
    brief = state.get("brief", "")
    cli_tags = set(state.get("tags", []))
    parsed = parse_brief(brief, state.get("key"), state.get("bpm"), state.get("preset"), cli_tags)
    session_id = state.get("session_id") or f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{slugify(brief)}"
    out_dir = str(Path(state.get("out_dir", "output/sessions")))
    session_dir = str(Path(out_dir) / session_id)
    messages = list(state.get("messages", []))
    messages.append(f"Parsed brief as {parsed['preset']}, {parsed['key']} minor, {parsed['bpm']} BPM.")
    return {
        **state,
        **parsed,
        "session_id": session_id,
        "session_dir": session_dir,
        "seed": state.get("seed") or session_id,
        "messages": messages,
    }


def ensure_sample_index(state: PhonkWorkflowState) -> PhonkWorkflowState:
    root = Path(state.get("root", "sample")).resolve()
    if not root.exists():
        raise SystemExit(f"Sample root not found: {root}")

    session_dir = Path(state["session_dir"])
    session_dir.mkdir(parents=True, exist_ok=True)
    index_json = session_dir / "sample_index.json"
    scan_report = session_dir / "sample_scan_report.html"
    cache_path = Path("output/audio_feature_cache.json")
    preferences_path = Path("output/sample_preferences.json")

    audio_cache: dict[str, Any] = {}
    if cache_path.exists():
        try:
            audio_cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            audio_cache = {}

    set_analysis_seconds(float(state.get("analysis_seconds", 2.0)))
    updated_cache: dict[str, Any] = {}
    records = scan_samples(root, audio_cache=audio_cache, updated_cache=updated_cache, analyze_audio=state.get("use_audio", True))
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(updated_cache, ensure_ascii=False, indent=2), encoding="utf-8")
    write_json(records, index_json)
    render_report(records, scan_report, root)

    counts = dict(role_stats(records).most_common())
    messages = list(state.get("messages", []))
    messages.append(f"Scanned {len(records)} audio files from {root}.")
    return {
        **state,
        "root": str(root),
        "index_json": str(index_json),
        "scan_report": str(scan_report),
        "cache_path": str(cache_path),
        "preferences_path": str(preferences_path),
        "total_samples": len(records),
        "role_counts": counts,
        "_records": records,
        "messages": messages,
    }


def select_sample_kit(state: PhonkWorkflowState) -> PhonkWorkflowState:
    records = state.get("_records", [])
    if not records:
        raise SystemExit("No sample records available. Scan samples before selecting a kit.")
    kit_dir = Path(state["session_dir"]) / "kit"
    preferences = load_preferences(Path(state["preferences_path"]))
    manifest = make_kit(
        records,
        kit_dir,
        state.get("key"),
        state.get("bpm"),
        set(state.get("tags", [])),
        state.get("seed", state["session_id"]),
        preferences,
    )
    messages = list(state.get("messages", []))
    messages.append(f"Selected {len(manifest)} kit files into {kit_dir}.")
    return {
        **state,
        "kit_dir": str(kit_dir),
        "kit_report": str(kit_dir / "kit_selection_report.html"),
        "manifest": manifest,
        "messages": messages,
    }


def quality_review(state: PhonkWorkflowState) -> PhonkWorkflowState:
    manifest = state.get("manifest", [])
    required_sections = {"kick", "snare_clap", "hat", "cowbell", "bass"}
    section_counts = Counter(str(item.get("section", "")) for item in manifest)
    scores = []
    no_waveform = []
    key_mismatches = []
    low_scores = []

    for item in manifest:
        try:
            score = float(item.get("score", 0))
        except (TypeError, ValueError):
            score = 0.0
        scores.append(score)
        why = " ".join(str(part) for part in item.get("why", []))
        if "no waveform features" in why:
            no_waveform.append(item)
        if "key mismatch" in why:
            key_mismatches.append(item)
        if score < 8:
            low_scores.append(item)

    missing = sorted(section for section in required_sections if section_counts.get(section, 0) == 0)
    average_score = round(sum(scores) / len(scores), 2) if scores else 0.0
    risks = []
    actions = []
    if missing:
        risks.append(f"缺少核心分组：{', '.join(missing)}")
        actions.append("补充对应文件夹或在 sample_indexer.py 的同义词表里加入你的命名。")
    if low_scores:
        risks.append(f"{len(low_scores)} 个候选评分低于 8，需要重点试听。")
        actions.append("把明显不合适的 source 路径加入 output/sample_preferences.json 的 banned_paths。")
    if no_waveform:
        risks.append(f"{len(no_waveform)} 个文件没有可用波形特征，多半是 mp3/flac/ogg 或解析失败。")
        actions.append("关键 one-shot 建议优先使用 WAV，方便分析 punch、低频和尾巴。")
    if key_mismatches:
        risks.append(f"{len(key_mismatches)} 个旋律/loop 候选与目标 key 不完全一致。")
        actions.append("旋律类素材进 FL 后先确认 pitch，必要时转调再用。")
    if not risks:
        risks.append("未发现明显结构性问题，但最终仍需要在 FL 里试听音色质感。")
        actions.append("先把 kick、bass、cowbell 三件套放进 FL，确认它们是否同一套质感。")

    review = {
        "average_score": average_score,
        "section_counts": dict(section_counts),
        "low_score_count": len(low_scores),
        "no_waveform_count": len(no_waveform),
        "key_mismatch_count": len(key_mismatches),
        "risks": risks,
        "actions": actions,
    }
    messages = list(state.get("messages", []))
    messages.append(f"Quality review average score: {average_score}.")
    return {**state, "review": review, "messages": messages}


def compact_manifest_for_llm(manifest: list[dict[str, Any]]) -> list[dict[str, Any]]:
    compact = []
    for item in manifest:
        compact.append(
            {
                "section": item.get("section", ""),
                "role": item.get("role", ""),
                "file": Path(str(item.get("source", ""))).name,
                "source": item.get("source", ""),
                "score": item.get("score", ""),
                "key": item.get("key", ""),
                "bpm": item.get("bpm", ""),
                "why": item.get("why", []),
            }
        )
    return compact


def extract_json_object(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else {"raw": parsed}
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        parsed = json.loads(cleaned[start : end + 1])
        return parsed if isinstance(parsed, dict) else {"raw": parsed}
    raise ValueError("LLM response did not contain a JSON object")


def chat_completions_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def call_openai_compatible_chat(config: dict[str, Any], messages: list[dict[str, str]]) -> dict[str, Any]:
    payload = {
        "model": config["model"],
        "messages": messages,
        "temperature": config["temperature"],
        "max_tokens": config["max_tokens"],
        "response_format": {"type": "json_object"},
    }

    def post(body: dict[str, Any]) -> dict[str, Any]:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            chat_completions_url(config["base_url"]),
            data=data,
            method="POST",
            headers={
                "Authorization": f"Bearer {config['api_key']}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=config["timeout"]) as response:
            text = response.read().decode("utf-8", errors="replace")
            try:
                return json.loads(text)
            except json.JSONDecodeError as exc:
                content_type = response.headers.get("content-type", "")
                preview = text[:500].replace("\n", " ")
                raise RuntimeError(
                    f"Provider returned non-JSON response from {chat_completions_url(config['base_url'])}. "
                    f"Content-Type: {content_type}. Body starts with: {preview}"
                ) from exc

    try:
        response_payload = post(payload)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        if exc.code not in {400, 422} or "response_format" not in body:
            raise RuntimeError(f"HTTP {exc.code}: {body[:1200]}") from exc
        payload.pop("response_format", None)
        response_payload = post(payload)
    content = response_payload["choices"][0]["message"]["content"]
    return extract_json_object(content)


def build_llm_messages(state: PhonkWorkflowState) -> list[dict[str, str]]:
    payload = {
        "brief": state.get("brief", ""),
        "target": {
            "preset": state.get("preset", ""),
            "key": state.get("key", ""),
            "bpm": state.get("bpm", ""),
            "tags": state.get("tags", []),
        },
        "algorithm_review": state.get("review", {}),
        "selected_samples": compact_manifest_for_llm(state.get("manifest", [])),
    }
    system = (
        "你是一个专门做 phonk house / drift phonk 的制作人助理。"
        "你的任务不是赞美结果，而是挑刺：判断 kick、bass、cowbell、hat、snare/clap 是否像同一套质感，"
        "哪些素材可能太亮、太软、太干净、尾巴太长、key 或 BPM 风险太大。"
        "只根据给定的文件名、分组、算法评分和 why 字段判断；不要假装听到了真实音频。"
        "必须输出严格 JSON。"
    )
    user = (
        "请审查这套 phonk kit。返回 JSON，字段必须包含："
        "status, overall_fit_score, verdict, core_combo, weak_sections, replace_candidates, suggested_bans, next_actions。"
        "overall_fit_score 是 0-100。"
        "core_combo 包含 kick, bass, cowbell, reason。"
        "replace_candidates 每项包含 section, file, source, reason, priority。"
        "suggested_bans 是你建议加入 banned_paths 的 source 列表。"
        "next_actions 是给 FL Studio 制作人的具体下一步。"
        "\n\n输入数据：\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def llm_sample_review(state: PhonkWorkflowState) -> PhonkWorkflowState:
    config = llm_config_from_env()
    use_llm, reason = should_use_llm(config)
    session_dir = Path(state["session_dir"])
    review_path = session_dir / "llm_sample_review.json"
    messages = list(state.get("messages", []))

    if not use_llm:
        llm_review = {
            "status": "skipped",
            "provider": config["provider"],
            "reason": reason,
            "overall_fit_score": None,
            "verdict": "LLM review skipped because no provider is configured.",
            "core_combo": {},
            "weak_sections": [],
            "replace_candidates": [],
            "suggested_bans": [],
            "next_actions": ["Fill .env with PHONK_LLM_BASE_URL, PHONK_LLM_API_KEY, and PHONK_LLM_MODEL to enable this node."],
        }
        review_path.write_text(json.dumps(llm_review, ensure_ascii=False, indent=2), encoding="utf-8")
        messages.append(f"LLM sample review skipped: {reason}.")
        return {**state, "llm_review": llm_review, "llm_review_path": str(review_path), "messages": messages}

    if reason.startswith("missing"):
        llm_review = {
            "status": "error",
            "provider": config["provider"],
            "reason": reason,
            "overall_fit_score": None,
            "verdict": "LLM review was required but provider settings are incomplete.",
            "core_combo": {},
            "weak_sections": [],
            "replace_candidates": [],
            "suggested_bans": [],
            "next_actions": ["Complete .env or set PHONK_LLM_ENABLED=auto/off."],
        }
        review_path.write_text(json.dumps(llm_review, ensure_ascii=False, indent=2), encoding="utf-8")
        messages.append(f"LLM sample review failed before request: {reason}.")
        return {**state, "llm_review": llm_review, "llm_review_path": str(review_path), "messages": messages}

    try:
        llm_review = call_openai_compatible_chat(config, build_llm_messages(state))
        llm_review.setdefault("status", "ok")
        llm_review["provider"] = config["provider"]
        llm_review["model"] = config["model"]
        messages.append(f"LLM sample review completed with {config['provider']} / {config['model']}.")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:1200]
        llm_review = {
            "status": "error",
            "provider": config["provider"],
            "model": config["model"],
            "reason": f"HTTP {exc.code}: {body}",
            "overall_fit_score": None,
            "verdict": "LLM provider request failed.",
            "core_combo": {},
            "weak_sections": [],
            "replace_candidates": [],
            "suggested_bans": [],
            "next_actions": ["Check .env base URL, model name, quota, and API key."],
        }
        messages.append(f"LLM sample review error: HTTP {exc.code}.")
    except Exception as exc:
        llm_review = {
            "status": "error",
            "provider": config["provider"],
            "model": config["model"],
            "reason": str(exc),
            "overall_fit_score": None,
            "verdict": "LLM review failed locally.",
            "core_combo": {},
            "weak_sections": [],
            "replace_candidates": [],
            "suggested_bans": [],
            "next_actions": ["Inspect llm_sample_review.json and provider settings."],
        }
        messages.append(f"LLM sample review error: {exc}.")

    review_path.write_text(json.dumps(llm_review, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**state, "llm_review": llm_review, "llm_review_path": str(review_path), "messages": messages}


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def extract_section_names(items: Any) -> set[str]:
    sections: set[str] = set()
    for item in as_list(items):
        if isinstance(item, dict):
            section = str(item.get("section", "")).strip()
            if section:
                sections.add(section)
        elif isinstance(item, str):
            match = re.search(r"\b(kick|snare_clap|hat|cowbell|bass|lead_synth|fx|loops_optional)\b", item)
            if match:
                sections.add(match.group(1))
    return sections


def collect_protected_filenames(llm_review: dict[str, Any]) -> set[str]:
    protected = set()
    core_combo = llm_review.get("core_combo", {})
    if not isinstance(core_combo, dict):
        return protected
    for key in ("kick", "bass", "cowbell"):
        value = core_combo.get(key)
        if isinstance(value, str) and value.strip():
            protected.add(Path(value.strip()).name)
    return protected


def find_manifest_sources_by_text(manifest: list[dict[str, Any]], text: str) -> set[str]:
    found: set[str] = set()
    if not text:
        return found
    lowered = text.lower()
    for item in manifest:
        source = str(item.get("source", ""))
        filename = Path(source).name
        target = str(item.get("target", ""))
        if source and (source.lower() in lowered or filename.lower() in lowered or Path(target).name.lower() in lowered):
            found.add(source)
    return found


def build_reselect_plan(state: PhonkWorkflowState) -> dict[str, Any]:
    llm_review = state.get("llm_review", {})
    manifest = state.get("manifest", [])
    status = str(llm_review.get("status", "")).lower()
    weak_sections = extract_section_names(llm_review.get("weak_sections", []))
    weak_sections.update(extract_section_names(llm_review.get("replace_candidates", [])))
    protected_filenames = collect_protected_filenames(llm_review)
    protected_sources = {
        str(item.get("source", ""))
        for item in manifest
        if Path(str(item.get("source", ""))).name in protected_filenames
    }

    banned_sources: set[str] = set()
    for item in as_list(llm_review.get("suggested_bans", [])):
        if isinstance(item, dict):
            for key in ("source", "path", "file"):
                banned_sources.update(find_manifest_sources_by_text(manifest, str(item.get(key, ""))))
        else:
            banned_sources.update(find_manifest_sources_by_text(manifest, str(item)))

    for item in as_list(llm_review.get("replace_candidates", [])):
        if isinstance(item, dict):
            for key in ("source", "file"):
                banned_sources.update(find_manifest_sources_by_text(manifest, str(item.get(key, ""))))
        else:
            banned_sources.update(find_manifest_sources_by_text(manifest, str(item)))

    for item in manifest:
        source = str(item.get("source", ""))
        section = str(item.get("section", ""))
        if section in weak_sections and source not in protected_sources:
            banned_sources.add(source)

    banned_sources.difference_update(protected_sources)
    if not banned_sources and status in {"", "ok", "good", "passed", "skipped", "error"}:
        return {
            "status": "skipped",
            "reason": f"LLM did not provide mappable replacement sources: {status or 'empty'}",
            "weak_sections": sorted(weak_sections),
            "protected_sources": sorted(protected_sources),
            "banned_sources": [],
            "changed_sections": {},
        }

    return {
        "status": "ready" if banned_sources else "skipped",
        "reason": "LLM requested replacements; weak sections were converted into temporary bans." if banned_sources else "No concrete sources could be mapped from LLM review.",
        "weak_sections": sorted(weak_sections),
        "protected_sources": sorted(protected_sources),
        "banned_sources": sorted(banned_sources),
        "changed_sections": {},
    }


def compare_manifests(original: list[dict[str, Any]], revised: list[dict[str, Any]]) -> dict[str, Any]:
    sections = sorted({str(item.get("section", "")) for item in original + revised if item.get("section")})
    changed_sections: dict[str, Any] = {}
    for section in sections:
        before = [str(item.get("source", "")) for item in original if item.get("section") == section]
        after = [str(item.get("source", "")) for item in revised if item.get("section") == section]
        reused = sorted(set(before).intersection(after))
        added = [source for source in after if source not in set(before)]
        removed = [source for source in before if source not in set(after)]
        if added or removed:
            changed_sections[section] = {
                "before_count": len(before),
                "after_count": len(after),
                "reused_count": len(reused),
                "added": added,
                "removed": removed,
            }
    return changed_sections


def auto_reselect_kit(state: PhonkWorkflowState) -> PhonkWorkflowState:
    plan = build_reselect_plan(state)
    plan_path = Path(state["session_dir"]) / "auto_reselect_plan.json"
    messages = list(state.get("messages", []))

    if plan["status"] != "ready":
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        messages.append(f"Auto reselect skipped: {plan['reason']}.")
        return {**state, "reselect_plan": plan, "reselect_plan_path": str(plan_path), "messages": messages}

    banned_sources = set(plan.get("banned_sources", []))
    records = [record for record in state.get("_records", []) if record.path not in banned_sources]
    preferences = load_preferences(Path(state["preferences_path"]))
    reselect_preferences = json.loads(json.dumps(preferences, ensure_ascii=False))
    reselect_preferences["banned_paths"] = sorted(set(reselect_preferences.get("banned_paths", [])).union(banned_sources))

    revised_kit_dir = Path(state["session_dir"]) / "kit_revision_2"
    revised_manifest = make_kit(
        records,
        revised_kit_dir,
        state.get("key"),
        state.get("bpm"),
        set(state.get("tags", [])),
        f"{state.get('seed', state['session_id'])}-revision-2",
        reselect_preferences,
    )
    plan["status"] = "completed"
    plan["changed_sections"] = compare_manifests(state.get("manifest", []), revised_manifest)
    plan["revised_kit_dir"] = str(revised_kit_dir)
    plan["revised_manifest_count"] = len(revised_manifest)
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    messages.append(
        f"Auto reselect completed: banned {len(banned_sources)} sources and created {len(revised_manifest)} files in {revised_kit_dir}."
    )
    return {
        **state,
        "reselect_plan": plan,
        "reselect_plan_path": str(plan_path),
        "revised_kit_dir": str(revised_kit_dir),
        "revised_kit_report": str(revised_kit_dir / "kit_selection_report.html"),
        "revised_manifest": revised_manifest,
        "messages": messages,
    }


def render_session_report(state: PhonkWorkflowState) -> str:
    manifest = state.get("manifest", [])
    review = state.get("review", {})
    llm_review = state.get("llm_review", {})
    llm_score = llm_review.get("overall_fit_score")
    llm_score_label = "n/a" if llm_score is None or llm_score == "" else llm_score
    reselect_plan = state.get("reselect_plan", {})
    revised_manifest = state.get("revised_manifest", [])
    reselect_status = reselect_plan.get("status", "none")
    role_counts = state.get("role_counts", {})
    top_roles = "".join(
        f"<tr><td>{html_escape(role)}</td><td>{count}</td></tr>"
        for role, count in list(role_counts.items())[:18]
    )
    manifest_rows = []
    for item in manifest:
        why = "; ".join(str(part) for part in item.get("why", []))
        score = item.get("score", "")
        try:
            score_float = float(score)
        except (TypeError, ValueError):
            score_float = 0.0
        score_class = "ok" if score_float >= 11 else "warn" if score_float >= 8 else "bad"
        manifest_rows.append(
            f"""
            <tr data-section="{html_escape(item.get('section', ''))}" data-score="{html_escape(score)}">
              <td>{html_escape(item.get("section", ""))}</td>
              <td><span class="badge {score_class}">{html_escape(score)}</span></td>
              <td>{html_escape(item.get("role", ""))}</td>
              <td>{html_escape(Path(str(item.get("target", ""))).name)}</td>
              <td>{html_escape(item.get("key", ""))}</td>
              <td>{html_escape(item.get("bpm", ""))}</td>
              <td>{html_escape(why)}</td>
              <td class="path">{html_escape(item.get("source", ""))}</td>
            </tr>
            """
        )

    risks = "".join(f"<li>{html_escape(risk)}</li>" for risk in review.get("risks", []))
    actions = "".join(f"<li>{html_escape(action)}</li>" for action in review.get("actions", []))
    llm_weak_sections = "".join(f"<li>{html_escape(item)}</li>" for item in llm_review.get("weak_sections", []))
    llm_next_actions = "".join(f"<li>{html_escape(item)}</li>" for item in llm_review.get("next_actions", []))
    llm_bans = "".join(f"<li class='path'>{html_escape(item)}</li>" for item in llm_review.get("suggested_bans", []))
    replace_rows = []
    for item in llm_review.get("replace_candidates", []):
        replace_rows.append(
            f"""
            <tr>
              <td>{html_escape(item.get("priority", ""))}</td>
              <td>{html_escape(item.get("section", ""))}</td>
              <td>{html_escape(item.get("file", ""))}</td>
              <td>{html_escape(item.get("reason", ""))}</td>
              <td class="path">{html_escape(item.get("source", ""))}</td>
            </tr>
            """
        )
    changed_rows = []
    for section, item in reselect_plan.get("changed_sections", {}).items():
        added = "<br>".join(html_escape(Path(source).name) for source in item.get("added", []))
        removed = "<br>".join(html_escape(Path(source).name) for source in item.get("removed", []))
        changed_rows.append(
            f"""
            <tr>
              <td>{html_escape(section)}</td>
              <td>{html_escape(item.get("before_count", 0))} -> {html_escape(item.get("after_count", 0))}</td>
              <td>{html_escape(item.get("reused_count", 0))}</td>
              <td>{added or "无"}</td>
              <td>{removed or "无"}</td>
            </tr>
            """
        )
    reselect_bans = "".join(f"<li class='path'>{html_escape(source)}</li>" for source in reselect_plan.get("banned_sources", []))
    reselect_protected = "".join(f"<li class='path'>{html_escape(source)}</li>" for source in reselect_plan.get("protected_sources", []))
    revised_manifest_rows = []
    for item in revised_manifest:
        why = "; ".join(str(part) for part in item.get("why", []))
        revised_manifest_rows.append(
            f"""
            <tr data-section="{html_escape(item.get('section', ''))}">
              <td>{html_escape(item.get("section", ""))}</td>
              <td>{html_escape(item.get("score", ""))}</td>
              <td>{html_escape(item.get("role", ""))}</td>
              <td>{html_escape(Path(str(item.get("target", ""))).name)}</td>
              <td>{html_escape(item.get("key", ""))}</td>
              <td>{html_escape(item.get("bpm", ""))}</td>
              <td>{html_escape(why)}</td>
              <td class="path">{html_escape(item.get("source", ""))}</td>
            </tr>
            """
        )
    core_combo = llm_review.get("core_combo", {})
    messages = "".join(f"<li>{html_escape(message)}</li>" for message in state.get("messages", []))
    tags = ", ".join(state.get("tags", []))
    command = (
        "python3 ./tools/phonk_workflow.py "
        f"--brief \"{state.get('brief', '')}\" "
        f"--root \"{state.get('root', 'sample')}\" "
        f"--out \"{state.get('out_dir', 'output/sessions')}\" "
        f"--seed \"{state.get('seed', '')}\""
    )
    created = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Phonk Agent Session Report</title>
  <style>
    :root {{
      --bg: #f6f7f9;
      --panel: #ffffff;
      --text: #17202a;
      --muted: #657281;
      --line: #d8dee6;
      --soft: #eef3f7;
      --accent: #0f766e;
      --good: #17643a;
      --warn: #8a5a00;
      --bad: #9f2f24;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: var(--bg); color: var(--text); font-size: 14px; line-height: 1.5; }}
    header {{ background: #111827; color: #fff; padding: 28px; }}
    header h1 {{ margin: 0 0 8px; font-size: 28px; letter-spacing: 0; }}
    header p {{ margin: 0; color: #cbd5e1; max-width: 980px; }}
    nav {{ display: flex; gap: 8px; flex-wrap: wrap; margin-top: 18px; }}
    nav a {{ color: #fff; text-decoration: none; border: 1px solid rgba(255,255,255,.24); border-radius: 6px; padding: 7px 10px; }}
    main {{ max-width: 1380px; margin: 0 auto; padding: 22px; }}
    section {{ margin: 16px 0; }}
    h2 {{ font-size: 18px; margin: 0 0 10px; }}
    .grid {{ display: grid; grid-template-columns: repeat(12, 1fr); gap: 12px; }}
    .card {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 16px; box-shadow: 0 8px 20px rgba(17, 24, 39, .05); }}
    .span-3 {{ grid-column: span 3; }}
    .span-4 {{ grid-column: span 4; }}
    .span-6 {{ grid-column: span 6; }}
    .span-8 {{ grid-column: span 8; }}
    .span-12 {{ grid-column: span 12; }}
    .metric {{ font-size: 28px; font-weight: 800; margin-top: 2px; }}
    .muted {{ color: var(--muted); }}
    table {{ width: 100%; border-collapse: collapse; background: #fff; border: 1px solid var(--line); }}
    th, td {{ padding: 9px 10px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }}
    th {{ background: var(--soft); font-size: 12px; text-transform: uppercase; color: #3d4856; }}
    tr[hidden] {{ display: none; }}
    .path, code {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12px; }}
    .path {{ word-break: break-all; }}
    .badge {{ display: inline-block; min-width: 52px; text-align: center; border-radius: 999px; padding: 3px 8px; font-weight: 800; }}
    .ok {{ color: var(--good); background: #e8f5ee; }}
    .warn {{ color: var(--warn); background: #fff3d6; }}
    .bad {{ color: var(--bad); background: #fdece9; }}
    .flow {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; }}
    .step {{ border: 1px solid var(--line); background: #fff; border-radius: 8px; padding: 12px; min-height: 86px; }}
    .step b {{ display: block; margin-bottom: 6px; }}
    .toolbar {{ display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }}
    input, select, button {{ min-height: 38px; border: 1px solid var(--line); border-radius: 6px; padding: 8px 10px; background: #fff; color: var(--text); }}
    input {{ flex: 1; min-width: 240px; }}
    button {{ cursor: pointer; font-weight: 700; }}
    pre {{ margin: 0; white-space: pre-wrap; word-break: break-word; background: #0f172a; color: #e2e8f0; border-radius: 8px; padding: 12px; }}
    details {{ border: 1px solid var(--line); border-radius: 8px; background: #fff; overflow: hidden; }}
    summary {{ cursor: pointer; background: var(--soft); padding: 12px 14px; font-weight: 800; }}
    details > div {{ padding: 14px; }}
    @media (max-width: 900px) {{
      .span-3, .span-4, .span-6, .span-8, .span-12 {{ grid-column: span 12; }}
      .flow {{ grid-template-columns: 1fr; }}
      main {{ padding: 14px; }}
    }}
  </style>
</head>
<body>
  <header>
    <h1>Phonk Agent Session Report</h1>
    <p>一句话结论：这次已经按 <b>{html_escape(state.get("key"))} minor / {html_escape(state.get("bpm"))} BPM / {html_escape(state.get("preset"))}</b> 生成了一个可审查的采样 kit，并完成基础质量复盘。</p>
    <nav>
      <a href="#summary">摘要</a>
      <a href="#flow">工作流</a>
      <a href="#review">质量判断</a>
      <a href="#llm">LLM 判断</a>
      <a href="#reselect">二次选样</a>
      <a href="#samples">采样清单</a>
      <a href="#next">下一步</a>
    </nav>
  </header>
  <main>
    <section id="summary" class="grid">
      <div class="card span-3"><div class="muted">Engine</div><div class="metric">{html_escape(state.get("engine", "linear fallback"))}</div></div>
      <div class="card span-3"><div class="muted">扫描音频</div><div class="metric">{html_escape(state.get("total_samples", 0))}</div></div>
      <div class="card span-3"><div class="muted">Kit 文件</div><div class="metric">{len(manifest)}</div></div>
      <div class="card span-3"><div class="muted">平均评分</div><div class="metric">{html_escape(review.get("average_score", 0))}</div></div>
      <div class="card span-3"><div class="muted">LLM 状态</div><div class="metric">{html_escape(llm_review.get("status", "none"))}</div></div>
      <div class="card span-3"><div class="muted">LLM 适配分</div><div class="metric">{html_escape(llm_score_label)}</div></div>
      <div class="card span-3"><div class="muted">二次选样</div><div class="metric">{html_escape(reselect_status)}</div></div>
      <div class="card span-3"><div class="muted">Revision 文件</div><div class="metric">{len(revised_manifest)}</div></div>
      <div class="card span-8">
        <h2>本次目标</h2>
        <p>{html_escape(state.get("brief", ""))}</p>
        <p class="muted">标签：{html_escape(tags)}。生成时间：{html_escape(created)}。</p>
      </div>
      <div class="card span-4">
        <h2>输出位置</h2>
        <p class="path">{html_escape(state.get("session_dir", ""))}</p>
        <p class="path">{html_escape(state.get("kit_dir", ""))}</p>
      </div>
    </section>

    <section id="flow" class="card">
      <h2>工作流节点</h2>
      <div class="flow">
        <div class="step"><b>1. Interpret</b><span>理解 brief，得到 key、BPM、preset、tags。</span></div>
        <div class="step"><b>2. Scan</b><span>扫描 sample，读取路径、命名和轻量波形特征。</span></div>
        <div class="step"><b>3. Select</b><span>按角色画像选择 kick、cowbell、bass 等核心素材。</span></div>
        <div class="step"><b>4. Review</b><span>检查缺失分组、低分候选、key mismatch 和波形缺失。</span></div>
        <div class="step"><b>5. LLM Judge</b><span>调用模型判断核心音色是否像同一套质感。</span></div>
        <div class="step"><b>6. Auto Reselect</b><span>把 LLM 判定不合格的素材转成临时 ban list，再回到 sample pool 重选。</span></div>
        <div class="step"><b>7. Report</b><span>输出这份 session 报告，方便你回听和微调。</span></div>
      </div>
      <details>
        <summary>运行日志</summary>
        <div><ol>{messages}</ol></div>
      </details>
    </section>

    <section id="review" class="grid">
      <div class="card span-6">
        <h2>关键风险</h2>
        <ul>{risks}</ul>
      </div>
      <div class="card span-6">
        <h2>推荐动作</h2>
        <ul>{actions}</ul>
      </div>
      <div class="card span-4">
        <h2>分类分布 Top</h2>
        <table><thead><tr><th>Role</th><th>Count</th></tr></thead><tbody>{top_roles}</tbody></table>
      </div>
      <div class="card span-8">
        <h2>质量指标</h2>
        <table>
          <thead><tr><th>指标</th><th>值</th><th>含义</th></tr></thead>
          <tbody>
            <tr><td>low_score_count</td><td>{html_escape(review.get("low_score_count", 0))}</td><td>低于 8 的候选越多，越需要人工试听。</td></tr>
            <tr><td>no_waveform_count</td><td>{html_escape(review.get("no_waveform_count", 0))}</td><td>无法读取 punch、亮度、低频、尾巴等波形指标。</td></tr>
            <tr><td>key_mismatch_count</td><td>{html_escape(review.get("key_mismatch_count", 0))}</td><td>旋律或 loop 与目标 key 不一致，可能需要转调。</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section id="llm" class="grid">
      <div class="card span-8">
        <h2>LLM 音色判断</h2>
        <p><b>Provider:</b> {html_escape(llm_review.get("provider", ""))} <span class="muted">{html_escape(llm_review.get("model", ""))}</span></p>
        <p>{html_escape(llm_review.get("verdict", "LLM review is not available yet."))}</p>
        <table>
          <thead><tr><th>核心组合</th><th>文件</th></tr></thead>
          <tbody>
            <tr><td>Kick</td><td>{html_escape(core_combo.get("kick", ""))}</td></tr>
            <tr><td>Bass</td><td>{html_escape(core_combo.get("bass", ""))}</td></tr>
            <tr><td>Cowbell</td><td>{html_escape(core_combo.get("cowbell", ""))}</td></tr>
            <tr><td>Reason</td><td>{html_escape(core_combo.get("reason", ""))}</td></tr>
          </tbody>
        </table>
      </div>
      <div class="card span-4">
        <h2>LLM 下一步</h2>
        <ul>{llm_next_actions or "<li>未配置 LLM 时，这里会保持为空。</li>"}</ul>
      </div>
      <div class="card span-6">
        <h2>薄弱分组</h2>
        <ul>{llm_weak_sections or "<li>暂无。</li>"}</ul>
      </div>
      <div class="card span-6">
        <h2>建议加入 banned_paths</h2>
        <ul>{llm_bans or "<li>暂无。</li>"}</ul>
      </div>
      <div class="card span-12">
        <h2>建议替换候选</h2>
        <table>
          <thead><tr><th>优先级</th><th>Section</th><th>File</th><th>Reason</th><th>Source</th></tr></thead>
          <tbody>{''.join(replace_rows) or "<tr><td colspan='5'>暂无。</td></tr>"}</tbody>
        </table>
      </div>
    </section>

    <section id="reselect" class="grid">
      <div class="card span-4">
        <h2>二次选样状态</h2>
        <p><b>{html_escape(reselect_status)}</b></p>
        <p>{html_escape(reselect_plan.get("reason", ""))}</p>
        <p class="path">{html_escape(state.get("revised_kit_dir", ""))}</p>
      </div>
      <div class="card span-4">
        <h2>保护素材</h2>
        <ul>{reselect_protected or "<li>暂无。</li>"}</ul>
      </div>
      <div class="card span-4">
        <h2>临时 Ban List</h2>
        <ul>{reselect_bans or "<li>暂无。</li>"}</ul>
      </div>
      <div class="card span-12">
        <h2>变化对比</h2>
        <table>
          <thead><tr><th>Section</th><th>数量</th><th>复用</th><th>新增</th><th>移除</th></tr></thead>
          <tbody>{''.join(changed_rows) or "<tr><td colspan='5'>没有发生替换。</td></tr>"}</tbody>
        </table>
      </div>
      <div class="card span-12">
        <h2>Revision 2 采样清单</h2>
        <table>
          <thead><tr><th>Section</th><th>Score</th><th>Role</th><th>Target</th><th>Key</th><th>BPM</th><th>Why</th><th>Source</th></tr></thead>
          <tbody>{''.join(revised_manifest_rows) or "<tr><td colspan='8'>未生成二次选样。</td></tr>"}</tbody>
        </table>
      </div>
    </section>

    <section id="samples" class="card">
      <h2>Kit 采样清单</h2>
      <div class="toolbar">
        <input id="search" placeholder="搜索 section、文件名、路径、why">
        <select id="sectionFilter">
          <option value="">全部分组</option>
          <option value="kick">kick</option>
          <option value="snare_clap">snare_clap</option>
          <option value="hat">hat</option>
          <option value="cowbell">cowbell</option>
          <option value="bass">bass</option>
          <option value="lead_synth">lead_synth</option>
          <option value="fx">fx</option>
          <option value="loops_optional">loops_optional</option>
        </select>
      </div>
      <table id="manifestTable">
        <thead><tr><th>Section</th><th>Score</th><th>Role</th><th>Target</th><th>Key</th><th>BPM</th><th>Why</th><th>Source</th></tr></thead>
        <tbody>{''.join(manifest_rows)}</tbody>
      </table>
    </section>

    <section id="next" class="grid">
      <div class="card span-6">
        <h2>下一步</h2>
        <p>先在 FL 里只试 <b>kick + bass + cowbell</b>。如果这三件不统一，就不要继续堆 lead 和 FX，直接把不合适的 source 加入偏好文件的 banned_paths。</p>
        <p class="path">{html_escape(state.get("preferences_path", ""))}</p>
      </div>
      <div class="card span-6">
        <h2>复现命令</h2>
        <pre id="cmd">{html_escape(command)}</pre>
        <p><button id="copyCommand">复制命令</button></p>
      </div>
    </section>
  </main>
  <script>
    const search = document.getElementById('search');
    const sectionFilter = document.getElementById('sectionFilter');
    const rows = Array.from(document.querySelectorAll('#manifestTable tbody tr'));
    function filterRows() {{
      const q = search.value.trim().toLowerCase();
      const section = sectionFilter.value;
      for (const row of rows) {{
        const okSearch = !q || row.innerText.toLowerCase().includes(q);
        const okSection = !section || row.dataset.section === section;
        row.hidden = !(okSearch && okSection);
      }}
    }}
    search.addEventListener('input', filterRows);
    sectionFilter.addEventListener('change', filterRows);
    document.getElementById('copyCommand').addEventListener('click', async () => {{
      await navigator.clipboard.writeText(document.getElementById('cmd').innerText);
      document.getElementById('copyCommand').innerText = '已复制';
    }});
  </script>
</body>
</html>
"""


def write_session_report(state: PhonkWorkflowState) -> PhonkWorkflowState:
    report_path = Path(state["session_dir"]) / "phonk_agent_session_report.html"
    report_path.write_text(render_session_report(state), encoding="utf-8")
    messages = list(state.get("messages", []))
    messages.append(f"Wrote session report to {report_path}.")
    return {**state, "report_path": str(report_path), "messages": messages}


def run_linear(initial: PhonkWorkflowState) -> PhonkWorkflowState:
    state = interpret_brief(initial)
    state = ensure_sample_index(state)
    state = select_sample_kit(state)
    state = quality_review(state)
    state = llm_sample_review(state)
    state = auto_reselect_kit(state)
    state = {**state, "engine": "linear fallback"}
    return write_session_report(state)


def run_langgraph(initial: PhonkWorkflowState) -> PhonkWorkflowState:
    try:
        from langgraph.graph import END, START, StateGraph
    except ModuleNotFoundError:
        return run_linear({**initial, "engine": "linear fallback"})

    workflow = StateGraph(PhonkWorkflowState)
    workflow.add_node("interpret_brief", interpret_brief)
    workflow.add_node("ensure_sample_index", ensure_sample_index)
    workflow.add_node("select_sample_kit", select_sample_kit)
    workflow.add_node("quality_review", quality_review)
    workflow.add_node("llm_sample_review", llm_sample_review)
    workflow.add_node("auto_reselect_kit", auto_reselect_kit)
    workflow.add_node("write_session_report", write_session_report)
    workflow.add_edge(START, "interpret_brief")
    workflow.add_edge("interpret_brief", "ensure_sample_index")
    workflow.add_edge("ensure_sample_index", "select_sample_kit")
    workflow.add_edge("select_sample_kit", "quality_review")
    workflow.add_edge("quality_review", "llm_sample_review")
    workflow.add_edge("llm_sample_review", "auto_reselect_kit")
    workflow.add_edge("auto_reselect_kit", "write_session_report")
    workflow.add_edge("write_session_report", END)
    graph = workflow.compile()
    return graph.invoke({**initial, "engine": "langgraph"})


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a LangGraph-style phonk sample-kit workflow.")
    parser.add_argument("--brief", default="dark dirty drift phonk E minor 128 bpm", help="Natural-language production goal")
    parser.add_argument("--root", default=str(sample_root()), help="Sample root directory (defaults to PHONK_SAMPLE_ROOT or ./sample)")
    parser.add_argument("--out", default="output/sessions", help="Output sessions directory")
    parser.add_argument("--session-id", help="Optional stable session id")
    parser.add_argument("--key", help="Preferred key, e.g. E or F#")
    parser.add_argument("--bpm", type=int, help="Preferred BPM")
    parser.add_argument("--preset", help="Workflow preset label")
    parser.add_argument("--tags", default="", help="Comma-separated extra tags")
    parser.add_argument("--seed", help="Stable seed for kit selection")
    parser.add_argument("--analysis-seconds", type=float, default=2.0, help="Seconds of each WAV to analyze")
    parser.add_argument("--no-audio", action="store_true", help="Skip waveform analysis")
    parser.add_argument("--env", type=Path, default=ENV_PATH, help="Path to local .env provider settings")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_env_file(args.env)
    tags = [tag.strip().lower() for tag in args.tags.split(",") if tag.strip()]
    initial: PhonkWorkflowState = {
        "brief": args.brief,
        "root": args.root,
        "out_dir": args.out,
        "session_id": args.session_id or "",
        "key": args.key or "",
        "bpm": args.bpm or 0,
        "preset": args.preset or "",
        "tags": tags,
        "seed": args.seed or "",
        "analysis_seconds": args.analysis_seconds,
        "use_audio": not args.no_audio,
        "messages": [],
    }
    if not initial["key"]:
        initial.pop("key")
    if not initial["bpm"]:
        initial.pop("bpm")
    if not initial["preset"]:
        initial.pop("preset")
    if not initial["session_id"]:
        initial.pop("session_id")
    if not initial["seed"]:
        initial.pop("seed")

    final_state = run_langgraph(initial)
    print(f"Engine: {final_state.get('engine')}")
    print(f"Session: {final_state.get('session_dir')}")
    print(f"Report: {final_state.get('report_path')}")
    print(f"Kit: {final_state.get('kit_dir')}")
    print(f"Samples scanned: {final_state.get('total_samples')}")
    print(f"Kit files: {len(final_state.get('manifest', []))}")
    print(f"LLM review: {final_state.get('llm_review', {}).get('status')}")
    print(f"LLM review file: {final_state.get('llm_review_path')}")
    print(f"Auto reselect: {final_state.get('reselect_plan', {}).get('status')}")
    print(f"Revision kit: {final_state.get('revised_kit_dir')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
