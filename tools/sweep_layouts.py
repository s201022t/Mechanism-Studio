"""Generate and verify every layout of a request and report what happens to each.

    python -X utf8 tools/sweep_layouts.py wro_two_wheel out/sweep/base.json [--jobs 4] [--compare before.json]

The search prunes layouts and the tests build only a few of them, so this is the
check that no arrangement crashes or starts failing. It takes minutes; run it
after changing the generator, not after every edit. Exit code 1 when a layout
raises an unexpected error or, with --compare, one that was clean no longer is.
"""
import argparse
import json
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def one(job):
    request, layout = job
    from mechstudio.design import base, search
    from mechstudio.library.store import load_library

    try:
        result, _ = search.evaluate(request, load_library(), layout)
    except Exception:           # evaluate records the expected kinds; anything else is a defect
        return {"key": search.candidate_key(request, layout), "layout": layout, "status": "crash",
                "message": traceback.format_exc()[-1500:]}
    row = {k: result.get(k) for k in ("key", "layout", "status", "kind", "message")}
    if result["status"] == "ok":
        row.update(geometric_fail=result["report"]["geometric_fail_count"],
                   failed=[c["id"] for c in result["report"]["checks"] if c["status"] == "FAIL"],
                   metrics=result["metrics"])
    return row


def clean(row) -> bool:
    return row["status"] == "ok" and not row["geometric_fail"]


def main(argv=None) -> int:
    from mechstudio.design import base

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("example")
    parser.add_argument("out")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--compare")
    args = parser.parse_args(argv)
    request = json.loads((ROOT / "examples" / f"{args.example}.json").read_text(encoding="utf-8"))
    jobs = [(request, layout) for layout in base.layouts(request)]
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(one, jobs))
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
    count = {}
    for row in rows:
        name = "clean" if clean(row) else "geometric FAIL" if row["status"] == "ok" else row["status"]
        count[name] = count.get(name, 0) + 1
    print(f"{len(rows)} layouts: {count}")
    bad = [r for r in rows if r["status"] in ("crash", "error")]
    for row in bad:
        print("  ", row["status"], row["layout"], row["message"].strip().splitlines()[-1])
    lost = []
    if args.compare:
        before = {r["key"]: r for r in json.loads(Path(args.compare).read_text(encoding="utf-8"))}
        lost = [r for r in rows if r["key"] in before and clean(before[r["key"]]) and not clean(r)]
        gained = [r for r in rows if r["key"] in before and clean(r) and not clean(before[r["key"]])]
        print(f"compared with {args.compare}: {len(lost)} no longer clean, {len(gained)} newly clean")
        for row in lost:
            print("   lost", row["layout"], row.get("failed") or row["message"])
    return 1 if bad or lost else 0


if __name__ == "__main__":
    sys.exit(main())
