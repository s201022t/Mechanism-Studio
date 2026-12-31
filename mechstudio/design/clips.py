"""Snap-in posts that hold routed wires, grown from the base plate or the upper deck.

A post is added only where the finished robot has room for it: under a roughly
level run of wire, clear of every part, other wire, screwdriver and the path by
which parts are lowered into place. Where the wire runs beside a plate rather
than over it, a flat tab reaches out from the plate edge and carries the post.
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
TAB_T = 3.0             # thickness of a tab reaching out from a plate
TAB_REACH = (6.0, 10.0, 14.0, 18.0, 22.0)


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
    top = design.facts["plate_top"]
    everything, _ = bodies_of(design)
    for name, shape in design.motion:
        everything.add(name, shape, 99)
    # parts above the plate are lowered in and parts below are pushed up: keep their paths clear
    bottom = design.facts["plate_bottom"]
    paths = {i.key: i.removal for i in design.instances}
    paths.update({n: info.get("removal", ()) for n, info in design.part_info.items()})
    # the surfaces a post can stand on: (way it faces, height, plates that have it)
    surfaces = [(1, top, plates)]
    deck = design.printed.get("controller_deck")
    if deck is not None:
        surfaces.append((1, getattr(design, "facts_deck")[1], {"controller_deck": deck}))
    surfaces.append((-1, bottom, plates))
    taken = []                       # per surface: footprints of everything standing on or passing that side
    for way, face, owners in surfaces:
        rects = []
        for name, _, _, lo, hi in everything.items:
            if name in owners or name.startswith("base_"):
                continue
            x0, y0, x1, y1 = lo[0], lo[1], hi[0], hi[1]
            z0, z1 = lo[2], hi[2]
            for dx, dy, dz in paths.get(name, ()):
                x0, y0, x1, y1 = min(x0, lo[0] + dx), min(y0, lo[1] + dy), max(x1, hi[0] + dx), max(y1, hi[1] + dy)
                z0, z1 = min(z0, lo[2] + dz), max(z1, hi[2] + dz)
            if (hi[2] > face + 0.5 and lo[2] < face + MAX_HEIGHT) if way > 0 else lo[2] < face - 0.5:
                rects.append((x0, y0, x1, y1, z0, z1))     # the space the part sweeps through
        taken.append(rects)
    screws = {way: [(f.seat[0], f.seat[1]) for f in design.fasteners if f.direction[2] * way < -0.5]
              for way in (1, -1)}
    wires = [(w["name"], w) for w in design.wires if w["points"]]
    chords = {n: wiring.resample(w["points"], 6.0) if len(w["points"]) > 3 else w["points"] for n, w in wires}
    added: dict[str, list] = {n: [] for n in (*plates, "controller_deck")}
    strict = design.request.get("symmetry") == "strict"      # then every post needs its twin
    boxes_of = {n: kernel.bbox(s) for n, s in design.printed.items() if n in added}

    def anchored(x0, y0, x1, y1, way, face, owners):
        """The plate that is solid under the whole rectangle, or None."""
        za, zb = sorted((face - way * 0.6, face - way * 0.05))
        # cheap refusal first: a foot with a point outside the plate cannot lie wholly inside it
        probes = [(x, y, (za + zb) / 2) for x in (x0 + 0.15, (x0 + x1) / 2, x1 - 0.15)
                  for y in (y0 + 0.15, (y0 + y1) / 2, y1 - 0.15)]
        foot = kernel.box(x0, y0, za, x1, y1, zb)
        for name, shape in owners.items():
            a, b = boxes_of[name]
            if a[0] <= x0 and x1 <= b[0] and a[1] <= y0 and y1 <= b[1] \
                    and all(kernel.inside(shape, p) for p in probes) \
                    and kernel.interference_volume(foot, shape) >= kernel.volume(foot) - 0.01:
                return name
        return None

    def fits(post, way, rects, owner, upright):
        lo, hi = kernel.bbox(post)
        a0, a1 = kernel.bbox(upright)          # a tab lies within the plate: only the post can be in a part's way
        if any(a0[0] < a[2] + 0.5 and a[0] - 0.5 < a1[0] and a0[1] < a[3] + 0.5 and a[1] - 0.5 < a1[1]
               and a0[2] < a[5] - 0.05 and a[4] + 0.05 < a1[2] for a in rects):
            return False
        if lo[2] < design.params.rules["min_ground_clearance"]:
            return False
        if everything.hit(post, 0.01, lambda n, s: n != owner):     # the other half of a split plate included
            return False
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
                    return False
        return True

    def room(point, along, diameter):
        half = diameter / 2 + PLAY + WALL
        for (way, face, owners), rects in zip(surfaces, taken):
            height = way * (point[2] - face) - diameter / 2
            if not (1.0 if way > 0 else 0.3) <= height <= MAX_HEIGHT:
                continue
            if any(math.hypot(point[0] - x, point[1] - y) < TOOL_KEEP for x, y in screws[way]):
                continue
            post = clip_solid(point, along, diameter, face)
            lo, hi = kernel.bbox(post)
            owner = anchored(lo[0] - 0.3, lo[1] - 0.3, hi[0] + 0.3, hi[1] + 0.3, way, face, owners)
            if owner:
                if fits(post, way, rects, owner, post):
                    return owner, post
                continue
            # beside the plate: a flat tab from the nearest solid part of its edge
            for reach in TAB_REACH:
                for ux, uy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    ax, ay = point[0] + ux * reach, point[1] + uy * reach
                    owner = anchored(ax - half, ay - half, ax + half, ay + half, way, face, owners)
                    if not owner:
                        continue
                    za, zb = sorted((face, face - way * TAB_T))
                    tab = kernel.box(min(point[0], ax) - half, min(point[1], ay) - half, za,
                                     max(point[0], ax) + half, max(point[1], ay) + half, zb)
                    solid = kernel.fuse([tab, post])
                    if len(kernel.solids(solid)) == 1 and fits(solid, way, rects, owner, post):
                        return owner, solid
        return None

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
            found = room(point, along, diameter)
            if not found:
                continue
            twin = None
            if strict:
                if abs(point[0]) < 8.0:      # a post on the centre line cannot be paired with a twin
                    continue
                other = (-point[0], point[1], point[2])
                twin = room(other, (-along[0], along[1]), diameter)          # must miss every wire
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
