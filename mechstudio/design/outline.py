"""Plate outlines that follow what has to fit on them.

The outline is the rounded convex hull of the areas the plate must carry, so
it is never wider or longer than the parts, screws and holes need.
"""
from __future__ import annotations

import math


def _hull(points):
    points = sorted(set(points))
    if len(points) < 3:
        return points

    def half(sequence):
        out = []
        for p in sequence:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])) <= 1e-9:
                out.pop()
            out.append(p)
        return out[:-1]

    return half(points) + half(reversed(points))


def rounded_hull(rects, margin: float, radius: float, half_width: float | None = None, mirrored: bool = True):
    """Counter-clockwise polygon that keeps ``margin`` around every rectangle.

    Corners are rounded with ``radius``. ``half_width`` caps the outline where
    the motor walls end it; ``mirrored`` makes it left/right symmetric.
    """
    points = []
    inset = max(0.0, radius - margin)
    for x0, y0, x1, y1 in rects:
        ix, iy = min(inset, (x1 - x0) / 2), min(inset, (y1 - y0) / 2)
        for cx, cy, start in ((x1 - ix, y1 - iy, 0), (x0 + ix, y1 - iy, 90),
                              (x0 + ix, y0 + iy, 180), (x1 - ix, y0 + iy, 270)):
            for step in range(0, 91, 15):
                angle = math.radians(start + step)
                points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    if half_width is not None:
        points = [(max(-half_width, min(half_width, x)), y) for x, y in points]
    if mirrored:
        points += [(-x, y) for x, y in points]
    return _hull([(round(x, 4), round(y, 4)) for x, y in points])


def depth_inside(polygon, x: float, y: float) -> float:
    """Distance from the point to the outline; negative outside."""
    best = math.inf
    for (ax, ay), (bx, by) in zip(polygon, polygon[1:] + polygon[:1]):
        length = math.hypot(bx - ax, by - ay)
        if length > 1e-9:
            best = min(best, ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / length)
    return best


def clip(polygon, window, distance: float = 0.0):
    """The part of ``polygon`` at least ``distance`` inside the convex counter-clockwise ``window``."""
    result = list(polygon)
    for (ax, ay), (bx, by) in zip(window, window[1:] + window[:1]):
        length = math.hypot(bx - ax, by - ay)
        if length < 1e-9:
            continue

        def depth(point):
            return ((bx - ax) * (point[1] - ay) - (by - ay) * (point[0] - ax)) / length - distance

        clipped = []
        for p, q in zip(result, result[1:] + result[:1]):
            dp, dq = depth(p), depth(q)
            if dp >= 0:
                clipped.append(p)
            if (dp < 0) != (dq < 0):
                t = dp / (dp - dq)
                clipped.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
        result = [p for p, q in zip(clipped, clipped[1:] + clipped[:1]) if math.dist(p, q) > 1e-6]
        if len(result) < 3:
            return []
    return result


def area(polygon) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(polygon, polygon[1:] + polygon[:1]))) / 2


def bounds(polygon):
    xs, ys = [p[0] for p in polygon], [p[1] for p in polygon]
    return min(xs), min(ys), max(xs), max(ys)
