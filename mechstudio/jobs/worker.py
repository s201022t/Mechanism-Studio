"""Subprocess entry points so that CAD work never blocks the UI server.

    python -m mechstudio.jobs.worker run <job_dir>
    python -m mechstudio.jobs.worker mesh <job_dir> <candidate_key>
    python -m mechstudio.jobs.worker export <job_dir> <candidate_key>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from ..cad import kernel
from ..design import animation, arm, base, search
from ..library.store import load_library
from .runner import run_job


def _state(directory: Path) -> dict:
    return json.loads((directory / "job.json").read_text(encoding="utf-8"))


def build(directory: Path, key: str):
    """Regenerate a candidate: (printed shapes, component shapes with colour, design, result)."""
    state = _state(directory)
    result = next(r for r in state["results"] if r["key"] == key)
    library = load_library()
    if state["request"].get("kind") == "arm":
        stage = arm.generate(state["request"], library)
        color = library[state["request"]["servo"]].color
        return (stage["printed"], {n: (s, color, n) for n, s in stage["components"].items()}, None, result,
                animation.of(stage))
    design = base.generate(state["request"], library, result["layout"])
    parts = {i.key: (i.shape, i.color, i.component_id) for i in design.instances}
    return design.printed, parts, design, result, design.animation


def mesh(directory: Path, key: str) -> None:
    printed, components, _, _, moves = build(directory, key)
    items = [{"name": n, "group": "printed", "color": "#d9a441", **kernel.mesh(s, 0.08)} for n, s in printed.items()]
    items += [{"name": n, "group": "component", "color": c, "component_id": cid, **kernel.mesh(s, 0.2)}
              for n, (s, c, cid) in components.items()]
    for item in items:
        if item["name"] in moves:
            item["motion"] = moves[item["name"]]
    target = directory / f"mesh-{key}.json"
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps({"items": items}), encoding="utf-8")
    temp.replace(target)


def export(directory: Path, key: str) -> None:
    printed, _, design, result, _ = build(directory, key)
    out = directory / f"export-{key}"
    if design is not None:
        search.export(design, result, out)
        return
    out.mkdir(parents=True, exist_ok=True)
    for name, shape in printed.items():
        kernel.write_step(shape, out / f"{name}.step")
        kernel.write_stl(shape, out / f"{name}.stl")
    (out / "report.json").write_text(json.dumps({"request": _state(directory)["request"], "result": result},
                                                ensure_ascii=False, indent=1), encoding="utf-8")


def main(argv: list[str]) -> int:
    command, directory = argv[0], Path(argv[1])
    if command == "run":
        request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
        options = json.loads((directory / "options.json").read_text(encoding="utf-8"))
        run_job(request, directory, **options)
    elif command == "mesh":
        mesh(directory, argv[2])
    elif command == "import":
        # argv[1] is the uploaded STEP file, argv[2] its original name, argv[3] the answer
        from ..library.step_import import draft

        try:
            answer = draft(argv[1], argv[2])
        except kernel.CadError as error:
            answer = {"error": str(error)}
        Path(argv[3]).write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
    elif command == "export":
        export(directory, argv[2])
    else:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
