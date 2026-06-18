#!/usr/bin/env python3
"""Local bridge server for the Phonk MIDI Kit Agent HTML app.

The browser cannot execute local Python directly. This tiny stdlib server
serves the HTML file and exposes localhost-only endpoints that run the sample
indexer and LangGraph-style workflow.
"""

from __future__ import annotations

import json
import subprocess
import sys
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]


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


def run_command(args: list[str]) -> dict[str, object]:
    completed = subprocess.run(
        args,
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=240,
        check=False,
    )
    return {
        "ok": completed.returncode == 0,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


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
                "./sample",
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
                "./sample",
                "--json",
                "./output/sample_index.json",
                "--html",
                "./output/sample_scan_report.html",
            ]
            result = run_command(cmd)
            response = {
                **result,
                "command": " ".join(cmd),
                "json": "output/sample_index.json",
                "report": "output/sample_scan_report.html",
            }
            self.write_json(response, status=200 if result["ok"] else 500)
        except Exception as exc:
            self.write_json({"ok": False, "error": str(exc)}, status=500)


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
