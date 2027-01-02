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
SLACK_ZONE = 40.0    # mm of a moving part's lead that moves along with it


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


PLAY_TEST = 0.8          # mm a wire is pushed to see that its post stops it
MAX_FREE = 80.0          # mm of bundle that may hang between supports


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
        # A lead on a part that itself moves travels with it: near that plug the positions the
        # moving mechanism sweeps are no obstacle. The mechanism reports the slack as unverified.
        moving = "frame" in source.pose and source.role != "battery"   # a pack on its edge does not move
        for label, port in (("plug", start), ("plug", end)):
            centre, size = port.connector
            box = kernel.box(*(centre[i] - size[i] / 2 + 0.05 for i in range(3)),
                             *(centre[i] + size[i] / 2 - 0.05 for i in range(3)))
            owner = port.instance
            swept = ("tire:", "motion:") if moving and owner == source.key else ("tire:",)
            hit = everything.hit(box, TOUCH, lambda n, s, o=owner: n != o and not n.startswith(swept))
            if hit:
                collisions.append(f"{name}: コネクタ <- {hit}")
        travelled = 0.0
        for piece in _segments(wiring.resample(points, 6.0) if len(points) > 3 else points, radius):
            lo, hi = kernel.bbox(piece)
            travelled += max(hi[i] - lo[i] for i in range(3))
            skipped = ("tire:", "wheel_left", "wheel_right")
            if moving and travelled <= SLACK_ZONE:
                skipped += ("motion:",)
            hit = everything.hit(piece, TOUCH, lambda n, s, k=skipped: not n.startswith(k))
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
    _check_clips(design, report)


def _check_clips(design, report: Report) -> None:
    """Each post must really trap its wire; report how far every wire runs unsupported."""
    wires = {w["name"]: w for w in design.wires if w["points"]}
    plates = {n: s for n, s in design.printed.items() if n.startswith("base_") or n == "controller_deck"}
    bad, held = [], {name: [] for name in wires}
    for clip in design.clips:
        wire = wires.get(clip["wire"])
        travelled, at = 0.0, None
        if wire:
            for p, q in zip(wire["points"], wire["points"][1:]):
                travelled += math.dist(p, q)
                if math.dist(q, clip["at"]) < 0.01:
                    at = travelled
                    break
        label = f"{clip['wire']} ({clip['at'][0]:.0f}, {clip['at'][1]:.0f})"
        if at is None:
            bad.append(label + ": 配線が通っていない")
            continue
        # move a short piece of the bundle sideways and down: the post has to stop it
        x, y, z = clip["at"]
        ux, uy = clip["along"]
        piece = kernel.cylinder((x - ux, y - uy, z), (ux, uy, 0), clip["diameter"] / 2, 2.0)
        shift = PLAY_TEST
        stops = [kernel.translate(piece, offset) for offset in
                 ((-uy * shift, ux * shift, 0), (uy * shift, -ux * shift, 0), (0, 0, -shift))]
        plate = plates.get(clip["plate"])
        if plate is None or any(kernel.interference_volume(s, plate) <= 0.05 for s in stops):
            bad.append(label + ": 支柱が配線を保持していない")
        else:
            held[clip["wire"]].append(at)
    spans = {}
    for name, positions in held.items():
        marks = [0.0, *sorted(positions), wires[name]["length"]]
        spans[name] = {"posts": len(positions), "longest_free_mm": round(max(b - a for a, b in zip(marks, marks[1:])), 1)}
    if bad:
        report.add("cable_fixation", "支柱が配線を保持する", False, "; ".join(bad[:6]), measured=spans)
        return
    loose = [f"{n}({s['longest_free_mm']:.0f})" for n, s in spans.items() if s["longest_free_mm"] > MAX_FREE]
    report.add("cable_fixation", f"配線を{MAX_FREE:.0f} mm以内の間隔で固定し、走行中も保持する", Status.UNKNOWN,
               f"支柱 {len(design.clips)}本。"
               + (f"支持の間隔が{MAX_FREE:.0f} mmを超える配線: {', '.join(loose[:6])}。" if loose else "全配線が間隔内。")
               + "保持力と擦れは実機で確認", measured=spans)
