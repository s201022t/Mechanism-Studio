"""3MF writing, and reading print files back to confirm what was written.

3MF is a zip of XML; units are millimetres. Each printed part is one object, laid
out in a row with its lowest point on the bed so that a slicer shows them apart.
STL and 3MF are checked on their own triangles: closed, and the same volume as
the solid they came from.
"""
from __future__ import annotations

import math
import struct
import zipfile
from xml.etree import ElementTree
from xml.sax.saxutils import quoteattr

from . import kernel

NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
TYPES = ('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
         '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
RELS = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        '</Relationships>')
GAP = 8.0


def welded(shape, tolerance: float = 0.05) -> tuple[list, list]:
    """Vertices shared between faces, so that the surface is one closed mesh."""
    raw = kernel.mesh(shape, tolerance)
    points, index, seen = raw["positions"], [], {}
    vertices = []
    for i in range(len(points) // 3):
        key = tuple(round(points[3 * i + k], 2) for k in range(3))
        if key not in seen:
            seen[key] = len(vertices)
            vertices.append(tuple(points[3 * i + k] for k in range(3)))
        index.append(seen[key])
    triangles = []
    ids = raw["indices"]
    for i in range(0, len(ids), 3):
        a, b, c = (index[ids[i + k]] for k in range(3))
        if a != b and b != c and a != c:
            triangles.append((a, b, c))
    return vertices, triangles


# print orientations tried: the part's own, and each of the other five faces turned down
TURNS = {None: None, ((1, 0, 0), 180): lambda p: (p[0], -p[1], -p[2]),
         ((1, 0, 0), 90): lambda p: (p[0], -p[2], p[1]), ((1, 0, 0), -90): lambda p: (p[0], p[2], -p[1]),
         ((0, 1, 0), 90): lambda p: (p[2], p[1], -p[0]), ((0, 1, 0), -90): lambda p: (-p[2], p[1], p[0])}


def overhang(vertices, triangles) -> tuple[float, float]:
    """(area facing down steeper than 45 degrees above the bed in mm^2, height in mm)."""
    bottom = min(p[2] for p in vertices)
    area = 0.0
    for a, b, c in triangles:
        p, q, r = vertices[a], vertices[b], vertices[c]
        u = [q[i] - p[i] for i in range(3)]
        w = [r[i] - p[i] for i in range(3)]
        n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
        length = math.sqrt(sum(x * x for x in n))
        if length and n[2] / length < -0.72 and max(p[2], q[2], r[2]) > bottom + 0.05:
            area += length / 2
    return area, max(p[2] for p in vertices) - bottom


def print_orientation(shape) -> tuple:
    """(turned shape, (axis, degrees) or None, overhang mm^2): the face to put on the bed.

    The part's own orientation is kept unless another clearly leaves less hanging in
    the air. This reduces supports; whether the part prints is for the slicer and a
    real print to say.
    """
    vertices, triangles = welded(shape)
    found = {}
    for turn, move in TURNS.items():
        found[turn] = overhang(vertices if move is None else [move(v) for v in vertices], triangles)
    best = min(found, key=lambda t: (round(found[t][0]), found[t][1]))
    if best is None or found[best][0] > found[None][0] * 0.7 - 20:
        return shape, None, round(found[None][0])
    return kernel.rotate(shape, (0, 0, 0), best[0], best[1]), best, round(found[best][0])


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
        shapes[name], turn, area = print_orientation(shape)
        turns[name] = {"print_turn": None if turn is None else {"axis": turn[0], "degrees": turn[1]},
                       "overhang_mm2": area}
    return shapes, turns


def write_3mf(parts: dict, path) -> None:
    objects, items, cursor = [], [], 0.0
    for number, (name, shape) in enumerate(parts.items(), start=1):
        vertices, triangles = welded(shape)
        lo, hi = kernel.bbox(shape)
        body = "".join(f'<vertex x="{x - lo[0]:.3f}" y="{y - lo[1]:.3f}" z="{z - lo[2]:.3f}"/>' for x, y, z in vertices)
        faces = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in triangles)
        objects.append(f'<object id="{number}" type="model" name={quoteattr(name)}><mesh><vertices>{body}</vertices>'
                       f'<triangles>{faces}</triangles></mesh></object>')
        items.append(f'<item objectid="{number}" transform="1 0 0 0 1 0 0 0 1 {cursor:.2f} 0 0"/>')
        cursor += hi[0] - lo[0] + GAP
    model = (f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xmlns="{NS}">'
             f'<resources>{"".join(objects)}</resources><build>{"".join(items)}</build></model>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", TYPES)
        archive.writestr("_rels/.rels", RELS)
        archive.writestr("3D/3dmodel.model", model)


def read_3mf(path) -> dict:
    """name -> (vertices, triangles)"""
    with zipfile.ZipFile(path) as archive:
        root = ElementTree.fromstring(archive.read("3D/3dmodel.model"))
    found = {}
    for obj in root.iter(f"{{{NS}}}object"):
        vertices = [tuple(float(v.get(k)) for k in "xyz") for v in obj.iter(f"{{{NS}}}vertex")]
        triangles = [tuple(int(t.get(k)) for k in ("v1", "v2", "v3")) for t in obj.iter(f"{{{NS}}}triangle")]
        found[obj.get("name")] = (vertices, triangles)
    return found


def read_stl(path) -> tuple[list, list]:
    data = open(path, "rb").read()
    count = struct.unpack_from("<I", data, 80)[0]
    if len(data) != 84 + 50 * count:
        raise kernel.CadError(f"not a complete binary STL: {path}")
    vertices, triangles, seen = [], [], {}
    for i in range(count):
        corner = []
        for k in range(3):
            point = struct.unpack_from("<3f", data, 84 + 50 * i + 12 + 12 * k)
            key = tuple(round(c, 3) for c in point)
            if key not in seen:
                seen[key] = len(vertices)
                vertices.append(point)
            corner.append(seen[key])
        if len(set(corner)) == 3:
            triangles.append(tuple(corner))
    return vertices, triangles


def inspect(vertices, triangles) -> dict:
    """Open edges (0 for a closed surface) and the enclosed volume in mm^3."""
    edges: dict = {}
    volume = 0.0
    for a, b, c in triangles:
        for u, v in ((a, b), (b, c), (c, a)):
            edges[(u, v)] = edges.get((u, v), 0) + 1
        p, q, r = vertices[a], vertices[b], vertices[c]
        volume += (p[0] * (q[1] * r[2] - q[2] * r[1]) - p[1] * (q[0] * r[2] - q[2] * r[0])
                   + p[2] * (q[0] * r[1] - q[1] * r[0])) / 6.0
    unmatched = sum(1 for (u, v), n in edges.items() if edges.get((v, u), 0) != n)
    return {"open_edges": unmatched, "volume": volume}
