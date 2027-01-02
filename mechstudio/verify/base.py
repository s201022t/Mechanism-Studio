"""Independent verification of a generated base.

Expected positions are recomputed here from the placement record and the
component data, then compared with features measured on the final solids. The
generator's own hole lists are not used.
"""
from __future__ import annotations

import math
from dataclasses import replace

from ..cad import features, kernel, printfiles
from ..core.verification import Report, Status
from ..design import stability
from ..design.base import Design
from . import assembly, competition, wiring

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
    probe = features.MeshProbe(solid)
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


def _check_mounted_arm(design: Design, report: Report, everything) -> None:
    if not design.extra_checks:
        return
    for check in design.extra_checks:
        report.checks.append(replace(check, id=f"arm_{check.id}", title=f"アーム単体: {check.title}"))
    own = {i.key for i in design.instance("servo")}
    own |= {n for n in design.printed if n.startswith("arm_")}
    own |= {s.name for s in design.fasteners if s.bench}
    hits = set()
    for name, shape in design.motion:
        found = everything.hit(shape, VOLUME_EPS, lambda n, s: n not in own)
        if found:
            hits.add(f"{name.split(':')[1]} <- {found}")
    low = min(kernel.bbox(shape)[0][2] for _, shape in design.motion)
    report.add("arm_on_base_motion", "搭載した状態で、可動部が全可動域で本体・車輪と干渉せず地面に触れない",
               not hits and low >= design.params.rules["min_ground_clearance"],
               "; ".join(sorted(hits)[:6]) or "刻み姿勢の検査。下の最低高さ(mm)を参照", measured=round(low, 2),
               required=design.params.rules["min_ground_clearance"])
    _check_reach(design, report, everything)
    _check_grasp(design, report, everything)
    for name, shape in design.motion:          # cables are kept out of the swept space too
        everything.add(name, shape, 99)


def _check_reach(design: Design, report: Report, everything) -> None:
    """How far the working end gets ahead of the robot, measured on the moving solids."""
    info = design.facts.get("arm")
    if not info or info["mechanism"] in ("lift", "pick"):       # the pick check places the object itself
        return
    ends = {"gripper": ("finger",), "rack": ("rack",), "slider": ("carriage",)}[info["mechanism"]]
    tips = [kernel.bbox(s)[1][1] for n, s in design.motion if n.split(":")[1].startswith(ends)]
    if not tips:
        return
    ahead = max(tips) - design.facts["outline"][3]
    wanted = info["turn"] != 180 or info["mechanism"] == "gripper"
    report.add("arm_reach", "動作端がベース前端より前に出る", ahead > 0 if wanted else Status.NOT_APPLICABLE,
               f"前端より {ahead:.1f} mm" if wanted else "横向き動作の指定", measured=round(ahead, 1), required=0,
               critical=False)


def _check_grasp(design: Design, report: Report, everything) -> None:
    """Approach, close on, and release a box standing on the floor in front of the robot."""
    info = design.facts.get("arm") or {}
    if info.get("pick"):
        _check_pick(design, report, everything, info)
        return
    jaw = info.get("jaw")
    if not jaw:
        return
    target = info.get("object")
    if not target:
        report.add("arm_grasp", "対象物への接近・把持・解放", Status.UNKNOWN, "つかむ対象の寸法(arm.object)が未指定")
        return
    width, depth, height = (float(target.get(k, 0)) for k in ("width_mm", "depth_mm", "height_mm"))
    round_one = target.get("shape") == "cylinder"
    y_mid = sum(jaw["y"]) / 2
    problems = []
    opening = 2 * (jaw["half_open"] - jaw.get("rib", 0.0))         # between the innermost faces
    if opening - width < 1.0:
        problems.append(f"対象幅 {width:g} mm は指の開き {opening:.0f} mm に合わない")
    if height < jaw["z_low"] + 3.0:
        problems.append(f"対象の高さ {height:g} mm は指の下端 {jaw['z_low']:.1f} mm に届かない")
    if round_one:
        body = kernel.cylinder((jaw["x"], y_mid, 0.05), (0, 0, 1), width / 2, height - 0.05)
    else:
        body = kernel.box(jaw["x"] - width / 2, y_mid - depth / 2, 0.05,
                          jaw["x"] + width / 2, y_mid + depth / 2, height)
    if not problems:
        reach = depth if not round_one else width
        for distance in (0.0, 2.0, 5.0, 10.0, 18.0, 30.0, reach + 45.0):    # the robot drives up to it
            hit = everything.hit(kernel.translate(body, (0, distance, 0)), VOLUME_EPS)
            if hit:
                problems.append(f"接近または解放で {hit} に当たる(手前 {distance:g} mm)")
                break
    travel, held = {}, {}
    if not problems:
        # close each jaw until it first touches the object
        sides = {}
        for name in ("arm_finger_lower", "arm_finger_upper"):
            finger = design.printed[name]
            lo, hi = kernel.bbox(finger)
            sides[name] = 1 if (lo[0] + hi[0]) / 2 < jaw["x"] else -1
            move = lambda t: kernel.translate(finger, (sides[name] * t, 0, 0))
            if kernel.interference_volume(move(jaw["stroke"]), body) <= 1e-4:
                problems.append(f"{name} が閉じても対象に触れない")
                continue
            low, high = 0.0, jaw["stroke"]
            for _ in range(10):
                middle = (low + high) / 2
                low, high = (low, middle) if kernel.interference_volume(move(middle), body) > 1e-4 else (middle, high)
            travel[name] = high
            held[name] = move(high)
        if len(travel) == 2 and abs(travel["arm_finger_lower"] - travel["arm_finger_upper"]) > 0.2:
            problems.append("左右の指が同時に対象へ届かない")
    report.add("arm_grasp", "対象物へ接近し、挟んで、開いて離れる形状上の成立", not problems,
               "; ".join(problems) or "直線接近。把持力と滑り、持上げは含まない",
               measured={"object": [width, depth, height], "shape": "cylinder" if round_one else "box",
                         "jaw_travel": {k: round(v, 2) for k, v in travel.items()}})
    if not problems:
        # carried posture: jaws closed on it. Can it slide out forwards or backwards without moving a jaw?
        blocked = all(any(kernel.interference_volume(f, kernel.translate(body, (0, d, 0))) > 1e-4
                          for f in held.values()) for d in (-1.5, 1.5))
        report.add("arm_carry", "運搬姿勢で対象が前後にも形で止まる", True if blocked else Status.UNKNOWN,
                   "指のリブが前後1.5 mmの移動を止める。傾き・持上げ・走行の振動は未検査" if blocked
                   else "平らな面で挟むため前後は摩擦だけで保持する。実機確認が必要", critical=False)
    report.add("arm_grip_force", "把持力と対象の保持", Status.UNKNOWN, "サーボトルク、指の剛性、摩擦が未登録")


def _check_pick(design: Design, report: Report, everything, info: dict) -> None:
    """Drive up to the object, close, raise it, set it down, open and drive away, on the whole robot."""
    from ..design.pick import object_solid            # only the shape of the object

    target, pick = info.get("object"), info["pick"]
    if not target:
        report.add("arm_grasp", "対象物の取得・持上げ・解放", Status.UNKNOWN, "つかむ対象の寸法(arm.object)が未指定")
        return
    at = pick["object_at"]
    moving = set(pick["carried"]) | set(pick["screws"]) | {pick["servo"]}
    shapes = {name: shape for name, shape, *_ in everything.items if not name.startswith("motion:")}
    fixed = {n: s for n, s in shapes.items() if n not in moving}
    low = {n: kernel.translate(s, pick["low"]) for n, s in shapes.items() if n in moving}

    def stands(dx=0.0, dy=0.0, dz=0.0):
        return object_solid(target, (at[0] + dx, at[1] + dy, at[2]), lifted=dz, axis="y")

    def first_hit(body, parts):
        return next((n for n, s in parts.items() if kernel.interference_volume(body, s) > VOLUME_EPS), None)

    problems = []
    if abs(at[2]) > 0.1:
        problems.append(f"対象が置かれる高さが床と {at[2]:.1f} mm ずれている")
    far = float(target.get("depth_mm", target["width_mm"])) + 25.0
    for distance in (far, 30.0, 18.0, 10.0, 5.0, 2.0, 0.0):         # the robot drives up to it, and away
        hit = first_hit(stands(dy=distance), {**fixed, **low})
        if hit:
            problems.append(f"接近または離脱で {hit} に当たる(手前 {distance:g} mm)")
            break
    jaws = []
    for name in ("arm_finger_lower", "arm_finger_upper"):
        way = pick["close"][name]
        jaw = kernel.translate(low[name], tuple(c * pick["travel"] for c in way))
        jaws.append((name, way, jaw))
        if kernel.interference_volume(jaw, stands()) > 0.5:
            problems.append(f"{name} が閉じると対象に食い込む")
        if kernel.interference_volume(kernel.translate(jaw, tuple(c * 0.4 for c in way)), stands()) <= 1e-4:
            problems.append(f"{name} が閉じても対象に触れない")
    top = [0.0, 0.0, 0.0]
    for shift in pick["raised"]:
        hit = first_hit(stands(*shift), fixed)
        if hit:
            problems.append(f"持ち上げ中に対象が {hit} に当たる")
            break
        top = shift
    report.add("arm_grasp", "対象物へ接近し、挟み、持ち上げ、下ろして開き、離れる形状上の成立", not problems,
               "; ".join(problems) or "刻み点のみの検査。下ろすときは持ち上げの逆の経路",
               measured={"object": [target.get("width_mm"), target.get("depth_mm"), target.get("height_mm")],
                         "jaw_travel": round(pick["travel"], 2), "raised_mm": round(top[2], 2)})
    if not problems:
        held = all(any(kernel.interference_volume(jaw, stands(dy=d)) > 1e-4 for _, _, jaw in jaws)
                   for d in (-1.5, 1.5))
        report.add("arm_carry", "運搬中に対象が前後にも形で止まる", True if held else Status.UNKNOWN,
                   "指の縦リブが前後1.5 mmの移動を止める。上下は摩擦だけ" if held else "摩擦だけで保持する",
                   critical=False)
    report.add("arm_grip_force", "把持力と対象の保持", Status.UNKNOWN,
               "持ち上げた対象は指の摩擦だけで支える。サーボトルク、指の剛性、摩擦が未登録")


SUPPORT_FREE = 400.0     # mm2 hanging steeper than 45 degrees that holes and short bridges account for


def _check_print_support(design: Design, report: Report) -> None:
    """How much of each printed part hangs in the air in the orientation it is exported in.

    A slicer reports success without supports even for a floor standing on two pins,
    so the area is measured here. Above the allowance the part needs supports or a
    redesign: left unverified, never passed.
    """
    shapes, _ = printfiles.oriented(design.printed, tuple(design.facts.get("print_flipped", ())))
    areas = {name: round(printfiles.overhang(*printfiles.welded(shape))[0]) for name, shape in shapes.items()}
    worst = {n: a for n, a in areas.items() if a > SUPPORT_FREE}
    design.overhang_mm2 = sum(areas.values())
    report.add("print_support", "サポートなしで印刷できる向きである",
               Status.UNKNOWN if worst else Status.PASS,
               "下向き面が多い(mm²): " + ", ".join(f"{n} {a}" for n, a in worst.items()) if worst else "",
               measured=areas, required=SUPPORT_FREE)


def _check_controller_level(design: Design, report: Report) -> None:
    """The controller board lies parallel to the ground, component side up (owner, 2027-01-02).

    Measured on the placed solid against the part record, not read from the layout:
    flat means the board's thickness direction is the vertical one.
    """
    p, bad = design.params, []
    for board in design.instance("controller"):
        cid = board.component_id
        if "board_x" not in p.component(cid).params:
            continue
        thick = p.get(cid, "board_thickness") + p.get(cid, "component_height")
        across = sorted((p.get(cid, "board_x"), p.get(cid, "board_y")))
        size = kernel.size(board.shape)
        if abs(size[2] - thick) > 0.05 or any(abs(a - b) > 0.05 for a, b in zip(sorted(size[:2]), across)):
            bad.append(f"{board.key}: {size[0]:.1f}×{size[1]:.1f}×{size[2]:.1f} mm")
        frame = board.pose.get("frame")
        if frame and max(abs(a - b) for a, b in zip(frame[3], (0.0, 0.0, 1.0))) > 1e-6:
            bad.append(f"{board.key}: 部品面の向きが真上でない")
    report.add("controller_level", "制御基板が地面と平行で部品面が上", not bad, "; ".join(bad))


def verify(design: Design) -> Report:
    report = Report()
    p, r, request = design.params, design.params.rules, design.request
    roles: dict[str, list[str]] = {}
    for entry in request["components"]:
        if entry.get("count", 1):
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
    _check_controller_level(design, report)
    _check_print_support(design, report)
    report.add("component_count", "要求した個数を全て配置した", not wrong,
               f"要求と配置の不一致: {wrong}" if wrong else "", measured=placed,
               required={c: len(v) for c, v in roles.items()})

    motor = design.instance("motor")[0].component_id
    spacing = p.value(motor, "mount_hole_spacing").value
    boss = p.value(motor, "boss_diameter").value
    motor_inputs = p.evidence(f"{motor}.mount_hole_spacing", f"{motor}.shaft_offset", f"{motor}.body_diameter",
                              f"{motor}.mount_thread")
    screw_hole = p.value(motor, "mount_thread").value + 0.4

    missing, measured = [], {}
    for inst in design.instance("motor"):
        face, direction = inst.pose["face"], inst.pose["direction"]
        found = []
        across = inst.pose["plug"]            # the holes lie at right angles to the plug
        along = (0.0, 1.0, 0.0) if abs(across[2]) > 0.5 else (0.0, 0.0, 1.0)
        for sign in (-1, 1):
            point = tuple(face[i] + sign * spacing / 2 * along[i] for i in range(3))
            hole = _find_hole(all_holes, point, direction, screw_hole - 0.2, screw_hole + 0.2)
            if hole is None:
                missing.append(f"{inst.key} y={point[1]:.2f} z={point[2]:.2f}")
                continue
            found.append(hole)
        if len(found) == 2:
            measured[inst.key] = round(sum((found[1].point[i] - found[0].point[i]) * along[i] for i in range(3)), 3)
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
        # the board's own frame: origin on its underside, u and v along it, w out of the component side
        origin, ex, ey, ez = board.pose.get("frame") or ((cx, cy, cz), (1, 0, 0), (0, 1, 0), (0, 0, 1))
        absent = []
        for sx in (-1, 1):
            for sy in (-1, 1):
                u, v = ox + sx * px / 2, oy + sy * py / 2
                point = tuple(origin[i] + u * ex[i] + v * ey[i] - 0.5 * ez[i] for i in range(3))
                pilot = _find_hole(all_holes, point, tuple(ez),
                                   r["m3_pilot"] - 0.15, r["m3_pilot"] + 0.15)
                if pilot is None:
                    absent.append((round(point[0], 2), round(point[1], 2)))
        report.add("controller_holes", "制御基板の固定穴4箇所が基板の穴ピッチと一致", not absent,
                   f"欠落: {absent}" if absent else "", required=[px, py],
                   inputs=p.evidence(f"{cid}.hole_pitch_x", f"{cid}.hole_pitch_y",
                                     f"{cid}.hole_pattern_offset_x", f"{cid}.underside_height"))
    else:
        report.add("controller_holes", "制御基板の固定", Status.UNKNOWN, "基板の穴データが未登録")

    # static interference, including screws and straps
    everything, screw_shapes = assembly.bodies_of(design)
    roles_by_key = {i.key: i.role for i in design.instances}
    clashes = []
    items = everything.items
    for index, (a, shape_a, _, lo_a, hi_a) in enumerate(items):
        for b, shape_b, _, lo_b, hi_b in items[index + 1:]:
            if any(hi_a[i] <= lo_b[i] or hi_b[i] <= lo_a[i] for i in range(3)):
                continue
            if _intended_overlap(a, b, roles_by_key):
                continue
            v = kernel.interference_volume(shape_a, shape_b)
            if v > VOLUME_EPS:
                clashes.append((a, b, round(v, 2)))
    envelope_inputs = [(f"{i.component_id} envelope", _weakest(p, i.component_id)) for i in design.instances]
    report.add("interference", "部品・印刷物・ネジ・ストラップが干渉しない", not clashes,
               f"干渉(mm³): {clashes[:6]}" if clashes else "", measured=len(clashes), required=0,
               inputs=envelope_inputs)

    # rotating envelope: tyre and printed wheel are solids of revolution about the axle
    tire_id = design.instance("tire")[0].component_id
    rotating = [(i.key, i.shape) for i in design.instance("tire")]
    rotating += [(n, s) for n, s in printed.items() if n.startswith("wheel_") and not n.startswith("wheel_cover")]
    rotating += [(i.key, i.shape) for i in design.instance("coupler")]
    nearest = math.inf
    for _, moving in rotating:
        nearest = everything.nearest(moving, lambda name, stage: not (
            name.startswith(("tire:", "motor:")) or name.startswith("wheel_") and not name.startswith("wheel_cover")),
            nearest)
    report.add("tire_clearance", "タイヤ・ホイール回転包絡と固定物の隙間", nearest >= r["tire_clearance"] - 1e-6,
               measured=round(nearest, 3), required=r["tire_clearance"],
               inputs=p.evidence(f"{tire_id}.outer_diameter", f"{tire_id}.width", f"{tire_id}.inner_diameter"))

    track_measured = None
    tires = design.instance("tire")
    centres = [sum(corner[0] for corner in kernel.bbox(t.shape)) / 2 for t in tires]   # the hub is off-centre
    track_measured = round(abs(centres[1] - centres[0]), 3)
    report.add("track", "トレッドが指定値と一致", abs(track_measured - request["track_mm"]) < 0.01,
               measured=track_measured, required=request["track_mm"], critical=False)

    shaft_reach = max(kernel.bbox(i.shape)[1][0] for i in design.instance("motor"))
    hub = printed.get("wheel_right") or next(i.shape for i in design.instance("coupler") if i.key == "wheel_right")
    bore_start = kernel.bbox(hub)[0][0]
    engagement = round(shaft_reach - bore_start, 3)
    report.add("shaft_engagement", "軸がホイールのハブに入る長さ", engagement >= r["min_shaft_engagement"] - 1e-6,
               measured=engagement, required=r["min_shaft_engagement"],
               inputs=p.evidence(f"{motor}.shaft_length", f"{tire_id}.width"))

    assembly.check_wheel_keying(design, report, p.evidence(f"{motor}.shaft_diameter", f"{motor}.dflat_thickness"))
    assembly.check_retention(design, report, everything)
    assembly.check_fasteners(design, report)
    assembly.check_tool_access(design, report, everything)
    assembly.check_insertion(design, report, everything)
    _check_mounted_arm(design, report, everything)

    thin = []
    for name, shape in printed.items():
        solid = kernel.solids(shape)[0]
        thin += [(name, d, pt) for d, pt in _thin_walls(solid, holes[name], r["min_wall"])
                 if d < 7.0 and not (name.startswith("wheel_") and not name.startswith("wheel_cover"))]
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
    wiring.check_routes(design, report, everything)
    plug = design.instance("motor")[0].pose["plug"]
    report.add("motor_plug_envelope", "モータ端子の胴からの張り出しと線の曲げが収まる", Status.UNKNOWN,
               f"端子は固定穴に直角に出ます(この案は{'上' if plug[2] > 0 else '下' if plug[2] < 0 else '前' if plug[1] > 0 else '後ろ'}向き)。"
               "張り出し量と曲げ半径は未実測で、仮の寸法で空間を確保しています")

    # ground, contact, support
    lows = {n: kernel.bbox(s)[0][2] for n, s in printed.items()     # the wheels touch the ground by design
            if not (n.startswith("wheel_") and not n.startswith("wheel_cover"))}
    lows.update({i.key: kernel.bbox(i.shape)[0][2] for i in design.instances
                 if i.role not in ("tire", "caster", "coupler")})
    lowest = min(lows.values())
    report.add("ground_clearance", "地上高", lowest >= r["min_ground_clearance"] - 1e-6,
               measured=round(lowest, 3), required=r["min_ground_clearance"],
               inputs=p.evidence(f"{tire_id}.outer_diameter", f"{motor}.body_diameter"))
    contact = {i.key: round(kernel.bbox(i.shape)[0][2], 3) for i in design.instances if i.role in ("tire", "caster")}
    caster_id = design.instance("caster")[0].component_id
    report.add("ground_contact", "左右タイヤと全キャスターが接地", all(abs(v) < 0.01 for v in contact.values()),
               measured=contact, inputs=p.evidence(f"{caster_id}.height", f"{tire_id}.outer_diameter"))

    stable = stability.evaluate(design)
    design.stability = stable
    every_mass_known = stable["measured_parts"] == stable["parts"]
    mass_text = f"質量 {stable['mass_g'][0]}〜{stable['mass_g'][1]} g(実測 {stable['measured_parts']}/{stable['parts']} 点)"
    report.add("support_balance", "重心が車輪とキャスターの支持範囲内(静止時)",
               Status.FAIL if stable["tips"] else
               (Status.PASS if every_mass_known and stable["margin_mm"] > 0 else Status.UNKNOWN),
               f"最悪の転倒余裕 {stable['margin_mm']:.1f} mm。{mass_text}"
               + (f"。アーム{stable['arm_poses']}姿勢と対象物{stable['object_g']:g} gを含む(荷なし {stable['empty_margin_mm']:.1f} mm)"
                  if stable["arm_poses"] else "。搬送物の質量か姿勢がないため、荷を持った状態は未評価" if design.request.get("arm") else ""), measured=stable["margin_mm"], required=0.0)
    limits = stable["tip_limit_ms2"]
    report.add("dynamic_stability", "急発進・急停止・旋回で倒れない", Status.UNKNOWN,
               f"倒れない加速度の上限: 急発進 {limits['forward_start']}、急停止 {limits['sudden_stop']}、"
               f"旋回 {min(limits['turn_left'], limits['turn_right'])} m/s²。走行時の加速度は未指定",
               measured=limits)
    if len(design.instance("caster")) > 1:
        report.add("caster_contact", "全ての接地点が同時に床に触れる", Status.UNKNOWN,
                   "接地点が3点を超えると、取付の高さの差で駆動輪が浮くことがあります。実物で確認してください")

    _check_breadboard(design, report)

    if any(i.role == "line_sensor" for i in design.instances):
        sid = design.instance("line_sensor")[0].component_id
        height = round(min(kernel.bbox(i.shape)[0][2] for i in design.instance("line_sensor")), 2)
        report.add("line_sensor_height", "ラインセンサの検出高さが適正", Status.UNKNOWN,
                   f"下面高さ {height} mm。適正な検出距離と検出面の位置が未登録", measured=height)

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
        union = [s for n, s in printed.items() if not n.startswith("arm_")]
        total = sum(kernel.volume(s) for s in union)
        shared = _shared_with_mirror(union)
        ratio = shared / total
        strict = request.get("symmetry") == "strict"
        result = True if ratio > 0.9999 else (False if strict else True)
        report.add("symmetry", "印刷部品の左右対称", result, f"一致率 {ratio:.4f}", measured=round(ratio, 4),
                   critical=strict)

    competition.check(design, report)
    report.add("strength", "強度・剛性", Status.UNKNOWN, "構造解析も実機荷重試験も未実施")
    report.add("print_fit", "実機印刷での穴・すきまの適合", Status.UNKNOWN, "試し刷りと実測が必要")
    return report


def _shared_with_mirror(union: list) -> float:
    """Total volume the parts share with the mirror images of all of them (about x = 0).

    Part a against the image of b is the mirror image of b against the image of
    a, so each pair is worked out once. A part across the centre line against its
    own image is likewise twice its right half against the image of its left
    half, which spares the kernel most of the faces.
    """
    mirrored = [kernel.mirror_x(s) for s in union]
    shared = 0.0
    for i, part in enumerate(union):
        (x0, y0, z0), (x1, y1, z1) = kernel.bbox(part)
        if x0 < -1e-3 and x1 > 1e-3:
            right = kernel.common(part, kernel.box(0, y0 - 1, z0 - 1, x1 + 1, y1 + 1, z1 + 1))
            left = kernel.common(part, kernel.box(x0 - 1, y0 - 1, z0 - 1, 0, y1 + 1, z1 + 1))
            shared += 2 * kernel.interference_volume(right, kernel.mirror_x(left))
        else:
            shared += kernel.interference_volume(part, mirrored[i])
        for image in mirrored[i + 1:]:
            shared += 2 * kernel.interference_volume(part, image)
    return shared


def _intended_overlap(a: str, b: str, roles: dict) -> bool:
    """Overlaps that are part of the design and are checked elsewhere."""
    for first, second in ((a, b), (b, a)):
        if roles.get(first) == "motor" and (roles.get(second) in ("tire", "coupler") or second.startswith("motor_")):
            return True            # shaft inside the wheel; screw threaded into the motor
        if first.startswith("controller:screw") and roles.get(second) == "controller":
            return True            # the screw passes through the board's hole
        if roles.get(first) == "coupler" and second.startswith(first + ":"):
            return True            # its own screws thread into the bought part
    return False


def _check_breadboard(design: Design, report: Report) -> None:
    """Parts plugged into the breadboard stay inside it; their pins are not checked."""
    info = design.facts.get("breadboard") or {}
    if not info.get("mounted") and not info.get("not_mounted"):
        return
    by_key = {i.key: i for i in design.instances}
    outside = []
    for key in info.get("mounted", []):
        child = by_key[key]
        lo, hi = kernel.bbox(child.shape)
        base_lo, base_hi = kernel.bbox(by_key[child.pose["on"]].shape)
        if lo[0] < base_lo[0] - 1e-6 or hi[0] > base_hi[0] + 1e-6 or lo[1] < base_lo[1] - 1e-6 \
                or hi[1] > base_hi[1] + 1e-6 or lo[2] < base_hi[2] - 1e-6:
            outside.append(key)
    left = info.get("not_mounted", [])
    report.add("breadboard_mount", "ブレッドボードに載る基板が外形内に重ならず載る", not outside,
               (f"はみ出し: {outside}。" if outside else "")
               + (f"載らないため別固定: {', '.join(left)}" if left else ""), measured=len(info.get("mounted", [])))
    if info.get("mounted"):
        report.add("header_fit", "基板のピンヘッダがブレッドボードの穴に合う", Status.UNKNOWN,
                   "ヘッダの位置・列数・高さが未登録(実物で確認が必要): " + ", ".join(info["mounted"]))


def _weakest(p, component_id: str) -> str:
    """Evidence level of a component envelope: verified only if nothing used is weak."""
    used = [c for name, c in p.used.items() if name.startswith(component_id + ".")]
    for confidence in used:
        if confidence not in ("datasheet", "measured", "prototype_verified"):
            return confidence
    return used[0] if used else "unknown"
