"""Geometric feature extraction from B-rep solids.

The result is purely geometric. A detected cylinder is never interpreted as a
particular screw, shaft or standard: that requires explicit metadata.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.gp import gp_Pnt
from OCP.TopAbs import TopAbs_IN, TopAbs_REVERSED
from OCP.TopoDS import TopoDS_Shape

from . import kernel


@dataclass(frozen=True)
class Cylinder:
    diameter: float
    axis: tuple[float, float, float]   # canonical direction (first non-zero > 0)
    point: tuple[float, float, float]  # midpoint of the axis segment
    length: float
    sweep_deg: float                   # 360 for a complete bore or boss
    concave: bool                      # True: material outside (a hole)


def _canonical(d: tuple[float, float, float]) -> tuple[float, float, float]:
    for c in d:
        if abs(c) > 1e-6:
            sign = 1.0 if c > 0 else -1.0
            return tuple(round(v * sign, 6) + 0.0 for v in d)
    return d


def cylinders(shape: TopoDS_Shape) -> list[Cylinder]:
    """All cylindrical surfaces, with split faces of one bore merged."""
    raw: dict[tuple, list] = {}
    for face in kernel.faces(shape):
        surface = BRepAdaptor_Surface(face, True)
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surface.Cylinder()
        axis = cyl.Axis()
        d = (axis.Direction().X(), axis.Direction().Y(), axis.Direction().Z())
        o = (axis.Location().X(), axis.Location().Y(), axis.Location().Z())
        direction = _canonical(d)
        flip = 1.0 if sum(a * b for a, b in zip(d, direction)) > 0 else -1.0
        t0 = sum(a * b for a, b in zip(o, direction))
        foot = tuple(o[i] - t0 * direction[i] for i in range(3))
        v0, v1 = surface.FirstVParameter(), surface.LastVParameter()
        lo, hi = sorted((t0 + flip * v0, t0 + flip * v1))
        sweep = math.degrees(surface.LastUParameter() - surface.FirstUParameter())
        # A forward cylindrical face has its normal away from the axis (boss).
        concave = face.Orientation() == TopAbs_REVERSED
        key = (round(cyl.Radius(), 3), direction, tuple(round(v, 2) + 0.0 for v in foot), concave)
        raw.setdefault(key, []).append((lo, hi, sweep))

    result = []
    for (radius, direction, foot, concave), segments in raw.items():
        segments.sort()
        merged: list[list] = []
        for lo, hi, sweep in segments:
            if merged and lo <= merged[-1][1] + 1e-3:
                group = merged[-1]
                group[1] = max(group[1], hi)
                group[2].setdefault((round(lo, 3), round(hi, 3)), 0.0)
                group[2][(round(lo, 3), round(hi, 3))] += sweep
            else:
                merged.append([lo, hi, {(round(lo, 3), round(hi, 3)): sweep}])
        for lo, hi, sweeps in merged:
            mid = (lo + hi) / 2
            point = tuple(round(foot[i] + mid * direction[i], 3) + 0.0 for i in range(3))
            result.append(Cylinder(
                diameter=round(radius * 2, 3), axis=direction, point=point,
                length=round(hi - lo, 3),
                sweep_deg=round(min(360.0, max(sweeps.values())), 1), concave=concave))
    result.sort(key=lambda c: (c.diameter, c.axis, c.point))
    return result


def holes(shape: TopoDS_Shape, min_sweep: float = 359.0) -> list[Cylinder]:
    return [c for c in cylinders(shape) if c.concave and c.sweep_deg >= min_sweep]


def plane_areas(shape: TopoDS_Shape) -> dict:
    """Planar face area grouped by outward normal (useful for print orientation)."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    totals: dict[tuple, float] = {}
    for face in kernel.faces(shape):
        surface = BRepAdaptor_Surface(face, True)
        if surface.GetType() != GeomAbs_Plane:
            continue
        direction = surface.Plane().Axis().Direction()
        sign = -1.0 if face.Orientation() == TopAbs_REVERSED else 1.0
        key = tuple(round(sign * v, 3) + 0.0 for v in (direction.X(), direction.Y(), direction.Z()))
        props = GProp_GProps()
        BRepGProp.SurfaceProperties_s(face, props)
        totals[key] = totals.get(key, 0.0) + props.Mass()
    return totals


class SolidProbe:
    """Point-in-solid queries against one solid (loads the solid only once)."""

    def __init__(self, solid: TopoDS_Shape):
        self._classifier = BRepClass3d_SolidClassifier(solid)

    def inside(self, point: tuple[float, float, float], tolerance: float = 1e-6) -> bool:
        self._classifier.Perform(gp_Pnt(*point), tolerance)
        return self._classifier.State() == TopAbs_IN


class MeshProbe:
    """Fast point-in-solid test against a fine triangulation of one solid.

    Vertical ray parity with triangles binned in XY. The triangulation deviates
    at most ``deflection`` from the B-rep, so callers must not rely on points
    closer to the surface than that (see tests/test_cad_poc.py).
    """

    def __init__(self, solid: TopoDS_Shape, deflection: float = 0.008, cell: float = 2.0):
        data = kernel.mesh(solid, deflection)
        pos, idx = data["positions"], data["indices"]
        self.deflection, self._cell = deflection, cell
        self._bins: dict[tuple[int, int], list] = {}
        for t in range(0, len(idx), 3):
            (ax, ay, az), (bx, by, bz), (cx, cy, cz) = (pos[3 * v:3 * v + 3] for v in idx[t:t + 3])
            det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(det) < 1e-12:
                continue                          # vertical triangle: parallel to the ray
            triangle = (cx, cy, (by - cy) / det, (cx - bx) / det, (cy - ay) / det, (ax - cx) / det, az, bz, cz)
            for i in range(int(min(ax, bx, cx) // cell), int(max(ax, bx, cx) // cell) + 1):
                for j in range(int(min(ay, by, cy) // cell), int(max(ay, by, cy) // cell) + 1):
                    self._bins.setdefault((i, j), []).append(triangle)

    def inside(self, point: tuple[float, float, float]) -> bool:
        # a tiny irrational offset keeps the ray off shared edges and vertices
        x, y, z = point[0] + 1.3713e-5, point[1] + 2.9171e-5, point[2]
        above = 0
        for cx, cy, a, b, c, d, z1, z2, z3 in self._bins.get((int(x // self._cell), int(y // self._cell)), ()):
            dx, dy = x - cx, y - cy
            u = a * dx + b * dy
            if u < 0.0:
                continue
            v = c * dx + d * dy
            if v < 0.0 or u + v > 1.0:
                continue
            if u * z1 + v * z2 + (1.0 - u - v) * z3 > z:
                above += 1
        return above % 2 == 1


def mirror_symmetry(shape: TopoDS_Shape, axis: int, tolerance: float = 0.05) -> float:
    """Fraction (0..1) of surface mesh area whose mirror image lies on the surface.

    Mirrors the bbox-centred vertices of a display mesh and looks them up in a
    spatial hash of surface samples. Analysis data only, never used as a check.
    """
    data = kernel.mesh(shape, tolerance)
    pos, tri = data["positions"], data["indices"]
    lo, hi = kernel.bbox(shape)
    pitch = max(max(hi[i] - lo[i] for i in range(3)) / 150, 0.5)
    cells: set[tuple] = set()
    samples: list[tuple] = []          # (point, area weight)
    for t in range(0, len(tri), 3):
        a, b, c = (pos[3 * v:3 * v + 3] for v in tri[t:t + 3])
        u = [b[i] - a[i] for i in range(3)]
        v = [c[i] - a[i] for i in range(3)]
        cross = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        area = 0.5 * math.sqrt(sum(x * x for x in cross))
        edge = max(math.dist(a, b), math.dist(b, c), math.dist(c, a))
        steps = max(1, min(80, int(edge / pitch) + 1))
        points = [tuple(a[i] + u[i] * p / steps + v[i] * q / steps for i in range(3))
                  for p in range(steps + 1) for q in range(steps + 1 - p)]
        for point in points:
            cells.add(tuple(int((point[i] - lo[i]) // pitch) for i in range(3)))
            samples.append((point, area / len(points)))
    total = matched = 0.0
    for point, weight in samples:
        mirrored = list(point)
        mirrored[axis] = lo[axis] + hi[axis] - point[axis]
        key = [int((mirrored[i] - lo[i]) // pitch) for i in range(3)]
        total += weight
        if any((key[0] + i, key[1] + j, key[2] + k) in cells
               for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)):
            matched += weight
    return matched / total if total else 0.0


def as_dicts(items: list[Cylinder]) -> list[dict]:
    return [asdict(item) for item in items]
