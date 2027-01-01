"""Slice exported STL files with the installed Bambu Studio for the A1 mini.

    python -X utf8 tools/slice_check.py FOLDER [FOLDER...] --out out/slicer/name.json

Every STL is sliced on its own, in the orientation it was exported in (the slicer
does not turn it), 0.4 mm nozzle, 0.20 mm Standard, Bambu PLA Basic, supports as
the preset has them (off; --support turns automatic supports on). Recorded per part: whether slicing succeeded, the
filament weight and print time the slicer predicts, and its warnings. This says
what the slicer says; it is not a print result.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

STUDIO = Path(r"C:\Program Files\Bambu Studio")
PROFILES = STUDIO / "resources" / "profiles" / "BBL"
PRESETS = {"machine": "Bambu Lab A1 mini 0.4 nozzle", "process": "0.20mm Standard @BBL A1M",
           "filament": "Bambu PLA Basic @BBL A1M"}


def flatten(kind: str, name: str) -> dict:
    """A preset with everything it inherits, the child's values winning."""
    data = json.loads((PROFILES / kind / f"{name}.json").read_text(encoding="utf-8"))
    parent = data.get("inherits")
    merged = flatten(kind, parent) if parent else {}
    for extra in data.get("include", []):
        merged.update(flatten(kind, extra))
    merged.update(data)
    return merged


def presets(folder: Path, support: bool = False) -> dict:
    files = {}
    for kind, name in PRESETS.items():
        data = flatten(kind, name)
        data.pop("inherits", None)
        data.pop("include", None)
        data["from"] = "system"
        if support and kind == "process":          # automatic supports, only to see what they would cost
            data.update(enable_support="1", support_type="normal(auto)")
        files[kind] = folder / f"{kind}.json"
        files[kind].write_text(json.dumps(data), encoding="utf-8")
    return files


def slice_one(stl: Path, files: dict, folder: Path) -> dict:
    out = folder / stl.stem
    out.mkdir(exist_ok=True)
    command = [str(STUDIO / "bambu-studio.exe"), "--load-settings", f"{files['machine']};{files['process']}",
               "--load-filaments", str(files["filament"]), "--slice", "0", "--ensure-on-bed", "--orient", "0",
               "--export-3mf", "out.gcode.3mf", "--outputdir", str(out), str(stl.resolve())]
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    except subprocess.TimeoutExpired:
        return {"sliced": False, "error": "timeout"}
    record: dict = {"sliced": False, "exit_code": done.returncode}
    try:
        record["error"] = json.loads((out / "result.json").read_text(encoding="utf-8")).get("error_string", "")
    except (OSError, ValueError):
        record["error"] = "no result file"
    package = out / "out.gcode.3mf"
    if done.returncode == 0 and package.exists():
        with zipfile.ZipFile(package) as archive:
            info = archive.read("Metadata/slice_info.config").decode("utf-8")
        values = dict(re.findall(r'<metadata key="(\w+)" value="([^"]*)"', info))
        record.update(sliced=True, grams=float(values.get("weight") or 0), seconds=int(values.get("prediction") or 0),
                      support=values.get("support_used"), outside=values.get("outside"),
                      warnings=re.findall(r'<warning msg="([^"]*)"', info))
    return record


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="+")
    parser.add_argument("--out", required=True)
    parser.add_argument("--support", action="store_true", help="slice with automatic supports on")
    args = parser.parse_args(argv)
    if not (STUDIO / "bambu-studio.exe").exists():
        print("Bambu Studio is not installed: slicing is UNKNOWN")
        return 2
    report = {"presets": PRESETS, "folders": {}}
    failed = 0
    with tempfile.TemporaryDirectory() as temp:
        files = presets(Path(temp), args.support)
        for folder in args.folders:
            parts = {}
            for stl in sorted(Path(folder).glob("*.stl")):
                parts[stl.stem] = record = slice_one(stl, files, Path(temp))
                failed += not record["sliced"]
                print(f"{stl.stem:50} {'ok' if record['sliced'] else 'NG'} {record.get('grams', '')} g "
                      f"{record.get('seconds', '')} s {' '.join(record.get('warnings', []))} "
                      f"{'' if record['sliced'] else record.get('error')}", flush=True)
            total = [p for p in parts.values() if p["sliced"]]
            report["folders"][str(folder)] = {"parts": parts, "sliced": len(total), "of": len(parts),
                                              "grams": round(sum(p["grams"] for p in total), 1),
                                              "seconds": sum(p["seconds"] for p in total)}
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    for name, record in report["folders"].items():
        print(f"{name}: {record['sliced']}/{record['of']} sliced, {record['grams']} g, {record['seconds'] / 3600:.1f} h")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
