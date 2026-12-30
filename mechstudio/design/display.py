"""Triangles for the 3D view. Verification never reads these."""
from __future__ import annotations

import json
from pathlib import Path

from ..cad import kernel


def explode_offsets(design) -> dict:
    """Where each part goes in the exploded view: back out along its assembly path."""
    steps = [(name, info.get("stage", 0), info.get("removal", ())) for name, info in design.part_info.items()]
    steps += [(i.key, i.stage, i.removal) for i in design.instances]
    found = {}
    for name, stage, removal in steps:
        if removal:
            way = removal[-1]
            length = sum(c * c for c in way) ** 0.5
            if length:
                found[name] = [round(c / length * (18 + 8 * stage), 1) for c in way]
    return found


def write_mesh(path: Path, printed: dict, components: dict, moves: dict, away: dict) -> None:
    """``components`` maps a name to (shape, colour, component id)."""
    items = [{"name": n, "group": "printed", "color": "#d9a441", **kernel.mesh(s, 0.08)} for n, s in printed.items()]
    items += [{"name": n, "group": "component", "color": c, "component_id": cid, **kernel.mesh(s, 0.2)}
              for n, (s, c, cid) in components.items()]
    for item in items:
        if item["name"] in moves:
            item["motion"] = moves[item["name"]]
        if item["name"] in away:
            item["explode"] = away[item["name"]]
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({"items": items}, separators=(",", ":")), encoding="utf-8")
    temp.replace(path)


def write_design_mesh(path: Path, design) -> None:
    parts = {i.key: (i.shape, i.color, i.component_id) for i in design.instances}
    write_mesh(path, design.printed, parts, design.animation, explode_offsets(design))
