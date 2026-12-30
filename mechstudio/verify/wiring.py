"""Measure the routed wires against the finished solids.

The bundle is swept along the route as cylinders and intersected with every
body. Route data is re-checked against the port definitions, so a route that
does not actually start and end at the connectors fails.
"""
from __future__ import annotations

import math

from ..cad import kernel
from ..core.verification import Report, Status
from ..design import ports, wiring

TOUCH = 0.5          # mm^3 of overlap that counts as a collision


def bend_radius(points, window=3.0) -> float:
    """Tightest bend: circle through points about ``window`` mm before and after each point."""
    along = [0.0]
    for a, b in zip(points, points[1:]):
        along.append(along[-1] + math.dist(a, b))

    def at(distance):
        for i in range(1, len(points)):
            if along[i] >= distance and along[i] > along[i - 1]:
                t = (distance - along[i - 1]) / (along[i] - along[i - 1])
                return [points[i - 1][k] + (points[i][k] - points[i - 1][k]) * t for k in range(3)]
        return list(points[-1])

    smallest = math.inf
    distance = window
    while distance <= along[-1] - window:
        p, q, r = at(distance - window), at(distance), at(distance + window)
        a, b, c = math.dist(q, r), math.dist(p, r), math.dist(p, q)
        u = [q[k] - p[k] for k in range(3)]
        v = [r[k] - p[k] for k in range(3)]
        cross = math.sqrt((u[1] * v[2] - u[2] * v[1]) ** 2 + (u[2] * v[0] - u[0] * v[2]) ** 2
                          + (u[0] * v[1] - u[1] * v[0]) ** 2)
        if cross > 1e-9:
            smallest = min(smallest, a * b * c / (2 * cross))
        elif b < a:                       # folds straight back on itself
            smallest = 0.0
        distance += 1.0
    return smallest


def _segments(points, radius):
    for a, b in zip(points, points[1:]):
        length = math.dist(a, b)
        if length > 0.05:
            direction = tuple((b[i] - a[i]) / length for i in range(3))
            yield kernel.cylinder(a, direction, radius, length)


def check_routes(design, report: Report, everything) -> None:
    expected = ports.connections(design)
    wires = {w["name"]: w for w in design.wires}
    instances = {i.key: i for i in design.instances}
    unknown, failed, collisions, tight, confidences = [], [], [], [], set()
    radii, unrated = {}, []
    lengths = {}
    rotating = [kernel.cylinder((kernel.bbox(t.shape)[0][0], 0, t.pose["centre"][2]), (1, 0, 0),
                                (kernel.bbox(t.shape)[1][2] - kernel.bbox(t.shape)[0][2]) / 2,
                                kernel.bbox(t.shape)[1][0] - kernel.bbox(t.shape)[0][0])
                for t in design.instance("tire")]
    for source, port_name, target, choices in expected:
        name = f"{source.key}.{port_name}"
        wire = wires.get(name)
        if wire is None or wire["problem"] == "unknown_port":
            unknown.append(name)
            continue
        if wire["problem"]:
            failed.append(f"{name}: {wire['problem']}")
            continue
        start = ports.place(design, source, port_name)
        end = ports.place(design, instances[wire["to"]], wire["to_port"])
        points = wire["points"]
        if wire["to_port"] not in choices or math.dist(points[0], start.exit) > 0.01 \
                or math.dist(points[-1], end.exit) > 0.01:
            failed.append(f"{name}: 経路が端子につながっていない")
            continue
        confidences.update((start.confidence, end.confidence))
        lengths[name] = wire["length"]
        radius = wire["diameter"] / 2
        for label, port in (("plug", start), ("plug", end)):
            centre, size = port.connector
            box = kernel.box(*(centre[i] - size[i] / 2 + 0.05 for i in range(3)),
                             *(centre[i] + size[i] / 2 - 0.05 for i in range(3)))
            owner = port.instance
            hit = everything.hit(box, TOUCH, lambda n, s, o=owner: n != o and not n.startswith("tire:"))
            if hit:
                collisions.append(f"{name}: コネクタ <- {hit}")
        for piece in _segments(wiring.resample(points, 6.0) if len(points) > 3 else points, radius):
            hit = everything.hit(piece, TOUCH, lambda n, s: not n.startswith(("tire:", "wheel_left", "wheel_right")))
            if hit is None and any(kernel.interference_volume(piece, r) > TOUCH for r in rotating):
                hit = "回転するタイヤ"
            if hit:
                collisions.append(f"{name} <- {hit}")
                break
        lowest = min(p[2] for p in points) - radius
        if lowest < design.params.rules["min_ground_clearance"] - 0.01:
            collisions.append(f"{name}: 地上高 {lowest:.1f}")
        achieved = bend_radius(points)
        radii[name] = None if achieved is math.inf else round(achieved, 1)
        if wire["bend_radius"] is None:
            unrated.append(f"{name} R{achieved:.1f}")
        elif achieved < wire["bend_radius"] * 0.95:
            tight.append(f"{name}: R{achieved:.1f} < R{wire['bend_radius']:g}")

    inputs = [(f"connector position ({c})", c) for c in sorted(confidences)]
    if unknown:
        report.add("cable_ports", "全ての配線の端子位置が分かる", Status.UNKNOWN,
                   "端子が未登録: " + ", ".join(unknown[:6]))
    report.add("cable_route", "全配線が端子から端子まで通る経路がある", not failed, "; ".join(failed[:6]),
               measured=len(lengths), required=len(expected), inputs=inputs)
    report.add("cable_clearance", "配線束とコネクタが部品・回転体に当たらない", not collisions,
               "; ".join(collisions[:6]), measured=lengths, inputs=inputs)
    if unrated and not tight:
        report.add("cable_bend", "曲げ半径が線材の許容値以上", Status.UNKNOWN,
                   "線材の最小曲げ半径が未登録。経路の最小半径を確認してください: " + ", ".join(unrated[:9]),
                   measured=radii)
    else:
        report.add("cable_bend", "曲げ半径が指定値以上", not tight, "; ".join(tight[:6]), measured=radii,
                   inputs=inputs)
    report.add("cable_fixation", "配線の固定と、走行中のたわみ", Status.UNKNOWN,
               "固定具の位置は未設計。束は経路の形を保てる前提")
