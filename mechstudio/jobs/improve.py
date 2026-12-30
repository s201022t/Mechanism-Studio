"""Unattended improvement of design choices, gated by regression.

Fixed benchmark requests are designed with variations of the generator's own
rules. A variation is adopted only if no benchmark gets worse and at least one
gets better, as judged by the unchanged independent checks. Rules that the
checks themselves use (clearances, wall, engagement, tool size) are locked.

    python -m mechstudio.jobs.improve <state_dir> [--minutes 60]
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from ..design import base, search
from ..design.params import DEFAULT_RULES
from ..library.store import load_library
from .runner import _write, default_workers, read_control

ROOT = Path(__file__).resolve().parents[2]

# Only choices that the verifier does not use as a requirement, and only in the
# direction that cannot weaken something no check can see (strength is not
# analysed, so joints, ribs and walls are never made smaller automatically).
TUNABLE = {
    "component_gap": (2.0, 3.0, 4.0, 5.0),
    "edge_margin": (2.0, 3.0, 5.0),
    "split_lap": (20.0, 24.0),
    "window_rib": (3.0, 4.0),
    "wire_bend_target": (6.0, 8.0),
}
# (name, example, indices into base.layouts())
BENCHMARKS = (
    ("base", "wro_two_wheel", (0, 2, 8, 16, 24, 40)),
    ("base-with-gripper", "wro_with_gripper", (1, 17, 19, 35)),
)


def state_dir() -> Path:
    return Path(os.environ.get("MECHSTUDIO_TUNING_DIR") or ROOT / "out" / "tuning")


def adopted_rules(directory: Path | None = None) -> dict:
    """Rules promoted so far; only tunable names with listed values are honoured."""
    try:
        stored = json.loads(((directory or state_dir()) / "adopted.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return {k: v for k, v in stored.items() if k in TUNABLE and v in TUNABLE[k]}


def benchmarks() -> list[tuple[str, dict, list[dict]]]:
    layouts = base.layouts()
    return [(name, json.loads((ROOT / "examples" / f"{example}.json").read_text(encoding="utf-8")),
             [layouts[i] for i in chosen]) for name, example, chosen in BENCHMARKS]


def summarise(results: list[dict]) -> dict:
    """What one benchmark achieved: how many layouts are sound, and the best one."""
    ok = [r for r in results if r.get("status") == "ok"]
    clean = sum(1 for r in ok if r["report"]["geometric_fail_count"] == 0)
    best = min(ok, key=search.score) if ok else None
    return {"clean": clean, "solved": len(ok), "best": list(search.score(best)) if best else None}


def _rank(summary: dict) -> tuple:
    """Lower is better: a sound best design, then more sound layouts, then its size."""
    best = summary["best"]
    if best is None:
        return (1,)
    fails, parts, length, volume, cable = best
    # small numeric noise must not count as progress
    return (0, fails, -summary["clean"], parts, round(length), round(volume), round(cable / 10))


def compare(current: dict, candidate: dict) -> tuple[bool, str]:
    """(adopt?, reason). Any benchmark getting worse rejects the candidate."""
    better = []
    for name, now in current.items():
        new = candidate[name]
        if new["solved"] < now["solved"] or new["clean"] < now["clean"] or _rank(new) > _rank(now):
            return False, f"悪化: {name}"
        if _rank(new) < _rank(now) or new["solved"] > now["solved"]:
            better.append(name)
    return (True, "改善: " + ", ".join(better)) if better else (False, "改善なし")


def _evaluate_one(request: dict, layout: dict) -> dict:
    return search.evaluate(request, load_library(), layout)[0]


class Evaluator:
    """Real CAD evaluation with a cache on disk, so that a restart loses nothing."""

    def __init__(self, directory: Path, workers: int | None = None):
        self.path, self.workers = directory / "cache.json", workers or default_workers()
        try:
            self.cache = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            self.cache = {}
        self.code = _code_stamp()
        self.pool = None          # one pool for the whole run: the same code judges every variant

    def close(self):
        if self.pool:
            self.pool.shutdown(cancel_futures=True)
            self.pool = None

    def __call__(self, rules: dict, should_stop) -> dict | None:
        jobs, wanted = {}, []
        for name, request, layouts in benchmarks():
            merged = {**request, "rules": {**request.get("rules", {}), **rules}}
            for layout in layouts:
                key = f"{self.code}:{search.candidate_key(merged, layout)}"
                wanted.append((name, key))
                if key not in self.cache:
                    jobs[key] = (merged, layout)
        if jobs:
            self.pool = self.pool or ProcessPoolExecutor(max_workers=self.workers)
            futures = {self.pool.submit(_evaluate_one, *job): key for key, job in jobs.items()}
            for future in as_completed(futures):
                result = future.result()
                result.pop("facts", None)
                self.cache[futures[future]] = result
                _write(self.path, self.cache)
                if should_stop():
                    self.close()
                    return None
        return {name: summarise([self.cache[k] for n, k in wanted if n == name]) for name, _, _ in benchmarks()}


def _code_stamp() -> str:
    """Cached results are only valid for the generator and checks that made them."""
    import hashlib

    digest = hashlib.sha256()
    for path in sorted((ROOT / "mechstudio").rglob("*")):
        if path.suffix in (".py", ".json"):
            digest.update(path.read_bytes())
    return digest.hexdigest()[:8]


def run(directory: Path, minutes: float = 60.0, evaluate=None) -> dict:
    """Greedy one-rule-at-a-time search until nothing improves, time or stop."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "control").unlink(missing_ok=True)
    evaluate = evaluate or Evaluator(directory)
    started = time.monotonic()
    try:
        history = json.loads((directory / "state.json").read_text(encoding="utf-8"))["history"]
    except (FileNotFoundError, json.JSONDecodeError, KeyError):
        history = []
    adopted = adopted_rules(directory)
    state = {"status": "running", "message": "現在の規則を測定中", "adopted": adopted, "history": history,
             "baseline": None, "tried": 0, "pid": os.getpid()}

    def save(status, message):
        state.update(status=status, message=message, elapsed_s=round(time.monotonic() - started, 1))
        _write(directory / "state.json", state)

    def should_stop():
        return read_control(directory) == "stop" or time.monotonic() - started >= minutes * 60

    save("running", state["message"])
    current = evaluate(adopted, should_stop)
    improved = current is not None
    while improved:
        improved = False
        state["baseline"] = current
        for name, values in TUNABLE.items():
            now = adopted.get(name, DEFAULT_RULES[name])
            for value in values:
                if value == now or should_stop():
                    continue
                save("running", f"{name} = {value:g} を検証中")
                candidate = evaluate({**adopted, name: value}, should_stop)
                if candidate is None:
                    continue
                state["tried"] += 1
                adopt, reason = compare(current, candidate)
                history.append({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "rule": name, "from": now,
                                "to": value, "adopted": adopt, "reason": reason, "result": candidate})
                if adopt:
                    adopted[name] = value
                    current = state["baseline"] = candidate
                    _write(directory / "adopted.json", adopted)
                    now, improved = value, True
                save("running", state["message"])
        if should_stop():
            break
    if isinstance(evaluate, Evaluator):
        evaluate.close()
    if read_control(directory) == "stop":
        save("stopped", "停止しました。測定済みの結果は次回に再利用します")
    elif should_stop():
        save("time_limit", "時間上限に達しました。次回は続きから実行します")
    else:
        save("completed", "これ以上改善する変更は見つかりませんでした")
    return state


def main(argv: list[str]) -> int:
    minutes = float(argv[argv.index("--minutes") + 1]) if "--minutes" in argv else 60.0
    run(Path(argv[0]), minutes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
