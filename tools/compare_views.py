"""Top, front, side, oblique and exploded views of several candidates at one scale.

    python -X utf8 tools/compare_views.py --out reports/t00-6 NAME=REQUEST.json:LAYOUT-JSON ...

Writes one PNG per view, the candidates left to right in the order given over a
50 mm bar, and ``metrics.json`` with their numbers.
Flat shading with the farthest triangles drawn first: good enough to compare
shapes, not a drawing to measure from. Printed parts are tan, bought parts blue,
tyres grey.
"""
import argparse
import json
import math
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mechstudio.cad import kernel                      # noqa: E402
from mechstudio.design import display, search          # noqa: E402
from mechstudio.library.store import load_library      # noqa: E402

# view -> (right, up, towards the viewer); the robot's front is +y
VIEWS = {"bottom": ((1, 0, 0), (0, -1, 0), (0, 0, -1)), "top": ((1, 0, 0), (0, 1, 0), (0, 0, 1)), "front": ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
         "side": ((0, 1, 0), (0, 0, 1), (1, 0, 0)), "iso": ((.766, .643, 0), (-.383, .457, .803), (.516, -.616, .596)),
         "exploded": ((.766, .643, 0), (-.383, .457, .803), (.516, -.616, .596))}
SCALE = 2.0         # pixels per millimetre
COLOURS = {"printed": (199, 150, 70), "component": (70, 110, 175), "tire": (130, 130, 130)}


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def triangles(data: dict, exploded: bool):
    for item in data["items"]:
        if item["group"] == "stability":
            continue
        colour = COLOURS["tire" if item["name"].startswith("tire") else item["group"]]
        shift = item.get("explode") if exploded else None
        shift = shift or (0, 0, 0)
        p = item["positions"]
        points = [(p[i] + shift[0], p[i + 1] + shift[1], p[i + 2] + shift[2]) for i in range(0, len(p), 3)]
        ix = item["indices"]
        for i in range(0, len(ix), 3):
            yield [points[ix[i]], points[ix[i + 1]], points[ix[i + 2]]], colour


def panel(data: dict, view: str):
    right, up, toward = VIEWS[view]
    drawn = []
    for corners, colour in triangles(data, view == "exploded"):
        a = [corners[1][k] - corners[0][k] for k in range(3)]
        b = [corners[2][k] - corners[0][k] for k in range(3)]
        n = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
        size = math.sqrt(dot(n, n))
        if size < 1e-9:
            continue
        shade = 0.45 + 0.55 * abs(dot(n, toward)) / size
        flat = [(dot(c, right), dot(c, up)) for c in corners]
        depth = sum(dot(c, toward) for c in corners) / 3
        drawn.append((depth, flat, "#%02x%02x%02x" % tuple(int(v * shade) for v in colour)))
    drawn.sort(key=lambda t: t[0])
    xs = [x for _, flat, _ in drawn for x, _ in flat]
    ys = [y for _, flat, _ in drawn for _, y in flat]
    return drawn, (min(xs), min(ys), max(xs), max(ys))


def fill(pixels: bytearray, width: int, height: int, flat, colour) -> None:
    """One triangle, row by row."""
    for row in range(max(0, math.ceil(min(y for _, y in flat) - 0.5)),
                     min(height, int(max(y for _, y in flat) - 0.5) + 1)):
        at, crossings = row + 0.5, []
        for (x0, y0), (x1, y1) in zip(flat, flat[1:] + flat[:1]):
            if (y0 <= at) != (y1 <= at):
                crossings.append(x0 + (at - y0) * (x1 - x0) / (y1 - y0))
        if len(crossings) == 2:
            left, right = sorted(crossings)
            i, j = max(0, int(left)), min(width, int(right + 1))
            pixels[(row * width + i) * 3:(row * width + j) * 3] = colour * (j - i)


def png(path: Path, pixels: bytearray, width: int, height: int) -> None:
    rows = b"".join(b"\0" + bytes(pixels[r * width * 3:(r + 1) * width * 3]) for r in range(height))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def sheet(meshes: dict, view: str, path: Path) -> None:
    """The candidates left to right in the order given, over a 50 mm bar."""
    panels = [panel(data, view) for data in meshes.values()]
    widths = [int((b[2] - b[0]) * SCALE) for _, b in panels]
    width = sum(widths) + 40 * (len(panels) + 1)
    height = int(max(b[3] - b[1] for _, b in panels) * SCALE) + 60
    pixels, x = bytearray(b"\xff" * (width * height * 3)), 40.0
    for (drawn, box), across in zip(panels, widths):
        for _, flat, colour in drawn:
            fill(pixels, width, height, [(x + (u - box[0]) * SCALE, 15 + (box[3] - v) * SCALE) for u, v in flat],
                 bytes.fromhex(colour[1:]))
        x += across + 40
    for row in range(height - 22, height - 19):
        pixels[(row * width + 40) * 3:(row * width + 40 + int(50 * SCALE)) * 3] = bytes(3) * int(50 * SCALE)
    png(path, pixels, width, height)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("candidates", nargs="+", help="NAME=REQUEST.json:LAYOUT-JSON")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    library, meshes, labels, metrics = load_library(), {}, {}, {}
    for given in args.candidates:
        name, rest = given.split("=", 1)
        file, layout = rest.split(":", 1)
        request = json.loads(Path(file).read_text(encoding="utf-8"))
        result, design = search.evaluate(request, library, json.loads(layout))
        target = out / f"{name}.mesh.tmp"
        display.write_design_mesh(target, design)
        meshes[name] = json.loads(target.read_text(encoding="utf-8"))
        target.unlink()
        m = result["metrics"]
        metrics[name] = {"request": file, "layout": json.loads(layout), "metrics": m,
                         "summary": result["report"]["summary"],
                         "geometric_fail_count": result["report"]["geometric_fail_count"],
                         "failed": [c["id"] for c in result["report"]["checks"] if c.get("geometric") == "FAIL"]}
        labels[name] = (f'{name}: {" x ".join(str(v) for v in m["size_mm"])} mm, {m["part_count"]} parts, '
                        f'{m["printed_volume_cm3"]} cm3')
        print(labels[name])
    for view in VIEWS:
        sheet(meshes, view, out / f"compare_{view}.png")
    (out / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
