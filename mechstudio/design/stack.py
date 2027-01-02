"""Stacked frame: motors across the axle, the other large parts placed around them.

Printed parts:

- ``base_plate``: the floor. Its top face is flat, so it prints upside down with
  the battery trough, the caster pads and the sensor pedestals standing up.
- ``frame_left`` / ``frame_right``: motor mounting wall, wheel cover and side wall
  in one. Every feature grows from the inner face, so each prints lying on it.
- ``controller_deck`` (frame "box"), or ``controller_deck`` and
  ``controller_deck_rear`` (frame "beam"): the crosswise members over the motors.
- ``motor_partition``: the thin wall between the backs of the motors.

The controller always lies flat on the deck over the motors: the owner ruled out
standing or tilted boards (2027-01-02), and ``verify.base`` checks it on its own.
The other large parts are placed independently of each other:

- battery (``battery``): stood on its long edge between the motors ("edge": as
  far forward as the robot already reaches; "edge_mid": centred on the axle),
  lying lengthwise between them ("rear"/"front", when the gap allows it),
  crosswise behind them in a recessed tray, or ahead of them on rails;
- small boards (``boards``): on the deck, to the front or rear;
- casters (``caster``): behind the axle, ahead of it or both;
- motor plugs (``plug``): front, rear or up, with the mounting holes turned to
  match.

Robots with an arm are left to the plate arrangement.

Coordinates as in ``base``: X right, Y forward, Z up, ground at z = 0, axle at y = 0.
"""
from __future__ import annotations

import math
from dataclasses import replace
from types import SimpleNamespace

from ..cad import kernel
from . import base, fixtures, frame, outline, ports, wiring
from .fixtures import Fastener, Fixing, hexagon
from .params import DesignError

WALL_HALF = 30.0        # half length of a side wall
SCREW_Y = 22.0          # floor and deck screws in a side wall
TROUGH_T = 1.6          # walls of the battery trough
LEDGE_IN = 2.5          # how far its two ledges reach in under the battery
TROUGH_FLOOR = 10.4     # the battery stands at this height: under the motor plugs, above the sensor plugs
DECK_T = 3.0
CASTER_SHIMS = 2        # 0.5 mm M8 washers under each screwed-in caster, its height adjustment
NOSE = 11.0             # room ahead of a pack on its edge for the cap that holds its front end
CAP_IN = 7.0            # how far that cap reaches back over the pack
SENSOR_AHEAD = 72.0     # front end of the line sensors; their optics then sit about 70 mm ahead of the axle
WASHER_T, WASHERS = 0.5, 2
FLOOR_PLATE = 3.0       # floor thickness unless the request sets plate_thickness: the side walls stiffen it
EDGE = 0.6              # floor and deck stand this far out of the side walls, round the screw holes
PARTITION_T = 0.8       # wall between the motors: thin, it carries nothing
BETWEEN = ("rear", "front")   # battery lying flat between the motors
EDGE_ON = ("edge", "edge_mid")   # battery stood on its long edge between the motors


def layouts() -> list[dict]:
    """Discrete arrangements of the stacked frame, in a stable order."""
    result = []
    for kind in ("box", "beam"):
        for battery in ("edge", "edge_mid", "behind", "ahead", "rear", "front"):
            for boards in ("front", "rear", "floor"):
                if boards == "floor" and battery not in EDGE_ON:
                    continue                      # the floor behind the motors is free only then
                for caster in ("rear", "front", "split"):
                    result.append({"frame": kind, "battery": battery, "boards": boards, "caster": caster})
    return result


def caster_rows(count: int, where: str) -> tuple[int, int]:
    """(behind the axle, ahead of it). A row holds two mirrored pairs and one on the centre line."""
    if where == "split":                  # a pair behind leaves the way out of a pack behind the motors free
        rear = 1 if count <= 2 else 2
        return (rear, count - rear) if count > 1 else (1, 0)
    first = min(count, 4)
    return (first, count - first) if where == "rear" else (count - first, first)


def _box(x0, y0, x1, y1, z0, z1):
    return kernel.box(min(x0, x1), min(y0, y1), z0, max(x0, x1), max(y0, y1), z1)


def _rect(x0, y0, x1, y1):
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def _overlap(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


PLUG_STRIP = 6.0        # half width kept free in front of a plug on a board edge, with its wire


def _beside_plugs(p, controller: str, side: float, rows: list, half: float) -> float | None:
    """The smallest sideways shift that puts every board clear of the plugs on that edge."""
    face = "+y" if side > 0 else "-y"
    strips = [(port["at"][0] - PLUG_STRIP, port["at"][0] + PLUG_STRIP)
              for port in p.component(controller).ports if port.get("face") == face]
    for step in range(int(2 * half) + 1):
        for shift in ((0.0,) if not step else (-step * 0.5, step * 0.5)):
            edges = [(x + shift - item.size[0] / 2, x + shift + item.size[0] / 2) for item, x, _ in rows]
            if all(-half <= a and b <= half and all(b <= lo or a >= hi for lo, hi in strips) for a, b in edges):
                return shift
    return None


def generate(request: dict, library: dict, layout: dict, plan_only: bool = False):
    p = base.make_params(request, library)
    roles = base.selection(request, p)
    r = p.rules
    motor, tire = roles["motor"][0], roles["tire"][0]
    controller, battery, caster = roles["controller"][0], roles["battery"][0], roles["caster"][0]

    body_d = p.get(motor, "body_diameter")
    motor_len = p.get(motor, "gear_length") + p.get(motor, "motor_length")
    spacing = p.get(motor, "mount_hole_spacing")
    boss_d = p.get(motor, "boss_diameter")
    thread = p.get(motor, "mount_thread")
    shaft_l = p.get(motor, "shaft_length")
    conn = [p.get(motor, f"connector_{n}") for n in ("width", "height", "depth")]
    wheel_d, wheel_w = p.get(tire, "outer_diameter"), p.get(tire, "width")
    rim_d = p.get(tire, "inner_diameter")
    caster_h, caster_d = p.get(caster, "height"), p.get(caster, "body_diameter")
    threaded = "thread_diameter" in p.component(caster).params
    thread_d = p.get(caster, "thread_diameter") if threaded else 0.0
    thread_l = p.get(caster, "thread_length") if threaded else 0.0
    track = request.get("track_mm")
    if not isinstance(track, (int, float)) or isinstance(track, bool) or not 40 <= track <= 600:
        raise DesignError("トレッド(track_mm)は 40〜600 mm で指定してください", "missing_input", ["track_mm"])

    rear_count, front_count = caster_rows(len(roles["caster"]), layout["caster"])
    if layout["caster"] == "split" and not (rear_count and front_count):
        raise DesignError("キャスター1個は前後に分けられません", "no_solution")
    between = layout["battery"] in BETWEEN
    on_edge = layout["battery"] in EDGE_ON
    seat = layout.get("controller", "top")
    if seat != "top":
        raise DesignError("制御基板は地面と平行に置きます。立てる配置は使えません", "no_solution")
    spot = layout["battery"]
    if request.get("arm"):
        raise DesignError("この骨格はアームを載せられません(天板は制御基板が使います)", "no_solution")
    if spot not in ("behind", "ahead", *BETWEEN, *EDGE_ON):
        raise DesignError("この骨格にない電池の位置です", "no_solution")
    controller_item = base._footprint(p, controller, "controller", 0)
    pack = base._footprint(p, battery, "battery", 0)
    boards = [base._footprint(p, cid, "board", i) for i, cid in enumerate(roles.get("board", []))]
    sensors = [base._footprint(p, cid, "line_sensor", i) for i, cid in enumerate(roles.get("line_sensor", []))]
    pitch = request.get("line_sensor_pitch_mm")
    if sensors and not isinstance(pitch, (int, float)):
        p.missing.append("line_sensor_pitch_mm")
    p.require_complete()

    # ---- what this frame can carry ---------------------------------------
    if p.get(motor, "shaft_offset") != 0:
        raise DesignError("off-centre gearmotor shafts are not supported yet", "geometry")
    if thread not in fixtures.SCREWS:
        raise DesignError(f"motor screw M{thread:g} is not supported (M3 or M2.5)", "no_solution")
    if "hole_pitch_x" not in p.component(controller).params:
        raise DesignError("中央積層の骨格は、固定穴のある制御基板が必要です", "no_solution")
    if any(s.fixing != "screwed_nut" for s in sensors):
        raise DesignError("中央積層の骨格は、ネジ固定のラインセンサが必要です", "no_solution")
    hole_px, hole_py = p.get(controller, "hole_pitch_x"), p.get(controller, "hole_pitch_y")
    offset_x = p.get(controller, "hole_pattern_offset_x")
    offset_y = p.get(controller, "hole_pattern_offset_y")
    lift = controller_item.lift

    clearance, head_d, head_h, counterbore = fixtures.SCREWS[thread]
    if thread == 3.0:
        clearance, head_h, counterbore = r["m3_clearance"], r["m3_head_height"], r["m3_counterbore"]
    axis_z = wheel_d / 2
    plate_t = r["plate_thickness"] if "plate_thickness" in request.get("rules", {}) else FLOOR_PLATE
    plate_top = axis_z - body_d / 2 - 0.5
    plate_bottom = plate_top - plate_t
    wall_t = r["motor_wall_thickness"]
    tire_inner = track / 2 - wheel_w / 2
    wall_outer = tire_inner - (base.wheel.LIP_W + r["tire_clearance"] + 0.5)
    face_x = wall_outer - wall_t
    half_w = wall_outer
    plate_half = wall_outer + EDGE
    motor_gap = 2 * (face_x - motor_len)

    floor_z = TROUGH_FLOOR - LEDGE_IN        # the lowest point of the trough
    if floor_z < r["min_ground_clearance"] + fixtures.STRAP_T:
        raise DesignError("電池の溝が最低地上高を下回ります", "no_solution")
    across_w = pack.size[1] / 2 + fixtures.FIT + TROUGH_T
    if between and motor_gap < 2 * across_w + 0.5:
        raise DesignError(f"モータの間 {motor_gap:.1f} mm に電池が入りません(トレッドを "
                          f"{2 * across_w + 0.5 - motor_gap:.1f} mm 以上広げてください)", "no_solution")
    if on_edge and motor_gap < pack.size[2] + 2 * fixtures.FIT:
        raise DesignError(f"モータの間 {motor_gap:.1f} mm に立てた電池が入りません(トレッドを "
                          f"{pack.size[2] + 2 * fixtures.FIT - motor_gap:.1f} mm 以上広げてください)", "no_solution")
    plug = base.motor_plug(request, layout, "rear" if spot == "ahead" else "front")
    # the plugs are inside the 56.5 mm motor: only the cans and the partition must not meet
    if motor_gap < (1.0 if between or on_edge else PARTITION_T + 1.0):
        raise DesignError(f"モータの間 {motor_gap:.1f} mm に隔壁が入りません", "no_solution")
    if plug == "down" and axis_z - body_d / 2 - conn[2] < plate_top:
        raise DesignError("下向きの端子は床板に当たります", "no_solution")
    if plate_bottom < max(caster_h, r["min_ground_clearance"]):
        raise DesignError("caster height exceeds the plate underside", "no_solution")
    if threaded and caster_h + thread_l < plate_bottom + 4.0:
        raise DesignError("キャスターのねじが床に届きません", "no_solution")
    if "hex_flats" in p.component(tire).params:
        seat_depth, hex_depth = p.get(tire, "hex_seat_depth"), p.get(tire, "hex_depth")
        if not face_x + shaft_l + 3.0 <= tire_inner + seat_depth + hex_depth - 4.0:
            raise DesignError("the coupler cannot hold the axle screw beyond the motor shaft", "no_solution")
    if not 2 * (base.wheel.HUB_R + base.wheel.RIM_T + 2) < rim_d < wheel_d - 2 * base.wheel.LIP_H:
        raise DesignError(f"rim diameter {rim_d:g} mm cannot be printed inside a {wheel_d:g} mm tyre", "geometry")

    holes_xy = [(offset_x + sx * hole_px / 2, offset_y + sy * hole_py / 2) for sx in (-1, 1) for sy in (-1, 1)]
    screw_x = face_x + 2.5
    if max(abs(x) for x, _ in holes_xy) + 5.0 > screw_x - 4.0:
        raise DesignError("制御基板の固定穴が左右の側壁に届く幅です(トレッドを広げてください)", "no_solution")

    # ---- the small boards -------------------------------------------------
    host = next((b for b in boards if p.component(b.component_id).category == "breadboard"), None)
    mounted, not_mounted = [], []
    if host is not None and request.get("breadboard_mount", True):
        modules = sorted((b for b in boards if p.component(b.component_id).category in ("sensor", "adc")),
                         key=lambda b: (-b.size[0] * b.size[1], b.key))
        mounted, not_mounted = base._on_breadboard(host, modules, r["module_gap"])
        boards = [b for b in boards if all(b is not child for child, _, _ in mounted)]
    shelf_side = 1.0 if layout["boards"] == "front" else -1.0
    on_floor = layout["boards"] == "floor"               # on the floor behind the motors, under the deck
    if on_floor and (not on_edge or request.get("symmetry") == "strict"):
        raise DesignError("小基板を床に置くのは、電池を立てた非対称の配置だけです", "no_solution")

    # ---- line sensors and where the battery ends ---------------------------
    behind_board = 15.4                          # the pedestal of a sensor reaches this far back
    board_length = max([s.size[1] for s in sensors], default=0.0)          # board and header pins
    sensor_front, sensor_places, span = 0.0, [], 0.0
    if sensors:
        if len({s.component_id for s in sensors}) > 1:
            raise DesignError("all line sensors must be the same part", "no_solution")
        width = sensors[0].size[0] + 2 * (r["min_wall"] + fixtures.FIT / 2)
        if len(sensors) > 1 and pitch < width + 0.5:
            raise DesignError("line sensors overlap at this pitch", "no_solution")
        span = pitch * (len(sensors) - 1) + width
        if span > 2 * half_w:
            raise DesignError("line sensor array is wider than the base", "no_solution")
    # how near to the axle something standing on the floor may start on each side
    def near(side: float) -> float:
        room = body_d / 2 + TROUGH_T + fixtures.SLOT_W + 1.0    # a strap comes up beside the motor cans
        if base.PLUGS[plug][1] == side:
            room = max(room, body_d / 2 + conn[2] + 1.0)        # the motor plugs reach out this way
        return room

    column = {-1.0: near(-1.0), 1.0: near(1.0)}      # first free distance from the axle
    if between:
        trough_front = pack.size[0] / 2 + (-12.0 if spot == "rear" else 6.0)
        pack_front = trough_front - fixtures.FIT
        pack_back = pack_front - pack.size[0]
        front_reach = trough_front + TROUGH_T
        half_x = pack.size[1] / 2
        pack_z = TROUGH_FLOOR
    elif on_edge:
        # stood on its long edge: as narrow as the pack gets, clear of the floor and
        # of anything standing up from it; its place along Y is settled below
        front_reach = body_d / 2
        half_x = pack.size[2] / 2
        studs = caster_h + thread_l if threaded else plate_top
        # a caster on the centre line has its stud under the pack
        pack_z = max(plate_top, studs + 0.4 if rear_count % 2 or front_count % 2 else plate_top)
        # straps cross the floor just outside the motor cans and their plugs
        # one strap behind the motors; the front end is held by a screwed cap, so that
        # nothing crosses the corridor of the motor leads ahead
        strap_y = -(body_d / 2 + 7.0 + (conn[2] if base.PLUGS[plug][1] < 0 else 0.0))
        pack_back = pack_front = 0.0
        trough_front = -math.inf                      # no trough: nothing below to keep off
    else:
        front_reach = body_d / 2
        half_x = pack.size[0] / 2
        if half_x + 9.0 > face_x:
            raise DesignError("電池が左右の側壁の間に横向きで入りません", "no_solution")
        if spot == "behind":
            pack_front = -column[-1.0]
            pack_back = pack_front - pack.size[1]
            pack_z = TROUGH_FLOOR
        else:                                        # ahead of the motors
            pack_back = column[1.0]
            pack_front = pack_back + pack.size[1]
            front_reach = pack_front + fixtures.SLOT_W + 1.5
            # straight on the floor, which then prints flat side down without support;
            # up on rails only where a caster stud stands under the pack
            stud_y = max(SENSOR_AHEAD, front_reach + 24.1) - 15.4 - caster_d / 2 - 5.0
            stud_under = threaded and front_count % 2 and stud_y - thread_d / 2 < pack_front
            pack_z = caster_h + thread_l + 0.4 if stud_under else plate_top
        trough_front = pack_front + fixtures.FIT
    pack_top = pack_z + (pack.size[1] if on_edge else pack.size[2])
    trough_in = half_x + fixtures.FIT
    trough_out = trough_in + TROUGH_T
    if sensors:
        sensor_front = max(SENSOR_AHEAD, front_reach + max(behind_board, board_length) + 0.4)
        for i, sensor in enumerate(sensors):
            x = (i - (len(sensors) - 1) / 2) * pitch
            sensor_places.append((sensor, x, sensor_front - sensor.size[1] / 2))
    if on_edge:
        nose = max(sensor_front + 1.2 if sensors else 0.0, wheel_d / 2)
        pack_front = pack.size[0] / 2 if spot == "edge_mid" else nose - NOSE - fixtures.FIT - TROUGH_T
        pack_back = pack_front - pack.size[0]
        # the cap and its foot stay between the sensors and do not push them forward
    pack_y = (pack_front + pack_back) / 2
    strap_x = (half_x * 0.85) if spot == "ahead" else half_x * 0.6

    # ---- casters ------------------------------------------------------------
    pad_r = (thread_d / 2 + 4.0) if threaded else caster_d / 2 + 4.0
    reach_c = max(pad_r, caster_d / 2) + 1.0

    def row(count: int, ahead: bool) -> list[tuple]:
        """The places of one row of casters."""
        if not count:
            return []
        centre = count % 2 == 1
        if centre and (between or (spot == "behind" and not ahead)):   # the pack slides out backwards, low down
            raise DesignError("中央の後ろキャスターが、電池を引き出す道に立ちます", "no_solution")
        places = []
        if count > 1:
            keep = trough_out + reach_c + 1.0 if between else (2 * reach_c + 1.0 if centre else reach_c + 4.0)
            high = max(keep, half_w - reach_c - 6.0)
            if spot == "behind" and not ahead:         # outside the pack as it comes out
                keep = high = max(half_x + pad_r + 0.5, plate_half - pad_r)
            columns = [abs(x) for _, x, _ in sensor_places] if ahead else []
            if ahead and spot == "ahead":
                columns.append(strap_x)
            options = [keep + 0.5 * k for k in range(int((high - keep) / 0.5) + 1)]
            taken: list[float] = []
            for _ in range(count // 2):
                free = [c for c in options if all(abs(c - t) >= 2 * reach_c for t in taken)]
                if not free:
                    raise DesignError("この幅にキャスターが並びきりません", "no_solution")
                # clear of the sensors and their plugs if possible, then as near 30 mm out as can be
                x = max(free, key=lambda c: (min([abs(c - v) for v in columns] + [12.5]), -abs(c - 30.0)))
                taken.append(x)
                places += [-x, x]
        if centre:
            places.append(0.0)
        if ahead:
            y = sensor_front - behind_board - reach_c if sensors else front_reach - reach_c
        else:
            trough_end = -pack_back - reach_c - 4.0 if between else -pack_back + reach_c if spot == "behind" else 0.0
            if on_edge and centre:                    # its pad stays behind the rear strap
                trough_end = -strap_y + 5.5 + reach_c
            y = -max(body_d / 2 + reach_c + 4.0, trough_end)
        if abs(y) < body_d / 2 + 4.0:
            raise DesignError("キャスターが車軸に近すぎます", "no_solution")
        return [(x, y) for x in places]

    caster_at = row(rear_count, False) + row(front_count, True)

    # ---- the deck -----------------------------------------------------------
    hole_reach = max(abs(y) for _, y in holes_xy) + 5.0
    plug_half = controller_item.size[1] / 2 + controller_item.margin()[1]
    base_y = max(hole_reach, SCREW_Y + 5.0)
    deck_y = {1.0: base_y, -1.0: base_y}
    shelf = []
    shelf_items = sorted(boards, key=lambda b: (-b.size[0] * b.size[1], b.key))
    if shelf_items and on_floor:
        # one on each side of the pack, as far forward as the motor cans allow
        ahead_edge = {1.0: -(body_d / 2 + 3.0), -1.0: -(body_d / 2 + 3.0)}
        for index, item in enumerate(shelf_items):
            side = 1.0 if index % 2 == 0 else -1.0
            x = side * (half_x + 7.0 + item.size[0] / 2)
            if abs(x) + item.size[0] / 2 > face_x - 1.0:
                raise DesignError("床の上の小基板が左右の側壁の間に入りません", "no_solution")
            shelf.append((item, x, ahead_edge[side] - item.size[1] / 2))
            ahead_edge[side] -= item.size[1] + r["component_gap"]
    elif shelf_items:
        rows, depth = base._pack(shelf_items, half_w - r["edge_margin"], r["component_gap"],
                                 request.get("symmetry") == "strict")
        start = plug_half + r["component_gap"]
        # the controller's plugs take only a strip of its edge: where the boards can
        # stand beside those strips they start right at the board, not beyond the plugs
        if request.get("symmetry") != "strict":
            aside = _beside_plugs(p, controller, shelf_side, rows, half_w - r["edge_margin"])
            if aside is not None:
                rows = [(item, x + aside, y) for item, x, y in rows]
                start = controller_item.size[1] / 2 + r["component_gap"]
        for item, x, y in rows:
            shelf.append((item, x, shelf_side * (start + y)))
        deck_y[shelf_side] = start + depth - r["component_gap"]
    deck_bottom = max(axis_z + body_d / 2 + 2.5, pack_top + 2.0)
    # ---- overall length -----------------------------------------------------
    rear_parts = [-wheel_d / 2, pack_back - 1.3] + [y - caster_d / 2 for _, y in caster_at]
    front_parts = [wheel_d / 2, front_reach] + [y + caster_d / 2 for _, y in caster_at]
    if sensors:
        front_parts.append(sensor_front + 1.2)
    for item, _, y in shelf:
        rear_parts.append(y - item.size[1] / 2)
        front_parts.append(y + item.size[1] / 2)
    if plan_only:
        length = max(front_parts) - min(rear_parts)
        limit = None
        if request.get("competition"):
            from ..verify import competition
            limit = competition.selected(request)[0]["start_size_mm"]
        if limit and length > limit[1] + 2.0:
            raise DesignError(f"大会の開始サイズ {limit[1]} mm を超えます(全長 約{length:.0f} mm)", "no_solution")
        # a rough centre of mass from the boxes: only used to decide what to try first
        weights = [(pack.size[0] * pack.size[1] * pack.size[2], pack_y)]
        weights += [(s.size[0] * s.size[1] * s.size[2], y) for s, _, y in [*sensor_places, *shelf]]
        cy = sum(w * y for w, y in weights) / (sum(w for w, _ in weights) + 2 * body_d * body_d * motor_len * 0.8)
        return {"length": length, "extra_parts": 1 if layout["frame"] == "beam" else 0,
                "balanced": min([0.0] + [y for _, y in caster_at]) <= cy <= max([0.0] + [y for _, y in caster_at])}

    design = base.Design(request, p, dict(layout))
    deck_top = deck_bottom + DECK_T
    board_base = deck_top + lift
    fixings: list[Fixing] = []
    keepout: list[tuple] = []

    # ---- side frames ---------------------------------------------------------
    cover = bool(request.get("wheel_cover", True))
    inner = wheel_d / 2 + r["fender_radial_clearance"]
    outer = inner + r["fender_thickness"]
    x_start = tire_inner - base.wheel.LIP_W - r["tire_clearance"] - 2.0
    x_end = track / 2 + wheel_w / 2 + 1.5
    wall_rear, wall_front = -WALL_HALF, WALL_HALF
    # with the pack behind the motors, the rear screws move in, clear of the opening for its plug
    rear_screw = next(y for y in (-SCREW_Y, 3.0 - SCREW_Y, -14.0, -SCREW_Y - 5.0)
                      if between or spot != "behind" or abs(y - pack_y) > 8.0)
    front_screw = next(y for y in (SCREW_Y, SCREW_Y - 3.0, 14.0, SCREW_Y + 5.0)
                       if spot != "ahead" or abs(y - pack_y) > 8.0)
    floor_screws = [(screw_x, rear_screw), (screw_x, front_screw)]
    deck_screws = [(screw_x, -SCREW_Y), (screw_x, SCREW_Y)]
    def side_frame(sd: float):
        body = [_box(sd * face_x, wall_rear, sd * wall_outer, wall_front, plate_top, deck_bottom)]
        cuts = []
        if cover:
            ring = kernel.cut(kernel.cylinder((min(sd * face_x, sd * x_end), 0, axis_z), (1, 0, 0), outer, x_end - face_x),
                              [kernel.cylinder((min(sd * face_x, sd * x_end) - 1, 0, axis_z), (1, 0, 0), inner, x_end - face_x + 2)])
            chord = inner * math.sin(math.radians(60))
            clip = _box(sd * (face_x - 1), -chord, sd * (x_end + 1), chord,
                              max(axis_z + inner * 0.5, deck_top + 0.3), axis_z + outer + 1)
            body.append(kernel.common(ring, clip))
            body.append(_box(sd * face_x, -6.0, sd * (x_start + 2.0), 6.0, deck_bottom - 0.5, axis_z + inner + 0.6))
        for dy, dz in base.motor_holes(plug, spacing):
            cuts.append(kernel.cylinder((sd * (face_x - 1), dy, axis_z + dz), (sd, 0, 0), clearance / 2, wall_t + 2))
            cuts.append(kernel.cylinder((sd * (wall_outer - head_h), dy, axis_z + dz), (sd, 0, 0), counterbore / 2,
                                        x_start - wall_outer + head_h + 3.0))
        cuts.append(kernel.cylinder((sd * (face_x - 1), 0, axis_z), (sd, 0, 0), boss_d / 2 + r["boss_clearance"], wall_t + 2))
        for way in (-1, 1):              # a window in the wall between its screws, beside the motor
            y0, y1 = sorted((way * 16.0, way * (wall_front - 3.0)))
            cuts.append(_box(sd * (face_x - 1), y0, sd * (wall_outer + 1), y1, plate_top + 9.0, deck_bottom - 11.0))
        for x, y in floor_screws:
            cuts.append(kernel.cylinder((sd * x, y, plate_top - 1), (0, 0, 1), r["m3_pilot"] / 2, 9.0))
        for x, y in deck_screws:
            cuts.append(kernel.cylinder((sd * x, y, deck_bottom - 10.0), (0, 0, 1), r["m3_pilot"] / 2, 11.0))
            if cover:       # the screwdriver goes down through the cover
                cuts.append(kernel.cylinder((sd * x, y, deck_top), (0, 0, 1), 3.2, outer))
        if spot in ("behind", "ahead"):   # the battery plug reaches into the wall it lies against
            low = min(plate_top - 0.5, pack_z + pack.size[2] / 2 - 4.5)
            cuts.append(_box(sd * (face_x - 1), pack_y - 6.0, sd * (wall_outer + 1), pack_y + 6.0,
                             low, max(low + 9.0, pack_z + pack.size[2] / 2 + 6.0)))
        return kernel.cut(kernel.fuse(body), cuts)

    design.printed_frames = {"frame_left": side_frame(-1.0), "frame_right": side_frame(1.0)}

    # ---- floor: trough, casters, sensors -------------------------------------
    rects = [_rect(face_x, wall_rear, wall_outer, wall_front), _rect(-wall_outer, wall_rear, -face_x, wall_front),
             ]
    # the floor reaches across from wall to wall; that band is outline only and may be lightened
    across = _rect(-wall_outer, -SCREW_Y - 5, wall_outer, SCREW_Y + 5)
    add, cut = [], []
    y_back_trough = pack_back
    recessed = between or spot == "behind"
    windows, window_rect = [], None
    if recessed:
        # no bottom: the pack's two lower edges rest on 45 degree ledges, so that the
        # floor, printed upside down, has no ceiling to bridge across the pack
        for way in (-1, 1):
            ledge = [(way * (half_x - LEDGE_IN), TROUGH_FLOOR - LEDGE_IN), (way * trough_out, TROUGH_FLOOR - LEDGE_IN),
                     (way * trough_out, TROUGH_FLOOR + fixtures.FIT), (way * trough_in, TROUGH_FLOOR + fixtures.FIT)]
            add.append(kernel.prism_xz(ledge, y_back_trough, trough_front + TROUGH_T))
            add.append(_box(way * trough_in, y_back_trough, way * trough_out, trough_front + TROUGH_T,
                            TROUGH_FLOOR - 0.01, plate_bottom + 0.01))
        add.append(_box(-trough_out, trough_front, trough_out, trough_front + TROUGH_T,
                        TROUGH_FLOOR - 0.01, plate_bottom + 0.01))
        window_back = pack_back - 60.0
        windows = [_box(-trough_in, window_back, trough_in, trough_front, TROUGH_FLOOR, plate_top + 1)]
        window_rect = _rect(-trough_in, window_back, trough_in, trough_front)
        rects.append(_rect(-trough_out, y_back_trough, trough_out, trough_front + TROUGH_T))

    pack_stage = 2

    def strap(name: str, shapes: list) -> None:
        design.purchased[name] = (kernel.fuse(shapes), "hook-and-loop strap 10 mm")
        design.purchased_stage[name] = pack_stage + 0.1            # closed once the pack is in

    if between:
        # two straps across the pack, under the trough; the rear one also passes behind it
        slot_x = trough_out + fixtures.SLOT_W / 2 + 0.2
        strap_ys = [pack_back + 14.0, pack_front - 22.0]
        if sensors:                                  # a strap passes under the trough: keep it off the sensor plugs
            strap_ys[1] = min(strap_ys[1], sensor_front - board_length - 14.0 - 12.0)
        for index, y in enumerate(strap_ys):
            for way in (-1, 1):
                x = way * slot_x
                cut.append(_box(x - fixtures.SLOT_W / 2, y - 5.5, x + fixtures.SLOT_W / 2, y + 5.5,
                                plate_bottom - 1, plate_top + 1))
            band = [_box(-slot_x - 0.5, y - 5, slot_x + 0.5, y + 5, pack_top, pack_top + fixtures.STRAP_T),
                    _box(-slot_x - 0.5, y - 5, slot_x + 0.5, y + 5, floor_z - fixtures.STRAP_T, floor_z)]
            for way in (-1, 1):
                band.append(_box(way * (slot_x - 0.5), y - 5, way * (slot_x + 0.5), y + 5,
                                 floor_z - fixtures.STRAP_T, pack_top + fixtures.STRAP_T))
            strap(f"strap_battery_{index + 1}", band)
            rects.append(_rect(-slot_x - 2, y - 7, slot_x + 2, y + 7))
        y = pack_back - 0.3                           # behind the pack, above its lead
        strap("strap_battery_end", [_box(-half_x, y - 1.0, half_x, y, pack_top - 4.0, pack_top - 0.5)])
    elif on_edge:
        # two loops round the pack and under the floor, outside the motor cans; a stop
        # ahead of it, a strap behind it; it slides out backwards
        # the strap lies against the pack's sides, which leaves the plugs their room beside it
        slot_x, leg_x = half_x + 0.85, half_x + 0.4
        if pack_z > plate_top + 0.01:
            for y0 in (pack_back, pack_front - 6.0):
                add.append(_box(-half_x, y0, half_x, y0 + 6.0, plate_top - 0.01, pack_z))
        for way in (-1, 1):
            x = way * slot_x
            cut.append(_box(x - fixtures.SLOT_W / 2, strap_y - 5.5, x + fixtures.SLOT_W / 2, strap_y + 5.5,
                            plate_bottom - 1, plate_top + 1))
        low, high = plate_bottom - fixtures.STRAP_T, pack_top + fixtures.STRAP_T
        band = [_box(-leg_x - 0.4, strap_y - 5, leg_x + 0.4, strap_y + 5, pack_top, high),
                _box(-leg_x - 0.4, strap_y - 5, leg_x + 0.4, strap_y + 5, low, plate_bottom)]
        band += [_box(way * (leg_x - 0.4), strap_y - 5, way * (leg_x + 0.4), strap_y + 5, low, high) for way in (-1, 1)]
        strap("strap_battery_1", band)
        rects.append(_rect(-slot_x - 2, strap_y - 7, slot_x + 2, strap_y + 7))
        y = pack_back - 0.3
        strap("strap_battery_end", [_box(-half_x, y - 1.0, half_x, y, pack_top - 4.0, pack_top - 0.5)])

        # the cap: an end wall with cheeks and a lid over the pack's front end, on a foot
        # with one screw; it prints standing on the end wall
        face = pack_front + fixtures.FIT
        cheek = half_x + fixtures.FIT
        lid = pack_top + fixtures.FIT
        cap = [_box(-cheek - TROUGH_T, face, cheek + TROUGH_T, face + TROUGH_T, plate_top, lid + TROUGH_T),
               _box(-cheek - TROUGH_T, face - CAP_IN, cheek + TROUGH_T, face + 0.01, lid, lid + TROUGH_T),
               _box(-6.0, face, 6.0, pack_front + NOSE - 2.0, plate_top, plate_top + 5.0)]
        cap += [_box(way * cheek, face - CAP_IN, way * (cheek + TROUGH_T), face + 0.01, pack_z + 6.0, lid + 0.01)
                for way in (-1, 1)]
        cap_screw = pack_front + NOSE - 5.5
        cap = kernel.cut(kernel.fuse(cap), [kernel.cylinder((0, cap_screw, plate_top - 1), (0, 0, 1),
                                                            r["m3_pilot"] / 2, 7.0)])
        cut.append(kernel.cylinder((0, cap_screw, plate_bottom - 1), (0, 0, 1), r["m3_clearance"] / 2, plate_t + 2))
        rects.append(_rect(-7.0, face - 1.0, 7.0, pack_front + NOSE - 1.0))
    elif spot == "behind":
        # two loops round the pack from front to back: they also hold it against sliding out
        slot_y = trough_front + TROUGH_T + fixtures.SLOT_W / 2 + 0.2
        for index, x in enumerate((-half_x * 0.6, half_x * 0.6)):
            cut.append(_box(x - 5.5, slot_y - fixtures.SLOT_W / 2, x + 5.5, slot_y + fixtures.SLOT_W / 2,
                            plate_bottom - 1, plate_top + 1))
            far = pack_back - 0.5
            strap(f"strap_battery_{index + 1}", [
                _box(x - 5, far - 0.5, x + 5, slot_y + 0.5, pack_top, pack_top + fixtures.STRAP_T),
                _box(x - 5, far - 0.5, x + 5, slot_y + 0.5, TROUGH_FLOOR - fixtures.STRAP_T, TROUGH_FLOOR - 0.02),
                _box(x - 5, far - 0.5, x + 5, far + 0.4, TROUGH_FLOOR - fixtures.STRAP_T, pack_top + fixtures.STRAP_T),
                _box(x - 5, slot_y - 0.5, x + 5, slot_y + 0.5, TROUGH_FLOOR - fixtures.STRAP_T,
                     pack_top + fixtures.STRAP_T)])
            rects.append(_rect(x - 7, slot_y - 3, x + 7, slot_y + 3))
        for way in (-1, 1):                          # the plug and the lead leave through an end of the tray
            cut.append(_box(way * (half_x - 0.1), pack_y - 5.0, way * (plate_half + 1.0), pack_y + 5.0,
                            TROUGH_FLOOR + 3.0, plate_top + 1))
            rects.append(_rect(way * half_x, pack_y - 6.0, way * (half_x + 9.0), pack_y + 6.0))
    elif spot == "ahead":
        # rails carry the pack over the caster studs, posts at its ends locate it,
        # two loops through the floor hold it; it slides out forwards
        for way in (-1, 1):
            if pack_z > plate_top:
                add.append(_box(way * (half_x - 24.0), pack_back, way * (half_x - 18.0), pack_front,
                                plate_top - 0.01, pack_z))
            # an M3 cap screw from above with its nut under the floor: the head stops
            # the pack at this end, and the floor stays flat to print on
            head_r, head_h = r["m3_head_diameter"] / 2, r["m3_head_height"]
            px, py = way * (half_x + fixtures.FIT + head_r), pack_y + 7.5
            screw = kernel.fuse([kernel.cylinder((px, py, plate_top), (0, 0, 1), head_r, head_h),
                                 kernel.cylinder((px, py, plate_bottom - fixtures.NUT_T), (0, 0, 1), 1.5,
                                                 plate_t + fixtures.NUT_T + 0.01)])
            side = "left" if way < 0 else "right"
            design.purchased[f"pack_stop_{side}"] = (screw, "M3x6 socket screw (pack stop)")
            design.purchased[f"pack_stop_nut_{side}"] = (kernel.cut(
                hexagon((px, py, plate_bottom - fixtures.NUT_T), "z", fixtures.NUT_FLATS, fixtures.NUT_T),
                [kernel.cylinder((px, py, plate_bottom - fixtures.NUT_T - 1), (0, 0, 1), 1.5, fixtures.NUT_T + 2)]),
                "M3 nut")
            design.purchased_stage[f"pack_stop_{side}"] = design.purchased_stage[f"pack_stop_nut_{side}"] = 0.2
            cut.append(kernel.cylinder((px, py, plate_bottom - 1), (0, 0, 1), r["m3_clearance"] / 2, plate_t + 2))
            rects.append(_rect(px - 4.0, py - 4.0, px + 4.0, py + 4.0))
            x = way * strap_x
            slots = (pack_back - 0.85, pack_front + 0.85)
            faces = (pack_back - 0.4, pack_front + 0.4)       # the strap lies against both long sides
            for y in slots:
                cut.append(_box(x - 5.5, y - fixtures.SLOT_W / 2, x + 5.5, y + fixtures.SLOT_W / 2,
                                plate_bottom - 1, plate_top + 1))
            low, high = plate_bottom - fixtures.STRAP_T, pack_top + fixtures.STRAP_T
            strap(f"strap_battery_{1 if way < 0 else 2}",
                  [_box(x - 5, faces[0] - 0.4, x + 5, faces[1] + 0.4, pack_top, high),
                   _box(x - 5, faces[0] - 0.4, x + 5, faces[1] + 0.4, low, plate_bottom)]
                  + [_box(x - 5, y - 0.4, x + 5, y + 0.4, low, high) for y in faces])
            rects.append(_rect(x - 7, slots[0] - 3, x + 7, slots[1] + 3))
    if not (between or on_edge):
        for y in (-7.0, 7.0):                        # the two feet of the partition
            cut.append(_box(-PARTITION_T / 2 - 0.1, y - 3.1, PARTITION_T / 2 + 0.1, y + 3.1,
                            plate_bottom - 1, plate_top + 1))
            rects.append(_rect(-3.0, y - 5.0, 3.0, y + 5.0))

    if on_edge:
        design.printed["battery_cap"] = cap
        design.part_info["battery_cap"] = {"stage": 0.3, "removal": ((0, 0, 60),)}
        design.fasteners.append(Fastener("battery_cap:floor_screw", (0.0, cap_screw, plate_bottom), (0, 0, 1), 8, 0.6))

    for index, (x, y) in enumerate(caster_at):
        if threaded:
            # washers between the caster and its pad: nominally all wheels and casters touch;
            # taking one out lifts that caster, so that the driven wheels cannot be left hanging
            seat = caster_h + CASTER_SHIMS * WASHER_T
            add.append(kernel.cylinder((x, y, seat), (0, 0, 1), pad_r, plate_bottom - seat + 0.01))
            for i in range(CASTER_SHIMS):
                name = f"caster{index + 1}_washer_{i + 1}"
                design.purchased[name] = (kernel.cut(
                    kernel.cylinder((x, y, caster_h + i * WASHER_T), (0, 0, 1), 7.5, WASHER_T),
                    [kernel.cylinder((x, y, caster_h + i * WASHER_T - 1), (0, 0, 1), thread_d / 2 + 0.2,
                                     WASHER_T + 2)]), "M8 washer 0.5 mm (caster height)")
                design.purchased_stage[name] = 1.6
            cut.append(kernel.cylinder((x, y, caster_h - 0.01), (0, 0, 1), thread_d / 2 - 0.5,
                                       max(thread_l, plate_top - caster_h) + 0.5))
        else:
            socket = fixtures.caster_socket(x, y, caster_d, caster_h, plate_bottom, r, 2)
            socket.fasteners = [replace(f, name=f.name.replace("caster:", f"caster{index + 1}:"))
                                for f in socket.fasteners]
            fixings.append(socket)
        rects.append(_rect(x - reach_c, y - reach_c, x + reach_c, y + reach_c))

    sensor_face = None
    if sensors:
        sid = sensors[0].component_id
        wanted = request.get("sensor_ground_height_mm")
        if wanted is None:
            found = p.value(sid, "sensing_height")
            wanted = found.value if found else None
        if wanted is None:
            raise DesignError("line sensor height is unknown", "missing_input", [f"{sid}.sensing_height"])
        sensor_face = float(wanted)
        tall, board_t = sensors[0].size[2], p.get(sid, "board_thickness")
        pedestal = sensor_face + tall + WASHERS * WASHER_T        # underside of the pedestal
        if not 2.0 <= sensor_face <= 40.0 or pedestal > plate_bottom - 1.0:
            raise DesignError(f"sensor height {sensor_face:g} mm cannot be mounted under this floor", "no_solution")
        spec = ports.port_specs(SimpleNamespace(params=p, request=request), sid)["signal"]
        for sensor, x, y in sensor_places:
            label = sensor.key.replace(":", "_").replace(".", "_")
            half = sensor.size[0] / 2
            end = y + sensor.size[1] / 2
            hole_y = end - p.get(sid, "hole_from_front")
            back = end - behind_board
            wall = r["min_wall"]
            add.append(_box(x - half - fixtures.FIT / 2 - wall, back, x + half + fixtures.FIT / 2 + wall, end + 1.2,
                            pedestal, plate_bottom + 0.01))
            for way in (-1, 1):                    # rails beside the board stop it turning
                add.append(_box(x + way * (half + fixtures.FIT / 2), back,
                                x + way * (half + fixtures.FIT / 2 + wall), end + 1.2,
                                sensor_face + tall - board_t, pedestal + 0.01))
            cut.append(kernel.cylinder((x, hole_y, pedestal - 1), (0, 0, 1), r["m3_clearance"] / 2,
                                       plate_top - pedestal + 2))
            cut.append(hexagon((x, hole_y, plate_top - fixtures.NUT_T), "z", fixtures.NUT_FLATS + 0.3,
                               fixtures.NUT_T + 1))
            nut = kernel.cut(hexagon((x, hole_y, plate_top - fixtures.NUT_T), "z", fixtures.NUT_FLATS, fixtures.NUT_T),
                             [kernel.cylinder((x, hole_y, plate_top - fixtures.NUT_T - 1), (0, 0, 1),
                                              r["m3_pilot"] / 2, fixtures.NUT_T + 2)])
            design.purchased[f"nut_{label}"] = (nut, "M3 nut")
            for i in range(WASHERS):
                z = sensor_face + tall + i * WASHER_T
                design.purchased[f"washer_{label}_{i + 1}"] = (kernel.cut(
                    kernel.cylinder((x, hole_y, z), (0, 0, 1), 3.0, WASHER_T),
                    [kernel.cylinder((x, hole_y, z - 1), (0, 0, 1), 1.7, WASHER_T + 2)]), "M3 washer 0.5 mm")
                design.purchased_stage[f"washer_{label}_{i + 1}"] = 1.6
            seat = sensor_face + tall - board_t
            grip = plate_top - seat
            length = next((n for n in reversed(fixtures.STANDARD_LENGTHS) if n <= grip + 1e-9), 4)
            design.fasteners.append(Fastener(f"{label}:screw", (x, hole_y, seat), (0, 0, 1), length, 2.6,
                                             into="nut", on_part=True))
            slot_y = end - sensor.size[1] - spec["depth"] - 4.0
            if slot_y < trough_front + TROUGH_T and abs(x) - 6.0 < trough_out:
                sx = math.copysign(max(abs(x), trough_out + 7.0), x)
            else:
                sx = x
            cut.append(_box(sx - 6.0, slot_y - 5.0, sx + 6.0, slot_y + 5.0, plate_bottom - 1, plate_top + 1))
            rects.append(_rect(x - half - 2, back, x + half + 2, end + 1.2))
            rects.append(_rect(sx - 7, slot_y - 6, sx + 7, slot_y + 6))

    for x, y in floor_screws:
        for side in (-1, 1):
            cut.append(kernel.cylinder((side * x, y, plate_bottom - 1), (0, 0, 1), r["m3_clearance"] / 2,
                                       plate_t + 2))

    for item, x, y in (shelf if on_floor else []):
        label = item.key.replace(":", "_").replace(".", "_")
        if item.fixing == "screwed":
            raise DesignError("a second board with screw holes is not supported on this frame", "no_solution")
        if item.fixing == "captured":
            fixing = fixtures.clamp(label, x, y, item.size[0], item.size[1], item.size[2], (plate_bottom, plate_top),
                                    1, r, 3.1, item.clip_axis())
        else:
            fixing = fixtures.fences_only(x, y, item.size[0], item.size[1], item.size[2], (plate_bottom, plate_top))
        for name in fixing.parts:
            fixing.info.setdefault(name, {"stage": 3.1, "removal": ((0, 0, 60),)})
        fixings.append(fixing)
    for fixing in fixings:
        add += fixing.add
        cut += fixing.cut

    strict_shape = request.get("symmetry") != "free"
    wanted = list(rects)
    for shape in add:
        lo, hi = kernel.bbox(shape)
        wanted.append((lo[0], lo[1], hi[0], hi[1]))
    contour = outline.rounded_hull([across, *wanted], r["edge_margin"], r["corner_radius"], plate_half, strict_shape)
    plate = kernel.prism_xy(contour, plate_bottom, plate_top)

    blocked = list(wanted)
    for shape in cut:
        lo, hi = kernel.bbox(shape)
        blocked.append((lo[0], lo[1], hi[0], hi[1]))
    standard = request.get("extension_standard", "lego")
    if standard not in ("lego", "m3"):
        raise DesignError("extension_standard must be 'lego' or 'm3'", "missing_input", ["extension_standard"])
    bore = r["grid_bore"] if standard == "lego" else r["m3_clearance"]
    step = r["grid_pitch"] if standard == "lego" else r["m3_grid_pitch"]
    lightening = bool(request.get("lightening", True))
    # measured with tools/compare_stiffness.py (reports/t00-8): the lattice is the
    # stiffer floor for its weight, members from the fixing points the better deck
    style = request.get("frame_style", "mixed")
    if style not in ("mixed", "members", "lattice"):
        raise DesignError("frame_style は mixed / members / lattice です", "missing_input", ["frame_style"])
    x_left, y_rear, x_right, y_front = outline.bounds(contour)
    grid_points = []
    if request.get("extension_grid", True):
        reach = (r["grid_counterbore"] if standard == "lego" else r["m3_clearance"]) / 2 + r["min_wall"]
        columns = int((half_w - reach) // step) + 1
        xs = sorted({s * (i + 0.5) * step for i in range(columns) for s in (-1, 1) if (i + 0.5) * step <= half_w - reach})
        ys = [j * step for j in range(math.ceil((y_rear + reach) / step), int((y_front - reach) // step) + 1)]
        clear = blocked + ([(-k[2], k[1], -k[0], k[3]) for k in blocked] if strict_shape else [])
        clear += [window_rect] if window_rect else []
        for x in xs:
            for y in ys:
                depth = outline.depth_inside(contour, x, y)
                if depth < reach or (lightening and depth >= reach + 0.75 * step):
                    continue
                if any(math.hypot(x - min(max(x, k[0]), k[2]), y - min(max(y, k[1]), k[3])) < reach for k in clear):
                    continue
                grid_points.append((x, y))
                cut.append(kernel.cylinder((x, y, plate_bottom - 1), (0, 0, 1), bore / 2, plate_t + 2))
    floor = kernel.cut(kernel.fuse([plate, *add]), [*windows, *cut])
    voids: dict[str, list] = {}
    plain = {"base_plate": floor}
    if lightening:
        used = blocked + ([(-k[2], k[1], -k[0], k[3]) for k in blocked] if strict_shape else [])
        discs = [(x, y, bore / 2 + frame.ISLAND) for x, y in grid_points]
        floor, voids["base_plate"] = frame.lighten(floor, contour, plate_bottom, plate_top, used, discs,
                                                   r["frame_rim"],
                                                   r["member_width"] if style == "members" else r["floor_rib"],
                                                   r["frame_pitch"], (), False,
                                                   None if style != "members" else [(w * x, y) for x, y in floor_screws
                                                                         for w in (-1, 1)])
    design.printed["base_plate"] = floor
    design.part_info["base_plate"] = {"stage": 0, "removal": ()}
    for name, shape in design.printed_frames.items():
        design.printed[name] = shape
        # pushed on from the side, motor and all, under the deck's notch and floor
        design.part_info[name] = {"stage": 0.5, "removal": (((-60 if name.endswith("left") else 60), 0, 0),)}
    if not (between or on_edge):
        flat = _box(-PARTITION_T / 2, -body_d / 2, PARTITION_T / 2, body_d / 2, plate_top, deck_bottom - 1.0)
        feet = [_box(-PARTITION_T / 2, y - 3.0, PARTITION_T / 2, y + 3.0, plate_bottom, plate_top + 0.01)
                for y in (-7.0, 7.0)]
        design.printed["motor_partition"] = kernel.fuse([flat, *feet])
        design.part_info["motor_partition"] = {"stage": 0.35, "removal": ((0, 0, 60),)}
    for side, label in ((-1, "left"), (1, "right")):
        for i, (x, y) in enumerate(floor_screws):
            design.fasteners.append(Fastener(f"frame_{label}:floor_screw_{i + 1}", (side * x, y, plate_bottom),
                                             (0, 0, 1), 10, 0.6))

    # ---- deck ------------------------------------------------------------------
    deck_contour_rects = [_rect(-half_w, -deck_y[-1.0], half_w, deck_y[1.0])]
    standoffs = holes_xy
    bosses, deck_cuts, deck_used = [], [], []
    for x, y in standoffs:
        if lift > 0:
            bosses.append((x, y, kernel.cylinder((x, y, deck_top - 0.01), (0, 0, 1), 4.0, lift + 0.01)))
        deck_cuts.append((x, y, kernel.cylinder((x, y, deck_bottom - 1), (0, 0, 1), r["m3_pilot"] / 2,
                                                DECK_T + lift + 2)))
        deck_used.append(_rect(x - 5, y - 5, x + 5, y + 5))
    for x, y in deck_screws:
        for side in (-1, 1):
            deck_cuts.append((side * x, y, kernel.cylinder((side * x, y, deck_bottom - 1), (0, 0, 1),
                                                           r["m3_clearance"] / 2, DECK_T + 2)))
            deck_used.append(_rect(side * x - 5, y - 5, side * x + 5, y + 5))
    if cover:                                     # the webs of the wheel covers pass through
        for side in (-1, 1):
            deck_cuts.append((side * x_start, 0.0, _box(side * (face_x - 0.3), -6.3, side * (half_w + 1), 6.3,
                                                        deck_bottom - 1, deck_top + 1)))
    # the motor leads come up through an opening over the two plugs, wherever they point
    way_y = base.PLUGS[plug][1]
    lead_x = max(face_x - motor_len + conn[1] + 2.0, conn[0] / 2 + r["cable_margin"])
    lead_y = body_d / 2 + conn[2] + r["cable_margin"] + 4.0 if way_y else conn[0] / 2 + r["cable_margin"] + 4.0
    deck_cuts.append((0.0, 0.0, _box(-lead_x, -lead_y, lead_x, lead_y, deck_bottom - 1, deck_top + 1)))
    deck_used.append(_rect(-lead_x, -lead_y, lead_x, lead_y))
    # a slot beyond each motor port of the controller, where its lead comes up to the plug
    for port in p.component(controller).ports:
        if port.get("face") in ("+y", "-y") and port["name"].startswith("motor"):
            way = 1.0 if port["face"] == "+y" else -1.0
            y0, y1 = sorted((way * (controller_item.size[1] / 2 - 3.0), way * (controller_item.size[1] / 2 + 22.0)))
            at = port["at"][0]
            for u in ((at, -at) if request.get("symmetry") == "strict" else (at,)):
                deck_cuts.append((u, (y0 + y1) / 2, _box(u - 5.0, y0, u + 5.0, y1, deck_bottom - 1, deck_top + 1)))
                deck_used.append(_rect(u - 5.0, y0, u + 5.0, y1))
    # the far end of each motor lead comes up through the middle, beside the partition
    off = motor_gap / 2 + conn[1] / 2
    for name, side in base.SIDES:
        aside = 0.0
        design.cable_passes.append({"name": f"motor_lead_{name}",
                                    "centre": [side * off, aside],
                                    "connector": [conn[1], min(conn[0], conn[2])],
                                    "z_range": [deck_bottom - 3.0, deck_top + 3.0], "motor_id": motor})
    upper_fixings: list[Fixing] = []
    for item, x, y in ([] if on_floor else shelf):
        label = item.key.replace(":", "_").replace(".", "_")
        level = (deck_bottom, deck_top)
        if item.fixing == "captured":
            fixing = fixtures.clamp(label, x, y, item.size[0], item.size[1], item.size[2], level, 1, r, 3.1,
                                    item.clip_axis())
        elif item.fixing == "screwed":
            raise DesignError("a second board with screw holes is not supported on this frame", "no_solution")
        else:
            fixing = fixtures.fences_only(x, y, item.size[0], item.size[1], item.size[2], level)
        for name in fixing.parts:
            fixing.info.setdefault(name, {"stage": 3.1, "removal": ((0, 0, 60),)})
        upper_fixings.append(fixing)
        for shape in fixing.add + fixing.cut:
            lo, hi = kernel.bbox(shape)
            deck_used.append((lo[0], lo[1], hi[0], hi[1]))

    def member(name: str, y0: float, y1: float) -> None:
        inside = lambda x, y: y0 - 0.01 <= y <= y1 + 0.01
        outline_rects = [_rect(-plate_half, y0 + 1.0, plate_half, y1 - 1.0)]
        part_contour = outline.rounded_hull(outline_rects, 1.0, 5.0, plate_half, strict_shape)
        body = [kernel.prism_xy(part_contour, deck_bottom, deck_top)]
        body += [shape for x, y, shape in bosses if inside(x, y)]
        holes = [shape for _, _, shape in deck_cuts
                 if kernel.bbox(shape)[1][1] > y0 and kernel.bbox(shape)[0][1] < y1]
        for fixing in upper_fixings:
            lo, hi = kernel.bbox(fixing.add[0])
            if inside((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2):
                body += fixing.add
                holes += fixing.cut
        part = kernel.cut(kernel.fuse(body), holes)
        plain[name] = part
        if lightening:
            used = [u for u in deck_used if u[3] > y0 and u[1] < y1]
            if strict_shape:
                used = used + [(-k[2], k[1], -k[0], k[3]) for k in used]
            part, voids[name] = frame.lighten(part, part_contour, deck_bottom, deck_top, used, [],
                                              r["frame_rim"],
                                              r["window_rib"] if style == "lattice" else r["member_width"],
                                              r["frame_pitch"], (), strict_shape,
                                              None if style == "lattice" else [(w * x, y) for x, y in deck_screws
                                                                    for w in (-1, 1) if y0 <= y <= y1])
        design.printed[name] = part
        # in place before the side frames close in under their covers
        design.part_info[name] = {"stage": 0.4, "removal": ((0, 0, 60),)}

    if layout["frame"] == "box":
        member("controller_deck", -deck_y[-1.0] - 1.0, deck_y[1.0] + 1.0)
    else:
        # two crosswise beams under the two rows of board screws
        row = max(abs(y - offset_y) for _, y in holes_xy)
        inner_edge = min(row - 6.0, SCREW_Y - 5.0)
        if inner_edge < 7.0:
            raise DesignError("基板の固定穴が近すぎて前後の横梁に分けられません", "no_solution")
        member("controller_deck", inner_edge, deck_y[1.0] + 1.0)
        member("controller_deck_rear", -deck_y[-1.0] - 1.0, -inner_edge)
    for side, label in ((-1, "left"), (1, "right")):
        for i, (x, y) in enumerate(deck_screws):
            owner = "controller_deck" if layout["frame"] == "box" or y > 0 else "controller_deck_rear"
            design.fasteners.append(Fastener(f"{owner}:screw_{label}_{i + 1}", (side * x, y, deck_top), (0, 0, -1),
                                             8, 0.6))
    design.facts_deck = (deck_bottom, deck_top)
    for fixing in fixings + upper_fixings:
        design.fasteners += fixing.fasteners
        design.purchased.update(fixing.purchased)
        for name, part in fixing.parts.items():
            design.printed[name] = part
            design.part_info[name] = fixing.info.get(name) or {"stage": 2.5, "removal": ((0, 0, 60),)}
    board_t = p.value(controller, "board_thickness").value
    controller_z = deck_top + lift
    cz = controller_z + board_t
    for i, (x, y) in enumerate(standoffs):
        design.fasteners.append(Fastener(f"controller:screw_{i + 1}", (x, y, cz), (0, 0, -1),
                                         fixtures.standard_length(cz - controller_z + 6.0), 3.3))

    # ---- parts -------------------------------------------------------------------
    def add_instance(key, component_id, role, shape, pose, **extra):
        design.instances.append(base.Instance(key, component_id, role, shape, pose,
                                              p.component(component_id).color, **extra))

    def place_box(item, x, y, z, **extra):
        add_instance(item.key, item.component_id, item.role,
                     _box(x - item.size[0] / 2, y - item.size[1] / 2, x + item.size[0] / 2, y + item.size[1] / 2,
                          z, z + item.size[2]), {"centre": [x, y, z], "rotated": item.rotated}, **extra)

    base.drive(design, add_instance, roles, face_x, wall_outer, track, axis_z, plug)
    for inst in design.instances:                 # the motors are screwed to their walls before the deck
        if inst.role == "motor":
            way = inst.pose["direction"][0]          # comes in with its side frame
            inst.stage, inst.removal = 0.45, ((way * 60.0, 0, 0),)
    for name, side in base.SIDES:
        for i, (dy, dz) in enumerate(base.motor_holes(plug, spacing)):
            design.fasteners.append(Fastener(f"motor_{name}:screw_{i + 1}", (side * (wall_outer - head_h), dy,
                                             axis_z + dz), (-side, 0.0, 0.0), 6, 0.5, into="component",
                                             thread=thread))
    size = ((pack.size[2], pack.size[0], pack.size[1]) if on_edge else
            (pack.size[1], pack.size[0], pack.size[2]) if between else pack.size)
    pack_x = 0.0
    pose = {"centre": [pack_x, pack_y, pack_z], "rotated": False}
    if between:
        pose["turn"] = 270                               # lengthwise, the lead at the open back
    elif on_edge:                                        # its own axes: length, width, thickness
        pose["frame"] = [[half_x, pack_y, pack_z + pack.size[1] / 2],
                         [0.0, -1.0, 0.0], [0.0, 0.0, 1.0], [-1.0, 0.0, 0.0]]
    add_instance(pack.key, pack.component_id, pack.role,
                 _box(pack_x - size[0] / 2, pack_y - size[1] / 2, pack_x + size[0] / 2, pack_y + size[1] / 2, pack_z, pack_top),
                 pose, stage=pack_stage, fixing="captured",
                 removal=((0, (1.0 if spot == "ahead" else -1.0) * (size[1] + 60.0), 0),))
    place_box(controller_item, 0.0, 0.0, controller_z, stage=3.2, fixing=controller_item.fixing)
    for item, x, y in shelf:
        place_box(item, x, y, plate_top if on_floor else deck_top, stage=3.15, fixing=item.fixing)
    if mounted:
        carrier = next(i for i in design.instances if i.key == host.key)
        cx_, cy_, cz_ = carrier.pose["centre"]
        for child, dx, dy in mounted:
            z = cz_ + host.size[2] + r["header_gap"]
            add_instance(child.key, child.component_id, child.role,
                         _box(cx_ + dx - child.size[0] / 2, cy_ + dy - child.size[1] / 2,
                              cx_ + dx + child.size[0] / 2, cy_ + dy + child.size[1] / 2, z, z + child.size[2]),
                         {"centre": [cx_ + dx, cy_ + dy, z], "rotated": child.rotated, "on": host.key},
                         stage=carrier.stage + 0.05, fixing="plugged")
    for index, (x, y) in enumerate(caster_at):
        if threaded:
            ball_d, ball_out = p.get(caster, "ball_diameter"), p.get(caster, "ball_protrusion")
            shape = kernel.fuse([
                kernel.cylinder((x, y, 0), (0, 0, 1), ball_d / 2, ball_out + 0.01),
                hexagon((x, y, ball_out), "z", p.get(caster, "hex_flats"), caster_h - ball_out),
                kernel.cylinder((x, y, caster_h - 0.01), (0, 0, 1), thread_d / 2 - 0.55, thread_l)])
        else:
            shape = kernel.cylinder((x, y, 0), (0, 0, 1), caster_d / 2, caster_h)
        add_instance(f"caster:{caster}:{index}", caster, "caster", shape, {"centre": [x, y, 0.0]},
                     removal=((0, 0, -40),), fixing="socket")
    for sensor, x, y in sensor_places:
        sid = sensor.component_id
        tall, board_t, pin = sensor.size[2], p.get(sid, "board_thickness"), p.get(sid, "pin_length")
        half, end = sensor.size[0] / 2, y + sensor.size[1] / 2
        back = end - sensor.size[1] + pin
        hole_y = end - p.get(sid, "hole_from_front")
        under = sensor_face + tall - board_t
        board = kernel.cut(_box(x - half, back, x + half, end, under, sensor_face + tall),
                           [kernel.cylinder((x, hole_y, under - 1), (0, 0, 1), p.get(sid, "hole_diameter") / 2,
                                            board_t + 2)])
        shape = kernel.fuse([board,
                             _box(x - 2.5, end - 3.5, x + 2.5, end - 0.5, sensor_face, under + 0.01),
                             _box(x - 3.9, back + 0.5, x + 3.9, back + 3.0, sensor_face + 0.1, under + 0.01),
                             _box(x - 3.0, back - pin, x + 3.0, back + 0.51, under - 1.2, under - 0.6)])
        add_instance(sensor.key, sid, "line_sensor", shape, {"centre": [x, y, sensor_face]},
                     stage=2, removal=((0, 0, -40),), fixing="screwed_nut")

    design.facts = {
        "track_mm": track, "axis_z": axis_z, "plate_bottom": plate_bottom, "plate_top": plate_top,
        "face_x": face_x, "wall_outer": wall_outer, "motor_gap": motor_gap,
        "grid_holes": len(grid_points), "windows": sum(len(v) for v in voids.values()), "controller_at": [0.0, 0.0],
        "extension_standard": standard, "outline": [-half_w, y_rear, half_w, y_front],
        "architecture": "stack", "frame": layout["frame"], "flat_top_floor": True,
        "print_flipped": ["base_plate"], "clip_ceiling": axis_z + outer if cover else board_base + 16.6,
        "battery_exchange": "ストラップを外して" + ("前へ引き出す" if spot == "ahead" else "後ろへ引き出す"),
        "controller_seat": seat, "battery_seat": spot,
        "partition": not (between or on_edge), "casters": len(caster_at),
        "motor_plug": plug,
        "breadboard": {"mounted": [c.key for c, _, _ in mounted], "not_mounted": not_mounted},
    }
    del design.printed_frames
    design.voids = voids
    wiring.route(design)
    from . import clips

    clips.place(design)
    for name, part in design.printed.items():          # quick refusals for the interference checks
        if voids.get(name):
            added = design.posts.get(name, ())
            kernel.enclose(part, kernel.fuse([plain[name], *added]) if added else plain[name])
    return design
