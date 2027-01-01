"""Candidate enumeration, ranking and de-duplication for base designs."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from ..cad import kernel, printfiles
from ..verify.base import verify
from ..verify.wiring import MAX_FREE
from . import base, evaluation, manual
from .params import DesignError


def candidate_key(request: dict, layout: dict) -> str:
    text = json.dumps([request, layout], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def geometry_signature(design: base.Design) -> str:
    """Equal signatures mean equal arrangements (used to drop duplicates)."""
    items = sorted((i.component_id, [round(v, 2) for point in kernel.bbox(i.shape) for v in point])
                   for i in design.instances)
    return hashlib.sha256(json.dumps(items).encode()).hexdigest()[:16]


def metrics(design: base.Design) -> dict:
    shapes = list(design.printed.values()) + [i.shape for i in design.instances]
    size = kernel.size(kernel.compound(shapes))
    return {
        "size_mm": [round(v, 1) for v in size],
        "printed_volume_cm3": round(sum(kernel.volume(s) for s in design.printed.values()) / 1000, 1),
        "part_count": len(design.printed),
        "cable_length_mm": round(sum(w.get("length", 0.0) for w in design.wires), 1),
        "extension_holes": design.facts["grid_holes"],
    }


PREFERENCE_MM = 3.0     # length that one point of the owner's mean rating above or below 3 is worth


def family(layout: dict) -> str:
    """Which way of building a layout belongs to; candidates are compared and rated by it."""
    return f"stack-{layout['frame']}" if layout.get("frame") else "plate"


def features(layout: dict) -> list[str]:
    """The placement decisions of a frame layout that a rating can also be about."""
    if not layout.get("frame"):
        return []
    return [f"seat={layout.get('controller', 'top')}", f"pack={layout.get('battery')}"]


def liking(layout: dict, preferences: dict | None) -> float:
    """Millimetres by which ratings move a layout up the order; nothing for what was never rated.

    The family counts in full. Where the board and the pack sit counts half, so that a rating
    of one candidate also speaks for other frames that place them the same way.
    """
    preferences = preferences or {}
    rated = preferences.get(family(layout))
    found = 0.0 if rated is None else PREFERENCE_MM * (float(rated) - 3.0)
    placed = [float(preferences[k]) - 3.0 for k in features(layout) if k in preferences]
    return found + (PREFERENCE_MM / 2 * sum(placed) / len(placed) if placed else 0.0)


STEADY_MM = 10.0        # a worst-case margin below this counts against a design, millimetre for millimetre
MAY_TIP_MM = 30.0       # added when some possible set of masses would leave it tipping
BRISK = 3.0             # m/s2 it should stand without tipping; each one short counts like 5 mm of length


def shakiness(metrics: dict) -> float:
    """Length-equivalent penalty for standing close to tipping: a preference, not a limit."""
    found = metrics.get("stability")
    if not found:
        return 0.0
    margin = found["margin_mm"]
    slack = min(found.get("tip_limit_ms2", {}).values(), default=BRISK)
    return min(90.0, max(0.0, STEADY_MM - margin) + (MAY_TIP_MM if margin < 0 else 0.0)
               + 5.0 * max(0.0, BRISK - slack))


LOW_MM, TALL_WEIGHT = 70.0, 0.3     # each mm of height above this counts like 0.3 mm of length


def handicap(metrics: dict) -> float:
    """Soft preferences as millimetres of length: never negative, so a length bound stays a bound."""
    return shakiness(metrics) + TALL_WEIGHT * max(0.0, metrics["size_mm"][2] - LOW_MM)


def score(result: dict, priority: str = "size", preferences: dict | None = None) -> tuple:
    """Lower is better. Failures always outrank size and weight preferences.

    ``size`` favours a shorter robot, ``parts`` favours fewer printed parts. Between
    otherwise equal designs, better supported wires come before a little less plastic.
    """
    report, m = result["report"], result["metrics"]
    first, second = m["size_mm"][1] - liking(result.get("layout", {}), preferences) + handicap(m), m["part_count"]
    if priority == "parts":
        first, second = second, first
    return (report["geometric_fail_count"], first, second, m.get("unsupported_mm", 0.0),
            m["printed_volume_cm3"], m["cable_length_mm"])


def unsupported_wire(report) -> float:
    """Total length by which wires run further between posts than the wanted spacing."""
    for check in report.checks:
        if check.id == "cable_fixation" and isinstance(check.measured, dict):
            return round(sum(max(0.0, v["longest_free_mm"] - MAX_FREE) for v in check.measured.values()), 1)
    return 0.0


def plan(request: dict, library: dict, layout: dict) -> dict:
    """Arithmetic screening of a layout: either lower bounds or the reason it is impossible."""
    try:
        return {"ok": True, **base.generate(request, library, layout, plan_only=True)}
    except DesignError as error:
        return {"ok": False, "key": candidate_key(request, layout), "layout": layout, "status": "rejected",
                "kind": error.kind, "message": str(error), "missing": error.missing}
    except kernel.CadError as error:
        return {"ok": False, "key": candidate_key(request, layout), "layout": layout, "status": "error",
                "kind": "geometry", "message": str(error), "missing": []}


def cannot_beat(bound: dict, best: dict, constant: int, priority: str = "size", favour: float = 0.0) -> bool:
    """True when a layout with these lower bounds can never rank above ``best``.

    Only used when ``best`` has no geometric failure: ranking is then decided by
    length and part count, and both bounds are never above the real values.
    ``constant`` is the number of printed parts that every layout shares; ``favour`` is
    how many millimetres ratings take off this layout more than off ``best``.
    """
    parts, length = constant + bound["extra_parts"], round(bound["length"], 1)
    # the best one's length as ranked; a bound carries no penalty, so it stays a bound
    found = (best["metrics"]["size_mm"][1] + handicap(best["metrics"]), best["metrics"]["part_count"])
    bounds = (length - 0.05 - favour, parts)
    if priority == "parts":
        found, bounds = found[::-1], bounds[::-1]
    return bounds > found


def evaluate(request: dict, library: dict, layout: dict) -> tuple[dict, base.Design | None]:
    """Generate and verify one layout. Errors are recorded, never hidden."""
    result = {"key": candidate_key(request, layout), "layout": layout}
    try:
        design = base.generate(request, library, layout)
        report = verify(design)
    except DesignError as error:
        result.update(status="rejected", kind=error.kind, message=str(error), missing=error.missing)
        return result, None
    except kernel.CadError as error:
        result.update(status="error", kind="geometry", message=str(error), missing=[])
        return result, None
    result.update(status="ok", signature=geometry_signature(design), report=report.to_dict(),
                  metrics={**metrics(design), "unsupported_mm": unsupported_wire(report),
                           "stability": getattr(design, "stability", None)}, facts={k: v for k, v in design.facts.items() if k != "fender_screws"})
    return result, design


def remove_previous_export(out) -> None:
    """Delete only the CAD files an earlier export listed, so that parts of two
    different candidates can never sit mixed in one folder."""
    try:
        listed = json.loads((out / "report.json").read_text(encoding="utf-8")).get("files", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return
    for name in listed:
        if isinstance(name, str) and name == Path(name).name and (Path(name).suffix in (".step", ".stl")
                                                                  or name in ("plate.3mf", "assembly.md")):
            (out / name).unlink(missing_ok=True)


def oriented(printed: dict, flipped: tuple = ()) -> tuple[dict, dict]:
    """The parts turned for printing. The base plates are designed to print as they stand,
    except the ``flipped`` ones, which are designed to lie on their top face."""
    shapes, turns = {}, {}
    for name, shape in printed.items():
        if name in flipped:
            shapes[name] = kernel.rotate(shape, (0, 0, 0), (1, 0, 0), 180)
            turns[name] = {"print_turn": {"axis": [1, 0, 0], "degrees": 180}, "overhang_mm2": None}
            continue
        if name.startswith("base_"):
            shapes[name] = shape
            continue
        shapes[name], turn, area = printfiles.print_orientation(shape)
        turns[name] = {"print_turn": None if turn is None else {"axis": turn[0], "degrees": turn[1]},
                       "overhang_mm2": area}
    return shapes, turns


def export(design: base.Design, result: dict, directory) -> list[str]:
    """STEP and STL of printed parts only, plus BOM and verification report."""
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    remove_previous_export(out)
    written = []
    printed, turns = oriented(design.printed, tuple(getattr(design, "facts", {}).get("print_flipped", ())))
    for name, shape in design.printed.items():
        kernel.write_step(shape, out / f"{name}.step")        # STEP stays where the part is assembled
        kernel.write_stl(printed[name], out / f"{name}.stl")  # STL and 3MF as they go on the bed
        written += [f"{name}.step", f"{name}.stl"]
    printfiles.write_3mf(printed, out / "plate.3mf")
    (out / "assembly.md").write_text(manual.assembly_manual(design, design.request.get("name", "")), encoding="utf-8")
    written += ["plate.3mf", "assembly.md"]
    checked = check_export(design.printed, out)
    for name, entry in turns.items():
        checked["parts"][name].update(entry)
    (out / "export_check.json").write_text(json.dumps(checked, ensure_ascii=False, indent=1), encoding="utf-8")
    bom: dict[str, int] = {}
    for inst in design.instances:
        bom[inst.component_id] = bom.get(inst.component_id, 0) + 1
    lines = ["kind,item,quantity,name"] + [
        f'component,{cid},{n},"{design.params.library[cid].name}"' for cid, n in sorted(bom.items())]
    lines += [f"fastener,{label},{n}," for label, n in sorted(Counter(s.designation for s in design.fasteners).items())]
    lines += [f"purchased,{label},{n}," for label, n in sorted(Counter(l for _, l in design.purchased.values()).items())]
    lines += [f"printed,{name},1," for name in design.printed]
    (out / "bom.csv").write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    (out / "report.json").write_text(json.dumps(
        {"request": design.request, "result": result, "inputs_used": design.params.used, "files": written},
        ensure_ascii=False, indent=1), encoding="utf-8")
    written += ["bom.csv", "report.json", "export_check.json"]
    return written + evaluation.write(design, result, out, written)


def check_export(printed: dict, out: Path) -> dict:
    """Read every file back: STEP keeps the volume, STL and 3MF are closed and close to it."""
    meshes = printfiles.read_3mf(out / "plate.3mf")
    parts, problems = {}, []
    for name, shape in printed.items():
        volume = kernel.volume(shape)
        step = kernel.volume(kernel.read_step(out / f"{name}.step"))
        stl = printfiles.inspect(*printfiles.read_stl(out / f"{name}.stl"))
        three = printfiles.inspect(*meshes[name]) if name in meshes else None
        entry = {"volume_mm3": round(volume, 2), "step_error": round(abs(step - volume) / volume, 6),
                 "stl_error": round(abs(stl["volume"] - volume) / volume, 5), "stl_open_edges": stl["open_edges"],
                 "3mf_error": round(abs(three["volume"] - volume) / volume, 5) if three else None,
                 "3mf_open_edges": three["open_edges"] if three else None,
                 "size_mm": [round(v, 2) for v in kernel.size(shape)]}
        parts[name] = entry
        if entry["step_error"] > 1e-5 or entry["stl_error"] > 0.01 or entry["stl_open_edges"] \
                or three is None or entry["3mf_error"] > 0.01 or entry["3mf_open_edges"]:
            problems.append(name)
    return {"passed": not problems, "problems": problems, "parts": parts}


def export_mechanism(stage: dict, request: dict, result: dict, directory) -> list[str]:
    """Same output set as a base, for an arm mechanism."""
    from types import SimpleNamespace

    built = stage.get("design")
    design = SimpleNamespace(
        printed=stage["printed"], request=request, params=stage["params"],
        instances=built.instances if built else
        [SimpleNamespace(component_id=request["servo"])],
        fasteners=stage["fasteners"], purchased=built.purchased if built else {},
        part_info=built.part_info if built else {})
    return export(design, result, directory)
