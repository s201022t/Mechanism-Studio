"""Servo driven rack-and-pinion linear stage, with motion verification.

Rack travels along X, pinion turns about Y at the origin, rack below the pinion.
Gear geometry is the standard 20 degree involute / straight rack pair.
"""
from __future__ import annotations

import math

from ..cad import kernel
from ..core.verification import Report, Status
from .params import DesignError, make_rules_only

PRESSURE = math.radians(20.0)
ARM_RULES = {"backlash": 0.25, "guide_clearance": 0.35, "face_width": 6.0, "rack_height": 6.0,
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


def generate(request: dict, library: dict) -> dict:
    """Build the stage and verify it. Returns {printed, components, report, facts}."""
    p, rules = make_rules_only(request, library, ARM_RULES)
    servo = request.get("servo")
    stroke, load = request.get("stroke_mm"), request.get("load_n")
    module, teeth = request.get("module_mm", 1.0), request.get("teeth", 24)
    for name, value in (("servo", servo), ("stroke_mm", stroke)):
        if not value:
            raise DesignError(f"{name} is required", "missing_input", [name])
    if not (isinstance(stroke, (int, float)) and 1 <= stroke <= 300):
        raise DesignError("stroke_mm must be 1..300", "missing_input", ["stroke_mm"])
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
    # the pinion needs about two pitches of teeth on each side of its axis
    x_start, x_end = -used_stroke - 2.5 * pitch, 2.5 * pitch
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
    broken = [n for n, s in printed.items() if len(kernel.solids(s)) != 1 or not kernel.is_valid(s)]
    report.add("solid_validity", "印刷部品が1つの有効なソリッドである", not broken, ", ".join(broken))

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

    # sweep the full motion on the real solids
    steps = max(24, int(used_stroke / (pitch / 8)) + 1)
    worst_gear = worst_guide = 0.0
    for i in range(steps + 1):
        s = used_stroke * i / steps
        moved = kernel.translate(rack, (s, 0, 0))
        turned = kernel.rotate(pinion, (0, 0, 0), (0, 1, 0), -math.degrees(s / rp))
        worst_gear = max(worst_gear, kernel.interference_volume(turned, moved))
        worst_guide = max(worst_guide, kernel.interference_volume(moved, channel),
                          kernel.interference_volume(moved, servo_shape),
                          kernel.interference_volume(turned, channel))
    report.add("motion_gear_mesh", f"全ストローク{steps + 1}姿勢で歯が食い込まない", worst_gear < 0.05,
               "刻み点のみの検査", measured=round(worst_gear, 4), required=0, inputs=p.evidence("rule:backlash"))
    report.add("motion_clearance", "全ストロークでラックとガイド・サーボが干渉しない", worst_guide < 0.01,
               measured=round(worst_guide, 4), required=0, inputs=p.evidence(f"{servo}.height"))
    report.add("undercut", "歯数がアンダーカット限界以上", teeth >= 17, measured=teeth, required=17, critical=False)
    report.add("horn_coupling", "サーボ出力軸とピニオンの結合", Status.UNKNOWN,
               "出力軸/ホーン形状が未登録。中心は下穴のみ")
    report.add("servo_mount", "サーボの固定", Status.UNKNOWN, "取付耳・穴の寸法が未登録のため未設計")
    report.add("rack_retention", "ラックの抜け・浮き上がり防止と端部ストッパ", Status.UNKNOWN, "未設計")
    report.add("strength", "歯と部材の強度", Status.UNKNOWN, "未解析")

    facts = {"travel_mm": round(travel, 3), "used_stroke_mm": round(used_stroke, 3), "pitch_radius_mm": rp,
             "rack_length_mm": round(x_end - x_start, 3), "required_teeth": need, "sweep_steps": steps + 1}
    return {"printed": printed, "components": {"servo": servo_shape}, "report": report, "facts": facts,
            "params": p}
