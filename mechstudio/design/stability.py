"""Centre of mass, support polygon and what tips the robot: rigid-body statics only.

Most bought parts have no registered mass, so every mass is an interval and so is
the centre of mass. A design is only called tipping when no mass inside those
intervals would keep it standing; otherwise the worst case is reported and left
unverified until the parts are weighed. Nothing here is a driving test.

    centre of mass   r = sum(m r) / sum(m)
    margin           distance from the centre of mass, projected on the floor,
                     to the nearest edge of the contact polygon (negative outside)
    tipping limit    a = g * (distance to the edge in that direction) / height
"""
from __future__ import annotations

import math

from ..cad import kernel

G = 9.81
EXACT = ("datasheet", "measured", "prototype_verified")
LISTED_SPREAD = 0.15            # a stated but unverified mass: this much either way
PLA = 1.24e-3                   # g/mm3
PRINTED_FILL = (0.4, 1.0)       # share of a printed solid that ends up as plastic
# Planning bounds on mass per volume of the modelled envelope, g/mm3. Not measurements:
# they only bracket a part until it is weighed.
DENSITY = {
    "motor": (2.0e-3, 5.0e-3), "battery": (1.5e-3, 2.8e-3), "controller": (0.15e-3, 1.5e-3),
    "board": (0.2e-3, 1.5e-3), "line_sensor": (0.2e-3, 1.5e-3), "tire": (0.3e-3, 1.5e-3),
    "coupler": (2.0e-3, 3.0e-3), "caster": (1.0e-3, 8.0e-3), "servo": (1.0e-3, 2.5e-3),
}
OTHER = (0.2e-3, 3.0e-3)


def masses(design, printed_g: dict | None = None) -> list[dict]:
    """Every part with its volume centre and the mass it may have, in grams.

    ``printed_g`` gives the slicer's filament weight of printed parts by name."""
    found = []
    for inst in design.instances:
        known = design.params.value(inst.component_id, "mass")
        volume = kernel.volume(inst.shape)
        if known is not None and known.confidence in EXACT:
            low = high = known.value
            basis = known.confidence
        elif known is not None:
            low, high = known.value * (1 - LISTED_SPREAD), known.value * (1 + LISTED_SPREAD)
            basis = known.confidence
        else:
            a, b = DENSITY.get(inst.role, OTHER)
            low, high, basis = volume * a, volume * b, "bounds"
        found.append({"name": inst.key, "role": inst.role, "low": low, "high": high, "basis": basis,
                      "at": kernel.center_of_volume(inst.shape)})
    for name, shape in design.printed.items():
        volume = kernel.volume(shape)
        sliced = (printed_g or {}).get(name)
        low, high = (sliced * 0.95, sliced * 1.05) if sliced else (volume * PLA * PRINTED_FILL[0], volume * PLA)
        found.append({"name": name, "role": "printed", "low": low, "high": high,
                      "basis": "slicer" if sliced else "bounds", "at": kernel.center_of_volume(shape)})
    return found


def extreme(parts: list[dict], axis: int, sign: float) -> float:
    """The furthest the centre of mass can be along one axis (sign -1: the other way)."""
    centre = sum(p["at"][axis] * (p["low"] + p["high"]) for p in parts) / sum(p["low"] + p["high"] for p in parts)
    for _ in range(len(parts) + 2):        # a part is heavy exactly when it lies beyond the centre
        weights = [p["high"] if sign * (p["at"][axis] - centre) > 0 else p["low"] for p in parts]
        moved = sum(w * p["at"][axis] for w, p in zip(weights, parts)) / sum(weights)
        if abs(moved - centre) < 1e-9:
            break
        centre = moved
    return centre


def hull(points: list[tuple]) -> list[tuple]:
    """Convex hull, anticlockwise."""
    ordered = sorted(set((round(x, 4), round(y, 4)) for x, y in points))
    if len(ordered) < 3:
        return ordered

    def half(sequence):
        out = []
        for p in sequence:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]

    return half(ordered) + half(ordered[::-1])


def _edges(polygon):
    """(point on the edge, unit normal pointing inwards)."""
    for (x0, y0), (x1, y1) in zip(polygon, polygon[1:] + polygon[:1]):
        length = math.hypot(x1 - x0, y1 - y0)
        yield (x0, y0), (-(y1 - y0) / length, (x1 - x0) / length)


def margin(polygon: list[tuple], point: tuple) -> float:
    return min((point[0] - x) * nx + (point[1] - y) * ny for (x, y), (nx, ny) in _edges(polygon))


def reach(polygon: list[tuple], point: tuple, direction: tuple) -> float:
    """How far from the point to the edge going in ``direction``; negative if already outside."""
    found = []
    for (x, y), (nx, ny) in _edges(polygon):
        closing = -(direction[0] * nx + direction[1] * ny)
        if closing > 1e-9:
            found.append(((point[0] - x) * nx + (point[1] - y) * ny) / closing)
    return min(found) if found else 0.0


# direction in which the effective point of support moves
PUSH = {"forward_start": (0.0, -1.0), "sudden_stop": (0.0, 1.0), "turn_left": (1.0, 0.0), "turn_right": (-1.0, 0.0)}


def state(parts: list[dict], polygon: list[tuple]) -> dict:
    """Centre-of-mass box, worst margin and tipping limits for one set of masses and one pose."""
    low = [extreme(parts, axis, -1.0) for axis in range(3)]
    high = [extreme(parts, axis, 1.0) for axis in range(3)]
    corners = [(x, y) for x in (low[0], high[0]) for y in (low[1], high[1])]
    if len(polygon) < 3:
        return {"low": low, "high": high, "margin": float("-inf"), "tips": True, "limits": {n: 0.0 for n in PUSH}}
    # certainly outside: the whole box of possible centres lies beyond one edge
    certain = any(all((cx - x) * nx + (cy - y) * ny < 0 for cx, cy in corners)
                  for (x, y), (nx, ny) in _edges(polygon))
    limits = {name: max(0.0, min(reach(polygon, c, d) for c in corners)) * G / high[2] for name, d in PUSH.items()}
    return {"low": low, "high": high, "margin": min(margin(polygon, c) for c in corners), "tips": certain,
            "limits": limits}


def load_of(design) -> float | None:
    """Mass of the handled object in grams, from the request; None when it is not given."""
    arm = design.request.get("arm") or {}
    target = arm.get("object") or {}
    if target.get("mass_g"):
        return float(target["mass_g"])
    return float(arm["load_n"]) / G * 1000.0 if arm.get("load_n") else None


def arm_poses(design, parts: list[dict]) -> list[list[dict]]:
    """The same masses with the arm moved and the object held, for each modelled pose."""
    arm = design.facts.get("arm") or {}
    grams, target = load_of(design), (design.request.get("arm") or {}).get("object") or {}
    if not grams:
        return []
    tall = float(target.get("height_mm", 0.0))
    held = lambda at: {"name": "object", "role": "object", "low": grams, "high": grams, "basis": "request", "at": at}
    if "pick" in arm:
        pick = arm["pick"]
        moving = {*pick["carried"], *pick["screws"], pick["servo"]}
        x, y, z = pick["object_at"]
        found = []
        for way in pick["raised"]:
            shifted = [dict(q, at=tuple(q["at"][i] + way[i] for i in range(3))) if q["name"] in moving else q
                       for q in parts]
            found.append(shifted + [held((x + way[0], y + way[1], z + tall / 2 + way[2]))])
        return found
    if "jaw" in arm:
        jaw = arm["jaw"]
        return [parts + [held((jaw["x"], sum(jaw["y"]) / 2, jaw["z_low"] + tall / 2))]]
    return []


def evaluate(design, parts: list[dict] | None = None) -> dict:
    parts = parts or masses(design)
    contacts = []
    for inst in design.instances:
        if inst.role == "tire":
            x, _, _ = kernel.center_of_volume(inst.shape)
            contacts.append((x, 0.0))
        elif inst.role == "caster":
            contacts.append(tuple(inst.pose["centre"][:2]))
    polygon = hull(contacts)
    empty = state(parts, polygon)
    loaded = [state(pose, polygon) for pose in arm_poses(design, parts)]
    every = [empty, *loaded]
    worst = min(s["margin"] for s in every)
    limits = {n: round(min(s["limits"][n] for s in every), 2) for n in PUSH}
    low, high = empty["low"], empty["high"]
    mid = [(a + b) / 2 for a, b in zip(low, high)]
    # share of the weight on the driven wheels. One line of casters fixes it; with casters on
    # both sides a rigid body does not, and only the possible range can be given.
    behind = [y for _, y in contacts[2:] if y < 0]
    ahead = [y for _, y in contacts[2:] if y > 0]
    ys = [v for s in every for v in (s["low"][1], s["high"][1])]
    clip = lambda v: round(max(0.0, min(1.0, v)), 3)
    drive = None
    if behind and ahead:
        most = [1 - max(y, 0.0) / max(ahead) - max(-y, 0.0) / -min(behind) for y in (min(ys), max(ys))]
        drive = [0.0, clip(max(most) if min(ys) * max(ys) > 0 else 1.0)]
    elif len({round(y, 2) for y in behind + ahead}) == 1:
        line = (behind + ahead)[0]
        drive = sorted(clip((line - y) / line) for y in (min(ys), max(ys)))
    adjusted = None
    if behind and ahead:      # the lighter end's caster set short: the wheels and one caster line carry it
        share = lambda y: 1 - y / max(ahead) if y >= 0 else 1 - y / min(behind)
        a, b = min(ys), max(ys)
        adjusted = [clip(min(share(a), share(b))), clip(1.0 if a <= 0 <= b else max(share(a), share(b)))]
    return {
        "mass_g": [round(sum(p["low"] for p in parts)), round(sum(p["high"] for p in parts))],
        "measured_parts": sum(p["basis"] in EXACT for p in parts), "parts": len(parts),
        "com_mm": [round(v, 1) for v in mid], "com_low": [round(v, 1) for v in low],
        "com_high": [round(v, 1) for v in high], "support": [[round(x, 1), round(y, 1)] for x, y in polygon],
        "margin_mm": round(worst, 1), "empty_margin_mm": round(empty["margin"], 1),
        "tips": any(s["tips"] for s in every), "tip_limit_ms2": limits,
        "object_g": None if load_of(design) is None else round(load_of(design), 1), "arm_poses": len(loaded),
        "drive_load": drive, "drive_load_adjusted": adjusted,
    }
