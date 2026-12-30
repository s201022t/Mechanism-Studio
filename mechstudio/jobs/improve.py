"""Unattended improvement of design choices, gated by regression.

Fixed training requests are designed with variations of the generator's own
rules. A variation is adopted only if no training benchmark gets worse and at
least one gets better, as judged by the unchanged independent checks. Separate
evaluation requests, never used to choose, then confirm the result: if they get
worse the latest adoptions are rolled back. Rules that the checks themselves use
(clearances, wall, engagement, tool size) are locked. This is a bounded search
over design rules, not machine learning.

    python -m mechstudio.jobs.improve <state_dir> [--minutes 60]
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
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


# Never used to choose a change: only to confirm that a gain holds on other requests.
# (name, example, changes to the request, indices into base.layouts())
HOLDOUT = (
    ("eval-wide", "wro_two_wheel", {"track_mm": 186, "line_sensor_pitch_mm": 30}, (1, 17, 41)),
    ("eval-m3-strict", "wro_two_wheel", {"extension_standard": "m3", "symmetry": "strict"}, (0, 16, 40)),
    ("eval-arm-rack", "wro_with_gripper", {"arm.mechanism": "rack"}, (17, 19)),
)


def state_dir() -> Path:
    return Path(os.environ.get("MECHSTUDIO_TUNING_DIR") or ROOT / "out" / "tuning")


def valid_rules(stored) -> dict:
    """Only tunable names with listed values are honoured, wherever the rules came from."""
    if not isinstance(stored, dict):
        return {}
    return {k: v for k, v in stored.items() if k in TUNABLE and v in TUNABLE[k]}


def adopted_rules(directory: Path | None = None) -> dict:
    """Rules promoted so far; only tunable names with listed values are honoured."""
    try:
        stored = json.loads(((directory or state_dir()) / "adopted.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return valid_rules(stored)


def holdout() -> list[tuple[str, dict, list[dict]]]:
    layouts, found = base.layouts(), []
    for name, example, changes, chosen in HOLDOUT:
        request = json.loads((ROOT / "examples" / f"{example}.json").read_text(encoding="utf-8"))
        for key, value in changes.items():
            if key.startswith("arm."):
                request["arm"][key[4:]] = value
                request["arm"].pop("object", None)
            else:
                request[key] = value
        found.append((name, request, [layouts[i] for i in chosen]))
    return found


def benchmarks() -> list[tuple[str, dict, list[dict]]]:
    layouts = base.layouts()
    return [(name, json.loads((ROOT / "examples" / f"{example}.json").read_text(encoding="utf-8")),
             [layouts[i] for i in chosen]) for name, example, chosen in BENCHMARKS]


def summarise(results: list[dict]) -> dict:
    """What one benchmark achieved: how many layouts are sound, and the best one."""
    ok = [r for r in results if r.get("status") == "ok"]
    clean = sum(1 for r in ok if r["report"]["geometric_fail_count"] == 0)
    best = min(ok, key=search.score) if ok else None
    seconds = [r["seconds"] for r in ok if "seconds" in r]
    return {"clean": clean, "solved": len(ok), "best": list(search.score(best)) if best else None,
            "tried": len(results), "seconds": round(sum(seconds) / len(seconds), 1) if seconds else None}


def _rank(summary: dict) -> tuple:
    """Lower is better: a sound best design, then more sound layouts, then its size."""
    best = summary["best"]
    if best is None:
        return (1,)
    fails, length, parts, volume, cable = best
    # small numeric noise must not count as progress
    return (0, fails, -summary["clean"], round(length), parts, round(volume), round(cable / 10))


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
    started = time.monotonic()
    result = search.evaluate(request, load_library(), layout)[0]
    result["seconds"] = round(time.monotonic() - started, 1)
    return result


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

    def __call__(self, rules: dict, should_stop, suite=benchmarks) -> dict | None:
        jobs, wanted = {}, []
        for name, request, layouts in suite():
            merged = {**request, "rules": {**request.get("rules", {}), **rules}}
            for layout in layouts:
                key = f"{self.code}:{search.candidate_key(merged, layout)}"
                wanted.append((name, key))
                if key not in self.cache:
                    jobs[key] = (merged, layout)
        if jobs:
            # workers are replaced now and then, so a long run cannot accumulate kernel memory
            self.pool = self.pool or ProcessPoolExecutor(max_workers=self.workers, max_tasks_per_child=12)
            futures = {self.pool.submit(_evaluate_one, *job): key for key, job in jobs.items()}
            for future in as_completed(futures):
                try:
                    result = future.result()
                except BrokenProcessPool:       # a crashed worker: say so, start afresh next time
                    self.close()
                    raise
                result.pop("facts", None)
                self.cache[futures[future]] = result
                _write(self.path, self.cache)
                if should_stop():
                    self.close()
                    return None
        return {name: summarise([self.cache[k] for n, k in wanted if n == name]) for name, _, _ in suite()}


def _code_stamp() -> str:
    """Cached results are only valid for the generator and checks that made them."""
    import hashlib

    digest = hashlib.sha256()
    for path in sorted((ROOT / "mechstudio").rglob("*")):
        if path.suffix in (".py", ".json"):
            digest.update(path.read_bytes())
    return digest.hexdigest()[:8]


def confirm(adopted: dict, order: list, evaluate, evaluate_holdout, should_stop, history) -> tuple[dict, dict | None]:
    """Check the adopted rules on unseen requests; undo the latest changes until none is worse.

    Returns (rules kept, comparison of default and kept rules or None if stopped).
    """
    reference = evaluate_holdout({}, should_stop)
    kept, order = dict(adopted), list(order)
    while reference is not None:
        measured = evaluate_holdout(kept, should_stop)
        if measured is None:
            break
        worse = [n for n in reference if measured[n]["solved"] < reference[n]["solved"]
                 or measured[n]["clean"] < reference[n]["clean"] or _rank(measured[n]) > _rank(reference[n])]
        if not worse or not kept:
            return kept, {"default": reference, "adopted": measured, "worse": worse}
        name = order.pop() if order else next(reversed(kept))
        previous = kept.pop(name, None)
        history.append({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "rule": name, "from": previous,
                        "to": DEFAULT_RULES[name], "adopted": False,
                        "reason": "評価用の条件で悪化したため取り消し: " + ", ".join(worse)})
    return kept, None


def run(directory: Path, minutes: float = 60.0, evaluate=None, evaluate_holdout=None) -> dict:
    """Greedy one-rule-at-a-time search until nothing improves, time or stop."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "control").unlink(missing_ok=True)
    evaluate = evaluate or Evaluator(directory)
    if evaluate_holdout is None and isinstance(evaluate, Evaluator):
        def evaluate_holdout(rules, stop):
            return evaluate(rules, stop, suite=holdout)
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
    if evaluate_holdout and adopted and not should_stop():
        save("running", "評価用の条件で確認中")
        order = [h["rule"] for h in history if h.get("adopted") and h["rule"] in adopted]
        kept, evaluation = confirm(adopted, order, evaluate, evaluate_holdout, should_stop, history)
        if evaluation is not None:
            adopted.clear()
            adopted.update(kept)
            state["evaluation"] = evaluation
            _write(directory / "adopted.json", adopted)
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
