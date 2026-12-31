"""Fingerprint of the designs a fixed set of requests produces, to prove that a speed
change altered nothing.

    python -X utf8 tools/fingerprint.py out/perf/fp_before.json
    python -X utf8 tools/fingerprint.py out/perf/fp_after.json --compare out/perf/fp_before.json

Recorded per case: every check with its status and measured value, the volume and
bounding box of every printed part, the posts, the wire lengths and the metrics.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mechstudio.cad import kernel                    # noqa: E402
from mechstudio.design import base, search           # noqa: E402
from mechstudio.library.store import load_library    # noqa: E402

L = dict(controller="deck", rotate_controller=False, battery="rear", boards="front", caster="rear")
A = dict(L, caster="front", arm_mount="raised")
CASES = {                      # example, request changes, layout (None: the first one of the request)
    "compact": ("wro_two_wheel", {}, L),
    "first": ("wro_two_wheel", {}, None),
    "strict": ("wro_two_wheel", {"symmetry": "strict"}, L),
    "gripper": ("wro_with_gripper", {}, A),
    "long": ("wro_two_wheel", {"competition": None},
             dict(controller="rear", rotate_controller=True, battery="rear", boards="rear", caster="rear")),
}


def rounded(value):
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(v) for v in value]
    return value


def fingerprint(name: str, library) -> dict:
    example, changes, layout = CASES[name]
    request = json.loads((ROOT / "examples" / f"{example}.json").read_text(encoding="utf-8"))
    for key, value in changes.items():
        if value is None:
            request.pop(key, None)
        else:
            request[key] = value
    result, design = search.evaluate(request, library, layout or base.layouts(request)[0])
    if design is None:
        return {"status": result["status"], "message": result["message"]}
    return rounded({
        "checks": {c["id"]: [c["geometric"], c["status"], c["measured"], c["message"]]
                   for c in result["report"]["checks"]},
        "printed": {n: [kernel.volume(s), kernel.bbox(s)] for n, s in sorted(design.printed.items())},
        "posts": design.clips, "wires": [[w["name"], w.get("length")] for w in design.wires],
        "metrics": result["metrics"],
    })


def main(argv):
    library = load_library()
    found, seconds = {}, {}
    for name in CASES:
        started = time.process_time()
        found[name] = fingerprint(name, library)
        seconds[name] = round(time.process_time() - started, 1)
        print(name, seconds[name], "CPU s", flush=True)
    target = Path(argv[0])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"cases": found, "cpu_s": seconds}, ensure_ascii=False, indent=1), encoding="utf-8")
    if "--compare" in argv:
        before = json.loads(Path(argv[argv.index("--compare") + 1]).read_text(encoding="utf-8"))
        now = json.loads(target.read_text(encoding="utf-8"))
        differ = [f"{case}.{key}" for case, record in now["cases"].items() for key in record
                  if record[key] != before["cases"].get(case, {}).get(key)]
        print("differences:", differ or "none")
        print("CPU s before", sum(before["cpu_s"].values()), "after", sum(seconds.values()))
        return 1 if differ else 0
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
