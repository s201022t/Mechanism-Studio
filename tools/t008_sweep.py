"""Search the base under a set of conditions and record the best design of each.

    python -X utf8 tools/t008_sweep.py [NAME...] --out reports/t00-8/sweep.json

Conditions are variations of examples/wro_two_casters.json. ``holdout_*`` are kept
apart: they are looked at only to see whether a change made for the others also
holds there, never tuned to. Each search writes to an empty folder in out/t008_sweep.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mechstudio.jobs import runner          # noqa: E402


def changed(counts=None, drop=(), **top):
    request = json.loads((ROOT / "examples" / "wro_two_casters.json").read_text(encoding="utf-8"))
    request.update(top)
    request["components"] = [c for c in request["components"] if c["id"] not in drop]
    for entry in request["components"]:
        if counts and entry["id"] in counts:
            entry["count"] = counts[entry["id"]]
    return request


BOARDS = ("mpu6050-breakout", "adafruit-ads7128", "likenny-breadboard-170")
CONDITIONS = {
    "casters_1": changed({"misumi-bchljj8": 1}),
    "casters_2": changed(),
    "casters_3": changed({"misumi-bchljj8": 3}),
    "casters_4": changed({"misumi-bchljj8": 4}),
    "casters_6": changed({"misumi-bchljj8": 6}),
    "track_150": changed(track_mm=150),
    "track_168": changed(track_mm=168),
    "track_190": changed(track_mm=190),
    "no_boards": changed(drop=BOARDS),
    "strict_symmetry": changed(symmetry="strict"),
    "holdout_two_sensors": changed({"maker-reflect-130181": 2, "misumi-bchljj8": 4}, track_mm=176,
                                   line_sensor_pitch_mm=50),
    "holdout_no_sensors": changed(drop=("maker-reflect-130181",), track_mm=182),
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="*")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    found = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    for name in args.names or CONDITIONS:
        folder = ROOT / "out" / "t008_sweep" / name
        shutil.rmtree(folder, ignore_errors=True)
        state = runner.run_job(CONDITIONS[name], folder, time_limit=900, max_candidates=48)
        best = next((r for r in state["results"] if r["key"] == state["best"]), None)
        record = {"seconds": state.get("elapsed_s"), "layouts": state["total"], "status": state["status"]}
        if best:
            record.update(layout=best["layout"], metrics=best["metrics"], summary=best["report"]["summary"])
            m, s = best["metrics"], best["metrics"]["stability"]
            print(f'{name}: {m["size_mm"]} {m["part_count"]} parts margin {s["margin_mm"]} '
                  f'{best["layout"]} ({record["seconds"]} s)', flush=True)
        else:
            record["message"] = state["message"]
            print(f'{name}: none — {state["message"][:150]}', flush=True)
        found[name] = record
        out.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
