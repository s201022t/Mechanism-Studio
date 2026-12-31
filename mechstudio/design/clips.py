"""Snap-in posts that hold routed wires, grown from the top or the underside of the base plate.

A post is added only where the finished robot has room for it: on solid plate,
under a roughly level run of wire, clear of every part, other wire, screwdriver
and the path by which parts are lowered into place.
"""
from __future__ import annotations

import math

from ..cad import kernel
from ..verify.assembly import bodies_of
from . import wiring

SPACING = 35.0          # wanted distance between supports along a wire
ALONG = 4.0             # post size along the wire
WALL = 1.2
PLAY = 0.2
MOUTH = 0.75            # opening at the top as a fraction of the bundle: the wire snaps in
MAX_HEIGHT = 45.0       # taller posts are too flimsy to print
TOOL_KEEP = 6.0


def clip_solid(at, along, diameter: float, base_z: float):
    """The post for a wire centred at ``at`` running along the unit vector ``along`` (level).

    ``base_z`` is the plate face it grows from; below the wire for the top face,
    above it for the underside, with the mouth always facing away from the plate.
    """
    x, y, z = at
    if base_z > z:                      # mirror of the upright post
        upright = clip_solid((x, y, -z), along, diameter, -base_z)
        return kernel.mirror_z(upright)
    half = diameter / 2 + PLAY + WALL
    angle = math.degrees(math.atan2(along[1], along[0]))
    top = z + diameter / 2
    post = kernel.box(x - ALONG / 2, y - half, base_z - 0.01, x + ALONG / 2, y + half, top)
    channel = kernel.cylinder((x - ALONG, y, z), (1, 0, 0), diameter / 2 + PLAY, 2 * ALONG)
    mouth = kernel.box(x - ALONG, y - diameter * MOUTH / 2, z, x + ALONG, y + diameter * MOUTH / 2, top + 1)
    return kernel.rotate(kernel.cut(post, [channel, mouth]), (x, y, 0), (0, 0, 1), angle)


def place(design) -> None:
    design.clips = []
    plates = {n: s for n, s in design.printed.items() if n.startswith("base_")}
    boxes = {n: kernel.bbox(s) for n, s in plates.items()}
    top = design.facts["plate_top"]
    everything, _ = bodies_of(design)
    for name, shape in design.motion:
        everything.add(name, shape, 99)
    # parts above the plate are lowered in and parts below are pushed up: keep their paths clear
    bottom = design.facts["plate_bottom"]
    paths = {i.key: i.removal for i in design.instances}
    paths.update({n: info.get("removal", ()) for n, info in design.part_info.items()})
    taken = {1: [], -1: []}
    for name, _, _, lo, hi in everything.items:
        if name.startswith("base_"):
            continue
        x0, y0, x1, y1 = lo[0], lo[1], hi[0], hi[1]
        for dx, dy, _ in paths.get(name, ()):
            x0, y0, x1, y1 = min(x0, lo[0] + dx), min(y0, lo[1] + dy), max(x1, hi[0] + dx), max(y1, hi[1] + dy)
        if hi[2] > top + 0.5:
            taken[1].append((x0, y0, x1, y1))
        if lo[2] < bottom - 0.5:
            taken[-1].append((x0, y0, x1, y1))
    screws = {way: [(f.seat[0], f.seat[1]) for f in design.fasteners if f.direction[2] * way < -0.5]
              for way in (1, -1)}
    wires = [(w["name"], w) for w in design.wires if w["points"]]
    chords = {n: wiring.resample(w["points"], 6.0) if len(w["points"]) > 3 else w["points"] for n, w in wires}
    added: dict[str, list] = {n: [] for n in plates}
    strict = design.request.get("symmetry") == "strict"      # then every post needs its twin

    def room(point, along, diameter, wire_name):
        way = 1 if point[2] > top else -1
        face = top if way > 0 else bottom
        height = way * (point[2] - face) - diameter / 2
        if not (1.0 if way > 0 else 0.3) <= height <= MAX_HEIGHT:
            return None
        post = clip_solid(point, along, diameter, face)
        lo, hi = kernel.bbox(post)
        if any(lo[0] < a[2] + 0.5 and a[0] - 0.5 < hi[0] and lo[1] < a[3] + 0.5 and a[1] - 0.5 < hi[1] for a in taken[way]):
            return None
        if any(math.hypot(point[0] - x, point[1] - y) < TOOL_KEEP for x, y in screws[way]):
            return None
        owner = None
        if lo[2] < design.params.rules["min_ground_clearance"]:
            return None
        za, zb = sorted((face - way * 0.6, face - way * 0.05))
        foot = kernel.box(lo[0] - 0.3, lo[1] - 0.3, za, hi[0] + 0.3, hi[1] + 0.3, zb)
        for name, shape in plates.items():
            a, b = boxes[name]
            if a[0] <= lo[0] and hi[0] <= b[0] and a[1] <= lo[1] and hi[1] <= b[1] \
                    and kernel.interference_volume(foot, shape) >= kernel.volume(foot) - 0.01:
                owner = name
                break
        if owner is None:
            return None
        if everything.hit(post, 0.01, lambda n, s: not n.startswith("base_")):
            return None
        for other, wire in wires:
            radius = wire["diameter"] / 2
            # the chords the verifier sweeps; a post on a bend would cut into its own wire too
            line = chords[other]
            for p, q in zip(line, line[1:]):
                if any(max(p[i], q[i]) + radius < lo[i] or min(p[i], q[i]) - radius > hi[i] for i in range(3)):
                    continue
                length = math.dist(p, q)
                if length > 0.05 and kernel.interference_volume(
                        kernel.cylinder(p, tuple(q[i] - p[i] for i in range(3)), radius, length), post) > 0.01:
                    return None
        return owner, post

    for name, wire in wires:
        points, diameter = wire["points"], wire["diameter"]
        travelled, last = 0.0, 0.0
        for index in range(1, len(points) - 1):
            step = math.dist(points[index - 1], points[index])
            travelled += step
            if travelled - last < SPACING or wire["length"] - travelled < 12.0:
                continue
            p, q = points[index - 1], points[index + 1]
            flat = math.hypot(q[0] - p[0], q[1] - p[1])
            if flat < 1.0 or abs(q[2] - p[2]) > 0.35 * flat:        # only level runs
                continue
            along = ((q[0] - p[0]) / flat, (q[1] - p[1]) / flat)
            point = points[index]
            # a bend this sharp would not lie in a straight channel
            u = (point[0] - p[0], point[1] - p[1])
            v = (q[0] - point[0], q[1] - point[1])
            norm = math.hypot(*u) * math.hypot(*v)
            if norm < 1e-6 or (u[0] * v[0] + u[1] * v[1]) / norm < 0.94:
                continue
            found = room(point, along, diameter, name)
            if not found:
                continue
            twin = None
            if strict:
                if abs(point[0]) < 8.0:      # a post on the centre line cannot be paired with a twin
                    continue
                other = (-point[0], point[1], point[2])
                twin = room(other, (-along[0], along[1]), diameter, "")      # must miss every wire
                if not twin:
                    continue
            for owner, post in (found, twin) if twin else (found,):
                added[owner].append(post)
                everything.add(f"clip:{owner}:{len(added[owner])}", post, 0)
            design.clips.append({"wire": name, "at": list(point), "along": list(along), "diameter": diameter,
                                 "plate": found[0]})
            last = travelled
    for name, posts in added.items():
        if posts:
            design.printed[name] = kernel.fuse([design.printed[name], *posts])
