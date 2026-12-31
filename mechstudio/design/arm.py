"""Servo driven rack-and-pinion linear stage, with motion verification.

Rack travels along X, pinion turns about Y at the origin, rack below the pinion.
Gear geometry is the standard 20 degree involute / straight rack pair.
"""
from __future__ import annotations

import math

from ..cad import kernel
from ..core.verification import Report, Status
from ..verify import assembly
from ..verify.competition import PLA_DENSITY
from . import link, stage
from .params import DEFAULT_RULES, DesignError, make_rules_only

PRESSURE = math.radians(20.0)
ARM_RULES = {**DEFAULT_RULES, "backlash": 0.25, "guide_clearance": 0.35, "face_width": 6.0, "rack_height": 6.0,
             "guide_wall": 2.0, "gear_efficiency": 0.7, "min_wall": 1.2, "pinion_bore": 3.0}


def involute(alpha: float) -> float:
    return math.tan(alpha) - alpha


def pinion_profile(module: float, teeth: int, backlash: float, flank_steps: int = 8):
    """Closed XZ outline with a tooth space centred at the bottom (-Z)."""
    rp = module * teeth / 2
    rb, ra, rf = rp * math.cos(PRESSURE), rp + module, rp - 1.25 * module
    half_pitch = math.pi / (2 * teeth) - backlash / (4 * rp)

    def half_angle(radius: float) -> float:
        alpha = math.acos(min(1.0, rb / max(radius, rb)))
        return half_pitch + involute(PRESSURE) - involute(alpha)

    start = max(rf, rb)
    radii = [start + (ra - start) * i / flank_steps for i in range(flank_steps + 1)]
    points = []
    for k in range(teeth):
        centre = -math.pi / 2 + (k + 0.5) * 2 * math.pi / teeth
        flank = [(rf, -half_angle(start))] if rf < start else []
        flank += [(rho, -half_angle(rho)) for rho in radii]
        outline = flank + [(rho, -angle) for rho, angle in reversed(flank)]
        points += [(rho * math.cos(centre + angle), rho * math.sin(centre + angle))
                   for rho, angle in outline]
    return points


def rack_profile(module: float, pitch_z: float, x_start: float, x_end: float, height: float, backlash: float):
    """Closed XZ outline of the rack; teeth point to +Z, one centred at x = 0."""
    pitch = math.pi * module
    root, tip = pitch_z - 1.25 * module, pitch_z + module
    half = pitch / 4 - backlash / 4
    top = []
    for k in range(math.ceil((x_start + pitch / 2) / pitch), int((x_end - pitch / 2) // pitch) + 1):
        c = k * pitch
        top += [(c - half - 1.25 * module * math.tan(PRESSURE), root), (c - half + module * math.tan(PRESSURE), tip),
                (c + half - module * math.tan(PRESSURE), tip), (c + half + 1.25 * module * math.tan(PRESSURE), root)]
    if not top:
        raise DesignError("rack is shorter than one tooth", "geometry")
    return [(x_start, root - height), (x_start, root)] + top + [(x_end, root), (x_end, root - height)]


def required_teeth(stroke: float, module: float, angle_deg: float) -> int:
    return math.ceil(stroke / (math.pi * module * angle_deg / 360.0) - 1e-9)


def _speed(report, p, servo: str, degrees: float, limit) -> None:
    """Time for one full movement, from the servo's rated seconds per 60 degrees."""
    rated = p.value(servo, "speed_s_per_60")
    if rated is None:
        report.add("drive_speed", "動作時間", Status.UNKNOWN, "サーボの速度(秒/60°)が未登録", required=limit)
        return
    seconds = rated.value * degrees / 60.0
    report.add("drive_speed", "無負荷速度から求めた片道の動作時間", limit is None or seconds <= limit,
               "無負荷の公称値。荷重があると遅くなる", measured=round(seconds, 2), required=limit,
               inputs=p.evidence(f"{servo}.speed_s_per_60"))


def _check_holder(report, built, target, static, swing: float, steps: int) -> None:
    """The object stands in the tray, cannot slide out sideways and clears the lift on the way up."""
    holder = built.facts.get("holder")
    if not holder:
        report.add("hold", "昇降部が対象物を保持する", Status.UNKNOWN,
                   "対象物の寸法(object)が未指定のため、受け皿を作っていません")
        return
    x, y, z = holder["centre"]
    width = float(target["width_mm"])
    height = float(target.get("height_mm", 20.0))
    if target.get("shape") == "cylinder":
        body = kernel.cylinder((x, y, z + 0.02), (0, 0, 1), width / 2, height)
    else:
        depth = float(target.get("depth_mm", width))
        body = kernel.box(x - depth / 2, y - width / 2, z + 0.02, x + depth / 2, y + width / 2, z + 0.02 + height)
    tray = built.printed["tray"]
    free = [label for label, move in (("前", (1.5, 0, 0)), ("後", (-1.5, 0, 0)), ("左", (0, 1.5, 0)), ("右", (0, -1.5, 0)))
            if kernel.interference_volume(kernel.translate(body, move), tray) <= 1e-4]
    worst = kernel.interference_volume(body, tray)
    length = built.facts["link_length"]
    for i in range(steps + 1):
        a = math.radians(-swing + 2 * swing * i / steps)
        lifted = kernel.translate(body, (length * (math.cos(a) - 1), 0.0, length * math.sin(a)))
        worst = max([worst] + [kernel.interference_volume(lifted, s) for s in static])
    report.add("hold", "受け皿に載せた対象物が横にずれず、昇降で本体に当たらない", not free and worst < 0.05,
               (f"止まらない向き: {''.join(free)}。" if free else "")
               + "載せる操作(床から拾う)、傾き、走行の振動は未検査", measured=round(worst, 4), critical=False)


def generate_lift(request: dict, library: dict, check: bool = True) -> dict:
    """Parallel four-bar lift: build it and verify it through its whole swing."""
    p, rules = make_rules_only(request, library, ARM_RULES)
    servo, lift, load = request.get("servo"), request.get("lift_mm"), request.get("load_n")
    if not servo or not isinstance(lift, (int, float)) or not 5 <= lift <= 150:
        raise DesignError("servo and lift_mm (5..150) are required", "missing_input", ["servo", "lift_mm"])
    angle_range = p.get(servo, "angle_range")
    body = [p.get(servo, n) for n in ("length_x", "length_y", "height")]
    offset = p.get(servo, "shaft_offset")
    p.require_complete()
    length, swing = link.size(lift, angle_range)
    target = request.get("object")
    built = link.build(servo, tuple(body), offset, request.get("horn"), p, rules, length, target)

    report = Report()
    printed = built.printed
    broken = [n for n, s in printed.items() if len(kernel.solids(s)) != 1 or not kernel.is_valid(s)]
    report.add("solid_validity", "印刷部品が1つの有効なソリッドである", not broken, ", ".join(broken))
    reached = 2 * length * math.sin(math.radians(swing))
    report.add("stroke", "サーボ可動角で要求昇降量に届く", reached >= lift - 1e-6 and 2 * swing <= angle_range,
               f"リンク長 {length:.1f} mm、揺動 ±{swing:.1f}°", measured=round(reached, 2), required=lift,
               inputs=p.evidence(f"{servo}.angle_range"))

    # the printed parts that rise with the load, as if solid (an upper figure); each link counts half
    moving = [(n, 1.0 if n in ("coupler", "tray") else 0.5) for n in printed if n in ("coupler", "tray", "crank", "upper_link")]
    own_g = sum(kernel.volume(printed[n]) * share for n, share in moving) / 1000 * PLA_DENSITY
    need = None if load is None else load + own_g * 9.81 / 1000
    torque = p.value(servo, "torque")
    if load is None:
        report.add("drive_force", "駆動力", Status.UNKNOWN, "必要荷重 load_n が未指定")
    elif torque is None or torque.value is None:
        report.add("drive_force", "駆動力", Status.UNKNOWN,
                   f"サーボのトルクが未登録。必要トルクは約{need * length / rules['gear_efficiency']:.0f} N·mm"
                   f"(荷重{load:g} N、中実とした可動部{own_g:.0f} g、効率は仮定値)", required=round(need, 2))
    else:
        force = torque.value * rules["gear_efficiency"] / length
        report.add("drive_force", "サーボトルクから求めた持上げ力が荷重と自重以上", force >= need,
                   f"リンク水平時(最不利)。中実とした可動部{own_g:.0f} gを含む", measured=round(force, 2),
                   required=round(need, 2),
                   inputs=p.evidence(f"{servo}.torque", "rule:gear_efficiency"))

    _speed(report, p, servo, 2 * swing, request.get("max_time_s"))
    if check:
        rules_shapes = {f.name: f.shape(rules) for f in built.fasteners}
        static = [printed["frame"], printed["servo_clamp"], built.instances[0].shape]
        static += [s for n, s in rules_shapes.items() if not n.startswith(("coupler:", "tray:"))]
        worst = 0.0
        steps = max(18, int(2 * swing / 5) + 1)
        for _, moved in link.poses(built, swing, steps):
            names = list(moved)
            for name, shape in moved.items():
                for other in static:
                    if name in ("crank", "upper_link") and other is rules_shapes.get("upper_link:screw_1"):
                        continue          # the pivot screw sits inside its own link
                    worst = max(worst, kernel.interference_volume(shape, other))
            for i, a in enumerate(names):
                for b in names[i + 1:]:
                    pair = {a.split("_screw")[0], b.split("_screw")[0]}
                    if "coupler" in (a.split("_screw")[0], b.split("_screw")[0]) and (a + b).count("_screw_"):
                        continue          # coupler screws thread into the link ends
                    worst = max(worst, kernel.interference_volume(moved[a], moved[b]))
        report.add("motion_clearance", f"揺動全域{steps + 1}姿勢で可動部が干渉しない", worst < 0.05, "刻み点のみの検査",
                   measured=round(worst, 4), required=0, inputs=p.evidence(f"{servo}.height"))
        _check_holder(report, built, target, static, swing, steps)
        report.add("horn_coupling", "サーボ出力軸とクランクの結合", Status.UNKNOWN, built.facts["horn_note"])
        everything, _ = assembly.bodies_of(built)
        assembly.check_retention(built, report, everything)
        assembly.check_fasteners(built, report)
        assembly.check_tool_access(built, report, everything)
        assembly.check_insertion(built, report, everything)
        report.add("joint_wear", "ネジを軸にした回転部の緩み・摩耗", Status.UNKNOWN, "実機未確認")
        report.add("strength", "リンクと軸の強度", Status.UNKNOWN, "未解析")

    facts = dict(built.facts, swing_deg=round(swing, 2), lift_mm=round(reached, 2))
    return {"printed": printed, "components": {"servo": built.instances[0].shape}, "report": report,
            "facts": facts, "fasteners": built.fasteners, "design": built, "params": p}


JAW_CLEARANCE = 4.0      # open jaws are this much wider than the object
MIN_AUTO_STROKE = 20     # below this the finger necks run into the mounting screws and the frame
OBJECT_FIELDS = ("width_mm", "depth_mm", "height_mm", "mass_g")
OBJECT_SHAPES = ("box", "cylinder")
BOX_RIB = 0.8


def jaw_profile(target: dict | None) -> tuple[float, float]:
    """(jaw length along the object, height of the two ribs on each jaw face).

    A box is gripped flat on the ribs. A cylinder (standing upright, its
    diameter is width_mm) sits between the ribs, which are high enough that it
    touches their edges and not the face, so it cannot slide along the jaw.
    """
    if not target:
        return stage.PAD_LENGTH, 0.0
    width = float(target.get("width_mm", 0))
    round_one = target.get("shape") == "cylinder"
    along = width if round_one else float(target.get("depth_mm", 0))
    length = float(min(20, max(stage.PAD_LENGTH, round(0.6 * along))))
    if not round_one or width <= 0:
        return length, BOX_RIB
    radius, half = width / 2, min(length / 2 - stage.RIB_WIDTH, 0.45 * width)
    return length, round(radius - math.sqrt(radius * radius - half * half) + 0.6, 1)


def from_object(request: dict) -> dict:
    """Sizes that follow from the object to be handled, where they were not given."""
    target = request.get("object")
    if target is None:
        return request
    if not isinstance(target, dict) or any(
            key in target and (isinstance(target[key], bool) or not isinstance(target[key], (int, float))
                               or not 0 < target[key] <= 2000) for key in OBJECT_FIELDS):
        raise DesignError("対象物の寸法(mm)と質量(g)は正の数で指定してください", "missing_input", ["object"])
    if target.get("shape", "box") not in OBJECT_SHAPES:
        raise DesignError("対象物の形は box(箱)か cylinder(立てた円柱)で指定してください", "missing_input", ["object"])
    request = dict(request)
    if request.get("mechanism") == "gripper" and not request.get("stroke_mm") and "width_mm" in target:
        rib = jaw_profile(target)[1]
        closed = stage.closed_gap(rib)
        request["stroke_mm"] = max(MIN_AUTO_STROKE,
                                   math.ceil((target["width_mm"] + JAW_CLEARANCE + 2 * rib - closed) / 2))
    if request.get("mechanism") in ("lift", "pick") and request.get("load_n") is None and "mass_g" in target:
        request["load_n"] = round(target["mass_g"] * 9.81 / 1000, 2)
    return request


def generate(request: dict, library: dict, check: bool = True) -> dict:
    """Build the mechanism and verify it. Returns {printed, components, report, facts}.

    ``check=False`` builds the shapes only, to measure the room an arm needs
    before its final dimensions are known; such a result carries no verification.
    """
    request = from_object(request)
    if request.get("mechanism") == "pick":
        from . import pick                     # it is built from the gripper and the lift of this module
        return pick.generate(request, library, check)
    if request.get("mechanism") == "lift":
        return generate_lift(request, library, check)
    p, rules = make_rules_only(request, library, ARM_RULES)
    servo = request.get("servo")
    stroke, load = request.get("stroke_mm"), request.get("load_n")
    module, teeth = request.get("module_mm", 1.0), request.get("teeth")
    for name, value in (("servo", servo), ("stroke_mm", stroke)):
        if not value:
            raise DesignError(f"{name} is required", "missing_input", [name])
    if not (isinstance(stroke, (int, float)) and 1 <= stroke <= 300):
        raise DesignError("stroke_mm must be 1..300", "missing_input", ["stroke_mm"])
    chosen = teeth is None
    if chosen:                       # smallest even count without undercut that reaches the stroke
        reach = p.value(servo, "angle_range")
        need_now = required_teeth(stroke, module, reach.value) if reach and reach.value else 18
        horn = request.get("horn") or {}
        if isinstance(horn.get("length"), (int, float)):
            # the horn hub has to pass the rack teeth when the pinion is pushed on
            hub_r = horn["length"] / 2 + rules["min_wall"]
            need_now = max(need_now, math.ceil(2 * (hub_r + 0.5 + module) / module))
        teeth = min(80, max(18, need_now + need_now % 2))
    if not (isinstance(teeth, int) and 10 <= teeth <= 80 and 0.5 <= module <= 3):
        raise DesignError("teeth 10..80 and module_mm 0.5..3 are required", "missing_input", ["teeth", "module_mm"])
    angle = p.get(servo, "angle_range")
    body = [p.get(servo, n) for n in ("length_x", "length_y", "height")]
    p.require_complete()

    rp = module * teeth / 2
    travel = math.pi * module * teeth * angle / 360.0
    face_w, clear, wall = rules["face_width"], rules["guide_clearance"], rules["guide_wall"]
    rack_h, backlash = rules["rack_height"], rules["backlash"]
    pitch = math.pi * module
    used_stroke = min(stroke, travel)
    kind = request.get("mechanism", "rack")
    if kind not in ("rack", "slider", "gripper"):
        raise DesignError("mechanism must be 'rack', 'slider', 'gripper', 'lift' or 'pick'", "missing_input", ["mechanism"])
    if kind == "gripper" and teeth % 2:
        raise DesignError("a gripper needs an even number of teeth so both racks mesh", "no_solution")
    reach_mm, drop_mm = request.get("reach_mm", 0.0), request.get("jaw_drop_mm", 0.0)
    for name, value in (("reach_mm", reach_mm), ("jaw_drop_mm", drop_mm)):
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= 150:
            raise DesignError(f"{name} must be 0..150", "missing_input", [name])
    # the pinion needs about two pitches of teeth on each side of its axis
    x_start, x_end = stage.rack_start(kind, used_stroke, -used_stroke - 2.5 * pitch), 2.5 * pitch
    if kind == "rack":
        x_end += reach_mm                     # the free end of a rack is what reaches out
    elif kind == "slider":
        x_start -= reach_mm
    pitch_z = -rp
    root = pitch_z - 1.25 * module
    bottom = root - rack_h

    bore = kernel.cylinder((0, -face_w, 0), (0, 1, 0), rules["pinion_bore"] / 2, 2 * face_w)
    pinion = kernel.cut(kernel.prism_xz(pinion_profile(module, teeth, backlash), -face_w / 2, face_w / 2), [bore])
    rack = kernel.prism_xz(rack_profile(module, pitch_z, x_start, x_end, rack_h, backlash), -face_w / 2, face_w / 2)

    half = face_w / 2 + clear
    guide_len = 5 * pitch + 10
    floor = bottom - clear
    channel = kernel.box(-guide_len / 2, -half - wall, floor - wall, guide_len / 2, half + wall, root)
    channel = kernel.cut(channel, [kernel.box(-guide_len, -half, floor, guide_len, half, root + 1)])

    # servo body sits behind the pinion, shaft end facing it
    lx, ly, height = body
    servo_shape = kernel.box(-lx / 2, half + wall + 1.0, -ly / 2, lx / 2, half + wall + 1.0 + height, ly / 2)

    printed = {"pinion": pinion, "rack": rack, "guide": channel}
    report = Report()

    need = required_teeth(stroke, module, angle)
    report.add("stroke", "サーボ可動角で要求ストロークに届く", travel >= stroke - 1e-9,
               "" if travel >= stroke else
               f"不足 {stroke - travel:.1f} mm。歯数{need}以上(モジュール{module:g}のまま)か、角度の大きい駆動が必要。条件は変更していません",
               measured=round(travel, 2), required=stroke, inputs=p.evidence(f"{servo}.angle_range"))

    torque = p.value(servo, "torque")
    if load is None:
        report.add("drive_force", "駆動力", Status.UNKNOWN, "必要荷重 load_n が未指定")
    elif torque is None:
        report.add("drive_force", "駆動力", Status.UNKNOWN, "サーボのトルクが未登録", required=load)
    else:
        force = torque.value * rules["gear_efficiency"] / rp
        report.add("drive_force", "サーボトルクから求めた駆動力が荷重以上", force >= load,
                   "歯車効率は仮定値", measured=round(force, 2), required=load,
                   inputs=p.evidence(f"{servo}.torque", "rule:gear_efficiency"))

    _speed(report, p, servo, min(angle, math.degrees(used_stroke / rp)), request.get("max_time_s"))
    shaft = p.value(servo, "shaft_offset")
    offset = None if shaft is None else shaft.value
    built = None
    upright = request.get("upright_jaw")        # set by the pick mechanism, which stands the gripper on end
    if offset is None:
        report.add("servo_mount", "サーボの固定", Status.UNKNOWN,
                   "出力軸の位置(本体中心からのずれ shaft_offset)が未登録のため、固定台を作っていません")
        report.add("rack_retention", "ラックの抜け・浮き上がり防止と端部ストッパ", Status.UNKNOWN,
                   "固定台を作れないため未生成")
        report.add("horn_coupling", "サーボ出力軸とピニオンの結合", Status.UNKNOWN, "出力軸の位置が未登録")
        components = {"servo": servo_shape}
    else:
        built = stage.build(servo, tuple(body), offset, request.get("horn"), p, rules, pinion, rack,
                            used_stroke, root, bottom, face_w, kind,
                            reach_mm if kind == "gripper" else 0.0, drop_mm,
                            (upright["length"], upright["rib"]) if upright else jaw_profile(request.get("object")),
                            upright)
        printed = built.printed
        components = {"servo": built.instances[0].shape}

    broken = [n for n, s in printed.items() if len(kernel.solids(s)) != 1 or not kernel.is_valid(s)]
    report.add("solid_validity", "印刷部品が1つの有効なソリッドである", not broken, ", ".join(broken))

    if check:
        _sweep(report, p, servo, printed, components, built, used_stroke, rp, pitch)
    report.add("undercut", "歯数がアンダーカット限界以上", teeth >= 17, measured=teeth, required=17, critical=False)
    if built is not None and check:
        report.add("horn_coupling", "サーボ出力軸とピニオンの結合", Status.UNKNOWN, built.facts["horn_note"])
        everything, _ = assembly.bodies_of(built)
        assembly.check_retention(built, report, everything)
        assembly.check_fasteners(built, report)
        assembly.check_tool_access(built, report, everything)
        assembly.check_insertion(built, report, everything)
    report.add("strength", "歯と部材の強度", Status.UNKNOWN, "未解析")

    facts = {"travel_mm": round(travel, 3), "used_stroke_mm": round(used_stroke, 3), "pitch_radius_mm": rp,
             "rack_length_mm": round(x_end - x_start, 3), "used_stroke_mm": used_stroke, "required_teeth": need,
             "teeth": teeth, "teeth_chosen_by_engine": chosen}
    fasteners = []
    if built is not None:
        facts.update(built.facts)
        fasteners = built.fasteners
    return {"printed": printed, "components": components, "report": report, "facts": facts,
            "fasteners": fasteners, "design": built, "params": p}


def _sweep(report, p, servo, printed, components, built, used_stroke, rp, pitch) -> None:
    """Move the real solids through the whole stroke and measure every collision."""
    pinion = printed["pinion"]
    movers = built.movers if built is not None else {"rack": 1}
    static = {n: s for n, s in printed.items() if n not in movers and n != "pinion"}
    static["servo"] = components["servo"]
    carried = []                                   # (shape, direction) screws riding on a rack
    if built is not None:
        for screw in built.fasteners:
            owner = screw.name.split(":")[0]
            shape = screw.shape(p.rules)
            if owner in movers:
                carried.append((shape, movers[owner], screw.name))
            else:
                static[screw.name] = shape
    everything = [(n, s) for n, s in printed.items()] + list(components.items())
    if built is not None:
        everything += [(f.name, f.shape(p.rules)) for f in built.fasteners]
    overlaps = [f"{a}/{b}" for i, (a, sa) in enumerate(everything) for b, sb in everything[i + 1:]
                if kernel.interference_volume(sa, sb) > 0.05]
    report.add("interference", "静止状態で部品・ネジが干渉しない", not overlaps, "; ".join(overlaps[:6]))
    steps = max(24, int(used_stroke / (pitch / 8)) + 1)
    worst_gear = worst_guide = worst_pair = 0.0
    for i in range(steps + 1):
        s = used_stroke * i / steps
        moved = {n: kernel.translate(printed[n], (s * d, 0, 0)) for n, d in movers.items()}
        screws = [(kernel.translate(c, (s * d, 0, 0)), d) for c, d, _ in carried]
        turned = kernel.rotate(pinion, (0, 0, 0), (0, 1, 0), -math.degrees(s / rp))
        worst_gear = max(worst_gear, *(kernel.interference_volume(turned, m)
                                       for n, m in moved.items() if n.startswith("rack")))
        others = [(m, movers[n]) for n, m in moved.items()] + screws
        for shape in static.values():
            for mover in [m for m, _ in others] + [turned]:
                worst_guide = max(worst_guide, kernel.interference_volume(mover, shape))
        for a, way_a in others:                    # the two sides must not collide with each other
            for b, way_b in others:
                if way_a > 0 > way_b:
                    worst_pair = max(worst_pair, kernel.interference_volume(a, b))
    report.add("motion_gear_mesh", f"全ストローク{steps + 1}姿勢で歯が食い込まない", worst_gear < 0.05,
               "刻み点のみの検査", measured=round(worst_gear, 4), required=0, inputs=p.evidence("rule:backlash"))
    report.add("motion_clearance", "全ストロークで可動部が固定部や相手側と干渉しない",
               max(worst_guide, worst_pair) < 0.05,
               measured=round(max(worst_guide, worst_pair), 4), required=0, inputs=p.evidence(f"{servo}.height"))
    if built is None:
        return
    stopper = printed["frame"]
    loose = []
    for name in [n for n in movers if n.startswith("rack")]:
        for label, d in (("+y", (0, 0.8, 0)), ("-y", (0, -0.8, 0)), ("+z", (0, 0, 0.8)), ("-z", (0, 0, -0.8))):
            if kernel.interference_volume(kernel.translate(printed[name], d), stopper) <= 0.3:
                loose.append(f"{name}{label}")
    report.add("rack_retention", "ラックが溝から横・上下に抜けない(0.8 mm移動テスト)", not loose, " ".join(loose))
    screw = next(c for c, _, name in carried if name == "rack:stop_screw")
    ends = [label for label, shift in (("始端", -0.8), ("終端", used_stroke + 0.8))
            if kernel.interference_volume(kernel.translate(screw, (shift, 0, 0)), stopper) <= 0.1]
    report.add("end_stops", "ストロークの両端でストッパに当たる", not ends,
               "当たらない: " + " ".join(ends) if ends else "")
    if "finger_lower" in movers:
        lower, upper = printed["finger_lower"], printed["finger_upper"]
        opened = kernel.min_distance(lower, upper)
        closed = kernel.min_distance(kernel.translate(lower, (used_stroke, 0, 0)),
                                     kernel.translate(upper, (-used_stroke, 0, 0)))
        report.add("jaw_range", "指が開閉して、閉じた時に接触直前まで近づく", closed <= 2.5 and opened > closed + used_stroke,
                   f"開き {opened:.1f} mm → 閉じ {closed:.1f} mm", measured=[round(opened, 2), round(closed, 2)])
