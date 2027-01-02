"""Unattended design job: resumable, de-duplicated, time limited, stoppable.

State lives in ``<dir>/job.json`` and is rewritten atomically after every
candidate. ``<dir>/control`` containing "stop" or "pause" is honoured between
candidates.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path

from ..cad import kernel
from ..design import animation, arm, base, display, search
from ..design.params import DesignError
from ..library.store import load_library


def _write(path: Path, data) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for attempt in range(20):           # Windows: a reader may hold the target briefly
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            time.sleep(0.05 * (attempt + 1))
    os.replace(temp, path)


def read_control(directory: Path) -> str:
    try:
        return (directory / "control").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""


def default_workers() -> int:
    return max(1, min(3, (os.cpu_count() or 2) - 1))


def code_stamp() -> str:
    """Stored results are only valid for the generator and checks that made them."""
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).resolve().parents[1].rglob("*")):
        if path.suffix in (".py", ".json"):
            digest.update(path.read_bytes())
    return digest.hexdigest()[:8]


class Cache:
    """Evaluated candidates of earlier jobs, for the same code, parts and request.

    The key of a candidate already covers the request and the layout; the folder
    name covers the code and every part record, so a change to either starts over.
    """

    def __init__(self, root: Path, library: dict):
        parts = repr(sorted((k, repr(v)) for k, v in library.items()))
        name = f"{code_stamp()}-{hashlib.sha256(parts.encode('utf-8')).hexdigest()[:8]}"
        self.path = Path(root) / name
        if Path(root).is_dir():          # results of older code or parts are never used again
            for old in Path(root).iterdir():
                if old.is_dir() and old.name != name:
                    shutil.rmtree(old, ignore_errors=True)
        self.path.mkdir(parents=True, exist_ok=True)

    def load(self, key: str, directory: Path) -> dict | None:
        try:
            result = json.loads((self.path / f"{key}.json").read_text(encoding="utf-8"))
            if result["status"] == "ok":
                shutil.copyfile(self.path / f"mesh-{key}.json", directory / f"mesh-{key}.json")
        except (OSError, ValueError, KeyError):
            return None
        return result

    def save(self, result: dict, directory: Path) -> None:
        key = result["key"]
        if result["status"] == "ok":
            mesh = directory / f"mesh-{key}.json"
            if not mesh.exists():
                return
            shutil.copyfile(mesh, self.path / mesh.name)
        _write(self.path / f"{key}.json", result)


def _evaluate(request: dict, library: dict, layout: dict, directory: Path) -> dict:
    """Worker entry point: CAD shapes stay in the worker, only results return.

    The display mesh is written while the design is in memory, so that showing a
    candidate does not have to generate it again.
    """
    result, design = search.evaluate(request, library, layout)
    if design is not None:
        display.write_design_mesh(directory / f"mesh-{result['key']}.json", design)
    return result


def no_solution(results, request: dict | None = None) -> str:
    """Why nothing can be offered, and what could be changed."""
    reasons: dict[str, int] = {}
    for result in results:
        if result.get("status") == "ok":
            for check in result["report"]["checks"]:
                if check["geometric"] == "FAIL":
                    reasons[check["title"]] = reasons.get(check["title"], 0) + 1
        elif result.get("message"):
            reasons[result["message"]] = reasons.get(result["message"], 0) + 1
    if not reasons:
        return ""
    top = sorted(reasons.items(), key=lambda item: -item[1])[:3]
    changes = []
    if (request or {}).get("symmetry") == "strict":
        changes.append("左右対称を「対称優先」にする")
    if (request or {}).get("breadboard_mount") is False:
        changes.append("「小基板をブレッドボードに載せる」を有効にする")
    changes.append("部品の個数、トレッド、アームの条件を変える")
    return ("条件を満たす案がありません。多かった理由: " + " / ".join(f"{text}({count}案)" for text, count in top)
            + "。変更の候補: " + "、".join(changes) + "。")


def run_arm_job(request: dict, directory: Path, library: dict) -> dict:
    """The arm stage has one arrangement today, so the job is a single evaluation."""
    state = {"request": request, "status": "running", "total": 1, "done": 0, "results": [],
             "best": None, "message": "生成中", "pid": os.getpid()}
    _write(directory / "job.json", state)
    key = search.candidate_key(request, {})
    try:
        stage = arm.generate(request, library)
    except (DesignError, kernel.CadError) as error:
        kind = getattr(error, "kind", "geometry")
        state.update(status="needs_input" if kind == "missing_input" else "completed", message=str(error),
                     results=[{"key": key, "layout": {}, "status": "rejected", "kind": kind,
                               "message": str(error), "missing": getattr(error, "missing", [])}], done=1)
    else:
        report = stage["report"].to_dict()
        size = kernel.size(kernel.compound(list(stage["printed"].values())))
        volume = sum(kernel.volume(s) for s in stage["printed"].values())
        result = {"key": key, "layout": {}, "status": "ok", "report": report, "facts": stage["facts"],
                  "metrics": {"size_mm": [round(v, 1) for v in size], "part_count": len(stage["printed"]),
                              "printed_volume_cm3": round(volume / 1000, 1)}}
        clean = report["geometric_fail_count"] == 0
        state.update(status="completed", results=[result], done=1, best=key if clean else None,
                     message="生成しました" if clean else no_solution([result], request))
        if clean:
            search.export_mechanism(stage, request, result, directory / "best")
        color = library[request["servo"]].color
        display.write_mesh(directory / f"mesh-{key}.json", stage["printed"],
                           {n: (s, color, n) for n, s in stage["components"].items()}, animation.of(stage), {})
    _write(directory / "job.json", state)
    return state


def run_job(request: dict, directory: Path, *, time_limit: float = 600, max_candidates: int = 160,
            library: dict | None = None, workers: int | None = None, log=lambda message: None,
            cache: Path | None = None) -> dict:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    library = library or load_library()
    if request.get("kind") == "arm":
        return run_arm_job(request, directory, library)
    state_path = directory / "job.json"
    results: dict[str, dict] = {}
    if state_path.exists():
        previous = json.loads(state_path.read_text(encoding="utf-8"))
        # results of older code were made under older rules (a standing board, say): never reuse them
        if previous.get("request") == request and previous.get("code") == code_stamp():
            results = {r["key"]: r for r in previous.get("results", [])}
    (directory / "control").unlink(missing_ok=True)

    every = base.layouts(request)
    layouts = every[:max_candidates + sum(1 for l in every if l.get("frame"))]    # the frames do not use up the cap
    started = time.monotonic()
    state = {"request": request, "status": "running", "total": len(layouts), "done": 0,
             "results": [], "best": None, "message": "", "pid": os.getpid(), "code": code_stamp()}

    priority = request.get("priority", "size")
    preferences = request.get("preferences")

    def rank(result: dict) -> tuple:
        return search.score(result, priority, preferences)

    def snapshot(status: str, message: str) -> None:
        ordered = [results[k] for k in (search.candidate_key(request, l) for l in layouts) if k in results]
        # a candidate with a failed check is kept in the record but never offered
        usable = sorted((r for r in ordered if r.get("status") == "ok" and not r.get("duplicate_of")
                         and r["report"]["geometric_fail_count"] == 0), key=rank)
        state.update(status=status, message=message, results=ordered, done=len(ordered),
                     best=usable[0]["key"] if usable else None,
                     elapsed_s=round(time.monotonic() - started, 1))
        _write(state_path, state)

    status, message = "completed", ""
    pending = [l for l in layouts if search.candidate_key(request, l) not in results]
    # Arithmetic screening first: impossible layouts cost nothing, and the most compact
    # ones are built first so that a good design appears early.
    exhaustive = request.get("search") == "exhaustive"
    bounds: dict[str, dict] = {}
    snapshot("running", "配置を事前確認中")
    for layout in list(pending):
        key = search.candidate_key(request, layout)
        found = search.plan(request, library, layout)
        if found.pop("ok"):
            bounds[key] = found
            continue
        results[key] = found
        pending.remove(layout)
        if found.get("kind") == "missing_input":
            status, message = "needs_input", found["message"]
            pending.clear()
            break
    def likely(layout: dict) -> tuple:
        bound = bounds[search.candidate_key(request, layout)]
        order = (bound["length"], bound["extra_parts"])
        # probably unbalanced ones are tried later, so that a sound design shows up sooner
        return (not bound.get("balanced", True), *(order if priority == "size" else order[::-1]))

    pending.sort(key=likely)
    # start with the most likely layout of each controller position: the short ones
    # are not always sound, and a first good design should not wait for all of them
    leads = list({(l.get("controller"), l.get("frame")): l for l in reversed(pending)}.values())[::-1]
    leads.sort(key=likely)
    pending = leads + [l for l in pending if l not in leads]

    def prune() -> None:
        """Drop layouts that cannot rank above the best clean design found so far."""
        if exhaustive:
            return
        clean = [r for r in results.values() if r.get("status") == "ok" and r["report"]["geometric_fail_count"] == 0]
        if not clean:
            return
        # each way of building is searched for its own best, so that there is one of each to compare
        leaders: dict[str, dict] = {}
        for r in sorted(clean, key=rank):
            leaders.setdefault(search.family(r["layout"]), r)
        for layout in list(pending):
            key = search.candidate_key(request, layout)
            best = leaders.get(search.family(layout))
            if best is None:
                continue
            constant = best["metrics"]["part_count"] - best["extra_parts"]
            favour = search.liking(layout, preferences) - search.liking(best["layout"], preferences)
            if search.cannot_beat(bounds[key], best, constant, priority, favour):
                pending.remove(layout)
                results[key] = {"key": key, "layout": layout, "status": "skipped", "kind": "not_competitive",
                                "message": "最良候補より長くなるか部品が増えるため生成していません", "missing": []}

    store = Cache(cache, library) if cache else None
    if store:
        for layout in list(pending):
            key = search.candidate_key(request, layout)
            found = store.load(key, directory)
            if found:
                found["extra_parts"] = bounds[key]["extra_parts"]
                results[key] = found
                pending.remove(layout)
        prune()

    workers = workers or default_workers()
    running: dict = {}
    pool = ProcessPoolExecutor(max_workers=workers) if pending else None
    snapshot("running", "探索中(最初の候補を検査しています)")
    try:
        while pending or running:
            control = read_control(directory)
            expired = time.monotonic() - started >= time_limit
            if status == "completed" and control == "stop":
                status, message = "stopped", "停止しました(再開すると続きから実行します)"
            elif status == "completed" and expired:
                status, message = "time_limit", "時間上限に達しました(再開できます)"
            if status != "completed":
                pending.clear()          # finish what is running, start nothing new
            while pending and len(running) < workers and control != "pause":
                layout = pending.pop(0)
                running[pool.submit(_evaluate, request, library, layout, directory)] = layout
            if not running:
                if pending:
                    snapshot("paused", "一時停止中")
                    time.sleep(0.5)
                continue
            finished, _ = wait(running, timeout=0.5, return_when=FIRST_COMPLETED)
            for future in finished:
                layout = running.pop(future)
                result = future.result()
                result["extra_parts"] = bounds[result["key"]]["extra_parts"]
                results[result["key"]] = result
                if store:
                    store.save(result, directory)
                log(f"[{len(results)}/{len(layouts)}] {layout} -> {result['status']}"
                    + (f" geomFAIL={result['report']['geometric_fail_count']}" if result["status"] == "ok"
                       else f" {result['message']}"))
                if result.get("kind") == "missing_input":
                    status, message = "needs_input", result["message"]
                    pending.clear()
                prune()
                snapshot("running", "探索中")
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)

    # duplicates are decided in layout order so that the outcome does not depend on timing
    seen: dict[str, str] = {}
    for layout in layouts:
        result = results.get(search.candidate_key(request, layout))
        if result and result.get("status") == "ok":
            result.pop("duplicate_of", None)
            # two ways of building can hold the bought parts in the same places and still differ
            first = seen.setdefault((search.family(layout), result["signature"]), result["key"])
            if first != result["key"]:
                result["duplicate_of"] = first

    snapshot(status, message)
    best = results.get(state["best"]) if state["best"] else None
    if best:
        design = base.generate(request, library, best["layout"])
        search.export(design, best, directory / "best")
        summary = ("最良候補を出力しました。形状検査の不合格なし。"
                   + ("" if best["report"]["approved_for_manufacturing"] else "未検証項目があるため製造承認はできません。"))
        snapshot(status, (message + " " + summary).strip())
    else:
        snapshot(status, (message + " " + no_solution(results.values(), request)).strip())
    return state
