"""Stability of an exported design again, with the slicer's weight for the printed parts.

    python -X utf8 tools/slice_check.py OUT/best --out OUT/slices.json
    python -X utf8 tools/sliced_stability.py REQUEST.json OUT/job.json OUT/slices.json

Bought parts keep their registered mass or, unweighed, their bounds.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mechstudio.design import base, stability          # noqa: E402
from mechstudio.library.store import load_library      # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("request")
    parser.add_argument("job")
    parser.add_argument("slices")
    args = parser.parse_args()
    read = lambda path: json.loads(Path(path).read_text(encoding="utf-8"))
    job = read(args.job)
    layout = next(r["layout"] for r in job["results"] if r["key"] == job["best"])
    design = base.generate(read(args.request), load_library(), layout)
    folder = next(iter(read(args.slices)["folders"].values()))
    grams = {name: part["grams"] for name, part in folder["parts"].items() if part.get("grams")}
    missing = sorted(set(design.printed) - set(grams))
    if missing:
        print("no slicer weight, volume bounds kept:", ", ".join(missing))
    for label, given in (("volume bounds", None), ("slicer", grams)):
        found = stability.evaluate(design, stability.masses(design, given))
        print(label, {k: found[k] for k in ("mass_g", "com_low", "com_high", "margin_mm", "tip_limit_ms2", "drive_load")})


if __name__ == "__main__":
    main()
