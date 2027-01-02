"""Floor and deck of one layout, lattice against members: volume and deflection under the same loads.

    python -X utf8 tools/compare_stiffness.py REQUEST.json LAYOUT-JSON [--out FILE.json]

Loads (the same for both): on the deck each part's upper mass bound at its place;
on the floor the pack's and, at each caster, a 3 N knock from below. Held where
the side walls are screwed on. A comparison of shapes (see design/structure.py),
not a strength result.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mechstudio.cad import features, kernel                 # noqa: E402
from mechstudio.design import base, stability, structure    # noqa: E402
from mechstudio.library.store import load_library           # noqa: E402

KNOCK_N = 3.0
STEP = 3.5


def member(shape, z_mid):
    probe = features.MeshProbe(shape, 0.05)
    (x0, y0, _), (x1, y1, _) = kernel.bbox(shape)
    return structure.sample(lambda x, y: probe.inside((x, y, z_mid)), x0, y0, x1, y1, STEP)


def measure(design, name: str) -> dict:
    facts = design.facts
    shape = design.printed[name]
    floor = name == "base_plate"
    z0, z1 = (facts["plate_bottom"], facts["plate_top"]) if floor else design.facts_deck
    points, beams = member(shape, (z0 + z1) / 2)
    screws = [s for s in design.fasteners if (s.name.startswith("frame_") if floor else s.name.startswith(name + ":"))]
    fixed = {structure.nearest(points, s.seat[0], s.seat[1]) for s in screws}
    loads: dict = {}

    def load(x, y, newtons):
        key = structure.nearest(points, x, y)
        loads[key] = loads.get(key, 0.0) + newtons

    weights = {m["name"]: m["high"] * stability.G / 1000 for m in stability.masses(design)}
    for inst in design.instances:
        cx, cy, _ = kernel.center_of_volume(inst.shape)
        if floor and inst.role == "battery":
            (_, lo, _), (_, hi, _) = kernel.bbox(inst.shape)
            for i in range(5):
                load(cx, lo + (hi - lo) * (i + 0.5) / 5, weights[inst.key] / 5)
        elif floor and inst.role == "caster":
            load(cx, cy, -KNOCK_N)
        elif not floor and inst.role in ("controller", "board") and kernel.bbox(inst.shape)[0][2] >= z1 - 0.1:
            load(cx, cy, weights[inst.key])
    found = structure.solve(points, beams, z1 - z0, fixed, loads)
    energy = sum(0.5 * force * found.get(key, 0.0) for key, force in loads.items())
    lost = sum(1 for key in loads if key not in found)
    return {"volume_cm3": round(kernel.volume(shape) / 1000, 2),
            "max_deflection_mm": round(max(abs(v) for v in found.values()), 3),
            "strain_energy_Nmm": round(energy, 3), "loads_unsupported": lost}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("request")
    parser.add_argument("layout")
    parser.add_argument("--out")
    args = parser.parse_args()
    request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    library, layout, result = load_library(), json.loads(args.layout), {}
    for style in ("lattice", "members"):
        design = base.generate({**request, "frame_style": style}, library, layout)
        names = [n for n in design.printed if n == "base_plate" or n.startswith("controller_deck")]
        result[style] = {n: measure(design, n) for n in names}
        for n, found in result[style].items():
            print(f"{style:8s} {n:22s} {found}")
    if args.out:
        Path(args.out).write_text(json.dumps({"layout": layout, "step_mm": STEP, "styles": result},
                                             ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
