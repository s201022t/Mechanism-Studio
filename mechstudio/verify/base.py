"""Independent verification of a generated base.

Expected positions are recomputed here from the placement record and the
component data, then compared with features measured on the final solids. The
generator's own hole lists are not used.
"""
from __future__ import annotations

import math

from ..cad import features, kernel
from ..core.verification import Report, Status
from ..design.base import Design

VOLUME_EPS = 0.01   # mm^3; below this two bodies are treated as merely touching


def _find_hole(holes, point, axis, d_min, d_max, reach=1.05, tolerance=0.05):
    """A complete hole on the axis through ``point``, within ``reach`` of its ends.

    The end distance matters: opposite mounts share one axis line.
    """
    for hole in holes:
        if not d_min <= hole.diameter <= d_max:
            continue
        if abs(abs(sum(hole.axis[i] * axis[i] for i in range(3))) - 1) > 1e-3:
            continue
        delta = [point[i] - hole.point[i] for i in range(3)]
        along = sum(delta[i] * hole.axis[i] for i in range(3))
        if abs(along) > hole.length / 2 + reach:
            continue
        if math.sqrt(sum((delta[i] - along * hole.axis[i]) ** 2 for i in range(3))) <= tolerance:
            return hole
    return None


def _thin_walls(solid, holes, min_wall, samples=24):
    """Holes around which material is missing at min_wall (sampled mid-bore)."""
    bad = []
    probe = features.SolidProbe(solid)
    for hole in holes:
        axis = hole.axis
        helper = (1.0, 0.0, 0.0) if abs(axis[0]) < 0.9 else (0.0, 1.0, 0.0)
        u = (axis[1] * helper[2] - axis[2] * helper[1], axis[2] * helper[0] - axis[0] * helper[2],
             axis[0] * helper[1] - axis[1] * helper[0])
        norm = math.sqrt(sum(c * c for c in u))
        u = tuple(c / norm for c in u)
        v = (axis[1] * u[2] - axis[2] * u[1], axis[2] * u[0] - axis[0] * u[2], axis[0] * u[1] - axis[1] * u[0])
        radius = hole.diameter / 2 + min_wall - 0.02
        for k in range(samples):
            angle = 2 * math.pi * k / samples
            point = tuple(hole.point[i] + radius * (math.cos(angle) * u[i] + math.sin(angle) * v[i])
                          for i in range(3))
            if not probe.inside(point):
                bad.append((hole.diameter, hole.point))
                break
    return bad


def verify(design: Design) -> Report:
    report = Report()
    p, r, request = design.params, design.params.rules, design.request
    roles: dict[str, list[str]] = {}
    for entry in request["components"]:
        roles.setdefault(entry["id"], []).extend([entry["id"]] * entry.get("count", 1))

    printed = design.printed
    holes = {name: features.holes(shape) for name, shape in printed.items()}
    all_holes = [h for group in holes.values() for h in group]

    # geometry health
    broken = [n for n, s in printed.items() if len(kernel.solids(s)) != 1 or not kernel.is_valid(s)]
    report.add("solid_validity", "印刷部品が1つの有効なソリッドである", not broken,
               ", ".join(broken), measured={n: len(kernel.solids(s)) for n, s in printed.items()})

    # T18 counts
    placed: dict[str, int] = {}
    for inst in design.instances:
        placed[inst.component_id] = placed.get(inst.component_id, 0) + 1
    wrong = {cid: (len(v), placed.get(cid, 0)) for cid, v in roles.items() if placed.get(cid, 0) != len(v)}
    report.add("component_count", "要求した個数を全て配置した", not wrong,
               f"要求と配置の不一致: {wrong}" if wrong else "", measured=placed,
               required={c: len(v) for c, v in roles.items()})

    motor = design.instance("motor")[0].component_id
    spacing = p.value(motor, "mount_hole_spacing").value
    boss = p.value(motor, "boss_diameter").value
    motor_inputs = p.evidence(f"{motor}.mount_hole_spacing", f"{motor}.shaft_offset", f"{motor}.body_diameter")

    screws = []   # (name, point on screw head seat, outward direction)
    missing, measured = [], {}
    for inst in design.instance("motor"):
        face, direction = inst.pose["face"], inst.pose["direction"]
        found = []
        for dz in (-spacing / 2, spacing / 2):
            point = (face[0], face[1], face[2] + dz)
            hole = _find_hole(all_holes, point, direction, r["m3_clearance"] - 0.2, r["m3_clearance"] + 0.2)
            if hole is None:
                missing.append(f"{inst.key} z={point[2]:.2f}")
                continue
            found.append(hole)
            head = _find_hole(all_holes, point, direction, r["m3_counterbore"] - 0.2, r["m3_counterbore"] + 0.2,
                              reach=r["motor_wall_thickness"])
            seat_x = (head.point[0] - direction[0] * head.length / 2) if head else hole.point[0]
            screws.append((f"{inst.key}:screw", (seat_x, point[1], point[2]), tuple(direction)))
        if len(found) == 2:
            measured[inst.key] = round(abs(found[1].point[2] - found[0].point[2]), 3)
    report.add("motor_mount_holes", "モータ固定穴2箇所が部品データの位置にある",
               not missing and all(abs(v - spacing) < 0.05 for v in measured.values()),
               "欠落: " + ", ".join(missing) if missing else "", measured=measured, required=spacing,
               inputs=motor_inputs)

    # controller board holes
    board = design.instance("controller")[0]
    cid = board.component_id
    if "hole_pitch_x" in p.component(cid).params:
        px, py = p.value(cid, "hole_pitch_x").value, p.value(cid, "hole_pitch_y").value
        ox, oy = p.value(cid, "hole_pattern_offset_x").value, p.value(cid, "hole_pattern_offset_y").value
        if board.pose["rotated"]:
            px, py, ox, oy = py, px, -oy, ox
        cx, cy, cz = board.pose["centre"]
        absent = []
        for sx in (-1, 1):
            for sy in (-1, 1):
                point = (cx + ox + sx * px / 2, cy + oy + sy * py / 2, cz - 0.5)
                pilot = _find_hole(all_holes, point, (0, 0, 1),
                                   r["m3_pilot"] - 0.15, r["m3_pilot"] + 0.15)
                if pilot is None:
                    absent.append((round(point[0], 2), round(point[1], 2)))
                else:
                    screws.append(("controller:screw", (point[0], point[1], cz + p.value(cid, "board_thickness").value), (0.0, 0.0, 1.0)))
        report.add("controller_holes", "制御基板の固定穴4箇所が基板の穴ピッチと一致", not absent,
                   f"欠落: {absent}" if absent else "", required=[px, py],
                   inputs=p.evidence(f"{cid}.hole_pitch_x", f"{cid}.hole_pitch_y",
                                     f"{cid}.hole_pattern_offset_x", f"{cid}.underside_height"))
    else:
        report.add("controller_holes", "制御基板の固定", Status.UNKNOWN, "基板の穴データが未登録")

    # static interference
    clashes = []
    names = list(printed)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            v = kernel.interference_volume(printed[a], printed[b])
            if v > VOLUME_EPS:
                clashes.append((a, b, round(v, 2)))
    for inst in design.instances:
        for name, shape in printed.items():
            v = kernel.interference_volume(inst.shape, shape)
            if v > VOLUME_EPS:
                clashes.append((inst.key, name, round(v, 2)))
    for i, a in enumerate(design.instances):
        for b in design.instances[i + 1:]:
            if {a.role, b.role} == {"motor", "tire"}:
                continue        # the shaft enters the wheel; see wheel_coupling
            v = kernel.interference_volume(a.shape, b.shape)
            if v > VOLUME_EPS:
                clashes.append((a.key, b.key, round(v, 2)))
    envelope_inputs = [(f"{i.component_id} envelope", _weakest(p, i.component_id)) for i in design.instances]
    report.add("interference", "部品どうし・部品と印刷物が干渉しない", not clashes,
               f"干渉(mm³): {clashes[:6]}" if clashes else "", measured=len(clashes), required=0,
               inputs=envelope_inputs)

    # tire rotating envelope (the envelope is a solid of revolution, so static = all angles)
    tire_id = design.instance("tire")[0].component_id
    nearest = math.inf
    for tire in design.instance("tire"):
        others = list(printed.items()) + [(i.key, i.shape) for i in design.instances if i.role not in ("tire", "motor")]
        for _, shape in others:
            nearest = min(nearest, kernel.min_distance(tire.shape, shape))
    report.add("tire_clearance", "タイヤ回転包絡と他の形状の隙間", nearest >= r["tire_clearance"] - 1e-6,
               measured=round(nearest, 3), required=r["tire_clearance"],
               inputs=p.evidence(f"{tire_id}.outer_diameter", f"{tire_id}.width"))

    track_measured = None
    tires = design.instance("tire")
    centres = [kernel.center_of_volume(t.shape)[0] for t in tires]
    track_measured = round(abs(centres[1] - centres[0]), 3)
    report.add("track", "トレッドが指定値と一致", abs(track_measured - request["track_mm"]) < 0.01,
               measured=track_measured, required=request["track_mm"], critical=False)

    shaft_reach = max(kernel.bbox(i.shape)[1][0] for i in design.instance("motor"))
    tire_inner = min(kernel.bbox(t.shape)[0][0] for t in tires if t.pose["side"] > 0)
    engagement = round(shaft_reach - tire_inner, 3)
    report.add("shaft_engagement", "軸がタイヤ幅内に入る長さ", engagement >= r["min_shaft_engagement"] - 1e-6,
               measured=engagement, required=r["min_shaft_engagement"],
               inputs=p.evidence(f"{motor}.shaft_length", f"{tire_id}.width"))
    report.add("wheel_coupling", "4 mm軸とホイールの結合", Status.UNKNOWN,
               "ホイール/ハブが部品ライブラリに未登録。結合部は設計していません")

    # screw tool access
    for screw_point in design.facts.get("fender_screws", []):
        screws.append(("cover:screw", tuple(screw_point), (0.0, 0.0, 1.0)))
    for screw_point in design.facts.get("split", {}).get("screws", []):
        screws.append(("split:screw", (screw_point[0], screw_point[1], screw_point[2] - 1.0), (0.0, 0.0, 1.0)))
    blocked = []
    for name, seat, direction in screws:
        start = tuple(seat[i] + 0.05 * direction[i] for i in range(3))
        tool = kernel.cylinder(start, direction, r["min_tool_diameter"] / 2, r["tool_length"])
        for label, shape in printed.items():
            # assembly order: motors and board first, covers next, tyres last
            if label.startswith("wheel_cover") and name != "cover:screw":
                continue
            if kernel.interference_volume(tool, shape) > VOLUME_EPS:
                blocked.append((name, label))
        for inst in design.instances:
            if inst.role in ("tire", "controller") and name in ("motor:screw", "cover:screw", "controller:screw"):
                continue
            if name.startswith("motor:") or inst.role == "tire":
                continue
            if name.startswith("split:") or name.startswith("controller"):
                continue        # fastened before the modules are placed
            if kernel.interference_volume(tool, inst.shape) > VOLUME_EPS:
                blocked.append((name, inst.key))
    report.add("tool_access", "ネジ頭の上に工具が入る(組立順: モータ→基板→カバー→タイヤ)", not blocked,
               f"遮蔽: {sorted(set(blocked))[:5]}" if blocked else "", measured=len(screws),
               inputs=p.evidence("rule:min_tool_diameter"))

    thin = []
    for name, shape in printed.items():
        solid = kernel.solids(shape)[0]
        thin += [(name, d, pt) for d, pt in _thin_walls(solid, holes[name], r["min_wall"])
                 if d < 7.0 and not name.startswith("wheel_cover")]
    report.add("hole_wall", f"穴の周囲に{r['min_wall']:g} mm以上の肉がある(ネジ穴・拡張穴)", not thin,
               f"{len(thin)}箇所: {thin[:3]}" if thin else "", measured=len(thin), required=r["min_wall"],
               inputs=p.evidence("rule:min_wall"))

    # T06/T07 cable pass-through
    for cable in design.cable_passes:
        w, h = cable["connector"]
        cx, cy = cable["centre"]
        z0, z1 = cable["z_range"]
        sweep = kernel.box(cx - w / 2, cy - h / 2, z0, cx + w / 2, cy + h / 2, z1)
        hits = [n for n, s in printed.items() if kernel.interference_volume(sweep, s) > VOLUME_EPS]
        hits += [i.key for i in design.instances
                 if i.role != "motor" and kernel.interference_volume(sweep, i.shape) > VOLUME_EPS]
        mid = cable["motor_id"]
        report.add(f"cable_pass_{cable['name']}", "モータ線(動力+エンコーダ)のコネクタが開口を通る", not hits,
                   f"経路を塞ぐ: {hits}" if hits else "開口の直上直下のみ検査",
                   required=[w, h], inputs=p.evidence(f"{mid}.connector_width", f"{mid}.connector_height"))
    report.add("cable_route", "線束の全経路(曲げ半径・長さ・固定)", Status.UNKNOWN,
               "モータ後端から基板端子までの経路は未検証。線径と曲げ半径が未登録")

    # ground, contact, support
    lows = {n: kernel.bbox(s)[0][2] for n, s in printed.items() if n != "caster_spacer"}
    lows.update({i.key: kernel.bbox(i.shape)[0][2] for i in design.instances if i.role not in ("tire", "caster")})
    lowest = min(lows.values())
    report.add("ground_clearance", "地上高", lowest >= r["min_ground_clearance"] - 1e-6,
               measured=round(lowest, 3), required=r["min_ground_clearance"],
               inputs=p.evidence(f"{tire_id}.outer_diameter", f"{motor}.body_diameter"))
    contact = {i.key: round(kernel.bbox(i.shape)[0][2], 3) for i in design.instances if i.role in ("tire", "caster")}
    caster_id = design.instance("caster")[0].component_id
    report.add("ground_contact", "左右タイヤとキャスターが接地", all(abs(v) < 0.01 for v in contact.values()),
               measured=contact, inputs=p.evidence(f"{caster_id}.height", f"{tire_id}.outer_diameter"))
    report.add("caster_attachment", "キャスターの固定方法", Status.UNKNOWN,
               "固定穴の寸法が未登録のため穴を作っていません(推測しない)")

    weighted = [(kernel.volume(i.shape), kernel.center_of_volume(i.shape)) for i in design.instances if i.role != "tire"]
    total = sum(w for w, _ in weighted)
    cy = sum(w * c[1] for w, c in weighted) / total
    caster_y = design.instance("caster")[0].pose["centre"][1]
    inside = min(0.0, caster_y) <= cy <= max(0.0, caster_y)
    report.add("support_balance", "重心が車輪とキャスターの支持範囲内(体積重心による目安)",
               Status.UNKNOWN if inside else Status.FAIL,
               f"体積重心 y={cy:.1f} mm(質量が未登録なので重心は未確定)", measured=round(cy, 2),
               required=sorted([0.0, caster_y]))

    if any(i.role == "line_sensor" for i in design.instances):
        sid = design.instance("line_sensor")[0].component_id
        height = round(min(kernel.bbox(i.shape)[0][2] for i in design.instance("line_sensor")), 2)
        report.add("line_sensor_mount", "ラインセンサの固定と検出高さ", Status.UNKNOWN,
                   f"下面高さ {height} mm(仮の外形)。固定穴と適正検出距離が未登録", measured=height)

    # printability
    printer = request.get("printer")
    if printer:
        limits = [p.value(printer, f"build_{n}").value for n in "xyz"]
        over = {n: [round(v, 1) for v in kernel.size(s)] for n, s in printed.items()
                if any(kernel.size(s)[i] > limits[i] + 1e-6 for i in range(3))}
        report.add("build_volume", "全部品が造形範囲に入る", not over, f"超過: {over}" if over else "",
                   required=limits, inputs=p.evidence(*(f"{printer}.build_{n}" for n in "xyz")))
    else:
        report.add("build_volume", "造形範囲", Status.UNKNOWN, "造形機が未指定")

    if request.get("max_size_mm"):
        everything = kernel.compound(list(printed.values()) + [i.shape for i in design.instances])
        actual = [round(v, 2) for v in kernel.size(everything)]
        limit = request["max_size_mm"]
        report.add("max_size", "指定された最大外形", all(actual[i] <= limit[i] + 1e-6 for i in range(3)),
                   measured=actual, required=limit)

    # symmetry of printed parts about x = 0
    if request.get("symmetry", "preferred") != "free":
        union = [s for s in printed.values()]
        total = sum(kernel.volume(s) for s in union)
        shared = 0.0
        mirrored = [kernel.mirror_x(s) for s in union]
        for original in union:
            for image in mirrored:
                shared += kernel.interference_volume(original, image)
        ratio = shared / total
        strict = request.get("symmetry") == "strict"
        result = True if ratio > 0.9999 else (False if strict else True)
        report.add("symmetry", "印刷部品の左右対称", result, f"一致率 {ratio:.4f}", measured=round(ratio, 4),
                   critical=strict)

    report.add("strength", "強度・剛性", Status.UNKNOWN, "構造解析も実機荷重試験も未実施")
    report.add("print_fit", "実機印刷での穴・すきまの適合", Status.UNKNOWN, "試し刷りと実測が必要")
    return report


def _weakest(p, component_id: str) -> str:
    """Evidence level of a component envelope: verified only if nothing used is weak."""
    used = [c for name, c in p.used.items() if name.startswith(component_id + ".")]
    for confidence in used:
        if confidence not in ("datasheet", "measured", "prototype_verified"):
            return confidence
    return used[0] if used else "unknown"
