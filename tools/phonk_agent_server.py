#!/usr/bin/env python3
"""Local bridge server for the Phonk MIDI Kit Agent HTML app.

The browser cannot execute local Python directly. This tiny stdlib server
serves the HTML file and exposes localhost-only endpoints that run the sample
indexer and LangGraph-style workflow.
"""

from __future__ import annotations

import json
import html
import re
import subprocess
import sys
import webbrowser
from dataclasses import asdict
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from project_config import sample_root


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_ROOT = sample_root()
MAX_JSON_BYTES = 5_000_000
MAX_REPORT_EXCERPT = 2400


def safe_text(value: object, default: str = "") -> str:
    if value is None:
        return default
    return str(value).strip() or default


def safe_int(value: object, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, number))


def run_command(args: list[str], timeout: int = 240) -> dict[str, object]:
    completed = subprocess.run(
        args,
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    return {
        "ok": completed.returncode == 0,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


def workspace_path(value: object) -> Path | None:
    text = safe_text(value)
    if not text:
        return None
    path = Path(text)
    if not path.is_absolute():
        path = ROOT / path
    try:
        resolved = path.resolve()
        resolved.relative_to(ROOT)
    except (OSError, ValueError):
        return None
    return resolved


def relative_to_root(path: Path | None) -> str:
    if not path:
        return ""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def html_escape(value: object) -> str:
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def read_json_file(path: Path | None) -> object | None:
    if not path or not path.exists() or not path.is_file():
        return None
    if path.stat().st_size > MAX_JSON_BYTES:
        return {"error": f"JSON file too large: {relative_to_root(path)}"}
    return json.loads(path.read_text(encoding="utf-8"))


def compact_manifest_items(manifest: object) -> list[dict[str, object]]:
    if not isinstance(manifest, list):
        return []
    items: list[dict[str, object]] = []
    for item in manifest[:80]:
        if not isinstance(item, dict):
            continue
        source = safe_text(item.get("source"))
        target = safe_text(item.get("target"))
        why = item.get("why") if isinstance(item.get("why"), list) else []
        items.append({
            "section": item.get("section", ""),
            "role": item.get("role", ""),
            "source_file": Path(source).name if source else "",
            "target_file": Path(target).name if target else "",
            "target": target,
            "key": item.get("key", ""),
            "bpm": item.get("bpm", ""),
            "score": item.get("score", ""),
            "confidence": item.get("confidence", ""),
            "why": why[:5],
        })
    return items


def compact_llm_review(review: object) -> dict[str, object]:
    if not isinstance(review, dict):
        return {}
    return {
        "status": review.get("status", ""),
        "overall_fit_score": review.get("overall_fit_score", ""),
        "verdict": review.get("verdict", ""),
        "core_combo": review.get("core_combo", {}),
        "weak_sections": review.get("weak_sections", []),
        "replace_candidates": review.get("replace_candidates", []),
        "suggested_bans": review.get("suggested_bans", [])[:30],
        "next_actions": review.get("next_actions", []),
        "provider": review.get("provider", ""),
        "model": review.get("model", ""),
    }


def compact_reselect_plan(plan: object) -> dict[str, object]:
    if not isinstance(plan, dict):
        return {}
    return {
        "status": plan.get("status", ""),
        "reason": plan.get("reason", ""),
        "weak_sections": plan.get("weak_sections", []),
        "changed_sections": plan.get("changed_sections", []),
        "revised_kit_dir": plan.get("revised_kit_dir", ""),
        "revised_manifest_count": plan.get("revised_manifest_count", ""),
        "protected_files": [Path(str(item)).name for item in plan.get("protected_sources", [])[:20]],
        "banned_files": [Path(str(item)).name for item in plan.get("banned_sources", [])[:30]],
    }


def read_report_excerpt(path: Path | None) -> str:
    if not path or not path.exists() or not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_REPORT_EXCERPT]


def parse_tags(value: object) -> set[str]:
    if isinstance(value, list):
        return {safe_text(item).lower() for item in value if safe_text(item)}
    return {tag.strip().lower() for tag in safe_text(value).split(",") if tag.strip()}


def desired_recommendation_sections() -> list[dict[str, object]]:
    return [
        {"id": "kick", "title": "Kick", "roles": ["kick"], "count": 3},
        {"id": "snare_clap", "title": "Snare / Clap", "roles": ["snare", "clap"], "count": 4},
        {"id": "hat", "title": "Hat", "roles": ["closed_hat", "open_hat"], "count": 4},
        {"id": "cowbell", "title": "Cowbell", "roles": ["cowbell"], "count": 5},
        {"id": "bass", "title": "Bass", "roles": ["bass", "bass_loop"], "count": 4},
        {"id": "lead_synth", "title": "Lead / Synth", "roles": ["lead", "synth", "brass", "piano", "synth_loop"], "count": 5},
        {"id": "fx", "title": "FX", "roles": ["fx_transition", "fx_down", "fx_impact", "fx_riser", "fx_atmosphere"], "count": 5},
        {"id": "vocal_optional", "title": "Vocal Optional", "roles": ["vocal_chop", "vocal_adlib", "vocal_loop", "vocal_rap_loop"], "count": 4},
    ]


def load_index_records(index_path: Path):
    from audio_analyzer import audio_meta_from_dict
    from sample_indexer import SampleRecord

    data = read_json_file(index_path)
    if isinstance(data, dict):
        items = data.get("records", [])
    elif isinstance(data, list):
        items = data
    else:
        items = []

    records = []
    for item in items:
        if not isinstance(item, dict):
            continue
        record_data = dict(item)
        record_data["audio"] = audio_meta_from_dict(record_data.get("audio") or {})
        try:
            records.append(SampleRecord(**record_data))
        except TypeError:
            continue
    return records


def arrangement_session_dir(payload: dict[str, object]) -> Path:
    workflow = payload.get("workflow_result")
    if isinstance(workflow, dict):
        session_id = safe_text(workflow.get("session_id"))
        if session_id:
            return ROOT / "output" / "sessions" / session_id
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
    seed = safe_text(params.get("seed") if isinstance(params, dict) else "", "no-session")
    return ROOT / "output" / "arrangements" / re.sub(r"[^a-zA-Z0-9_.-]+", "-", seed)[:80]


def save_arrangement_plan(payload: dict[str, object], result: dict[str, object]) -> dict[str, str]:
    out_dir = arrangement_session_dir(payload)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "arrangement_plan.json"
    html_path = out_dir / "arrangement_plan.html"
    saved = {
        "request": payload,
        "result": result,
    }
    json_path.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
    sections = result.get("section_plan", []) if isinstance(result.get("section_plan"), list) else []
    rows = []
    for section in sections:
        if not isinstance(section, dict):
            continue
        tracks = section.get("tracks") if isinstance(section.get("tracks"), dict) else {}
        track_text = "<br>".join(f"<b>{html_escape(track)}</b>: {html_escape(action)}" for track, action in tracks.items())
        rows.append(
            "<tr>"
            f"<td>{html_escape(section.get('section', ''))}</td>"
            f"<td>{html_escape(section.get('bars', ''))}</td>"
            f"<td>{html_escape(section.get('intensity', ''))}</td>"
            f"<td>{html_escape(section.get('intent', ''))}</td>"
            f"<td>{track_text}</td>"
            "</tr>"
        )
    content = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Arrangement Plan</title>
  <style>
    body {{ margin: 0; background: #f7f8fa; color: #172033; font: 14px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }}
    header {{ padding: 24px; background: #111827; color: white; }}
    main {{ max-width: 1200px; margin: 0 auto; padding: 20px; }}
    .panel {{ background: white; border: 1px solid #d8dee6; border-radius: 8px; padding: 16px; margin-bottom: 16px; }}
    table {{ width: 100%; border-collapse: collapse; background: white; border: 1px solid #d8dee6; }}
    th, td {{ padding: 10px; border-bottom: 1px solid #d8dee6; text-align: left; vertical-align: top; }}
    th {{ background: #eef3f7; font-size: 12px; text-transform: uppercase; }}
  </style>
</head>
<body>
  <header>
    <h1>Arrangement Plan</h1>
    <p>{html_escape(result.get("source_summary", ""))}</p>
  </header>
  <main>
    <section class="panel">
      <h2>{html_escape(result.get("song_form", "Arrangement"))}</h2>
      <p>{html_escape(result.get("creative_rationale", ""))}</p>
    </section>
    <table>
      <thead><tr><th>Section</th><th>Bars</th><th>Intensity</th><th>Intent</th><th>Tracks</th></tr></thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
  </main>
</body>
</html>
"""
    html_path.write_text(content, encoding="utf-8")
    return {"arrangement_json": relative_to_root(json_path), "arrangement_html": relative_to_root(html_path)}


def enrich_arrangement_payload(payload: dict[str, object]) -> dict[str, object]:
    enriched = dict(payload)
    workflow = payload.get("workflow_result")
    if not isinstance(workflow, dict):
        enriched["resolved_workflow_context"] = {"available": False, "reason": "No workflow_result in request."}
        return enriched

    report_path = workspace_path(workflow.get("report"))
    revision_kit_dir = workspace_path(workflow.get("revision_kit"))
    kit_dir = workspace_path(workflow.get("kit"))
    llm_review_path = workspace_path(workflow.get("llm_review"))
    reselect_plan_path = workspace_path(workflow.get("auto_reselect_plan"))

    revision_manifest = read_json_file(revision_kit_dir / "manifest.json" if revision_kit_dir else None)
    first_manifest = read_json_file(kit_dir / "manifest.json" if kit_dir else None)
    llm_review = read_json_file(llm_review_path)
    reselect_plan = read_json_file(reselect_plan_path)

    context = {
        "available": True,
        "session_id": workflow.get("session_id", ""),
        "paths": {
            "session_report": relative_to_root(report_path),
            "kit": relative_to_root(kit_dir),
            "revision_kit": relative_to_root(revision_kit_dir),
            "llm_review": relative_to_root(llm_review_path),
            "auto_reselect_plan": relative_to_root(reselect_plan_path),
        },
        "files_read": {
            "session_report": bool(report_path and report_path.exists()),
            "kit_manifest": isinstance(first_manifest, list),
            "revision_kit_manifest": isinstance(revision_manifest, list),
            "llm_review": isinstance(llm_review, dict),
            "auto_reselect_plan": isinstance(reselect_plan, dict),
        },
        "revision_kit_manifest": compact_manifest_items(revision_manifest),
        "initial_kit_manifest": compact_manifest_items(first_manifest),
        "llm_sample_review": compact_llm_review(llm_review),
        "auto_reselect_plan": compact_reselect_plan(reselect_plan),
        "session_report_excerpt": read_report_excerpt(report_path),
    }
    enriched["resolved_workflow_context"] = context
    return enriched


class Handler(SimpleHTTPRequestHandler):
    server_version = "PhonkMidiKitAgentServer/0.1"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        super().end_headers()

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.end_headers()

    def do_GET(self) -> None:
        if urlparse(self.path).path == "/api/status":
            self.write_json({"ok": True, "root": str(ROOT)})
            return
        super().do_GET()

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/workflow":
            self.handle_workflow()
            return
        if path == "/api/rescan":
            self.handle_rescan()
            return
        if path == "/api/recommend":
            self.handle_recommend()
            return
        if path == "/api/arrangement":
            self.handle_arrangement()
            return
        self.write_json({"ok": False, "error": f"Unknown endpoint: {path}"}, status=404)

    def read_json_body(self) -> dict[str, object]:
        length = int(self.headers.get("content-length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def write_json(self, payload: dict[str, object], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_workflow(self) -> None:
        try:
            payload = self.read_json_body()
            preset = safe_text(payload.get("preset"), "dark_drift")
            key = safe_text(payload.get("key"), "E")
            scale = safe_text(payload.get("scale"), "minor")
            bpm = safe_int(payload.get("bpm"), 128, 80, 220)
            bars = safe_int(payload.get("bars"), 8, 4, 64)
            seed = safe_text(payload.get("seed"), "phonk-web")
            tags = safe_text(payload.get("tags"), "")
            brief = safe_text(payload.get("brief")) or f"{preset} {key} {scale} {bpm} bpm {bars} bars {tags}".strip()
            session_id = safe_text(payload.get("session_id")) or f"web-{preset}-{key}-{bpm}bpm-{seed}"
            cmd = [
                sys.executable,
                "./tools/phonk_workflow.py",
                "--brief",
                brief,
                "--root",
                str(SAMPLE_ROOT),
                "--out",
                "./output/sessions",
                "--session-id",
                session_id,
                "--seed",
                seed,
                "--key",
                key,
                "--bpm",
                str(bpm),
                "--tags",
                tags,
            ]
            result = run_command(cmd)
            session_dir = Path("output/sessions") / session_id
            response = {
                **result,
                "command": " ".join(cmd),
                "session_id": session_id,
                "session_dir": str(session_dir),
                "report": str(session_dir / "phonk_agent_session_report.html"),
                "kit": str(session_dir / "kit"),
                "revision_kit": str(session_dir / "kit_revision_2"),
                "llm_review": str(session_dir / "llm_sample_review.json"),
                "auto_reselect_plan": str(session_dir / "auto_reselect_plan.json"),
            }
            self.write_json(response, status=200 if result["ok"] else 500)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=500)

    def handle_rescan(self) -> None:
        try:
            cmd = [
                sys.executable,
                "./tools/sample_indexer.py",
                "--root",
                str(SAMPLE_ROOT),
                "--json",
                "./output/sample_index.json",
                "--html",
                "./output/sample_scan_report.html",
            ]
            result = run_command(cmd, timeout=1800)
            response = {
                **result,
                "command": " ".join(cmd),
                "json": "output/sample_index.json",
                "report": "output/sample_scan_report.html",
            }
            self.write_json(response, status=200 if result["ok"] else 500)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=500)

    def handle_recommend(self) -> None:
        try:
            payload = self.read_json_body()
            key = safe_text(payload.get("key"), "E")
            bpm = safe_int(payload.get("bpm"), 128, 80, 220)
            seed = safe_text(payload.get("seed"), "phonk-web")
            tags = parse_tags(payload.get("tags"))

            from sample_indexer import choose, load_preferences, score_breakdown
            import random

            records = load_index_records(ROOT / "output" / "sample_index.json")
            preferences = load_preferences(ROOT / "output" / "sample_preferences.json")
            recommendations: dict[str, list[dict[str, object]]] = {}
            for section in desired_recommendation_sections():
                section_id = safe_text(section.get("id"))
                roles = [safe_text(role) for role in section.get("roles", []) if safe_text(role)]
                count = safe_int(section.get("count"), 3, 1, 12)
                selected = choose(
                    records,
                    roles,
                    count,
                    key,
                    bpm,
                    tags,
                    preferences,
                    random.Random(f"{seed}:recommend:{section_id}"),
                )
                recommendations[section_id] = []
                for record in selected:
                    breakdown = score_breakdown(record, key, bpm, tags, preferences)
                    recommendations[section_id].append({
                        "record": asdict(record),
                        "score": breakdown["total"],
                        "why": breakdown["notes"],
                    })

            self.write_json({
                "ok": True,
                "source": "python_sample_indexer",
                "total": len(records),
                "tags": sorted(tags),
                "recommendations": recommendations,
            })
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=500)

    def handle_arrangement(self) -> None:
        try:
            payload = self.read_json_body()
            enriched_payload = enrich_arrangement_payload(payload)
            from phonk_workflow import (
                call_openai_compatible_chat,
                llm_config_from_env,
                load_env_file,
                should_use_llm,
            )

            load_env_file(ROOT / ".env")
            config = llm_config_from_env()
            use_llm, reason = should_use_llm(config)
            if not use_llm:
                self.write_json({
                    "ok": False,
                    "status": "fallback",
                    "reason": reason,
                    "message": "LLM arrangement agent is not configured; use browser fallback.",
                    "context_used": enriched_payload.get("resolved_workflow_context", {}).get("files_read", {}),
                })
                return

            messages = [
                {
                    "role": "system",
                    "content": (
                        "你是一个专门帮助新手制作 phonk house / drift phonk 的编排 agent。"
                        "你要根据 MIDI 摘要、kit 采样摘要、BPM/key/风格，给出能直接照着在 FL Studio Playlist 里操作的编排建议。"
                        "不要泛泛而谈。每个段落必须具体到 Drums、Bass、Cowbell、Lead、Chord Stab、FX/Vocal 该进入、静音、删减、滤波或变化的位置。"
                        "不要套用固定 72 小节模板；如果用户说已经做好 build up 或 drop，你要围绕已完成部分补足 intro、break、variation、outro。"
                        "段落数量、段落名称、小节范围都可以自由决定，必须根据 project_context.arrangement_request 和实际 kit/midi 信息变化。"
                        "至少在 3 个轨道动作里点名具体 sample 文件名或 section 里的素材特征。"
                        "如果 project_context.resolved_workflow_context 里有 revision_kit_manifest、llm_sample_review、auto_reselect_plan，"
                        "必须优先参考这些最终工作流结果，而不是只参考浏览器即时推荐。"
                        "只返回 JSON，不要 Markdown。"
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps({
                        "task": "Create a practical full-song arrangement plan for a beginner phonk producer.",
                        "required_json_shape": {
                            "status": "ok",
                            "source_summary": "short sentence about what you used",
                            "song_form": "recommended total bars and main sections",
                            "creative_rationale": "why this structure fits this exact MIDI and kit",
                            "assumptions": ["short assumption strings"],
                            "section_plan": [
                                {
                                    "section": "section name chosen by you",
                                    "bars": "bar range chosen by you",
                                    "intensity": 1,
                                    "intent": "what this section should do",
                                    "tracks": {
                                        "Drums": "specific FL action",
                                        "Bass": "specific FL action",
                                        "Cowbell": "specific FL action",
                                        "Lead": "specific FL action",
                                        "Chord Stab": "specific FL action",
                                        "FX / Vocal": "specific FL action"
                                    }
                                }
                            ],
                            "workflow_tips": ["concrete FL Studio operation tips"],
                            "variation_ideas": ["alternative arrangement choices for the same material"],
                            "risks": ["things to check by ear"]
                        },
                        "project_context": enriched_payload,
                    }, ensure_ascii=False),
                },
            ]
            result = call_openai_compatible_chat(config, messages)
            result.setdefault("status", "ok")
            result["ok"] = True
            result["provider"] = config["provider"]
            result["model"] = config["model"]
            result["context_used"] = enriched_payload.get("resolved_workflow_context", {}).get("files_read", {})
            result["saved"] = save_arrangement_plan(enriched_payload, result)
            self.write_json(result)
        except Exception as exc:
            self.write_json({"ok": False, "status": "error", "error": str(exc)}, status=500)


def main() -> int:
    port = safe_int(sys.argv[1] if len(sys.argv) > 1 else None, 8765, 1024, 65535)
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/phonk_midi_agent.html"
    print(f"Phonk MIDI Kit Agent server: {url}")
    print("Press Ctrl+C to stop.")
    try:
        webbrowser.open(url)
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
