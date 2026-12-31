"""How the moving parts of a mechanism travel, for playback in the viewer.

Every entry describes one part for a parameter t from 0 to 1:
  slide  offset = vector * t
  turn   rotation about (centre, axis) from angle a to angle b
  orbit  the part keeps its attitude while the point `arm` swings about axis
This drives the picture only; collisions are checked on the solids elsewhere.
"""
from __future__ import annotations

import math


def of(stage: dict) -> dict:
    built = stage.get("design")
    if built is None:
        return {}
    if "animation" in stage:                       # a mechanism that describes its own motion
        return stage["animation"]
    facts = stage["facts"]
    y = (0.0, 1.0, 0.0)
    if "swing_deg" in facts:
        swing = math.radians(facts["swing_deg"])
        d = built.facts["pivot_spacing"]
        carried = {"orbit": {"arm": [built.facts["link_length"], 0, 0], "axis": y, "from": swing, "to": -swing}}
        return {**({"tray": carried} if "tray" in built.printed else {}),
                "crank": {"turn": {"centre": [0, 0, 0], "axis": y, "from": swing, "to": -swing}},
                "upper_link": {"turn": {"centre": [0, 0, d], "axis": y, "from": swing, "to": -swing}},
                "coupler": carried}
    travel = facts["used_stroke_mm"]
    moves = {name: {"slide": [travel * way, 0, 0]} for name, way in built.movers.items()}
    moves["pinion"] = {"turn": {"centre": [0, 0, 0], "axis": y, "from": 0.0,
                                "to": -travel / facts["pitch_radius_mm"]}}
    return moves


def placed(moves: dict, turn: int, offset: tuple, prefix: str) -> dict:
    """The same motion after the mechanism was turned about Z and moved onto a base."""
    def rotate(v):
        return [-v[1], v[0], v[2]] if turn == 90 else [-v[0], -v[1], v[2]]

    def one(move):
        if "steps" in move:                        # several motions one after another
            return {"steps": [dict(one({k: v for k, v in step.items() if k != "window"}), window=step["window"])
                              for step in move["steps"]]}
        (kind, spec), = move.items()
        if kind == "slide":
            return {"slide": rotate(spec)}
        spec = dict(spec, axis=rotate(spec["axis"]))
        if kind == "turn":
            spec["centre"] = [c + o for c, o in zip(rotate(spec["centre"]), offset)]
        else:
            spec["arm"] = rotate(spec["arm"])
        return {kind: spec}

    return {prefix + name: one(move) for name, move in moves.items()}
