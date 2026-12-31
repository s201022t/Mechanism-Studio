"""Pick up, carry, set down and let go: a gripper with its fingers down on a parallel lift.

Two servos. The gripper is the ordinary rack-and-pinion one, stood on end (pinion
axis vertical, fingers pointing down) and screwed to a face on the lift's end
plate by its own four mounting holes. The fingers take an object from above by
its two sides; upright ribs close behind and in front of it, so only the vertical
direction relies on friction.
"""
from __future__ import annotations

import math
from dataclasses import replace
from types import SimpleNamespace

from ..cad import kernel
from ..core.verification import Report, Status
from ..verify import assembly
from ..verify.competition import PLA_DENSITY
from . import link, stage
from .fixtures import Fastener, standard_length
from .params import DesignError, make_rules_only

RIB = 1.2                  # how far the upright ribs stand out of a jaw face
RIB_PLAY = 0.3             # between a rib and the end of the object
JAW_CLEARANCE = 4.0        # open ribs are this much wider than the object
MAX_GRIP = 16.0            # height of the object the jaws reach down over
ABOVE = 2.0                # between the top of the object and the underside of the gripper guide
FACE_T = 4.0               # the lift's face that the gripper is screwed to
SEAT = 2.0                 # depth of the screw head recess in that face
FACE_AT = 5.0              # behind the face: clear of the link ends and their screws
CLOSE_UNTIL = 0.35         # share of the animation spent closing the jaws


def upright_jaw(target: dict) -> dict:
    """Jaw sizes and gripper stroke for an object held by its sides from above."""
    width = float(target["width_mm"])
    height = float(target.get("height_mm", 20.0))
    round_one = target.get("shape") == "cylinder"
    depth = width if round_one else float(target.get("depth_mm", width))
    grip = min(MAX_GRIP, max(8.0, height - 5.0))
    if round_one:                      # touches the edges of two ribs, so it cannot roll along the jaw
        at = min(0.3 * width, 6.0)
        rib = round(width / 2 - math.sqrt((width / 2) ** 2 - at * at) + 0.6, 1)
    else:
        at, rib = depth / 2 + RIB_PLAY + stage.RIB_WIDTH / 2, RIB
    half_z = max(stage.PAD_HALF_Z, at + stage.RIB_WIDTH / 2)
    closed = stage.closed_gap(rib)
    stroke = max(20, math.ceil((width + JAW_CLEARANCE + 2 * rib - closed) / 2))
    return {"length": grip, "rib": rib, "at": [-at, at], "half_z": half_z, "stroke_mm": stroke, "grip": grip}


def _stand(shape):
    """Gripper axes to lift axes: its rack stack forward, sideways stays sideways, its servo up."""
    turned = kernel.rotate(shape, (0, 0, 0), (1, 0, 0), 90)
    return kernel.rotate(turned, (0, 0, 0), (0, 0, 1), 90)


def _stand_point(p):
    return (p[2], p[0], p[1])


def generate(request: dict, library: dict, check: bool = True) -> dict:
    from . import arm                   # arm dispatches to this module

    p, rules = make_rules_only(request, library, arm.ARM_RULES)
    servo, lift, target, load = (request.get(k) for k in ("servo", "lift_mm", "object", "load_n"))
    if not servo or not isinstance(lift, (int, float)) or not 5 <= lift <= 150:
        raise DesignError("servo and lift_mm (5..150) are required", "missing_input", ["servo", "lift_mm"])
    if not isinstance(target, dict) or not all(target.get(k) for k in ("width_mm", "height_mm")):
        raise DesignError("つかむ対象の寸法(object の幅と高さ)が必要です", "missing_input", ["object"])
    jaw = upright_jaw(target)
    height = float(target["height_mm"])

    def gripper_with(longer: float, checked: bool):
        made = arm.generate({**request, "mechanism": "gripper",
                             "stroke_mm": request.get("stroke_mm") or jaw["stroke_mm"], "reach_mm": 1.0 + longer,
                             "jaw_drop_mm": 0, "load_n": None, "upright_jaw": jaw}, library, checked)
        if made.get("design") is None:
            raise DesignError(f"the gripper has no mount: {servo}.shaft_offset is unknown", "missing_input",
                              [f"{servo}.shaft_offset"])
        return made

    # with longer fingers the gripper stands higher, clear of the plate it hangs in front of
    keep, longer = request.get("keep_above_mm"), 0.0
    if keep is not None:
        plain = gripper_with(0.0, False)["design"]
        lowest = kernel.bbox(plain.printed["frame"])[0][1] + height - plain.facts["jaw_back_y"] - 1.0 + ABOVE
        longer = float(math.ceil(max(0.0, float(keep) - lowest)))
    gripper = gripper_with(longer, check)
    held = gripper["design"]
    angle_range = p.get(servo, "angle_range")
    body = tuple(p.get(servo, n) for n in ("length_x", "length_y", "height"))
    offset = p.get(servo, "shaft_offset")
    p.require_complete()
    length, swing = link.size(lift, angle_range)
    base = link.build(servo, body, offset, request.get("horn"), p, rules, length, None)

    s = math.radians(swing)
    # the lift has parts of the same name: the gripper's are told apart
    names = {n: {"frame": "gripper_frame", "servo_clamp": "gripper_clamp"}.get(n, n) for n in gripper["printed"]}
    renamed = lambda screw: f"{names.get(screw.split(':')[0], screw.split(':')[0])}:{screw.split(':', 1)[1]}"
    plate_bottom, d = base.facts["plate_bottom"], base.facts["pivot_spacing"]
    outer = -held.facts["jaw_back_y"] - 1.0
    tip = held.facts["jaw_front_y"]                 # the finger tips, along the gripper's own y
    floor_below = request.get("floor_below_mm")
    if floor_below is None:            # on its own: at the height that puts the gripper just below the pivot
        floor_below = round(plate_bottom + height + outer + ABOVE + length * math.sin(s) + 20.0, 1)
    floor = plate_bottom - float(floor_below)       # the floor, in the lift's coordinates
    face_x = length + FACE_AT + FACE_T
    tx = face_x - held.facts["plate_bottom"]
    tz = floor + height + outer + ABOVE + longer + length * math.sin(s)    # axis height with the lift level

    def place(shape):
        return kernel.translate(_stand(shape), (tx, 0.0, tz))

    def place_point(q):
        x, y, z = _stand_point(q)
        return (x + tx, y, z + tz)

    # ---- the face on the lift that the gripper is screwed to ---------------
    holes = [(x, y + tz) for x, y in held.facts["mount_holes"]]        # (lift y, lift z)
    y0, y1 = min(h[0] for h in holes) - 5.5, max(h[0] for h in holes) + 5.5
    z0, z1 = min(h[1] for h in holes) - 5.5, max(h[1] for h in holes) + 5.5
    # the end plate without its flange: the gripper takes that place
    end = kernel.common(base.printed["coupler"], kernel.box(length - 20, -20, -20, length + 5.5, 20, d + 20))
    (_, back0, _), (_, back1, _) = kernel.bbox(kernel.common(end, kernel.box(length - 4, -20, -20, length + 4, 20, d + 20)))
    z0, z1 = min(z0, d), max(z1, 0.0)        # it reaches from the lift's end plate to wherever the gripper is
    x_face = length + FACE_AT
    face = kernel.box(x_face, y0, z0, face_x, y1, z1)
    neck = kernel.box(length + 3.0, back0, max(z0, -6.0), x_face + 0.01, back1, min(z1, d + 6.0))
    # screwed from behind: from in front the long fingers would be in the driver's way
    cuts = [kernel.cylinder((x_face - 1, y, z), (1, 0, 0), rules["m3_clearance"] / 2, FACE_T + 2) for y, z in holes]
    cuts += [kernel.cylinder((x_face - 1, y, z), (1, 0, 0), rules["m3_counterbore"] / 2, SEAT + 1) for y, z in holes]
    coupler = kernel.cut(kernel.fuse([end, neck, face]), cuts)
    used = [kernel.box(x_face, back0, max(z0, -6.0), face_x, back1, min(z1, d + 6.0))]
    from . import frame as lighten
    turned = kernel.rotate(coupler, (0, 0, 0), (0, 1, 0), 90)          # the face lies flat for the frame cutter
    shapes = [kernel.rotate(u, (0, 0, 0), (0, 1, 0), 90) for u in used]
    centres = [kernel.bbox(kernel.rotate(kernel.cylinder((x_face, y, z), (1, 0, 0), 1.0, 1.0),
                                         (0, 0, 0), (0, 1, 0), 90)) for y, z in holes]
    (fx0, fy0, fz0), (fx1, fy1, fz1) = kernel.bbox(kernel.rotate(face, (0, 0, 0), (0, 1, 0), 90))
    lightened = lighten.mount_plate(turned, (fx0, fy0, fx1, fy1), fz0, fz1, shapes,
                                    [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in centres], rules)
    coupler = kernel.rotate(lightened, (0, 0, 0), (0, 1, 0), -90)

    # ---- one mechanism ------------------------------------------------------
    printed = dict(base.printed, coupler=coupler)
    printed.update({names[name]: place(shape) for name, shape in gripper["printed"].items()})
    carried = ["coupler", *names.values()]
    screws = [Fastener(f"gripper_mount:screw_{i + 1}", (x_face + SEAT, y, z), (1, 0, 0),
                       standard_length(FACE_T - SEAT + stage.PLATE_T), 7) for i, (y, z) in enumerate(holes)]
    inner = [Fastener(renamed(f.name), place_point(f.seat), _stand_point(f.direction), f.length, f.stage, into=f.into,
                      grub=f.grub, bench=True, thread=f.thread, on_part=f.on_part) for f in held.fasteners]
    servo_part = held.instances[0]
    (sx0, sy0, sz0), (sx1, sy1, _) = kernel.bbox(servo_part.shape)
    frame_of = [place_point(((sx0 + sx1) / 2, (sy0 + sy1) / 2, sz0)),
                _stand_point((1, 0, 0)), _stand_point((0, 1, 0)), _stand_point((0, 0, 1))]
    second = replace(servo_part, key=f"{servo_part.key}:gripper", shape=place(servo_part.shape), stage=6, removal=(),
                     pose={"frame": frame_of})
    part_info = dict(base.part_info)
    part_info["coupler"] = {"stage": 5, "removal": ((0, -30.0, 0),)}
    for name in names.values():                     # put together on the bench, checked as a gripper on its own
        part_info[name] = {"stage": 6, "removal": ()}
    built = SimpleNamespace(
        printed=printed, part_info=part_info, instances=[*base.instances, second],
        fasteners=base.fasteners + screws + inner, purchased={}, params=p,
        facts=dict(base.facts), movers={})

    half = float(target["width_mm"]) / 2
    if target.get("shape") == "cylinder":       # the inner edges of the two ribs touch it
        nearest = jaw["at"][1] - stage.RIB_WIDTH / 2
        face = jaw["rib"] + math.sqrt(max(0.0, half * half - nearest * nearest))
    else:                                       # the jaw faces touch it, the ribs close past its ends
        face = half
    travel = max(0.0, held.facts["jaw_half_open"] - face)
    ways = {names[name]: way for name, way in held.movers.items()}     # gripper x is lift y
    # every screw that travels with the load -> the way it also moves with its finger
    riders = {f.name: ways.get(f.name.split(":")[0], 0) for f in inner + screws}
    riders.update({f.name: 0 for f in base.fasteners if f.name.startswith("coupler:")})
    tip_z = tz - length * math.sin(s) + tip                            # at the lowest pose
    low_shift = (length * (math.cos(s) - 1), 0.0, -length * math.sin(s))
    built.facts.update(
        pick={"swing_deg": swing, "carried": carried, "ways": ways, "riders": riders, "travel": travel,
              "axis_at": [tx, 0.0, tz], "pitch_radius": gripper["facts"]["pitch_radius_mm"],
              "object_at": [tx + low_shift[0], 0.0, floor], "floor": floor, "low_shift": list(low_shift),
              "tip_z": tip_z, "half_open": held.facts["jaw_half_open"], "stroke": gripper["facts"]["used_stroke_mm"],
              "rib": jaw["rib"], "grip": jaw["grip"]},
        floor_below=floor_below)

    report = Report()
    broken = [n for n, shape in printed.items() if len(kernel.solids(shape)) != 1 or not kernel.is_valid(shape)]
    report.add("solid_validity", "印刷部品が1つの有効なソリッドである", not broken, ", ".join(broken))
    reached = 2 * length * math.sin(s)
    report.add("stroke", "サーボ可動角で要求昇降量に届く", reached >= lift - 1e-6 and 2 * swing <= angle_range,
               f"リンク長 {length:.1f} mm、揺動 ±{swing:.1f}°", measured=round(reached, 2), required=lift,
               inputs=p.evidence(f"{servo}.angle_range"))
    report.add("floor_clearance", "一番下でも指先が床から離れる", tip_z - floor >= rules["min_ground_clearance"],
               measured=round(tip_z - floor, 2), required=rules["min_ground_clearance"])

    # weight the lift has to raise: the object, the printed parts that move (as if solid) and the gripper servo
    own_g = sum(kernel.volume(printed[n]) * (1.0 if n in carried else 0.5)
                for n in (*carried, "crank", "upper_link")) / 1000 * PLA_DENSITY
    need = None if load is None else load + own_g * 9.81 / 1000
    torque = p.value(servo, "torque")
    if load is None:
        report.add("drive_force", "昇降の駆動力", Status.UNKNOWN, "必要荷重 load_n が未指定")
    elif torque is None or torque.value is None:
        report.add("drive_force", "昇降の駆動力", Status.UNKNOWN,
                   f"サーボのトルクが未登録。必要トルクは約{need * length / rules['gear_efficiency']:.0f} N·mm"
                   f"(対象{load:g} N、中実とした可動部{own_g:.0f} g。グリッパーのサーボ質量は含まない。効率は仮定値)",
                   required=round(need, 2))
    else:
        force = torque.value * rules["gear_efficiency"] / length
        report.add("drive_force", "昇降の持上げ力が対象と自重以上", force >= need,
                   f"中実とした可動部{own_g:.0f} gを含む。グリッパーのサーボ質量は含まない",
                   measured=round(force, 2), required=round(need, 2),
                   inputs=p.evidence(f"{servo}.torque", "rule:gear_efficiency"))
    arm._speed(report, p, servo, 2 * swing, request.get("max_time_s"))

    if check:
        _motion(report, built, rules, swing)
        _sequence(report, built, target, lift)
        report.add("moving_lead", "昇降するグリッパーのサーボ配線の余長", Status.UNKNOWN,
                   f"グリッパーのサーボは{lift:g} mm昇降する。配線の余長と引っ掛かりは形状で検査できないので実機で確認")
        report.add("horn_coupling", "サーボ出力軸とクランク・ピニオンの結合", Status.UNKNOWN, base.facts["horn_note"])
        everything, _ = assembly.bodies_of(built)
        assembly.check_retention(built, report, everything)
        assembly.check_fasteners(built, report)
        assembly.check_tool_access(built, report, everything)
        assembly.check_insertion(built, report, everything)
        report.add("joint_wear", "ネジを軸にした回転部の緩み・摩耗", Status.UNKNOWN, "実機未確認")
        report.add("strength", "リンク・指・取付面の強度と剛性", Status.UNKNOWN, "未解析")
        for c in gripper["report"].checks:          # the gripper's own inner checks travel with it
            if c.id.startswith(("motion_", "rack_", "end_", "jaw_", "screw_", "tool_", "insertion_", "retention")):
                report.checks.append(replace(c, id=f"grip_{c.id}", title=f"グリッパー: {c.title}"))

    facts = dict(built.facts, swing_deg=round(swing, 2), lift_mm=round(reached, 2))
    return {"printed": printed, "components": {"servo": base.instances[0].shape, "gripper_servo": second.shape},
            "report": report, "facts": facts, "fasteners": built.fasteners, "design": built, "params": p,
            "animation": _animation(built, length, d, swing)}


def carried_at(built, angle: float, closed: float):
    """The carried parts and their screws with the lift at ``angle`` and each finger moved ``closed`` mm."""
    facts, rules = built.facts, built.params.rules
    length = facts["link_length"]
    a = math.radians(angle)
    shift = (length * (math.cos(a) - 1), 0.0, length * math.sin(a))
    ways = facts["pick"]["ways"]
    moved = {}
    for name in facts["pick"]["carried"]:
        way = ways.get(name, 0)
        moved[name] = kernel.translate(built.printed[name], (shift[0], shift[1] + way * closed, shift[2]))
    riders = facts["pick"]["riders"]
    for screw in built.fasteners:
        if screw.name in riders:
            way = riders[screw.name]
            moved[screw.name] = kernel.translate(screw.shape(rules), (shift[0], shift[1] + way * closed, shift[2]))
    moved["gripper_servo"] = kernel.translate(built.instances[-1].shape, shift)
    return moved


def fingers(built) -> set:
    """The names that move when the gripper opens or closes; all others stay where they are."""
    pick = built.facts["pick"]
    return {name for table in (pick["ways"], pick["riders"]) for name, way in table.items() if way}


def poses(built, swing: float, steps: int, closed: float):
    """Every moving part through the swing, fingers moved ``closed`` mm each."""
    for i in range(steps + 1):
        angle = -swing + 2 * swing * i / steps
        moved = carried_at(built, angle, closed)
        a = math.radians(angle)
        d = built.facts["pivot_spacing"]
        moved["crank"] = kernel.rotate(built.printed["crank"], (0, 0, 0), (0, 1, 0), -angle)
        moved["upper_link"] = kernel.rotate(built.printed["upper_link"], (0, 0, d), (0, 1, 0), -angle)
        yield angle, moved


def _static(built, rules) -> dict:
    result = {n: built.printed[n] for n in ("frame", "servo_clamp")}
    result["lift_servo"] = built.instances[0].shape
    for screw in built.fasteners:
        if screw.name not in built.facts["pick"]["riders"] and not screw.name.startswith("upper_link:"):
            result[screw.name] = screw.shape(rules)
    return result


def _motion(report, built, rules, swing: float) -> None:
    """The moving parts against the standing ones and the links, at every sampled angle, open and closed."""
    static = _static(built, rules)
    steps = max(12, int(2 * swing / 5) + 1)
    worst, pair = 0.0, ""
    moving = fingers(built)
    for closed in (0.0, built.facts["pick"]["travel"]):
        for angle, moved in poses(built, swing, steps, closed):
            links = {n: moved[n] for n in ("crank", "upper_link")}
            others = [(n, s) for n, s in moved.items() if n not in links]
            tests = [(a, x, b, y) for a, x in moved.items() for b, y in static.items()]
            tests += [("crank", links["crank"], "upper_link", links["upper_link"])]
            tests += [(a, x, b, y) for a, x in links.items() for b, y in others
                      if not (b == "coupler" or b.startswith("coupler:"))]
            tests += [(a, x, "coupler", moved["coupler"]) for a, x in links.items()]
            tests += [(a, x, b, y) for a, x in links.items() for b, y in others if b.startswith("coupler:")
                      and a == "crank" and b == "coupler:screw_2"]
            for a, x, b, y in tests:
                if closed and a not in moving and b not in moving:
                    continue                      # the same solids in the same places as with the jaws open
                volume = kernel.interference_volume(x, y)
                if volume > worst:
                    worst, pair = volume, f"{a} と {b}({angle:.0f}°)"
    moved = carried_at(built, 0.0, 0.0)          # what rides together keeps the same places at every angle
    for name, shape in moved.items():
        if name != "coupler" and not name.startswith("coupler:"):
            volume = kernel.interference_volume(moved["coupler"], shape)
            if volume > worst:
                worst, pair = volume, f"coupler と {name}"
    report.add("motion_clearance", f"昇降全域{steps + 1}姿勢×開閉2状態で可動部が干渉しない", worst < 0.05,
               f"刻み点のみの検査{'。最大: ' + pair if worst >= 0.05 else ''}", measured=round(worst, 4), required=0)


def object_solid(target: dict, at, lifted: float = 0.0, shift_x: float = 0.0, axis: str = "x"):
    """The object standing on (or ``lifted`` above) the floor point ``at``; ``axis`` is its depth direction."""
    width = float(target["width_mm"])
    height = float(target["height_mm"])
    x, y, z = at[0] + shift_x, at[1], at[2] + 0.05 + lifted
    if target.get("shape") == "cylinder":
        return kernel.cylinder((x, y, z), (0, 0, 1), width / 2, height - 0.05)
    depth = float(target.get("depth_mm", width))
    dx, dy = (depth, width) if axis == "x" else (width, depth)
    return kernel.box(x - dx / 2, y - dy / 2, z, x + dx / 2, y + dy / 2, z + height - 0.05)


def _sequence(report, built, target: dict, lift: float) -> None:
    """Approach, close, lift, set down, open, leave: each step on the solids, at sampled positions."""
    facts, rules = built.facts, built.params.rules
    pick = facts["pick"]
    swing, travel, at = pick["swing_deg"], pick["travel"], pick["object_at"]
    length = facts["link_length"]
    standing = object_solid(target, at)
    static = _static(built, rules)
    low = carried_at(built, -swing, 0.0)
    problems = []

    def first_hit(body, parts, limit=1e-3):
        return next((n for n, s in parts.items() if kernel.interference_volume(body, s) > limit), None)

    # approach and leave: the mechanism, open and low, comes over the object along x
    far = float(target.get("depth_mm", target["width_mm"])) + 25.0
    for distance in (far, 30.0, 18.0, 10.0, 5.0, 2.0, 0.0):
        hit = first_hit(object_solid(target, at, shift_x=distance), {**static, **low})
        if hit:
            problems.append(f"接近・離脱で {hit} に当たる(手前 {distance:g} mm)")
            break
    # closing: both faces reach the object together and the ribs close past its ends
    closed = carried_at(built, -swing, travel)
    for name in ("finger_lower", "finger_upper"):
        if kernel.interference_volume(closed[name], standing) > 0.5:
            problems.append(f"{name} が閉じると対象に食い込む")
        way = pick["ways"][name]
        if kernel.interference_volume(kernel.translate(closed[name], (0, way * 0.4, 0)), standing) <= 1e-4:
            problems.append(f"{name} が閉じても対象に触れない")
    jaws = [closed["finger_lower"], closed["finger_upper"]]
    held = all(any(kernel.interference_volume(j, object_solid(target, at, shift_x=d)) > 1e-4 for j in jaws)
               for d in (-1.5, 1.5))
    # carrying: the object goes up with the closed jaws and must miss everything that stands still
    steps = 8
    start = math.radians(-swing)
    highest = 0.0
    for i in range(steps + 1):
        a = math.radians(-swing + 2 * swing * i / steps)
        rise = length * (math.sin(a) - math.sin(start))
        highest = max(highest, rise)
        body = object_solid(target, at, lifted=rise, shift_x=length * (math.cos(a) - math.cos(start)))
        hit = first_hit(body, static)
        if hit:
            problems.append(f"持ち上げ中に対象が {hit} に当たる")
            break
    report.add("pick_sequence", "対象物へ下ろした指を差し込み、挟み、持ち上げ、下ろして開き、離れる", not problems,
               "; ".join(problems) or "刻み点のみの検査。下ろすときは持ち上げの逆の経路",
               measured={"jaw_travel": round(travel, 2), "raised_mm": round(highest, 2),
                         "grip_height": pick["grip"]}, required=lift)
    report.add("pick_fore_aft", "持っている間、対象が前後に形で止まる", True if held else Status.UNKNOWN,
               "指の縦リブが1.5 mmの移動を止める" if held else "摩擦だけで保持する", critical=False)
    report.add("pick_hold", "持ち上げた対象が落ちない", Status.UNKNOWN,
               "上下は指で挟む摩擦だけで保持する。サーボトルク、指の剛性、摩擦が未登録。実機確認が必要")


def _animation(built, length: float, d: float, swing: float) -> dict:
    """Close first, then raise; playing it backwards sets down and lets go."""
    s = math.radians(swing)
    pick = built.facts["pick"]
    y = (0.0, 1.0, 0.0)
    close_w, raise_w = [0.0, CLOSE_UNTIL], [CLOSE_UNTIL, 1.0]
    raised = {"orbit": {"arm": [length, 0, 0], "axis": y, "from": s, "to": -s}, "window": raise_w}
    moves = {}
    for name in pick["carried"]:
        way = pick["ways"].get(name)
        steps = [{"slide": [0, way * pick["travel"], 0], "window": close_w}] if way else []
        if name == "pinion":
            turn = -pick["travel"] / pick["pitch_radius"]
            steps = [{"turn": {"centre": pick["axis_at"], "axis": (0.0, 0.0, 1.0), "from": 0.0, "to": turn},
                      "window": close_w}]
        moves[name] = {"steps": steps + [raised]}
    moves["crank"] = {"steps": [{"turn": {"centre": [0, 0, 0], "axis": y, "from": s, "to": -s}, "window": raise_w}]}
    moves["upper_link"] = {"steps": [{"turn": {"centre": [0, 0, d], "axis": y, "from": s, "to": -s},
                                      "window": raise_w}]}
    return moves
