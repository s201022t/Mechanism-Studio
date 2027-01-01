"""Where the time of one design goes: CAD kernel operations and design stages.

    python -X utf8 tools/profile_design.py wro_two_wheel [out/perf/profile.json]

Times are wall-clock, measured by wrapping the functions (cProfile loses the time
spent inside OCCT). "self" excludes time in other wrapped functions.
"""
import functools
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mechstudio.cad import features, kernel            # noqa: E402
from mechstudio.design import base, clips, display, search, wiring  # noqa: E402
from mechstudio.library.store import load_library      # noqa: E402
from mechstudio.verify import assembly, competition    # noqa: E402
from mechstudio.verify import base as verify_base      # noqa: E402
from mechstudio.verify import wiring as verify_wiring  # noqa: E402

TOTAL, SELF, CALLS = defaultdict(float), defaultdict(float), defaultdict(int)
_STACK: list[float] = []
LAYOUT = {"controller": "deck", "rotate_controller": False, "battery": "rear", "boards": "front",
          "caster": "rear"}


def wrap(module, name):
    original = getattr(module, name)
    label = f"{module.__name__.removeprefix('mechstudio.')}.{name}"

    @functools.wraps(original)
    def timed(*args, **kwargs):
        _STACK.append(0.0)
        started = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            spent = time.perf_counter() - started
            inner = _STACK.pop()
            if _STACK:
                _STACK[-1] += spent
            TOTAL[label] += spent
            SELF[label] += spent - inner
            CALLS[label] += 1

    setattr(module, name, timed)


def instrument():
    for name in ("box", "cylinder", "_boolean", "fuse", "cut", "translate", "rotate", "mirror_x", "solids",
                 "faces", "volume", "bbox", "is_valid", "_face_in_box", "inside", "interference_volume",
                 "min_distance", "read_step", "write_step", "write_stl", "mesh", "prism_xy", "prism_xz"):
        wrap(kernel, name)
    wrap(features, "holes")
    wrap(features, "cylinders")
    for module, names in ((base, ("generate",)), (clips, ("place",)), (wiring, ("route",)),
                          (verify_base, ("verify", "_thin_walls", "_check_mounted_arm")),
                          (assembly, ("bodies_of", "check_retention", "check_fasteners", "check_tool_access",
                                      "check_insertion", "check_wheel_keying")),
                          (verify_wiring, ("check_routes",)), (competition, ("check",)),
                          (display, ("write_design_mesh",)), (search, ("export",))):
        for name in names:
            if hasattr(module, name):
                wrap(module, name)


def main(argv):
    name = argv[0] if argv else "wro_two_wheel"
    request = json.loads((ROOT / "examples" / f"{name}.json").read_text(encoding="utf-8"))
    layout = dict(LAYOUT, **({"caster": "front", "arm_mount": "raised"} if "gripper" in name or "pick" in name else {}))
    library = load_library()
    instrument()
    started = time.perf_counter()
    result, _ = search.evaluate(request, library, layout)
    wall = time.perf_counter() - started
    rows = sorted(SELF, key=lambda k: -SELF[k])
    print(f"{name}: {wall:.1f} s, status {result['status']}")
    print(f"{'function':38}{'calls':>9}{'self s':>9}{'total s':>9}")
    for key in rows[:28]:
        print(f"{key:38}{CALLS[key]:>9}{SELF[key]:>9.2f}{TOTAL[key]:>9.2f}")
    if len(argv) > 1:
        Path(argv[1]).parent.mkdir(parents=True, exist_ok=True)
        Path(argv[1]).write_text(json.dumps(
            {"example": name, "wall_s": round(wall, 2),
             "functions": {k: [CALLS[k], round(SELF[k], 3), round(TOTAL[k], 3)] for k in rows}}, indent=1),
            encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
