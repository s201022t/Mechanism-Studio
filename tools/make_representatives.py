"""Generate the representative designs of T00 and record what the checks said.

    .venv\\Scripts\\python -X utf8 tools\\make_representatives.py [case ...]

Each case is a real search job. Output goes to out/representative/<case>/ (not
committed): job.json, best/ (STEP, STL, 3MF, BOM, assembly instructions, check
report, read-back check). A summary table is written to out/representative/summary.md.
"""
from __future__ import annotations

import copy
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mechstudio.jobs.runner import run_job  # noqa: E402

OUT = ROOT / "out" / "representative"
ARMS = ("rack", "slider", "gripper", "lift", "pick")


def example(name: str) -> dict:
    return json.loads((ROOT / "examples" / f"{name}.json").read_text(encoding="utf-8"))


def cases() -> dict[str, dict]:
    base = example("wro_two_wheel")
    found = {
        "base_fewest_parts": {**base, "priority": "parts"},
        "base_compact": {**base, "priority": "size"},
        "base_symmetric": {**base, "symmetry": "strict"},
    }
    other = copy.deepcopy(base)                       # a different set of parts
    other["components"] = [c for c in other["components"]
                           if c["id"] not in ("mpu6050-breakout", "adafruit-ads7128")]
    for entry in other["components"]:
        if entry["id"] == "maker-reflect-130181":
            entry["count"] = 2
    found["base_other_parts"] = other

    def counted(**counts):
        request = copy.deepcopy(base)
        for entry in request["components"]:
            entry["count"] = counts.get(entry["id"].replace("-", "_"), entry["count"])
        return request

    found["base_two_casters"] = counted(misumi_bchljj8=2)
    found["base_no_adc"] = counted(adafruit_ads7128=0)
    found["base_no_breadboard"] = counted(likenny_breadboard_170=0)
    for kind in ARMS:
        found[f"arm_{kind}"] = example(f"arm_{kind}_sg90")
    combined = example("wro_with_gripper")
    for kind in ARMS:
        request = copy.deepcopy(combined)
        arm = request["arm"]
        arm["mechanism"] = kind
        if kind not in ("gripper", "pick"):
            arm.pop("object", None)
        if kind == "pick":
            arm.pop("stroke_mm", None)
            arm["lift_mm"] = example("arm_pick_sg90")["lift_mm"]
        if kind == "lift":
            arm.pop("stroke_mm", None)
            arm.setdefault("lift_mm", example("arm_lift_sg90")["lift_mm"])
        found[f"base_with_{kind}"] = request
    return found


def run_case(name: str, request: dict) -> dict:
    directory = OUT / name
    shutil.rmtree(directory, ignore_errors=True)
    started = time.monotonic()
    first: list[float] = []

    def log(message: str) -> None:
        if not first and "geomFAIL=0" in message:
            first.append(round(time.monotonic() - started))

    state = run_job(request, directory, time_limit=3600, log=log)
    best = next((r for r in state["results"] if r["key"] == state["best"]), None)
    row = {"case": name, "seconds": round(time.monotonic() - started), "status": state["status"],
           "first_clean_s": first[0] if first else None,
           "message": state["message"]}
    if best:
        summary = best["report"]["summary"]
        row.update(size=best["metrics"]["size_mm"], parts=best["metrics"]["part_count"],
                   volume=best["metrics"]["printed_volume_cm3"], layout=best["layout"],
                   geometric_fail=best["report"].get("geometric_fail_count", summary.get("FAIL")),
                   fail=summary.get("FAIL"), unknown=summary.get("UNKNOWN"), passed=summary.get("PASS"),
                   failed_checks=[c["id"] for c in best["report"]["checks"] if c["status"] == "FAIL"])
        check = directory / "best" / "export_check.json"
        if check.exists():
            row["export_readback"] = json.loads(check.read_text(encoding="utf-8"))["passed"]
    (directory / "summary.json").write_text(json.dumps(row, ensure_ascii=False, indent=1), encoding="utf-8")
    return row


def write_table() -> None:
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(OUT.glob("*/summary.json"))]
    lines = ["| ケース | 秒 | 大きさ mm | 印刷点数 | 体積 cm³ | 合格 / 不合格 / 未確定 | 出力の再読込 |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        if "size" not in r:
            lines.append(f"| {r['case']} | {r['seconds']} | 解なし: {r['message'][:80]} | | | | |")
            continue
        back = {True: "一致", False: "不一致", None: "-"}[r.get("export_readback")]
        lines.append(f"| {r['case']} | {r['seconds']} | {' × '.join(map(str, r['size']))} | {r['parts']} | "
                     f"{r['volume']} | {r['passed']} / {r['fail']} / {r['unknown']} | {back} |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str]) -> int:
    every = cases()
    for name in argv or list(every):
        row = run_case(name, every[name])
        print(json.dumps(row, ensure_ascii=False), flush=True)
        write_table()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
