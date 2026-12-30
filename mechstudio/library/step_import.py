"""Turn a STEP file into a draft component record.

Only what the geometry itself says is filled in: the bounding box, and, for a
flat board with four equal holes in a rectangle, the hole pattern. Everything
stays at an evidence level that cannot support PASS until the user measures it.
"""
from __future__ import annotations

from collections import defaultdict

from ..cad import features, kernel

EVIDENCE = "drawing_reading"


def draft(path: str, filename: str) -> dict:
    shape = kernel.read_step(path)
    solids = kernel.solids(shape)
    if not solids:
        raise kernel.CadError("STEP file contains no solid")
    lo, hi = kernel.bbox(shape)
    size = [round(hi[i] - lo[i], 3) for i in range(3)]
    holes = [h for h in features.cylinders(shape)
             if h.concave and h.sweep_deg > 180 and abs(abs(h.axis[2]) - 1) < 1e-3 and 1.0 <= h.diameter <= 8.0]
    source = f"STEP取込: {filename}(形状の外形。実物は未確認)"

    def value(number):
        return {"value": number, "unit": "mm", "confidence": EVIDENCE, "source": source}

    record = {"params": {"length_x": value(size[0]), "length_y": value(size[1]), "height": value(size[2])}}
    pattern = _rectangle(holes)
    if pattern:
        (px, py), (cx, cy), diameter = pattern
        record["pattern"] = {
            "board_x": value(size[0]), "board_y": value(size[1]),
            "hole_pitch_x": value(px), "hole_pitch_y": value(py),
            "hole_pattern_offset_x": value(round(cx - (lo[0] + hi[0]) / 2, 3)),
            "hole_pattern_offset_y": value(round(cy - (lo[1] + hi[1]) / 2, 3)),
            "hole_diameter": value(diameter)}
    return {"size": size, "solids": len(solids),
            "holes": sorted({(round(h.diameter, 2), round(h.point[0] - (lo[0] + hi[0]) / 2, 2),
                              round(h.point[1] - (lo[1] + hi[1]) / 2, 2)) for h in holes}),
            **record}


def _rectangle(holes):
    """Exactly four equal vertical holes at the corners of a rectangle, else None."""
    by_size = defaultdict(set)
    for hole in holes:
        by_size[round(hole.diameter, 2)].add((round(hole.point[0], 2), round(hole.point[1], 2)))
    for diameter, points in sorted(by_size.items(), reverse=True):
        xs, ys = sorted({p[0] for p in points}), sorted({p[1] for p in points})
        if len(points) == 4 and len(xs) == 2 and len(ys) == 2 and all((x, y) in points for x in xs for y in ys):
            return ((round(xs[1] - xs[0], 3), round(ys[1] - ys[0], 3)),
                    ((xs[0] + xs[1]) / 2, (ys[0] + ys[1]) / 2), diameter)
    return None
