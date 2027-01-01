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


def masses(design) -> list[dict]:
    """Every part with its volume centre and the mass it may have, in grams."""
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
        found.append({"name": name, "role": "printed", "low": volume * PLA * PRINTED_FILL[0],
                      "high": volume * PLA, "basis": "bounds", "at": kernel.center_of_volume(shape)})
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
    low = [extreme(parts, axis, -1.0) for axis in range(3)]
    high = [extreme(parts, axis, 1.0) for axis in range(3)]
    mid = [(a + b) / 2 for a, b in zip(low, high)]
    corners = [(x, y) for x in (low[0], high[0]) for y in (low[1], high[1])]
    if len(polygon) < 3:
        worst, certain = float("-inf"), True
        limits = {name: 0.0 for name in PUSH}
    else:
        worst = min(margin(polygon, c) for c in corners)
        # certainly outside: the whole box of possible centres lies beyond one edge
        certain = any(all((cx - x) * nx + (cy - y) * ny < 0 for cx, cy in corners)
                      for (x, y), (nx, ny) in _edges(polygon))
        limits = {name: round(max(0.0, min(reach(polygon, c, d) for c in corners)) * G / high[2], 2)
                  for name, d in PUSH.items()}
    casters = sorted({round(y, 2) for _, y in contacts[2:]}) if len(contacts) > 2 else []
    drive = None
    if casters and (casters[-1] < 0 or casters[0] > 0) and len(casters) == 1:
        share = [(casters[0] - y) / casters[0] for y in (low[1], high[1])]
        drive = [round(max(0.0, min(1.0, v)), 3) for v in sorted(share)]
    return {
        "mass_g": [round(sum(p["low"] for p in parts)), round(sum(p["high"] for p in parts))],
        "measured_parts": sum(p["basis"] in EXACT for p in parts), "parts": len(parts),
        "com_mm": [round(v, 1) for v in mid], "com_low": [round(v, 1) for v in low],
        "com_high": [round(v, 1) for v in high], "support": [[round(x, 1), round(y, 1)] for x, y in polygon],
        "margin_mm": round(worst, 1), "tips": certain, "tip_limit_ms2": limits,
        # share of the weight on the driven wheels; only defined with one line of casters
        "drive_load": drive,
    }
