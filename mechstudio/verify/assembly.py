"""Checks that a design can be held together and put together.

Everything is measured on solids: retention by trying to move each part, screws
by the holes they sit in, wheel keying by turning the wheel, and assembly order
by sweeping each part out along its removal path past what is already fitted.
"""
from __future__ import annotations

import math

from ..cad import features, kernel
from ..core.verification import Report, Status

NUDGE = 0.8            # mm a part is pushed when testing retention
CAUGHT = 0.3           # mm^3 of overlap that counts as being stopped
CLASH = 0.5            # mm^3 along an assembly path
DIRECTIONS = {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0),
              "+z": (0, 0, 1), "-z": (0, 0, -1)}


class Bodies:
    """Shapes with cached bounding boxes, so that far-apart pairs cost nothing."""

    def __init__(self):
        self.items: list[tuple] = []          # (name, shape, stage, lo, hi)

    def add(self, name, shape, stage):
        lo, hi = kernel.bbox(shape)
        self.items.append((name, shape, stage, lo, hi))

    def near(self, lo, hi, keep):
        for name, other, stage, a, b in self.items:
            if keep(name, stage) and all(hi[i] > a[i] and b[i] > lo[i] for i in range(3)):
                yield name, other

    def hit(self, shape, threshold, keep=lambda name, stage: True, box=None) -> str | None:
        lo, hi = box or kernel.bbox(shape)
        for name, other in self.near(lo, hi, keep):
            if kernel.interference_volume(shape, other) > threshold:
                return name
        return None

    def stops(self, shape, keep) -> tuple[float, list | None]:
        """Total overlap with everything kept, and the x/y extent of that overlap."""
        total, extent = 0.0, None
        lo, hi = kernel.bbox(shape)
        for _, other in self.near(lo, hi, keep):
            for solid in kernel.solids(kernel.common(shape, other)):
                volume = kernel.volume(solid)
                if volume <= 0.05:
                    continue
                total += volume
                c, d = kernel.bbox(solid)
                box = [c[0], c[1], d[0], d[1]]
                extent = box if extent is None else [min(extent[0], box[0]), min(extent[1], box[1]),
                                                     max(extent[2], box[2]), max(extent[3], box[3])]
        return total, extent

    def nearest(self, shape, keep, limit=math.inf) -> float:
        """Smallest distance to the kept shapes; boxes that are already farther are skipped."""
        lo, hi = kernel.bbox(shape)
        ordered = []
        for name, other, stage, a, b in self.items:
            if keep(name, stage):
                gap = math.sqrt(sum(max(a[i] - hi[i], lo[i] - b[i], 0.0) ** 2 for i in range(3)))
                ordered.append((gap, name, other))
        best = limit
        for gap, _, other in sorted(ordered, key=lambda item: item[0]):
            if gap >= best:
                break
            best = min(best, kernel.min_distance(shape, other))
        return best


def bodies_of(design) -> tuple[Bodies, dict]:
    rules = design.params.rules
    everything = Bodies()
    for name, shape in design.printed.items():
        everything.add(name, shape, design.part_info.get(name, {"stage": 0})["stage"])
    for inst in design.instances:
        everything.add(inst.key, inst.shape, inst.stage)
    screws = {}
    for screw in design.fasteners:
        shape = screw.shape(rules)
        screws[screw.name] = shape
        everything.add(screw.name, shape, screw.stage)
    for name, (shape, _) in design.purchased.items():
        everything.add(name, shape, getattr(design, "purchased_stage", {}).get(name, 2.5))
    return everything, screws


def check_retention(design, report: Report, everything: Bodies) -> None:
    loose, adhesive, friction, plugged = [], [], [], []
    tested = 0
    for inst in design.instances:
        if inst.role in ("tire", "motor", "coupler") or (inst.fixing == "screwed" and inst.role == "controller"):
            continue          # screwed parts are covered by the hole, screw and wheel checks
        if inst.fixing == "plugged":
            plugged.append(inst.key)
            continue
        tested += 1
        free = []
        for label, d in DIRECTIONS.items():
            moved = kernel.translate(inst.shape, tuple(NUDGE * c for c in d))
            others = lambda name, stage: name != inst.key
            if not d[2]:
                if not everything.hit(moved, CAUGHT, others):
                    free.append(label)
                continue
            total, extent = everything.stops(moved, others)
            if total <= CAUGHT:
                free.append(label)
                continue
            # holding one end only would let the part tip out: stops must straddle the centre
            lo, hi = kernel.bbox(inst.shape)
            cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
            # a board clamped by a screw cannot tip about that screw
            if inst.fixing != "screwed_nut" and not (extent[0] < cx < extent[2] and extent[1] < cy < extent[3]):
                free.append(label + "(片側)")
        if inst.fixing == "adhesive" and free == ["+z"]:
            adhesive.append(inst.key)
        elif inst.fixing == "socket" and free == ["-z"]:
            friction.append(inst.key)
        elif free:
            loose.append(f"{inst.key}: {' '.join(free)}")
    report.add("retention", "各部品がどの方向にも固定構造で止まる(0.8 mm移動テスト)", not loose,
               "; ".join(loose), measured=tested)
    if adhesive:
        report.add("retention_adhesive", "両面テープに頼る固定(上方向)", Status.UNKNOWN,
                   "走行振動に耐えるかは未評価: " + ", ".join(adhesive))
    if plugged:
        report.add("retention_plugged", "ブレッドボードへの差し込みに頼る固定", Status.UNKNOWN,
                   "走行振動で抜けないかは未評価: " + ", ".join(plugged))
    if friction:
        report.add("retention_friction", "止めネジの摩擦に頼る固定(抜け方向)", Status.UNKNOWN,
                   "保持力は未評価: " + ", ".join(friction))


def check_fasteners(design, report: Report) -> None:
    r = design.params.rules
    pilots, probes = [], {}
    for name, shape in design.printed.items():
        pilots += [c for c in features.cylinders(shape)
                   if c.concave and abs(c.diameter - r["m3_pilot"]) < 0.11 and c.sweep_deg > 180]
    seats = []
    short, unseated = [], []
    for screw in design.fasteners:
        start, way = screw.seat, screw.direction
        if screw.into == "plastic":
            engaged = 0.0
            for hole in pilots:
                if abs(abs(sum(hole.axis[i] * way[i] for i in range(3))) - 1) > 1e-3:
                    continue
                delta = [hole.point[i] - start[i] for i in range(3)]
                along = sum(delta[i] * way[i] for i in range(3))
                if math.sqrt(sum((delta[i] - along * way[i]) ** 2 for i in range(3))) > 0.05:
                    continue
                overlap = min(screw.length, along + hole.length / 2) - max(0.0, along - hole.length / 2)
                engaged += max(0.0, overlap)
            needed = 3.0 if screw.grub else r["min_engagement"]
            if engaged < needed - 0.05:
                short.append(f"{screw.name}: {engaged:.1f} < {needed:g}")
        # the head must bear on printed material (board screws bear on the board itself)
        if screw.into == "nut":
            nut = design.purchased.get("nut_" + screw.name.split(":")[0])
            tip = [start[i] + screw.length * way[i] for i in range(3)]
            caught = 0.0
            if nut:
                lo, hi = kernel.bbox(nut[0])
                axis = max(range(3), key=lambda i: abs(way[i]))
                if all(lo[i] <= start[i] <= hi[i] for i in range(3) if i != axis):
                    caught = max(0.0, (tip[axis] - lo[axis]) if way[axis] > 0 else (hi[axis] - tip[axis]))
            if caught < 1.6 - 0.05:
                short.append(f"{screw.name}: ナットへの掛かり {caught:.1f} < 1.6")
        if not screw.grub and not screw.on_part and not screw.name.startswith("controller:"):
            seats.append(screw)
    for screw in seats:
        way = screw.direction
        helper = (1, 0, 0) if abs(way[0]) < 0.9 else (0, 1, 0)
        u = (way[1] * helper[2] - way[2] * helper[1], way[2] * helper[0] - way[0] * helper[2],
             way[0] * helper[1] - way[1] * helper[0])
        norm = math.sqrt(sum(c * c for c in u))
        u = [c / norm for c in u]
        v = (way[1] * u[2] - way[2] * u[1], way[2] * u[0] - way[0] * u[2], way[0] * u[1] - way[1] * u[0])
        supported = 0
        for k in range(12):
            angle = 2 * math.pi * k / 12 + 0.1
            probe_r = screw.head(design.params.rules)[0] / 2 - 0.4
            point = tuple(screw.seat[i] + 0.15 * way[i] + probe_r * (math.cos(angle) * u[i] + math.sin(angle) * v[i])
                          for i in range(3))
            for name, shape in design.printed.items():
                lo, hi = probes.setdefault(name, (None, kernel.bbox(shape)))[1]
                if all(lo[i] <= point[i] <= hi[i] for i in range(3)):
                    if probes[name][0] is None:
                        probes[name] = (features.MeshProbe(kernel.solids(shape)[0]), (lo, hi))
                    if probes[name][0].inside(point):
                        supported += 1
                        break
        if supported < 9:
            unseated.append(f"{screw.name}: {supported}/12")
    report.add("screw_engagement", "ネジが下穴に必要長さ以上掛かる", not short, "; ".join(short[:6]),
               measured=len(design.fasteners), required=r["min_engagement"],
               inputs=[("rule:min_engagement", "design_rule")])
    report.add("screw_seats", "ネジ頭の座面が材料に当たる", not unseated, "; ".join(unseated[:6]),
               measured=len(seats), inputs=[("rule:m3_head_diameter", "design_rule")])


def check_tool_access(design, report: Report, everything: Bodies) -> None:
    r = design.params.rules
    blocked = []
    for screw in design.fasteners:
        if screw.bench:            # access was checked on the sub-assembly by itself
            continue
        back = tuple(-c for c in screw.direction)
        outer = 0.0 if screw.grub else screw.head(r)[1]
        start = tuple(screw.seat[i] + (outer + 0.05) * back[i] for i in range(3))
        keep = lambda name, stage, s=screw: stage <= s.stage and name != s.name
        if screw.name.startswith("controller:"):      # its head sits among the parts on the board
            keep = lambda name, stage, s=screw: stage <= s.stage and name != s.name and not name.startswith("controller:")
        if screw.name.startswith("wheel_") and screw.name.endswith(":set_screw"):
            # a wheel can be turned by hand to any angle before tightening
            start = (screw.seat[0], 0.0, screw.seat[2] + 0.05)
            axis_z = design.facts["axis_z"]
            clear = False
            for angle in range(0, 360, 45):
                tool = kernel.cylinder(start, (0, 0, 1), r["hex_key_diameter"] / 2, r["tool_length"])
                tool = kernel.rotate(tool, (0, 0, axis_z), (1, 0, 0), angle)
                wheel_name = screw.name.split(":")[0]
                own = kernel.rotate(_hub(design, wheel_name), (0, 0, axis_z), (1, 0, 0), angle)
                if not everything.hit(tool, 0.01, lambda n, s, k=keep, w=wheel_name: k(n, s) and n != w) \
                        and kernel.interference_volume(tool, own) <= 0.01:
                    clear = True
                    break
            if not clear:
                blocked.append(f"{screw.name}: どの回転角でも遮蔽")
            continue
        radius = (r["hex_key_diameter"] if screw.grub else r["min_tool_diameter"]) / 2
        tool = kernel.cylinder(start, back, radius, r["tool_length"])
        obstacle = everything.hit(tool, 0.01, keep)
        if obstacle:
            blocked.append(f"{screw.name} <- {obstacle}")
    report.add("tool_access", "組立順で、各ネジの上に工具が入る", not blocked, "; ".join(blocked[:6]),
               measured=len(design.fasteners), inputs=[("rule:min_tool_diameter", "design_rule"), ("rule:hex_key_diameter", "design_rule")])


def check_insertion(design, report: Report, everything: Bodies) -> None:
    moving = [(name, design.printed[name], info["stage"], info["removal"])
              for name, info in design.part_info.items()]
    moving += [(i.key, i.shape, i.stage, i.removal) for i in design.instances]
    stuck = []
    for name, shape, stage, path in moving:
        previous = (0.0, 0.0, 0.0)
        lo, hi = kernel.bbox(shape)
        for waypoint in path:
            delta = [waypoint[i] - previous[i] for i in range(3)]
            length = math.sqrt(sum(c * c for c in delta))
            obstacle = None
            for distance in [d for d in (1.0, 3.0, 7.0, 14.0, 24.0, 40.0) if d < length] + [length]:
                offset = tuple(previous[i] + delta[i] * distance / length for i in range(3))
                obstacle = everything.hit(kernel.translate(shape, offset), CLASH,
                                          lambda n, s, st=stage, me=name: s < st and n != me,
                                          box=([lo[i] + offset[i] for i in range(3)],
                                               [hi[i] + offset[i] for i in range(3)]))
                if obstacle:
                    break
            if obstacle:
                stuck.append(f"{name} <- {obstacle}")
                break
            previous = waypoint
    report.add("insertion_paths", "組立順に各部品を差し込む経路が空いている(刻み点検査)", not stuck,
               "; ".join(stuck[:6]), measured=len(moving))


def _hub(design, name: str):
    """The printed wheel, or the bought coupler that carries a bought wheel."""
    return design.printed.get(name) or next((i.shape for i in design.instances if i.key == name), None)


def check_wheel_keying(design, report: Report, inputs) -> None:
    axis_z = design.facts["axis_z"]
    free = []
    motors = {i.key.split(":")[1]: i for i in design.instance("motor")}
    for side, motor in motors.items():
        wheel = _hub(design, f"wheel_{side}")
        if wheel is None:
            free.append(f"{side}: ホイールがない")
            continue
        turned = kernel.rotate(wheel, (0, 0, axis_z), (1, 0, 0), 15)
        if kernel.interference_volume(turned, motor.shape) < 0.1:
            free.append(f"{side}: 空転する")
        tire = next((i for i in design.instance("tire") if i.key.split(":")[1] == side), None)
        if tire is not None and "hex_flats" in design.params.component(tire.component_id).params:
            slipping = kernel.rotate(tire.shape, (0, 0, axis_z), (1, 0, 0), 15)
            if kernel.interference_volume(slipping, wheel) < 0.1:
                free.append(f"{side}: 市販ホイールが六角で空転する")
            if not any(s.name == f"wheel_{side}:axle_screw" for s in design.fasteners):
                free.append(f"{side}: 市販ホイールの抜け止めがない")
        if not any(s.name == f"wheel_{side}:set_screw" for s in design.fasteners):
            free.append(f"{side}: 抜け止めがない")
    report.add("wheel_coupling", "ホイールがD軸に回り止めされ、止めネジがある", not free, "; ".join(free),
               inputs=inputs)
