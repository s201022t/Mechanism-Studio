"""Comparative stiffness of a flat printed member, as a grillage of beams.

The member is sampled on a square grid. Every pair of neighbouring grid points is
a beam whose width is the share of its strip that is actually solid, so pockets,
slots and ribs of any shape count, whatever produced them. Each point has a
vertical deflection and two rotations.

This compares layouts under the same loads. It is not a strength analysis: the
modulus is an assumed in-plane value for printed PLA, the thickness is taken as
uniform, ribs standing out of the plate are left out (so the result is on the
soft side), and no stress is reported. Nothing here may turn a check into PASS.

Validated against beam theory in ``tests/test_structure.py``.
"""
from __future__ import annotations

import math

E_PLA = 3000.0          # N/mm2, assumption for printed PLA loaded in the layer plane
G_PLA = E_PLA / 2.6


def sample(solid_at, x0, y0, x1, y1, step):
    """Grid points and the beams between them with their solid share.

    ``solid_at(x, y)`` says whether the member is solid there. Returns
    (points, beams): points as {(i, j): (x, y)}, beams as (a, b, share).
    """
    nx, ny = max(1, round((x1 - x0) / step)), max(1, round((y1 - y0) / step))
    hx, hy = (x1 - x0) / nx, (y1 - y0) / ny
    across, along = (-0.375, -0.125, 0.125, 0.375), (0.1, 0.3, 0.5, 0.7, 0.9)
    beams = []
    for i in range(nx + 1):
        for j in range(ny + 1):
            for di, dj in ((1, 0), (0, 1)):
                if i + di > nx or j + dj > ny:
                    continue
                ax, ay = x0 + i * hx, y0 + j * hy
                bx, by = ax + di * hx, ay + dj * hy
                wide = hy if di else hx              # the strip this beam stands for
                # an edge strip is half as wide: the plate ends at the grid line
                offsets = [o for o in across
                           if not (di and ((j == 0 and o < 0) or (j == ny and o > 0)))
                           and not (dj and ((i == 0 and o < 0) or (i == nx and o > 0)))]
                full = wide * len(offsets) / len(across)
                shares = []
                for t in along:
                    px, py = ax + (bx - ax) * t, ay + (by - ay) * t
                    inside = sum(solid_at(px + (0 if di else o * wide), py + (o * wide if di else 0))
                                 for o in offsets)
                    shares.append(inside / len(offsets))
                width = full * min(shares)          # the narrowest section governs a pocketed strip
                if width > 1e-6:
                    beams.append(((i, j), (i + di, j + dj), width))
    used = {k for a, b, _ in beams for k in (a, b)}
    return {k: (x0 + k[0] * hx, y0 + k[1] * hy) for k in used}, beams


def _element(length, width, thickness, axis):
    """6x6 stiffness of a beam along x (axis 0) or y (axis 1); dof per end: w, rx, ry."""
    inertia = width * thickness ** 3 / 12.0
    torsion = width * thickness ** 3 / 6.0          # grillage analogy: half a plate's twist per direction
    ei, gj = E_PLA * inertia, G_PLA * torsion
    a, b, c, d = 12 * ei / length ** 3, 6 * ei / length ** 2, 4 * ei / length, 2 * ei / length
    t = gj / length
    # local: w1, slope1, w2, slope2 with slope = dw/ds
    bend = [[a, b, -a, b], [b, c, -b, d], [-a, -b, a, -b], [b, d, -b, c]]
    k = [[0.0] * 6 for _ in range(6)]
    # along x: slope = -ry, twist = rx.  along y: slope = rx, twist = ry
    slope, sign, twist = (2, -1.0, 1) if axis == 0 else (1, 1.0, 2)
    index = [0, slope, 3, 3 + slope]
    factor = [1.0, sign, 1.0, sign]
    for p in range(4):
        for q in range(4):
            k[index[p]][index[q]] += factor[p] * factor[q] * bend[p][q]
    for p, q, v in ((twist, twist, t), (3 + twist, 3 + twist, t), (twist, 3 + twist, -t), (3 + twist, twist, -t)):
        k[p][q] += v
    return k


def solve(points, beams, thickness, fixed, loads):
    """Deflection in mm (positive down) at every point.

    ``fixed``: points held vertically (they may still rotate); ``loads``: {point: newtons down}.
    Points with no connection to a held point are left out of the result.
    """
    links: dict = {}
    for a, b, _ in beams:
        links.setdefault(a, []).append(b)
        links.setdefault(b, []).append(a)
    reached, queue = set(), [p for p in fixed if p in links]
    reached.update(queue)
    while queue:
        for n in links[queue.pop()]:
            if n not in reached:
                reached.add(n)
                queue.append(n)
    # number the points along the shorter side first, which keeps the band narrow
    xs = {k[0] for k in reached}
    ys = {k[1] for k in reached}
    order = sorted(reached, key=(lambda k: (k[1], k[0])) if len(xs) <= len(ys) else (lambda k: (k[0], k[1])))
    number = {k: i for i, k in enumerate(order)}
    n = 3 * len(order)
    band = 3 * (min(len(xs), len(ys)) + 2)
    matrix = [[0.0] * (band + 1) for _ in range(n)]          # lower band: matrix[row][row - col]
    for a, b, width in beams:
        if a not in number or b not in number:
            continue
        axis = 0 if a[1] == b[1] else 1
        length = abs(points[b][axis] - points[a][axis])
        k = _element(length, width, thickness, axis)
        dofs = [3 * number[a] + d for d in range(3)] + [3 * number[b] + d for d in range(3)]
        for p, row in enumerate(dofs):
            for q, col in enumerate(dofs):
                if row >= col:
                    matrix[row][row - col] += k[p][q]
    force = [0.0] * n
    for key, value in loads.items():
        if key in number:
            force[3 * number[key]] += value
    held = {3 * number[k] for k in fixed if k in number}
    for row in range(n):
        for off in range(1, min(band, row) + 1):
            if row in held or row - off in held:
                matrix[row][off] = 0.0
        if row in held:
            matrix[row][0], force[row] = 1.0, 0.0
    scale = max((m[0] for m in matrix), default=1.0)
    for row in range(n):                                     # Cholesky, banded
        first = max(0, row - band)
        line = matrix[row]
        for col in range(first, row + 1):
            other = matrix[col]
            start = max(first, col - band)
            total = line[row - col]
            for m in range(start, col):
                total -= line[row - m] * other[col - m]
            if col == row:
                line[0] = math.sqrt(total) if total > 1e-12 * scale else math.sqrt(1e-9 * scale)
            else:
                line[row - col] = total / other[0]
    for row in range(n):
        total = force[row]
        for off in range(1, min(band, row) + 1):
            total -= matrix[row][off] * force[row - off]
        force[row] = total / matrix[row][0]
    for row in range(n - 1, -1, -1):
        total = force[row]
        for off in range(1, min(band, n - 1 - row) + 1):
            total -= matrix[row + off][off] * force[row + off]
        force[row] = total / matrix[row][0]
    return {k: force[3 * i] for k, i in number.items()}


def nearest(points, x, y):
    return min(points, key=lambda k: (points[k][0] - x) ** 2 + (points[k][1] - y) ** 2)
