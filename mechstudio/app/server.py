"""Local UI server. Binds to the loopback interface only; no external traffic."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..design import base
from ..design.params import DesignError
from ..jobs import improve, ratings
from ..jobs.runner import code_stamp
from ..library import store
from ..library.store import LibraryError, load_library
from ..verify import competition

ROOT = Path(__file__).resolve().parents[2]
STATIC = Path(__file__).parent / "static"
JOBS = ROOT / "out" / "jobs"
RATINGS = ROOT / "user_ratings"     # the owner's opinions: on this computer only, never in the repository
JOB_ID = re.compile(r"^\d{8}-\d{6}-\d{3}$")
KEY = re.compile(r"^[0-9a-f]{16}$")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json"}

_processes: dict[str, subprocess.Popen] = {}
_lock = threading.Lock()


def _worker(*args: str) -> list[str]:
    return [sys.executable, "-X", "utf8", "-m", "mechstudio.jobs.worker", *args]


def _start_job(directory: Path) -> None:
    with _lock:
        running = _processes.get(directory.name)
        if running and running.poll() is None:
            return
        log = (directory / "worker.log").open("ab")
        _processes[directory.name] = subprocess.Popen(_worker("run", str(directory)), cwd=ROOT,
                                                      stdout=log, stderr=subprocess.STDOUT)
        log.close()


def withdraw_standing(state: dict) -> dict:
    """Jobs saved by an older version may hold designs with a standing controller.

    The board has to be parallel to the ground, so those are never offered again.
    The saved file is left as it is.
    """
    for result in state.get("results", []):
        if (result.get("layout") or {}).get("controller") in ("rear", "front"):
            result.update(status="rejected", message="制御基板を立てた旧版の案は使いません(地面と平行が条件です)")
            if state.get("best") == result.get("key"):
                state["best"] = None
    return state


def job_state(directory: Path) -> dict:
    try:
        state = json.loads((directory / "job.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, PermissionError):
        state = {"status": "starting", "results": [], "done": 0, "total": 0, "best": None, "message": ""}
    state = withdraw_standing(state)
    process = _processes.get(directory.name)
    alive = process is not None and process.poll() is None
    if not alive and state["status"] in ("running", "paused", "starting"):
        if process is not None:
            state.update(status="error", message="ワーカーが異常終了しました(worker.log を確認)")
        else:
            state.update(status="stopped", message="前回の実行は中断されました(再開できます)")
    elif alive and state["status"] == "running" and (directory / "control").exists():
        if (directory / "control").read_text(encoding="utf-8").strip() == "stop":
            state["status"] = "stopping"
    elif alive and state["status"] not in ("running", "paused"):
        state["status"] = "running"
    return state


def improve_state() -> dict:
    try:
        state = json.loads((improve.state_dir() / "state.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, PermissionError):
        state = {"status": "idle", "message": "未実行", "history": [], "tried": 0}
    process = _processes.get("improve")
    alive = process is not None and process.poll() is None
    if alive:
        state["status"] = "running"
    elif state["status"] == "running":
        state.update(status="stopped" if process is None else "error",
                     message="前回の実行は中断されました" if process is None else "異常終了しました(worker.log を確認)")
    state["adopted"] = improve.adopted_rules()
    state["history"] = state.get("history", [])[-30:]
    return state


def _invalid(request: dict) -> str | None:
    """Input that can be rejected at once, before a search is started."""
    try:
        competition.selected(request)
        if request.get("kind") == "base":
            base.selection(request, base.make_params(request, load_library()))
    except DesignError as error:
        return str(error)
    except (TypeError, AttributeError, KeyError, ValueError):
        return "条件の形式が正しくありません"
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "MechanismStudio"

    def log_message(self, format, *args):      # keep the console quiet
        pass

    def _send(self, status: int, body: bytes, content_type: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = HTTPStatus.OK) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json")

    def _local(self) -> bool:
        """Reject DNS-rebinding and cross-site requests."""
        allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if self.headers.get("Host") not in allowed:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin.removeprefix("http://") in allowed

    def do_GET(self):
        if not self._local():
            return self._json({"error": "forbidden"}, HTTPStatus.FORBIDDEN)
        parts = [p for p in self.path.split("?")[0].split("/") if p]
        if parts[:1] != ["api"]:
            return self._static(parts)
        if parts == ["api", "library"]:
            origin = store.origins()
            return self._json([{**asdict(c), "origin": origin.get(c.id)} for c in load_library().values()])
        if parts == ["api", "examples"]:
            return self._json({p.stem: json.loads(p.read_text(encoding="utf-8"))
                               for p in sorted((ROOT / "examples").glob("*.json"))})
        if parts == ["api", "competitions"]:
            return self._json(competition.profiles())
        if parts == ["api", "jobs"]:
            jobs = []
            for directory in sorted(JOBS.glob("*"), reverse=True)[:20]:
                if JOB_ID.match(directory.name) and (directory / "request.json").exists():
                    request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
                    jobs.append({"id": directory.name, "name": request.get("name", "")})
            return self._json(jobs)
        if parts == ["api", "ratings"]:
            return self._json({"preferences": ratings.preferences(RATINGS), "records": ratings.load(RATINGS)})
        if parts == ["api", "improve"]:
            return self._json(improve_state())
        if parts == ["api", "improve", "export"]:
            return self._json({"format": "mechanism-studio-rules", "version": 1,
                               "rules": improve.adopted_rules()})
        directory = self._job_dir(parts)
        if directory is None:
            return self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        if len(parts) == 3:
            return self._json({"id": directory.name, **job_state(directory)})
        if len(parts) == 5 and parts[3] == "mesh" and KEY.match(parts[4]):
            target = directory / f"mesh-{parts[4]}.json"
            if not target.exists():
                done = subprocess.run(_worker("mesh", str(directory), parts[4]), cwd=ROOT,
                                      capture_output=True, timeout=300)
                if done.returncode or not target.exists():
                    return self._json({"error": "表示形状を作れませんでした"}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return self._send(HTTPStatus.OK, target.read_bytes(), "application/json")
        return self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        if not self._local() or self.headers.get("Content-Type") != "application/json":
            return self._json({"error": "forbidden"}, HTTPStatus.FORBIDDEN)
        parts = [p for p in self.path.split("/") if p]
        length = int(self.headers.get("Content-Length") or 0)
        largest = 40_000_000 if parts == ["api", "library", "import"] else 1_000_000
        if not 0 < length <= largest:
            return self._json({"error": "bad request"}, HTTPStatus.BAD_REQUEST)
        try:
            body = json.loads(self.rfile.read(length))
            assert isinstance(body, dict)
        except (ValueError, AssertionError):
            return self._json({"error": "bad request"}, HTTPStatus.BAD_REQUEST)

        if parts[:2] == ["api", "library"]:
            return self._library(parts[2:], body)

        if parts == ["api", "improve"]:
            return self._improve(body)

        if parts == ["api", "ratings"]:
            job = self._job_dir(["api", "jobs", str(body.get("job", ""))])
            if job is None:
                return self._json({"error": "ジョブがありません"}, HTTPStatus.NOT_FOUND)
            try:
                record = ratings.save(RATINGS, job_state(job), str(body.get("key", "")), dict(body.get("scores", {})),
                                      str(body.get("comment", "")), str(body.get("image", "")), code_stamp())
            except (ValueError, TypeError, OSError) as error:
                return self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
            return self._json({"saved": record["at"], "preferences": ratings.preferences(RATINGS)})

        if parts == ["api", "jobs"]:
            request = body.get("request")
            limit = body.get("time_limit", 900)
            if not isinstance(request, dict) or not isinstance(limit, (int, float)) or not 1 <= limit <= 86400:
                return self._json({"error": "request and time_limit are required"}, HTTPStatus.BAD_REQUEST)
            problem = _invalid(request)
            if problem:
                return self._json({"error": problem}, HTTPStatus.BAD_REQUEST)
            if request.get("kind") == "base":          # recorded in the job, so the order can be reproduced
                request = {k: v for k, v in request.items() if k != "preferences"}
                liked = ratings.preferences(RATINGS) if body.get("use_ratings", True) else {}
                if liked:
                    request["preferences"] = liked
            job_id = time.strftime("%Y%m%d-%H%M%S-") + f"{time.time_ns() // 1_000_000 % 1000:03d}"
            if request.get("kind") == "base" and body.get("use_adopted", True):
                adopted = improve.adopted_rules()          # recorded in the job, so it can be reproduced
                if adopted:
                    request = {**request, "rules": {**adopted, **request.get("rules", {})}}
            directory = JOBS / job_id
            directory.mkdir(parents=True)
            (directory / "request.json").write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
            (directory / "options.json").write_text(json.dumps({"time_limit": limit}), encoding="utf-8")
            _start_job(directory)
            return self._json({"id": job_id})

        directory = self._job_dir(parts)
        if directory is None:
            return self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        if len(parts) == 4 and parts[3] == "control":
            action = body.get("action")
            if action in ("stop", "pause"):
                (directory / "control").write_text(action, encoding="utf-8")
            elif action == "resume":
                (directory / "control").unlink(missing_ok=True)
                _start_job(directory)          # no-op while the worker is alive
            else:
                return self._json({"error": "unknown action"}, HTTPStatus.BAD_REQUEST)
            return self._json({"ok": True})
        if len(parts) == 4 and parts[3] == "export" and KEY.match(str(body.get("key", ""))):
            done = subprocess.run(_worker("export", str(directory), body["key"]), cwd=ROOT,
                                  capture_output=True, timeout=600)
            out = directory / f"export-{body['key']}"
            if done.returncode or not out.exists():
                return self._json({"error": "出力に失敗しました"}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return self._json({"folder": str(out), "files": sorted(p.name for p in out.iterdir())})
        return self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def _library(self, action, body):
        try:
            if not action:
                data = body.get("component")
                if not isinstance(data, dict):
                    raise LibraryError("component is required")
                return self._json({"id": store.save_component(data).id})
            if action == ["delete"]:
                store.delete_component(str(body.get("id", "")))
                return self._json({"ok": True})
            if action == ["import"]:
                return self._json(self._import(body))
        except (LibraryError, ValueError, TypeError, AttributeError, KeyError) as error:
            return self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        return self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def _import(self, body):
        content = base64.b64decode(body.get("data", ""), validate=True)
        if not content.startswith(b"ISO-10303-21"):
            raise LibraryError("STEPファイルではありません")
        with tempfile.TemporaryDirectory() as folder:
            source, answer = Path(folder) / "part.step", Path(folder) / "answer.json"
            source.write_bytes(content)
            name = Path(str(body.get("filename", "part.step"))).name[:120]
            subprocess.run(_worker("import", str(source), name, str(answer)), cwd=ROOT,
                           capture_output=True, timeout=300)
            if not answer.exists():
                raise LibraryError("STEPファイルを読めませんでした")
            result = json.loads(answer.read_text(encoding="utf-8"))
        if "error" in result:
            raise LibraryError(f"STEPファイルを読めませんでした: {result['error']}")
        return result

    def _improve(self, body):
        directory, action = improve.state_dir(), body.get("action")
        directory.mkdir(parents=True, exist_ok=True)
        running = _processes.get("improve")
        alive = running is not None and running.poll() is None
        if action == "start":
            minutes = body.get("minutes", 60)
            if not isinstance(minutes, (int, float)) or not 1 <= minutes <= 1440:
                return self._json({"error": "minutes must be 1..1440"}, HTTPStatus.BAD_REQUEST)
            if not alive:
                (directory / "control").unlink(missing_ok=True)
                with (directory / "worker.log").open("ab") as log:
                    _processes["improve"] = subprocess.Popen(
                        [sys.executable, "-X", "utf8", "-m", "mechstudio.jobs.improve", str(directory),
                         "--minutes", str(minutes)], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        elif action == "stop":
            (directory / "control").write_text("stop", encoding="utf-8")
        elif action == "import":
            if alive:
                return self._json({"error": "実行中は読み込めません"}, HTTPStatus.BAD_REQUEST)
            given = body.get("rules")
            rules = improve.valid_rules(given)
            if not isinstance(given, dict) or len(rules) != len(given):
                return self._json({"error": "規則ファイルに、許可されていない規則か値があります"}, HTTPStatus.BAD_REQUEST)
            (directory / "adopted.json").write_text(json.dumps(rules), encoding="utf-8")
        elif action == "reset":
            if alive:
                return self._json({"error": "実行中はリセットできません"}, HTTPStatus.BAD_REQUEST)
            (directory / "adopted.json").unlink(missing_ok=True)
        else:
            return self._json({"error": "unknown action"}, HTTPStatus.BAD_REQUEST)
        return self._json({"ok": True})

    def _job_dir(self, parts):
        if len(parts) >= 3 and parts[:2] == ["api", "jobs"] and JOB_ID.match(parts[2]):
            directory = JOBS / parts[2]
            return directory if directory.is_dir() else None
        return None

    def _static(self, parts):
        target = (STATIC / "/".join(parts or ["index.html"])).resolve()
        if not target.is_relative_to(STATIC.resolve()) or not target.is_file() or target.suffix not in TYPES:
            return self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        data = target.read_bytes()
        extra = {}
        if target.name == "index.html":
            inline = re.search(rb'<script type="importmap">(.*?)</script>', data, re.S)
            digest = base64.b64encode(hashlib.sha256(inline.group(1)).digest()).decode() if inline else ""
            extra["Content-Security-Policy"] = (
                f"default-src 'self'; script-src 'self' 'sha256-{digest}'; style-src 'self' 'unsafe-inline'")
        return self._send(HTTPStatus.OK, data, TYPES[target.suffix], extra)


def serve(port: int = 8765, open_browser: bool = False) -> None:
    address = f"http://127.0.0.1:{port}/"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError as error:
        raise SystemExit(f"ポート {port} を使えません(すでに起動していませんか): {error}")
    print(f"Mechanism Studio: {address}", flush=True)
    if open_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for process in _processes.values():
            if process.poll() is None:
                process.terminate()
        server.server_close()
