#!/usr/bin/env python3
"""Local sample-pack scanner for the Phonk MIDI Kit Agent.

The scanner is intentionally dependency-free. It classifies audio files from
folder/file names first, then extracts light WAV/AIFF metadata when possible.
"""

from __future__ import annotations

import argparse
import html
import json
import random
import re
import shutil
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from project_config import sample_root

from audio_analyzer import AudioMeta, audio_fingerprint, audio_meta_from_dict, read_audio_meta, set_analysis_seconds


AUDIO_EXTENSIONS = {".wav", ".mp3", ".flac", ".aif", ".aiff", ".ogg"}

KEY_ALIASES = {
    "db": "C#",
    "eb": "D#",
    "gb": "F#",
    "ab": "G#",
    "bb": "A#",
}

TAGS = {
    "clean",
    "dirty",
    "dark",
    "heavy",
    "hard",
    "soft",
    "short",
    "long",
    "top",
    "full",
    "open",
    "close",
    "closed",
    "female",
    "male",
    "rap",
    "brazilian",
    "memphis",
    "drift",
    "vinyl",
    "noise",
    "impact",
    "transition",
    "riser",
    "down",
    "atmosphere",
    "arp",
    "melodic",
    "piano",
    "brass",
    "808",
}


ROLE_LABELS = {
    "kick": "Kick",
    "snare": "Snare",
    "clap": "Clap",
    "closed_hat": "Closed Hat",
    "open_hat": "Open Hat",
    "crash": "Crash",
    "cowbell": "Cowbell",
    "bass": "Bass One Shot",
    "lead": "Lead One Shot",
    "synth": "Synth One Shot",
    "brass": "Brass One Shot",
    "piano": "Piano One Shot",
    "fx_transition": "FX Transition",
    "fx_atmosphere": "FX Atmosphere",
    "fx_noise": "FX Noise",
    "fx_down": "FX Down",
    "fx_impact": "FX Impact",
    "fx_riser": "FX Riser",
    "drum_loop_full": "Drum Full Loop",
    "drum_loop_top": "Drum Top Loop",
    "drum_fill_short": "Drum Short Fill",
    "drum_fill_long": "Drum Long Fill",
    "bass_loop": "Bass Loop",
    "brass_loop": "Brass Loop",
    "cowbell_loop": "Cowbell Loop",
    "synth_loop": "Synth Loop",
    "vocal_loop": "Vocal Loop",
    "vocal_rap_loop": "Rap Vocal Loop",
    "vocal_chop": "Vocal Chop",
    "vocal_adlib": "Vocal Adlib",
    "vocal_one_shot": "Vocal One Shot",
    "unknown": "Unknown",
}


ROLE_GROUPS = {
    "kick": "drums",
    "snare": "drums",
    "clap": "drums",
    "closed_hat": "drums",
    "open_hat": "drums",
    "crash": "drums",
    "cowbell": "cowbell",
    "bass": "bass",
    "lead": "melodic",
    "synth": "melodic",
    "brass": "melodic",
    "piano": "melodic",
    "fx_transition": "fx",
    "fx_atmosphere": "fx",
    "fx_noise": "fx",
    "fx_down": "fx",
    "fx_impact": "fx",
    "fx_riser": "fx",
    "drum_loop_full": "drum_loop",
    "drum_loop_top": "drum_loop",
    "drum_fill_short": "drum_fill",
    "drum_fill_long": "drum_fill",
    "bass_loop": "bass",
    "brass_loop": "melodic",
    "cowbell_loop": "cowbell",
    "synth_loop": "melodic",
    "vocal_loop": "vocal",
    "vocal_rap_loop": "vocal",
    "vocal_chop": "vocal",
    "vocal_adlib": "vocal",
    "vocal_one_shot": "vocal",
    "unknown": "unknown",
}


# Positive aliases only. Scoring also uses folder context so names like
# A_kick/heavy_kick, "Hi hat/Close hat", and "Synth Loops/Cowbells" work.
ROLE_RULES = {
    "kick": {"kick": 8, "bd": 6, "bassdrum": 7, "bass_drum": 7},
    "snare": {"snare": 8, "snr": 5},
    "clap": {"clap": 8, "claps": 8},
    "closed_hat": {"closedhat": 9, "closehat": 9, "closed_hat": 9, "close_hat": 9, "chh": 7, "closed": 4, "close": 4},
    "open_hat": {"openhat": 9, "open_hat": 9, "ohh": 7, "open": 4},
    "crash": {"crash": 8, "cymbal": 5},
    "cowbell": {"cowbell": 10, "cowbells": 10, "cow": 3},
    "bass": {"bass": 8, "808": 6, "sub": 5, "reese": 5},
    "lead": {"lead": 9, "pluck": 5, "hook": 4},
    "synth": {"synth": 7, "arp": 5, "melodic": 3},
    "brass": {"brass": 8, "horn": 5},
    "piano": {"piano": 8, "keys": 4},
    "fx_transition": {"transition": 8, "trans": 5},
    "fx_atmosphere": {"atmosphere": 8, "atmo": 6, "ambient": 5, "texture": 4},
    "fx_noise": {"noise": 8, "vinyl": 5},
    "fx_down": {"down": 8, "downer": 8},
    "fx_impact": {"impact": 8, "hit": 3},
    "fx_riser": {"riser": 8, "rise": 6, "uplifter": 6},
    "drum_loop_full": {"drums": 4, "drum": 4, "full": 6},
    "drum_loop_top": {"drums": 4, "drum": 4, "top": 6, "tops": 6},
    "drum_fill_short": {"drums": 3, "drum": 3, "fill": 6, "fills": 6, "short": 5},
    "drum_fill_long": {"drums": 3, "drum": 3, "fill": 6, "fills": 6, "long": 5},
    "bass_loop": {"bass": 7},
    "brass_loop": {"brass": 7},
    "cowbell_loop": {"cowbell": 9, "cowbells": 9},
    "synth_loop": {"synth": 7, "arp": 5, "melodic": 4},
    "vocal_loop": {"vocal": 7, "vox": 6, "female": 3, "male": 3},
    "vocal_rap_loop": {"vocal": 5, "rap": 7},
    "vocal_chop": {"vocal": 5, "chop": 8, "chops": 8},
    "vocal_adlib": {"vocal": 5, "adlib": 8, "adlibs": 8},
    "vocal_one_shot": {"vocal": 6, "vox": 5},
}


@dataclass
class SampleRecord:
    path: str
    pack: str
    filename: str
    extension: str
    mode: str
    role: str
    role_label: str
    group: str
    confidence: float
    runner_up: str
    runner_up_score: float
    bpm: int | None
    key: str | None
    scale: str | None
    tags: list[str]
    tokens: list[str]
    reasons: list[str]
    audio: AudioMeta


def normalize_piece(text: str) -> str:
    text = text.lower()
    text = text.replace("#", " sharp ")
    text = text.replace("♯", " sharp ")
    text = text.replace("♭", " flat ")
    text = re.sub(r"([a-g])\s*sharp", r"\1#", text)
    text = re.sub(r"([a-g])\s*flat", r"\1b", text)
    return text


def tokenize(text: str) -> list[str]:
    normalized = normalize_piece(text)
    rough = re.split(r"[^a-z0-9#]+", normalized)
    tokens = [part for part in rough if part]
    joined = set(tokens)
    for idx in range(len(tokens) - 1):
        joined.add(tokens[idx] + tokens[idx + 1])
        joined.add(tokens[idx] + "_" + tokens[idx + 1])
    return sorted(joined)


def weighted_tokens(path: Path, root: Path) -> list[tuple[str, float, str]]:
    rel = path.relative_to(root)
    items: list[tuple[str, float, str]] = []
    for depth, part in enumerate(rel.parts[:-1]):
        weight = 1.0 + min(depth, 4) * 0.2
        for token in tokenize(part):
            items.append((token, weight, part))
    for token in tokenize(path.stem):
        items.append((token, 1.45, path.name))
    return items


def detect_mode(tokens: set[str], path_text: str) -> str:
    compact = path_text.lower().replace(" ", "_")
    if "one_shot" in compact or "one-shots" in compact or "one_shots" in compact or "oneshot" in compact:
        return "one_shot"
    if "loop" in tokens or "loops" in tokens:
        return "loop"
    return "unknown"


def score_roles(token_items: list[tuple[str, float, str]], mode: str) -> tuple[str, float, str, float, list[str]]:
    scores: dict[str, float] = defaultdict(float)
    reasons: dict[str, list[str]] = defaultdict(list)
    tokens = {token for token, _, _ in token_items}
    file_hits: set[str] = set()

    for role, aliases in ROLE_RULES.items():
        for token, weight, source in token_items:
            if token in aliases:
                amount = aliases[token] * weight
                scores[role] += amount
                if Path(source).suffix.lower() in AUDIO_EXTENSIONS:
                    file_hits.add(role)
                if len(reasons[role]) < 4:
                    reasons[role].append(f"{token} @ {source}")

    # A specific file name should beat a generic parent folder. This is what
    # handles Synth/Lead_*.wav, Down/impact_*.wav, A_kick/*.wav, etc.
    for role in file_hits:
        scores[role] += 10
        if len(reasons[role]) < 4:
            reasons[role].append("filename specificity")

    # Context nudges: mode changes what "bass", "synth", "vocal" should mean.
    if mode == "loop":
        for base, loop_role in [("bass", "bass_loop"), ("synth", "synth_loop"), ("brass", "brass_loop"), ("cowbell", "cowbell_loop")]:
            if base in tokens or base + "s" in tokens:
                scores[loop_role] += 12
                reasons[loop_role].append("loop context")
        if {"drum", "drums"} & tokens:
            if "full" in tokens:
                scores["drum_loop_full"] += 12
                reasons["drum_loop_full"].append("drum full loop context")
            if "top" in tokens or "tops" in tokens:
                scores["drum_loop_top"] += 12
                reasons["drum_loop_top"].append("drum top loop context")
            if "fill" in tokens or "fills" in tokens:
                if "short" in tokens:
                    scores["drum_fill_short"] += 12
                    reasons["drum_fill_short"].append("short fill context")
                if "long" in tokens:
                    scores["drum_fill_long"] += 12
                    reasons["drum_fill_long"].append("long fill context")
        if "vocal" in tokens or "vox" in tokens:
            if "rap" in tokens:
                scores["vocal_rap_loop"] += 12
                reasons["vocal_rap_loop"].append("rap vocal loop context")
            else:
                scores["vocal_loop"] += 8
                reasons["vocal_loop"].append("vocal loop context")

    if mode == "one_shot":
        for loop_role in ["bass_loop", "synth_loop", "brass_loop", "cowbell_loop", "vocal_loop", "vocal_rap_loop"]:
            scores[loop_role] *= 0.25
        if "adlib" in tokens or "adlibs" in tokens:
            scores["vocal_adlib"] += 12
            reasons["vocal_adlib"].append("adlib one-shot context")
        if "chop" in tokens or "chops" in tokens:
            scores["vocal_chop"] += 12
            reasons["vocal_chop"].append("vocal chop context")

    if "fx" in tokens:
        for role in ["fx_transition", "fx_atmosphere", "fx_noise", "fx_down", "fx_impact", "fx_riser"]:
            scores[role] += 3

    if "hat" in tokens or "hihat" in tokens or "hi_hat" in tokens:
        if "open" in tokens:
            scores["open_hat"] += 12
            reasons["open_hat"].append("open hat context")
        elif "close" in tokens or "closed" in tokens:
            scores["closed_hat"] += 12
            reasons["closed_hat"].append("closed hat context")

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if not ranked or ranked[0][1] <= 0:
        return "unknown", 0.0, "unknown", 0.0, []

    role, score = ranked[0]
    runner, runner_score = ranked[1] if len(ranked) > 1 else ("unknown", 0.0)
    margin = max(0.0, score - runner_score)
    confidence = 0.42 + min(0.34, margin / (score + runner_score + 1)) + min(0.18, score / 80)
    if role in file_hits:
        confidence += 0.14
    confidence = max(0.0, min(0.99, confidence))
    return role, confidence, runner, runner_score, reasons[role]


def extract_bpm(text: str) -> int | None:
    candidates = [int(value) for value in re.findall(r"(?<!\d)([1-2]?\d{2})(?!\d)", text)]
    plausible = [value for value in candidates if 60 <= value <= 220]
    return plausible[0] if plausible else None


def extract_key_scale(text: str) -> tuple[str | None, str | None]:
    key_pattern = r"(?<![a-z])([a-g](?:#|b)?)(?:\s*|-|_)*(min|minor|maj|major)?(?![a-z])"
    normalized = normalize_piece(text)
    matches = list(re.finditer(key_pattern, normalized, flags=re.IGNORECASE))
    if not matches:
        return None, None

    # Prefer the last musical key in the filename/path. Prefixes often contain
    # pack initials that accidentally look like note names.
    raw_key, raw_scale = matches[-1].group(1), matches[-1].group(2)
    key = raw_key.upper().replace("B", "b") if len(raw_key) > 1 and raw_key.endswith("b") else raw_key.upper()
    key = KEY_ALIASES.get(key.lower(), key)
    scale = None
    if raw_scale:
        scale = "minor" if raw_scale.lower().startswith("min") else "major"
    return key, scale


def detect_tags(tokens: set[str]) -> list[str]:
    tags = set()
    for token in tokens:
        if token in TAGS:
            tags.add("closed" if token == "close" else token)
    if "openhat" in tokens or "open_hat" in tokens:
        tags.add("open")
    if "closedhat" in tokens or "closehat" in tokens or "close_hat" in tokens:
        tags.add("closed")
    return sorted(tags)


def enrich_tags_with_audio(tags: list[str], audio: AudioMeta, role: str) -> list[str]:
    enriched = set(tags)
    if audio.tone_brightness:
        enriched.add(audio.tone_brightness)
    if audio.low_weight:
        enriched.add(audio.low_weight)
    if audio.punch:
        enriched.add(audio.punch)
    if audio.tail:
        enriched.add(audio.tail)

    if audio.low_weight in {"sub-heavy", "weighty"} and role in {"kick", "bass", "bass_loop"}:
        enriched.add("heavy")
    if audio.punch in {"punchy", "very punchy"} and role in {"kick", "snare", "clap"}:
        enriched.add("hard")
    if audio.tone_brightness in {"bright", "sharp"} and role in {"cowbell", "closed_hat", "open_hat", "lead"}:
        enriched.add("cutting")
    return sorted(enriched)


def discover_pack(path: Path, root: Path) -> str:
    rel = path.relative_to(root)
    return rel.parts[0] if len(rel.parts) > 1 else root.name


def scan_samples(root: Path, audio_cache: dict | None = None, updated_cache: dict | None = None, analyze_audio: bool = True) -> list[SampleRecord]:
    root = root.resolve()
    records = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        token_items = weighted_tokens(path, root)
        tokens = {token for token, _, _ in token_items}
        path_text = " ".join(path.relative_to(root).parts)
        mode = detect_mode(tokens, path_text)
        role, confidence, runner, runner_score, reasons = score_roles(token_items, mode)
        bpm = extract_bpm(path_text)
        key, scale = extract_key_scale(path_text)
        fingerprint = audio_fingerprint(path)
        cache_key = str(path)
        cached = (audio_cache or {}).get(cache_key)
        if cached and cached.get("fingerprint") == fingerprint:
            audio = audio_meta_from_dict(cached.get("audio"))
            if updated_cache is not None:
                updated_cache[cache_key] = cached
        elif analyze_audio:
            audio = read_audio_meta(path)
            if updated_cache is not None:
                updated_cache[cache_key] = {
                    "fingerprint": fingerprint,
                    "audio": asdict(audio),
                }
        else:
            audio = AudioMeta()
            if updated_cache is not None and cached:
                updated_cache[cache_key] = cached
        tags = enrich_tags_with_audio(detect_tags(tokens), audio, role)
        record = SampleRecord(
            path=str(path),
            pack=discover_pack(path, root),
            filename=path.name,
            extension=path.suffix.lower(),
            mode=mode,
            role=role,
            role_label=ROLE_LABELS.get(role, role),
            group=ROLE_GROUPS.get(role, "unknown"),
            confidence=round(confidence, 3),
            runner_up=runner,
            runner_up_score=round(runner_score, 2),
            bpm=bpm,
            key=key,
            scale=scale,
            tags=tags,
            tokens=sorted(tokens),
            reasons=reasons,
            audio=audio,
        )
        records.append(record)
    return records


def write_json(records: list[SampleRecord], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "total": len(records),
        "records": [asdict(record) for record in records],
    }
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def html_escape(value: object) -> str:
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def role_stats(records: Iterable[SampleRecord]) -> Counter:
    return Counter(record.role_label for record in records)


def default_preferences() -> dict:
    return {
        "banned_paths": [],
        "favorite_paths": [],
        "role_tag_boosts": {
            "kick": {"heavy": 1.2, "hard": 0.8, "short": 0.8},
            "cowbell": {"dirty": 1.2, "dark": 0.8, "cutting": 0.8, "short": 0.6},
            "bass": {"sub-heavy": 1.4, "dark": 0.8, "heavy": 0.8},
            "closed_hat": {"sharp": 1.0, "very punchy": 0.8, "short": 0.6},
            "open_hat": {"sharp": 0.8, "short": 0.4},
            "snare": {"punchy": 0.8, "very punchy": 1.0, "short": 0.4},
            "clap": {"bright": 0.6, "very punchy": 0.8, "short": 0.4},
        },
        "filename_boosts": {
            "kick": {"hard": 0.8, "heavy": 1.0, "punch": 0.8},
            "cowbell": {"dark": 1.0, "dirty": 1.0, "phonk": 0.5},
            "bass": {"808": 1.0, "dist": 0.8, "reese": 0.5},
        },
    }


def load_preferences(path: Path) -> dict:
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            loaded = {}
    else:
        loaded = {}

    prefs = default_preferences()
    for key, value in loaded.items():
        if isinstance(value, dict) and isinstance(prefs.get(key), dict):
            prefs[key].update(value)
        else:
            prefs[key] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
    return prefs


def render_report(records: list[SampleRecord], output_path: Path, root: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    stats = role_stats(records)
    mode_stats = Counter(record.mode for record in records)
    low_conf = [record for record in records if record.confidence < 0.55 or record.role == "unknown"]
    rows = []
    for record in records:
        rel_path = Path(record.path).relative_to(root.resolve())
        tags = ", ".join(record.tags)
        reasons = "; ".join(record.reasons)
        confidence_class = "ok" if record.confidence >= 0.72 else "warn" if record.confidence >= 0.55 else "bad"
        audio = record.audio
        duration = f"{audio.duration_seconds:.2f}s" if audio.duration_seconds is not None else ""
        centroid = f"{audio.spectral_centroid_hz:.0f}" if audio.spectral_centroid_hz is not None else ""
        low_ratio = f"{audio.low_energy_ratio:.2f}" if audio.low_energy_ratio is not None else ""
        high_ratio = f"{audio.high_energy_ratio:.2f}" if audio.high_energy_ratio is not None else ""
        rows.append(
            f"""
            <tr data-role="{html_escape(record.role_label)}" data-mode="{html_escape(record.mode)}" data-confidence="{record.confidence}">
              <td><span class="badge {confidence_class}">{record.confidence:.2f}</span></td>
              <td>{html_escape(record.role_label)}</td>
              <td>{html_escape(record.mode)}</td>
              <td>{html_escape(record.key or "")}</td>
              <td>{html_escape(record.bpm or "")}</td>
              <td>{html_escape(duration)}</td>
              <td>{html_escape(audio.tone_brightness or "")}</td>
              <td>{html_escape(audio.punch or "")}</td>
              <td>{html_escape(audio.tail or "")}</td>
              <td>{html_escape(centroid)}</td>
              <td>{html_escape(low_ratio)} / {html_escape(high_ratio)}</td>
              <td>{html_escape(tags)}</td>
              <td class="path">{html_escape(rel_path)}</td>
              <td>{html_escape(reasons)}</td>
            </tr>
            """
        )

    stat_cards = "\n".join(
        f'<div class="stat"><b>{html_escape(role)}</b><span>{count}</span></div>'
        for role, count in stats.most_common()
    )
    low_rows = "\n".join(
        f"<tr><td>{record.confidence:.2f}</td><td>{html_escape(record.role_label)}</td><td class='path'>{html_escape(Path(record.path).relative_to(root.resolve()))}</td><td>{html_escape(record.runner_up)}</td></tr>"
        for record in low_conf[:80]
    )

    content = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Sample Scan Report</title>
  <style>
    :root {{
      --bg: #f7f8fa;
      --panel: #fff;
      --text: #1c222b;
      --muted: #657282;
      --line: #d8dee6;
      --soft: #eef3f7;
      --green: #197a3e;
      --yellow: #9a5a00;
      --red: #aa2e25;
      --accent: #0f766e;
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: var(--bg); color: var(--text); font-size: 14px; line-height: 1.5; }}
    header {{ padding: 28px; background: #111827; color: #fff; }}
    header h1 {{ margin: 0 0 8px; font-size: 26px; letter-spacing: 0; }}
    header p {{ margin: 0; color: #cbd5e1; max-width: 900px; }}
    main {{ padding: 22px; max-width: 1380px; margin: 0 auto; }}
    section {{ margin: 16px 0; }}
    h2 {{ font-size: 18px; margin: 0 0 10px; }}
    .grid {{ display: grid; grid-template-columns: repeat(12, 1fr); gap: 12px; }}
    .card {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 16px; box-shadow: 0 8px 22px rgba(30, 41, 59, 0.06); }}
    .span-4 {{ grid-column: span 4; }}
    .span-8 {{ grid-column: span 8; }}
    .span-12 {{ grid-column: span 12; }}
    .big {{ font-size: 28px; font-weight: 800; margin-top: 2px; }}
    .muted {{ color: var(--muted); }}
    .stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; }}
    .stat {{ border: 1px solid var(--line); background: var(--soft); border-radius: 6px; padding: 10px; display: flex; justify-content: space-between; gap: 10px; }}
    .stat span {{ font-weight: 800; }}
    .toolbar {{ display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }}
    input, select {{ min-height: 40px; border: 1px solid var(--line); border-radius: 6px; padding: 9px 10px; background: #fff; }}
    input {{ flex: 1; min-width: 260px; }}
    table {{ width: 100%; border-collapse: collapse; background: #fff; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }}
    th, td {{ padding: 9px 10px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }}
    th {{ background: var(--soft); color: #3d4856; font-size: 12px; text-transform: uppercase; }}
    tr[hidden] {{ display: none; }}
    .path {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12px; word-break: break-all; }}
    .badge {{ display: inline-block; min-width: 44px; text-align: center; border-radius: 999px; padding: 3px 7px; font-weight: 800; }}
    .ok {{ color: var(--green); background: #eaf7ef; }}
    .warn {{ color: var(--yellow); background: #fff4dd; }}
    .bad {{ color: var(--red); background: #fdecea; }}
    details {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }}
    summary {{ cursor: pointer; padding: 13px 15px; background: var(--soft); font-weight: 800; }}
    details > div {{ padding: 15px; }}
    @media (max-width: 860px) {{ .span-4, .span-8, .span-12 {{ grid-column: span 12; }} main {{ padding: 14px; }} }}
  </style>
</head>
<body>
  <header>
    <h1>Sample Scan Report</h1>
    <p>扫描目录：{html_escape(root)}。这份报告用于校准采样分类器，重点看分类是否符合你的实际文件夹命名习惯。</p>
  </header>
  <main>
    <section class="grid">
      <div class="card span-4"><div class="muted">音频文件</div><div class="big">{len(records)}</div></div>
      <div class="card span-4"><div class="muted">One Shots</div><div class="big">{mode_stats.get("one_shot", 0)}</div></div>
      <div class="card span-4"><div class="muted">Loops</div><div class="big">{mode_stats.get("loop", 0)}</div></div>
    </section>

    <section class="grid">
      <div class="card span-8">
        <h2>分类分布</h2>
        <div class="stats">{stat_cards}</div>
      </div>
      <div class="card span-4">
        <h2>关键判断</h2>
        <p>当前报告已经合并两层判断：先用路径/文件名识别类型，再用 WAV 波形估计亮度、低频重量、punch 和尾巴。下一批包如果出现 <b>A_kick</b>、<b>heavy_kick</b>、<b>808s</b>、<b>vox</b>、<b>perc</b> 等命名，也会通过同义词表进入同一套角色。</p>
        <p class="muted">低置信度数量：{len(low_conf)}。这些是后续微调词典最有价值的样本。</p>
      </div>
    </section>

    <section>
      <details {"open" if low_conf else ""}>
        <summary>低置信度 / 待确认样本</summary>
        <div>
          <table>
            <thead><tr><th>置信度</th><th>当前分类</th><th>路径</th><th>第二候选</th></tr></thead>
            <tbody>{low_rows or "<tr><td colspan='4'>没有明显低置信度样本。</td></tr>"}</tbody>
          </table>
        </div>
      </details>
    </section>

    <section class="card">
      <h2>完整索引</h2>
      <div class="toolbar">
        <input id="search" placeholder="搜索路径、分类、tag、key、BPM">
        <select id="modeFilter">
          <option value="">全部模式</option>
          <option value="one_shot">One Shot</option>
          <option value="loop">Loop</option>
          <option value="unknown">Unknown</option>
        </select>
        <select id="confidenceFilter">
          <option value="0">全部置信度</option>
          <option value="0.72">高置信度 >= 0.72</option>
          <option value="0.55">可用 >= 0.55</option>
        </select>
      </div>
      <table id="sampleTable">
        <thead><tr><th>置信度</th><th>分类</th><th>模式</th><th>Key</th><th>BPM</th><th>时长</th><th>亮度</th><th>Punch</th><th>尾巴</th><th>Centroid</th><th>低/高频</th><th>Tags</th><th>路径</th><th>命中原因</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table>
    </section>
  </main>
  <script>
    const search = document.getElementById('search');
    const modeFilter = document.getElementById('modeFilter');
    const confidenceFilter = document.getElementById('confidenceFilter');
    const rows = Array.from(document.querySelectorAll('#sampleTable tbody tr'));
    function applyFilters() {{
      const q = search.value.trim().toLowerCase();
      const mode = modeFilter.value;
      const minConf = Number(confidenceFilter.value);
      for (const row of rows) {{
        const text = row.innerText.toLowerCase();
        const okSearch = !q || text.includes(q);
        const okMode = !mode || row.dataset.mode === mode;
        const okConf = Number(row.dataset.confidence) >= minConf;
        row.hidden = !(okSearch && okMode && okConf);
      }}
    }}
    search.addEventListener('input', applyFilters);
    modeFilter.addEventListener('change', applyFilters);
    confidenceFilter.addEventListener('change', applyFilters);
  </script>
</body>
</html>
"""
    output_path.write_text(content, encoding="utf-8")


def range_score(value: float | None, low: float, high: float, weight: float, tolerance: float | None = None) -> float:
    if value is None:
        return 0.0
    if low <= value <= high:
        return weight
    tolerance = tolerance if tolerance is not None else max((high - low) * 0.75, 1e-6)
    if value < low:
        distance = low - value
    else:
        distance = value - high
    return -weight * min(1.0, distance / tolerance)


def upper_score(value: float | None, high: float, weight: float, tolerance: float | None = None) -> float:
    if value is None:
        return 0.0
    if value <= high:
        return weight
    tolerance = tolerance if tolerance is not None else max(high, 1e-6)
    return -weight * min(1.0, (value - high) / tolerance)


def lower_score(value: float | None, low: float, weight: float, tolerance: float | None = None) -> float:
    if value is None:
        return 0.0
    if value >= low:
        return weight
    tolerance = tolerance if tolerance is not None else max(low, 1e-6)
    return -weight * min(1.0, (low - value) / tolerance)


def score_for_kit(record: SampleRecord, desired_key: str | None, desired_bpm: int | None, desired_tags: set[str], preferences: dict | None = None) -> float:
    return score_breakdown(record, desired_key, desired_bpm, desired_tags, preferences)["total"]


def score_breakdown(record: SampleRecord, desired_key: str | None, desired_bpm: int | None, desired_tags: set[str], preferences: dict | None = None) -> dict[str, float | list[str]]:
    notes: list[str] = []
    score = record.confidence * 10
    notes.append(f"classification {record.confidence:.2f}")

    if desired_key and record.key:
        if record.key == desired_key:
            score += 5
            notes.append(f"key match {desired_key}")
        else:
            score -= 1
            notes.append(f"key mismatch {record.key}")
    if desired_bpm and record.bpm:
        bpm_score = max(0, 4 - abs(record.bpm - desired_bpm) / 4)
        score += bpm_score
        if bpm_score:
            notes.append(f"bpm close +{bpm_score:.1f}")
    tag_score = len(desired_tags.intersection(record.tags)) * 2
    score += tag_score
    if tag_score:
        notes.append(f"style tags +{tag_score:.1f}")
    if "dirty" in desired_tags and "clean" in record.tags:
        score -= 1.5
        notes.append("clean sample in dirty kit")

    audio_score, audio_notes = audio_fit_score(record)
    score += audio_score
    notes.extend(audio_notes)

    pref_score, pref_notes = preference_score(record, preferences or {})
    score += pref_score
    notes.extend(pref_notes)
    return {"total": round(score, 3), "notes": notes}


def preference_score(record: SampleRecord, preferences: dict) -> tuple[float, list[str]]:
    notes = []
    path = record.path
    filename = record.filename.lower()
    if path in set(preferences.get("banned_paths", [])):
        return -999.0, ["banned by preference"]

    score = 0.0
    if path in set(preferences.get("favorite_paths", [])):
        score += 12.0
        notes.append("favorite sample")

    tag_boosts = preferences.get("role_tag_boosts", {}).get(record.role, {})
    for tag in record.tags:
        if tag in tag_boosts:
            score += float(tag_boosts[tag])
            notes.append(f"preferred tag {tag}")

    filename_boosts = preferences.get("filename_boosts", {}).get(record.role, {})
    for text, amount in filename_boosts.items():
        if text.lower() in filename:
            score += float(amount)
            notes.append(f"preferred name {text}")

    return score, notes


def audio_fit_score(record: SampleRecord) -> tuple[float, list[str]]:
    audio = record.audio
    if not audio or audio.sample_rate is None:
        return 0.0, ["no waveform features"]

    score = 0.0
    notes: list[str] = []
    low = audio.low_energy_ratio or 0.0
    high = audio.high_energy_ratio or 0.0
    centroid = audio.spectral_centroid_hz or 0.0
    transient = audio.transient_strength or 0.0
    tail = audio.tail or ""
    duration = audio.duration_seconds

    if record.role == "kick":
        score += lower_score(low, 0.42, 3.0, 0.35)
        score += range_score(centroid, 35, 260, 2.5, 300)
        score += upper_score(high, 0.08, 1.5, 0.18)
        score += range_score(duration, 0.08, 0.55, 1.8, 0.6)
        if tail == "long":
            score -= 2.0
            notes.append("kick tail too long")
        if score > 0:
            notes.append("kick profile fit")
    elif record.role in {"snare", "clap"}:
        score += lower_score(transient, 3.0, 1.5, 6)
        score += range_score(centroid, 900, 5200, 2.2, 3500)
        score += range_score(duration, 0.08, 1.0, 1.0, 1.0)
        if tail == "long":
            score -= 1.2
            notes.append("snare/clap tail long")
        if score > 0:
            notes.append("snare/clap profile fit")
    elif record.role in {"closed_hat", "open_hat"}:
        score += lower_score(high, 0.24, 2.5, 0.24)
        score += lower_score(centroid, 4200, 2.0, 4000)
        score += upper_score(low, 0.06, 1.4, 0.12)
        score += range_score(duration, 0.03, 0.8, 1.0, 0.8)
        if score > 0:
            notes.append("hat profile fit")
    elif record.role == "cowbell":
        score += range_score(centroid, 750, 5200, 3.0, 3500)
        score += upper_score(low, 0.18, 2.0, 0.25)
        score += range_score(duration, 0.08, 1.8, 1.6, 1.5)
        if tail == "short":
            score += 1.2
        elif tail == "long":
            score -= 1.4
            notes.append("cowbell tail long")
        if high > 0.45:
            score -= 1.2
            notes.append("cowbell too hissy")
        if score > 0:
            notes.append("cowbell profile fit")
    elif record.role in {"bass", "bass_loop"}:
        score += lower_score(low, 0.40, 3.2, 0.35)
        score += range_score(centroid, 35, 520, 2.2, 650)
        score += upper_score(high, 0.12, 1.4, 0.25)
        score += range_score(duration, 0.12, 2.4, 1.0, 2.0)
        if score > 0:
            notes.append("bass profile fit")
    elif record.group == "melodic":
        score += range_score(centroid, 350, 4200, 1.5, 4000)
        score += upper_score(low, 0.35, 1.0, 0.45)
        if tail == "long" and record.mode == "one_shot":
            score -= 0.8
            notes.append("melodic tail long")
    elif record.group == "fx":
        if tail in {"medium", "long"}:
            score += 0.8
            notes.append("fx tail fit")
    return score, notes


def weighted_pick(items: list[tuple[SampleRecord, float]], rng: random.Random) -> SampleRecord:
    if not items:
        raise ValueError("Cannot pick from an empty candidate list.")
    floor = min(score for _, score in items)
    weights = [max(0.05, score - floor + 0.35) ** 1.8 for _, score in items]
    total = sum(weights)
    marker = rng.random() * total
    running = 0.0
    for (record, _), weight in zip(items, weights):
        running += weight
        if running >= marker:
            return record
    return items[-1][0]


def diversity_penalty(record: SampleRecord, selected: list[SampleRecord]) -> float:
    penalty = 0.0
    record_stem = Path(record.filename).stem.lower()
    record_prefix = re.split(r"[_\-\s]+", record_stem)[0]
    for existing in selected:
        if existing.pack == record.pack:
            penalty += 0.45
        if existing.role == record.role:
            penalty += 0.2
        existing_prefix = re.split(r"[_\-\s]+", Path(existing.filename).stem.lower())[0]
        if record_prefix and record_prefix == existing_prefix:
            penalty += 0.35
    return penalty


def choose(
    records: list[SampleRecord],
    roles: list[str],
    count: int,
    desired_key: str | None,
    desired_bpm: int | None,
    desired_tags: set[str],
    preferences: dict | None = None,
    rng: random.Random | None = None,
) -> list[SampleRecord]:
    pool = [record for record in records if record.role in roles]
    scored = sorted(
        ((record, score_for_kit(record, desired_key, desired_bpm, desired_tags, preferences)) for record in pool),
        key=lambda item: item[1],
        reverse=True,
    )
    if not rng:
        return [record for record, _ in scored[:count]]

    selected: list[SampleRecord] = []
    remaining = scored[:]
    while remaining and len(selected) < count:
        best_score = remaining[0][1]
        pool_size = min(len(remaining), max(count * 5, count + 8))
        quality_pool = [
            (record, score)
            for record, score in remaining[:pool_size]
            if score >= best_score - 4.5
        ] or remaining[: max(1, min(pool_size, count))]
        adjusted = [
            (record, score - diversity_penalty(record, selected))
            for record, score in quality_pool
        ]
        picked = weighted_pick(adjusted, rng)
        selected.append(picked)
        remaining = [(record, score) for record, score in remaining if record.path != picked.path]
    return selected


def make_kit(records: list[SampleRecord], output_dir: Path, desired_key: str | None, desired_bpm: int | None, tags: set[str], seed: str, preferences: dict | None = None) -> list[dict[str, str]]:
    kit_plan = [
        ("kick", ["kick"], 3),
        ("snare_clap", ["snare", "clap"], 4),
        ("hat", ["closed_hat", "open_hat"], 4),
        ("cowbell", ["cowbell"], 5),
        ("bass", ["bass"], 3),
        ("lead_synth", ["lead", "synth", "brass", "piano"], 4),
        ("fx", ["fx_transition", "fx_down", "fx_impact", "fx_riser", "fx_atmosphere"], 5),
        ("loops_optional", ["bass_loop", "synth_loop", "cowbell_loop", "drum_loop_top", "vocal_loop", "vocal_rap_loop", "vocal_chop"], 6),
    ]
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for folder, roles, count in kit_plan:
        selected = choose(records, roles, count, desired_key, desired_bpm, tags, preferences, random.Random(f"{seed}:{folder}"))
        target_folder = output_dir / folder
        target_folder.mkdir(exist_ok=True)
        for index, record in enumerate(selected, start=1):
            source = Path(record.path)
            target = target_folder / f"{index:02d}_{source.name}"
            if target.exists():
                target.unlink()
            shutil.copy2(source, target)
            breakdown = score_breakdown(record, desired_key, desired_bpm, tags, preferences)
            manifest.append({
                "section": folder,
                "role": record.role_label,
                "source": str(source),
                "target": str(target),
                "confidence": f"{record.confidence:.2f}",
                "score": f"{breakdown['total']:.2f}",
                "why": breakdown["notes"],
                "key": record.key or "",
                "bpm": str(record.bpm or ""),
            })
    (output_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    render_kit_report(manifest, output_dir / "kit_selection_report.html")
    return manifest


def render_kit_report(manifest: list[dict[str, object]], output_path: Path) -> None:
    rows = []
    for item in manifest:
        why = "; ".join(str(part) for part in item.get("why", []))
        rows.append(
            f"""
            <tr>
              <td>{html_escape(item.get("section", ""))}</td>
              <td>{html_escape(item.get("score", ""))}</td>
              <td>{html_escape(item.get("role", ""))}</td>
              <td>{html_escape(Path(str(item.get("source", ""))).name)}</td>
              <td>{html_escape(item.get("key", ""))}</td>
              <td>{html_escape(item.get("bpm", ""))}</td>
              <td>{html_escape(why)}</td>
              <td class="path">{html_escape(item.get("source", ""))}</td>
            </tr>
            """
        )

    content = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Kit Selection Report</title>
  <style>
    body {{ margin: 0; background: #f7f8fa; color: #1c222b; font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
    header {{ padding: 24px; background: #111827; color: #fff; }}
    main {{ padding: 20px; max-width: 1400px; margin: 0 auto; }}
    table {{ width: 100%; border-collapse: collapse; background: #fff; border: 1px solid #d8dee6; }}
    th, td {{ padding: 9px 10px; border-bottom: 1px solid #d8dee6; text-align: left; vertical-align: top; }}
    th {{ background: #eef3f7; font-size: 12px; text-transform: uppercase; }}
    .path {{ font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12px; word-break: break-all; }}
    p {{ color: #cbd5e1; max-width: 900px; }}
  </style>
</head>
<body>
  <header>
    <h1>Kit Selection Report</h1>
    <p>用于审查这套 kit 为什么被选中。听起来不合适的采样，可以把 source 路径加入 output/sample_preferences.json 的 banned_paths。</p>
  </header>
  <main>
    <table>
      <thead><tr><th>Section</th><th>Score</th><th>Role</th><th>File</th><th>Key</th><th>BPM</th><th>Why</th><th>Source</th></tr></thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
  </main>
</body>
</html>
"""
    output_path.write_text(content, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan and classify local sample packs.")
    parser.add_argument("--root", type=Path, default=sample_root(), help="Sample root directory (defaults to PHONK_SAMPLE_ROOT or ./sample)")
    parser.add_argument("--json", type=Path, default=Path("output/sample_index.json"), help="Output JSON index")
    parser.add_argument("--html", type=Path, default=Path("output/sample_scan_report.html"), help="Output HTML report")
    parser.add_argument("--cache", type=Path, default=Path("output/audio_feature_cache.json"), help="Audio feature cache")
    parser.add_argument("--preferences", type=Path, default=Path("output/sample_preferences.json"), help="Sample selection preferences")
    parser.add_argument("--analysis-seconds", type=float, default=2.0, help="Seconds of each file to analyze for waveform features")
    parser.add_argument("--no-audio", action="store_true", help="Skip waveform analysis and classify by names/folders only")
    parser.add_argument("--kit", type=Path, help="Optional folder to copy a recommended kit into")
    parser.add_argument("--key", help="Preferred key for kit selection, e.g. E or F#")
    parser.add_argument("--bpm", type=int, help="Preferred BPM for kit selection")
    parser.add_argument("--tags", default="", help="Comma-separated tags for kit selection, e.g. dirty,dark,drift")
    parser.add_argument("--seed", default="kit-001", help="Kit selection seed")
    args = parser.parse_args()

    root = args.root.resolve()
    if not root.exists():
        raise SystemExit(f"Sample root not found: {root}")

    set_analysis_seconds(args.analysis_seconds)
    audio_cache = {}
    if args.cache.exists():
        try:
            audio_cache = json.loads(args.cache.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            audio_cache = {}
    updated_cache: dict = {}
    preferences = load_preferences(args.preferences)

    records = scan_samples(root, audio_cache=audio_cache, updated_cache=updated_cache, analyze_audio=not args.no_audio)
    args.cache.parent.mkdir(parents=True, exist_ok=True)
    args.cache.write_text(json.dumps(updated_cache, ensure_ascii=False, indent=2), encoding="utf-8")
    write_json(records, args.json)
    render_report(records, args.html, root)

    print(f"Scanned {len(records)} audio files")
    print(f"JSON index: {args.json}")
    print(f"HTML report: {args.html}")
    print(f"Audio cache: {args.cache}")
    print(f"Preferences: {args.preferences}")
    for label, count in role_stats(records).most_common(12):
        print(f"{label}: {count}")

    if args.kit:
        tags = {tag.strip().lower() for tag in args.tags.split(",") if tag.strip()}
        manifest = make_kit(records, args.kit, args.key, args.bpm, tags, args.seed, preferences)
        print(f"Kit files copied: {len(manifest)}")
        print(f"Kit folder: {args.kit}")
        print(f"Kit report: {args.kit / 'kit_selection_report.html'}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
