"""Candidate enumeration, ranking and de-duplication for base designs."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from ..cad import kernel
from ..verify.base import verify
from . import base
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


def score(result: dict) -> tuple:
    """Lower is better. Failures always outrank size and weight preferences."""
    report, m = result["report"], result["metrics"]
    return (report["geometric_fail_count"], m["part_count"], m["size_mm"][1], m["printed_volume_cm3"],
            m["cable_length_mm"])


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
                  metrics=metrics(design), facts={k: v for k, v in design.facts.items() if k != "fender_screws"})
    return result, design


def remove_previous_export(out) -> None:
    """Delete only the CAD files an earlier export listed, so that parts of two
    different candidates can never sit mixed in one folder."""
    try:
        listed = json.loads((out / "report.json").read_text(encoding="utf-8")).get("files", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return
    for name in listed:
        if isinstance(name, str) and name == Path(name).name and Path(name).suffix in (".step", ".stl"):
            (out / name).unlink(missing_ok=True)


def export(design: base.Design, result: dict, directory) -> list[str]:
    """STEP and STL of printed parts only, plus BOM and verification report."""
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    remove_previous_export(out)
    written = []
    for name, shape in design.printed.items():
        kernel.write_step(shape, out / f"{name}.step")
        kernel.write_stl(shape, out / f"{name}.stl")
        written += [f"{name}.step", f"{name}.stl"]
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
    return written + ["bom.csv", "report.json"]


def export_mechanism(stage: dict, request: dict, result: dict, directory) -> list[str]:
    """Same output set as a base, for an arm mechanism."""
    from types import SimpleNamespace

    built = stage.get("design")
    design = SimpleNamespace(
        printed=stage["printed"], request=request, params=stage["params"],
        instances=built.instances if built else
        [SimpleNamespace(component_id=request["servo"])],
        fasteners=stage["fasteners"], purchased=built.purchased if built else {})
    return export(design, result, directory)
