"""Turn a solid plate into a frame: a rim, ribs and islands around what is used.

Everything that is not the rim, a rib or an area something is mounted on is cut
out, the way the reference chassis are built from beams and thin trusses. The
result must stay one piece; an area the lattice misses gets its own rib to the
rim. Strength is not analysed here: the rib sizes are design rules.
"""
from __future__ import annotations

import math

from ..cad import kernel
from . import outline

ISLAND = 1.6        # plate kept around a used area
CORNER = 1.5        # radius of the pocket corners
SMALLEST = 40.0     # mm²; smaller pockets save nothing and print badly


def _needed(near, bounds):
    """The used areas that take something from a cell no other one already takes."""
    cx0, cy0, cx1, cy1 = bounds
    result, taken = [], []
    for r, disc in sorted(near, key=lambda u: -(u[0][2] - u[0][0]) * (u[0][3] - u[0][1])):
        x0, y0, x1, y1 = max(r[0], cx0), max(r[1], cy0), min(r[2], cx1), min(r[3], cy1)
        if any(a <= x0 + 1e-6 and b <= y0 + 1e-6 and c >= x1 - 1e-6 and d >= y1 - 1e-6 for a, b, c, d in taken):
            continue
        result.append((r, disc))
        if disc is None:            # only a rectangle covers all of its bounds
            taken.append((x0, y0, x1, y1))
    return result


def pockets(contour, z0, z1, rects, discs, rim, rib, pitch, rails=()):
    """Cutting solids for a plate between ``z0`` and ``z1``.

    ``rects`` and ``discs`` (x, y, radius) stay solid, as do the rim, a diagonal
    lattice of ribs and each of ``rails`` (x0, y0, x1, y1). Each cell of the
    lattice is worked out on its own, so only cells that something stands in
    need the CAD kernel to subtract anything.
    """
    lo, hi = z0 - 0.5, z1 + 0.5
    used = [((x0 - ISLAND, y0 - ISLAND, x1 + ISLAND, y1 + ISLAND), None) for x0, y0, x1, y1 in rects]
    used += [(tuple(rail), None) for rail in rails]
    used += [((x - radius, y - radius, x + radius, y + radius), (x, y, radius)) for x, y, radius in discs]
    lo_x, lo_y, hi_x, hi_y = outline.bounds(contour)
    half = rib / math.sqrt(2)          # half a rib, measured along x + y or y - x
    # lines y = ±x + k * pitch: mirrored about x = 0 by construction
    first = math.floor((lo_y - max(-lo_x, hi_x)) / pitch) - 1
    last = math.ceil((hi_y + max(-lo_x, hi_x)) / pitch) + 1
    result = []
    for i in range(first, last):
        for j in range(first, last):
            u0, u1 = i * pitch + half, (i + 1) * pitch - half          # x + y
            v0, v1 = j * pitch + half, (j + 1) * pitch - half          # y - x
            diamond = [((u - v) / 2, (u + v) / 2) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
            cell = outline.clip(diamond, contour, rim)
            if not cell or outline.area(cell) < SMALLEST:
                continue
            cx0, cy0, cx1, cy1 = outline.bounds(cell)
            near = [(r, disc) for r, disc in used if r[0] < cx1 and r[2] > cx0 and r[1] < cy1 and r[3] > cy0]
            if any(disc is None and r[0] <= cx0 and r[1] <= cy0 and r[2] >= cx1 and r[3] >= cy1 for r, disc in near):
                continue                                               # wholly in use
            piece = kernel.prism_xy(cell, lo, hi)
            if near:
                # one tool at a time: the kernel's cost grows with the square of overlapping tools
                for r, disc in _needed(near, (cx0, cy0, cx1, cy1)):
                    piece = kernel.cut(piece, [
                        kernel.box(r[0], r[1], lo - 1, r[2], r[3], hi + 1) if disc is None else
                        kernel.cylinder((disc[0], disc[1], lo - 1), (0, 0, 1), disc[2], hi - lo + 2)])
                found = [p for p in kernel.solids(piece) if kernel.volume(p) >= SMALLEST * (hi - lo)]
            else:
                found = [piece]
            result += [kernel.round_uprights(p, CORNER) for p in found]
    return result


def members(nodes, supports):
    """Straight members from the points that carry something to the points that hold the plate.

    A spanning tree grown outwards from the supports, so that every node has a
    path to one, plus the shortest other link of each node, which closes
    triangles. Returns pairs of points.
    """
    held = list(supports)
    left = [n for n in nodes if n not in held]
    pairs = []
    while left:
        node, to = min(((n, h) for n in left for h in held), key=lambda e: math.dist(*e))
        pairs.append((node, to))
        held.append(node)
        left.remove(node)
    for node in nodes:
        tied = {b for a, b in pairs if a == node} | {a for a, b in pairs if b == node}
        others = [h for h in held if h != node and h not in tied]
        if others and node not in supports:
            pairs.append((node, min(others, key=lambda h: math.dist(node, h))))
    return pairs


def skeleton(contour, z0, z1, rects, discs, rim, rib, supports, mirrored=False):
    """Cutting solids that leave the rim, the used areas and members between them."""
    lo, hi = z0 - 0.5, z1 + 0.5
    x0, y0, x1, y1 = outline.bounds(contour)
    inner = outline.clip([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], contour, rim)
    if not inner:
        return []
    keep = [kernel.box(a - ISLAND, b - ISLAND, lo - 1, c + ISLAND, d + ISLAND, hi + 1) for a, b, c, d in rects]
    keep += [kernel.cylinder((x, y, lo - 1), (0, 0, 1), radius, hi - lo + 2) for x, y, radius in discs]
    nodes: list[tuple] = []
    for point in [((a + c) / 2, (b + d) / 2) for a, b, c, d in rects] + [(x, y) for x, y, _ in discs]:
        if all(math.dist(point, n) > 10.0 for n in nodes):
            nodes.append(point)
    pairs = members(nodes, list(supports))
    if mirrored:
        pairs += [((-a[0], a[1]), (-b[0], b[1])) for a, b in pairs]
    seen = set()
    for a, b in pairs:
        key = tuple(sorted((tuple(round(v, 1) for v in a), tuple(round(v, 1) for v in b))))
        length = math.dist(a, b)
        if key in seen or length < 0.5:
            continue
        seen.add(key)
        nx, ny = -(b[1] - a[1]) / length * rib / 2, (b[0] - a[0]) / length * rib / 2
        keep.append(kernel.prism_xy([(a[0] + nx, a[1] + ny), (a[0] - nx, a[1] - ny),
                                     (b[0] - nx, b[1] - ny), (b[0] + nx, b[1] + ny)], lo - 1, hi + 1))
    rest = kernel.cut(kernel.prism_xy(inner, lo, hi), keep)
    return [kernel.round_uprights(p, CORNER) for p in kernel.solids(rest)
            if kernel.volume(p) >= SMALLEST * (hi - lo)]


def lighten(plate, contour, z0, z1, rects, discs, rim, rib, pitch, rails=(), mirrored=False, supports=None):
    """``plate`` with its pockets cut, and the solids that were taken out of it.

    ``mirrored``: the plate is symmetric about x = 0 and has to stay so.
    """
    if supports is None:
        voids = pockets(contour, z0, z1, rects, discs, rim, rib, pitch, rails)
    else:
        voids = skeleton(contour, z0, z1, rects, discs, rim, rib, supports, mirrored)
    if not voids:
        return plate, []
    result = kernel.cut(plate, voids)
    for _ in range(3):
        loose = sorted(kernel.solids(result), key=kernel.volume)[:-1]
        if not loose:
            return result, voids
        ribs = []
        for piece in loose:          # straight to the side of the plate it is on
            (x0, y0, _), (x1, y1, _) = kernel.bbox(piece)
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            left, right = outline.bounds(contour)[0], outline.bounds(contour)[2]
            ends = (x, right) if x >= 0 else (left, x)
            ribs.append(kernel.box(ends[0], y - rib / 2, z0 - 2, ends[1] + 0.01, y + rib / 2, z1 + 2))
            if mirrored:
                ribs.append(kernel.mirror_x(ribs[-1]))
        voids = [v for void in voids for v in kernel.solids(kernel.cut(void, ribs))]
        result = kernel.cut(plate, voids)
    if len(kernel.solids(result)) > 1:
        return plate, []             # better heavy than in pieces
    return result, voids


def mount_plate(part, box, z0, z1, standing, holes, rules):
    """``part`` with the unused areas of its rectangular mounting plate cut out.

    ``box`` is (x0, y0, x1, y1) of the plate, ``standing`` the shapes built on or
    cut into it, ``holes`` the (x, y) of its mounting screws.
    """
    x0, y0, x1, y1 = box
    used = []
    for shape in standing:
        lo, hi = kernel.bbox(shape)
        used.append((lo[0], lo[1], hi[0], hi[1]))
    discs = [(x, y, rules["m3_head_diameter"] / 2 + ISLAND + 1.0) for x, y in holes]
    part, _ = lighten(part, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1, used, discs,
                      rules["frame_rim"], rules["window_rib"], rules["frame_pitch"])
    return part
