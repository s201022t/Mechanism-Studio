"""Find a physical route with room for every wire bundle.

Only space is considered (no electrics). The search runs on a coarse grid; the
verifier later sweeps the bundle along the result and measures it exactly.
"""
from __future__ import annotations

import heapq
import math

from ..cad import kernel
from . import ports

STEP = 2.5                 # grid pitch
MARGIN = 0.6               # free space kept around a bundle
TURN_COST = 0.6            # extra cost per change of direction, in grid steps
MOVES = [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1) if dx or dy or dz]


class Grid:
    def __init__(self, lo, hi):
        self.lo = lo
        self.n = tuple(int(math.ceil((hi[i] - lo[i]) / STEP)) + 1 for i in range(3))
        self.surface: set[tuple] = set()

    def cell(self, point) -> tuple:
        return tuple(int(round((point[i] - self.lo[i]) / STEP)) for i in range(3))

    def point(self, cell) -> tuple:
        return tuple(self.lo[i] + cell[i] * STEP for i in range(3))

    def add_surface(self, shape) -> None:
        mesh = kernel.mesh(shape, 0.3)
        p, index = mesh["positions"], mesh["indices"]
        add = self.surface.add
        inv = 1.0 / STEP
        ox, oy, oz = self.lo
        for t in range(0, len(index), 3):
            a, b, c = (index[t] * 3, index[t + 1] * 3, index[t + 2] * 3)
            ax, ay, az = p[a], p[a + 1], p[a + 2]
            ux, uy, uz = p[b] - ax, p[b + 1] - ay, p[b + 2] - az
            vx, vy, vz = p[c] - ax, p[c + 1] - ay, p[c + 2] - az
            longest = max(ux * ux + uy * uy + uz * uz, vx * vx + vy * vy + vz * vz,
                          (ux - vx) ** 2 + (uy - vy) ** 2 + (uz - vz) ** 2)
            n = max(1, int(math.sqrt(longest) * inv * 1.5) + 1)
            for i in range(n + 1):
                for j in range(n + 1 - i):
                    s, r = i / n, j / n
                    add((int((ax + s * ux + r * vx - ox) * inv + 0.5),
                         int((ay + s * uy + r * vy - oy) * inv + 0.5),
                         int((az + s * uz + r * vz - oz) * inv + 0.5)))

    def blocked(self, radius: float) -> set:
        reach = int(radius / STEP) + 1
        offsets = [(dx, dy, dz) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                   for dz in range(-reach, reach + 1)
                   if math.sqrt(dx * dx + dy * dy + dz * dz) * STEP < radius + STEP * 0.3]
        return {(x + dx, y + dy, z + dz) for x, y, z in self.surface for dx, dy, dz in offsets}


def _search(grid: Grid, blocked: set, start: tuple, goal: tuple, floor: int, limit=120000) -> list | None:
    """A* over the grid. Cells are flat integers whose order is that of their (x, y, z),
    so that equal costs are settled the same way as with tuples."""
    nx, ny, nz = grid.n
    if not all(0 <= start[i] < grid.n[i] and 0 <= goal[i] < grid.n[i] for i in range(3)):
        return None
    height, deep = nz + 2, (ny + 2) * (nz + 2)      # one closed cell of padding on every side
    size = (nx + 2) * deep
    index = lambda c: (c[0] + 1) * deep + (c[1] + 1) * height + c[2] + 1
    lowest = min(max(floor, 0), nz)
    column = bytes(1 if z == 0 or z == nz + 1 or z - 1 < lowest else 0 for z in range(height))
    wall = bytearray(b"\x01" * size)
    for x in range(1, nx + 1):
        for y in range(1, ny + 1):
            at = x * deep + y * height
            wall[at:at + height] = column
    for x, y, z in blocked:
        if 0 <= x < nx and 0 <= y < ny and 0 <= z < nz:
            wall[(x + 1) * deep + (y + 1) * height + z + 1] = 1
    moves = [(m, dx * deep + dy * height + dz, dx, dy, dz, math.sqrt(abs(dx) + abs(dy) + abs(dz)))
             for m, (dx, dy, dz) in enumerate(MOVES)]
    first, last = index(start), index(goal)
    best = [1e18] * size
    parent = [-1] * size
    best[first] = 0.0
    apart, push, pop = math.dist, heapq.heappush, heapq.heappop
    queue = [(math.dist(start, goal), 0.0, first, -1, start[0], start[1], start[2])]
    seen = 0
    while queue:
        _, cost, cell, heading, x, y, z = pop(queue)
        if cell == last:
            path = []
            while cell != -1:
                i, rest = divmod(cell, deep)
                j, k = divmod(rest, height)
                path.append((i - 1, j - 1, k - 1))
                cell = parent[cell]
            return path[::-1]
        if cost > best[cell]:
            continue
        seen += 1
        if seen > limit:
            return None
        for m, offset, dx, dy, dz, step in moves:
            nxt = cell + offset
            if wall[nxt] and nxt != last:
                continue
            total = cost + step + (0.0 if heading < 0 or m == heading else TURN_COST)
            if total < best[nxt]:
                best[nxt] = total
                parent[nxt] = cell
                ax, ay, az = x + dx, y + dy, z + dz
                push(queue, (total + apart((ax, ay, az), goal) * 1.6,
                             total, nxt, m, ax, ay, az))
    return None


def _visible(grid: Grid, blocked: set, a, b, floor: int) -> bool:
    length = math.dist(a, b)
    for k in range(1, int(length / (STEP / 2)) + 1):
        t = k * STEP / 2 / length
        if t >= 1:
            break
        cell = grid.cell(tuple(a[i] + (b[i] - a[i]) * t for i in range(3)))
        if cell in blocked or cell[2] < floor:
            return False
    return True


def _straighten(grid, blocked, points, floor) -> list:
    result = [points[0]]
    index = 0
    while index < len(points) - 1:
        ahead = len(points) - 1
        while ahead > index + 1 and not _visible(grid, blocked, points[index], points[ahead], floor):
            ahead -= 1
        result.append(points[ahead])
        index = ahead
    return result


def resample(points: list, spacing: float) -> list:
    """Points at (nearly) even spacing along a polyline, keeping both ends."""
    lengths = [math.dist(p, q) for p, q in zip(points, points[1:])]
    total = sum(lengths)
    count = max(2, int(round(total / spacing)))
    result, index, walked = [tuple(points[0])], 0, 0.0
    for k in range(1, count):
        target = total * k / count
        while walked + lengths[index] < target:
            walked += lengths[index]
            index += 1
        t = (target - walked) / lengths[index] if lengths[index] else 0.0
        p, q = points[index], points[index + 1]
        result.append(tuple(p[i] + (q[i] - p[i]) * t for i in range(3)))
    result.append(tuple(points[-1]))
    return result


def _radius(p, q, r) -> float:
    """Radius of the circle through three points (inf when they are in line)."""
    a, b, c = math.dist(q, r), math.dist(p, r), math.dist(p, q)
    u = [q[k] - p[k] for k in range(3)]
    v = [r[k] - p[k] for k in range(3)]
    cross = math.sqrt((u[1] * v[2] - u[2] * v[1]) ** 2 + (u[2] * v[0] - u[0] * v[2]) ** 2
                      + (u[0] * v[1] - u[1] * v[0]) ** 2)
    if cross < 1e-9:
        return math.inf if b >= a else 0.0
    return a * b * c / (2 * cross)


def smooth(grid: Grid, blocked: set, points: list, floor: int, fixed: int, radius: float,
           rounds=1500) -> list:
    """Open up every bend tighter than ``radius`` without entering blocked space.

    A wire is not a stretched band: where it bends too sharply the neighbouring
    points are relaxed (the wire gets longer or shorter as needed) until the
    circle through them is large enough. ``fixed`` points at each end stay put.
    """
    line = [list(p) for p in points]
    for turn in range(rounds):
        n = len(line)
        tight = set()
        for i in range(1, n - 1):
            reach = min(2, i, n - 1 - i)
            if _radius(line[i - reach], line[i], line[i + reach]) < radius * 1.05:
                tight.update(range(i - 4, i + 5))
        if not tight:
            break
        for i in range(fixed, n - fixed):
            if i not in tight:
                continue
            a, b, c, d = line[i - 2], line[i - 1], line[i + 1], line[i + 2]
            old = line[i]
            new = [old[k] + 0.8 * ((-a[k] + 4 * b[k] + 4 * c[k] - d[k]) / 6 - old[k]) for k in range(3)]
            cell = grid.cell(new)
            if cell != grid.cell(old) and (cell in blocked or cell[2] < floor):
                continue
            line[i] = new
        if turn % 20 == 19:
            middle = resample(line[fixed - 1:n - fixed + 1], 3.0)
            line = line[:fixed - 1] + [list(p) for p in middle] + line[n - fixed + 1:]
    return [tuple(round(v, 3) for v in p) for p in line]


def _rotating_envelopes(design) -> list:
    result = []
    for inst in design.instance("tire"):
        lo, hi = kernel.bbox(inst.shape)
        centre = inst.pose["centre"]
        radius = (hi[2] - lo[2]) / 2 + design.params.rules["tire_clearance"]
        result.append(kernel.cylinder((lo[0] - 1.5, 0, centre[2]), (1, 0, 0), radius, hi[0] - lo[0] + 3))
    return result


def obstacles(design) -> list:
    shapes = [s for n, s in design.printed.items() if not (n.startswith("wheel_") and not n.startswith("wheel_cover"))]
    shapes += [i.shape for i in design.instances if i.role != "tire"]
    for inst in design.instances:      # a pack on its edge: its top edge is what a lead cuts; keep further off it
        if inst.role == "battery" and "frame" in inst.pose:
            (x0, y0, _), (x1, y1, z1) = kernel.bbox(inst.shape)
            shapes.append(kernel.box(x0 - 1.5, y0, z1 - 4.0, x1 + 1.5, y1, z1 + 2.5))
    shapes += [s.shape(design.params.rules) for s in design.fasteners]
    shapes += [s for s, _ in design.purchased.values()]
    return shapes + [s for _, s in design.motion] + _rotating_envelopes(design)


def _clips(line, radius, solids) -> bool:
    """Whether the swept wire really overlaps printed material (the grid is only 'nearly' right)."""
    line = resample(line, 6.0) if len(line) > 3 else line
    for p, q in zip(line, line[1:]):
        length = math.dist(p, q)
        if length < 0.05:
            continue
        lo = [min(p[i], q[i]) - radius for i in range(3)]
        hi = [max(p[i], q[i]) + radius for i in range(3)]
        near = [s for s, (a, b) in solids if all(hi[i] > a[i] and b[i] > lo[i] for i in range(3))]
        if not near:
            continue
        piece = kernel.cylinder(p, tuple(q[i] - p[i] for i in range(3)), radius, length)
        if any(kernel.interference_volume(piece, s) > 0.01 for s in near):
            return True
    return False


def _attempt(grid, start, end, diameter, radius, cache, routed_cells, floor_z, wire, extra=0.0) -> list | None:
    clearance = diameter / 2 + MARGIN + extra
    if clearance not in cache:
        cache[clearance] = grid.blocked(clearance)
    blocked = cache[clearance] | {c for cells, _ in routed_cells for c in cells}
    floor = int(math.ceil((floor_z + diameter / 2 - grid.lo[2]) / STEP))

    def lead(port):
        # leave the plug straight before the first bend; shorten if something is in the way
        for length in (3.0 + radius * 1.2, 3.0 + radius * 0.7, 3.0 + diameter, 3.0):
            tip = tuple(port.exit[i] + port.direction[i] * length for i in range(3))
            if grid.cell(tip) not in blocked:
                return tip
        return None

    a, b = lead(start), lead(end)
    if a is None or b is None:
        wire["problem"] = "no_connector_space"
        return None
    # the wire must reach each lead from ahead or from the side, never by doubling back
    for port, tip in ((start, a), (end, b)):
        length = math.dist(port.exit, tip)
        reach = int(max(length, diameter * 1.5) / STEP) + 1
        home = grid.cell(tip)
        behind = set()
        for dx in range(-reach, reach + 1):
            for dy in range(-reach, reach + 1):
                for dz in range(-reach, reach + 1):
                    cell = (home[0] + dx, home[1] + dy, home[2] + dz)
                    offset = [grid.point(cell)[i] - port.exit[i] for i in range(3)]
                    t = sum(offset[i] * port.direction[i] for i in range(3))
                    off_axis = math.sqrt(max(0.0, sum(c * c for c in offset) - t * t))
                    if t < length - STEP * 0.6 and off_axis < diameter * 1.5:
                        behind.add(cell)
        blocked = blocked | behind
    path = _search(grid, blocked, grid.cell(a), grid.cell(b), floor)
    if path is None:
        wire["problem"] = "no_path"
        return None
    middle = [a] + [grid.point(c) for c in path[1:-1]] + [b]
    middle = _straighten(grid, blocked, middle, floor)
    # three points along each plug direction hold the wire straight as it leaves
    def along(port, distance):
        return tuple(port.exit[i] + port.direction[i] * distance for i in range(3))

    head = [start.exit, along(start, 1.5), along(start, 3.0)]
    tail = [along(end, 3.0), along(end, 1.5), end.exit]
    body = resample([head[-1]] + middle + [tail[0]], 3.0)
    line = smooth(grid, blocked, head[:-1] + body + tail[1:], floor, fixed=3, radius=radius)
    # the grid is coarse: never let the bundle hang below the ground clearance because of rounding
    lowest = floor_z + diameter / 2
    return line[:3] + [(x, y, max(z, lowest)) for x, y, z in line[3:-3]] + line[-3:]


TIGHT = MARGIN + 0.8       # planning clearance given up on a second try, so that only cells on a surface block
WIDER = 8 * STEP           # extra room around the robot when a wire finds no way inside the usual box


def route(design) -> None:
    """Fill design.wires. A wire that cannot be routed is recorded with a reason."""
    _route(design, 0.0)
    if any(w["problem"] == "no_path" for w in design.wires):
        # a connector at the very end of a short robot is approached from beyond that end
        _route(design, WIDER)


def _route(design, wider: float) -> None:
    links = ports.connections(design)
    design.wires = []
    shapes = obstacles(design)
    boxes = [kernel.bbox(s) for s in shapes]
    lo = [min(b[0][i] for b in boxes) - 10 - wider for i in range(3)]
    hi = [max(b[1][i] for b in boxes) + 10 + wider for i in range(3)]
    lo[2] = max(lo[2], 0.0)
    hi[2] += 16                # plugs on top of the highest board need room above it
    grid = Grid(lo, hi)
    for shape in shapes:
        grid.add_surface(shape)
    floor_z = design.params.rules["min_ground_clearance"]
    used: set[str] = set()
    cache: dict[float, set] = {}
    routed_cells: list = []
    printed = [(s, kernel.bbox(s)) for n, s in design.printed.items() if n.startswith(("base_", "controller_deck"))]
    # a pack stood on its edge leaves the motor leads a millimetre: plan again if one brushes it
    printed += [(i.shape, kernel.bbox(i.shape)) for i in design.instances
                if i.role == "battery" and "frame" in i.pose]

    def position(instance):
        a, b = kernel.bbox(instance.shape)
        return [(a[i] + b[i]) / 2 for i in range(3)]

    for source, port_name, target, choices in links:
        wire = {"name": f"{source.key}.{port_name}", "from": source.key, "to": target.key,
                "points": [], "problem": ""}
        design.wires.append(wire)
        start = ports.place(design, source, port_name)
        options = [ports.place(design, target, c) for c in choices]
        options = [o for o in options if o is not None]
        if start is None or not options:
            wire["problem"] = "unknown_port"
            continue
        free = [o for o in options if o.key not in used] or options
        for end in sorted(free, key=lambda o: math.dist(o.exit, position(source))):
            diameter = max(start.diameter, end.diameter)
            known = [r for r in (start.bend_radius, end.bend_radius) if r is not None]
            required = max(known) if len(known) == 2 else None
            radius = max(known + [design.params.rules["wire_bend_target"]])     # what the route aims for
            wire.update(to_port=end.name, diameter=diameter, bend_radius=required, problem="",
                        confidence=[start.confidence, end.confidence])
            line = _attempt(grid, start, end, diameter, radius, cache, routed_cells, floor_z, wire)
            for extra in (0.8, 1.6):                              # plan again with more room
                if not line or not _clips(line, diameter / 2, printed):
                    break
                line = _attempt(grid, start, end, diameter, radius, cache, routed_cells, floor_z, wire, extra) or line
            if line:
                # a failed second try leaves the first line, so its complaint goes too; whether
                # that line really touches anything is the verifier's sweep of the exact wire
                wire["problem"] = ""
                break
        if not line and design.facts.get("architecture") == "stack":
            # the grid is coarser than the gap: plan once more to the bare bundle. The verifier sweeps
            # the exact wire, so a route that touches anything is still refused there.
            wire["problem"] = ""
            line = _attempt(grid, start, end, diameter, radius, cache, routed_cells, floor_z, wire, -TIGHT)
            if line:
                wire["problem"] = ""
        if not line:
            continue
        used.add(end.key)
        wire["points"] = line
        wire["length"] = round(sum(math.dist(p, q) for p, q in zip(line, line[1:])), 1)
        cells = set()
        for p, q in zip(line, line[1:]):
            n = int(math.dist(p, q) / STEP) + 1
            for k in range(n + 1):
                cells.add(grid.cell(tuple(p[i] + (q[i] - p[i]) * k / n for i in range(3))))
        ends = (grid.cell(start.exit), grid.cell(end.exit))
        routed_cells.append(({c for c in cells if all(math.dist(c, e) > 3 for e in ends)}, diameter))
