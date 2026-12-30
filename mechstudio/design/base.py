"""Parametric two-wheel differential drive base.

Coordinates: X right, Y forward, Z up, ground at z = 0, wheel axis on y = 0.
Printed parts are built mirrored about x = 0.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..cad import kernel
from ..library.store import Component
from .params import DEFAULT_RULES, DesignError, Params

SIDES = (("left", -1.0), ("right", 1.0))
DECK_ROLES = {"controller"}


@dataclass
class Instance:
    key: str
    component_id: str
    role: str
    shape: object
    pose: dict
    color: str


@dataclass
class Design:
    request: dict
    params: Params
    layout: dict
    printed: dict = field(default_factory=dict)       # name -> solid shape
    instances: list[Instance] = field(default_factory=list)
    facts: dict = field(default_factory=dict)         # generator notes, not evidence
    cable_passes: list[dict] = field(default_factory=list)

    def instance(self, role: str) -> list[Instance]:
        return [i for i in self.instances if i.role == role]


@dataclass
class Item:
    key: str
    component_id: str
    role: str
    size: tuple[float, float, float]   # footprint x, y and height
    lift: float = 0.0                  # standoff height under the item
    rotated: bool = False


def _rect(x0, y0, x1, y1):
    return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


def make_params(request: dict, library: dict[str, Component]) -> Params:
    rules = dict(DEFAULT_RULES)
    for key, value in request.get("rules", {}).items():
        if key not in rules or not isinstance(value, (int, float)) or value < 0:
            raise DesignError(f"invalid design rule: {key}", "missing_input", [key])
        rules[key] = float(value)
    return Params(library, dict(request.get("overrides", {})), rules)


def selection(request: dict, params: Params) -> dict[str, list[str]]:
    """Expand {component_id: count} into instances grouped by role."""
    roles: dict[str, list[str]] = {}
    for entry in request.get("components", []):
        component = params.component(entry["id"])
        count = entry.get("count", 1)
        if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 16:
            raise DesignError(f"count for {component.id} must be 1..16", "missing_input", [component.id])
        role = entry.get("role") or {
            "motor": "motor", "wheel": "tire", "battery": "battery", "caster": "caster",
            "controller": "controller", "breadboard": "board", "adc": "board", "servo": "servo",
            "sensor": "board",
        }.get(component.category)
        if component.id == "maker-reflect-130181" and not entry.get("role"):
            role = "line_sensor"
        if role is None:
            raise DesignError(f"{component.id} cannot be placed on a base", "no_solution")
        if role == "controller" and roles.get("controller"):
            role = "board"                      # first controller is the main one
        roles.setdefault(role, []).extend([component.id] * count)
    for role, needed in (("motor", 2), ("tire", 2)):
        if len(roles.get(role, [])) != needed:
            raise DesignError(f"a two-wheel base needs exactly {needed} of role '{role}'", "missing_input", [role])
        if len(set(roles[role])) != 1:
            raise DesignError(f"left and right '{role}' must be the same component", "no_solution")
    for role in ("battery", "caster", "controller"):
        if len(roles.get(role, [])) != 1:
            raise DesignError(f"the base needs exactly one '{role}'", "missing_input", [role])
    if roles.get("servo"):
        raise DesignError("servos belong to the arm generator, not the base", "no_solution")
    return roles


def _footprint(params: Params, component_id: str, role: str, index: int) -> Item:
    component = params.component(component_id)
    key = f"{role}:{component_id}:{index}"
    if component.category == "controller" and "board_x" in component.params:
        size = (params.get(component_id, "board_x"), params.get(component_id, "board_y"),
                params.get(component_id, "component_height") + params.get(component_id, "board_thickness"))
        lift = params.get(component_id, "underside_height") if "underside_height" in component.params else 0.0
        return Item(key, component_id, role, size, lift)
    size = (params.get(component_id, "length_x"), params.get(component_id, "length_y"),
            params.get(component_id, "height"))
    return Item(key, component_id, role, size)


def _pack(items: list[Item], half_width: float, gap: float, one_per_row: bool) -> tuple[list, float]:
    """Centred shelf packing. Returns [(item, x_centre, y_offset)] and total depth."""
    rows: list[list[Item]] = []
    limit = 2 * half_width
    for item in items:
        if item.size[0] > limit:
            item.size = (item.size[1], item.size[0], item.size[2])
            item.rotated = True
        if item.size[0] > limit:
            raise DesignError(f"{item.key} is wider than the base", "no_solution")
        row = rows[-1] if rows else None
        if row is not None and not one_per_row and sum(i.size[0] + gap for i in row) + item.size[0] <= limit:
            row.append(item)
        else:
            rows.append([item])
    placed, depth = [], 0.0
    for row in rows:
        width = sum(i.size[0] for i in row) + gap * (len(row) - 1)
        row_depth = max(i.size[1] for i in row)
        x = -width / 2
        for item in row:
            placed.append((item, x + item.size[0] / 2, depth + item.size[1] / 2))
            x += item.size[0] + gap
        depth += row_depth + gap
    return placed, depth


def _motor_shape(p: Params, motor: str, face_x: float, side: float, axis_z: float):
    """Envelope of one gear motor. The body points inwards from the mounting face."""
    body_d = p.get(motor, "body_diameter")
    length = p.get(motor, "gear_length") + p.get(motor, "motor_length")
    start = face_x - length if side > 0 else -face_x
    body = kernel.cylinder((start, 0, axis_z), (1, 0, 0), body_d / 2, length)
    boss_l, shaft_l = p.get(motor, "boss_length"), p.get(motor, "shaft_length")
    boss = kernel.cylinder((face_x if side > 0 else -face_x, 0, axis_z), (side, 0, 0),
                           p.get(motor, "boss_diameter") / 2, boss_l)
    shaft_d = p.get(motor, "shaft_diameter")
    base_x = face_x * side
    shaft = kernel.cylinder((base_x, 0, axis_z), (side, 0, 0), shaft_d / 2, shaft_l)
    flat_l, flat_t = p.get(motor, "dflat_length"), p.get(motor, "dflat_thickness")
    if flat_t < shaft_d and 0 < flat_l <= shaft_l:
        tip = base_x + side * shaft_l
        inner = tip - side * flat_l
        cutter = kernel.box(min(tip, inner), -shaft_d, axis_z - shaft_d / 2 + flat_t,
                            max(tip, inner), shaft_d, axis_z + shaft_d)
        shaft = kernel.cut(shaft, [cutter])
    return kernel.fuse([body, boss, shaft])


def generate(request: dict, library: dict[str, Component], layout: dict) -> Design:
    """Build one candidate for a layout. Raises DesignError when impossible."""
    p = make_params(request, library)
    roles = selection(request, p)
    r = p.rules
    motor, tire = roles["motor"][0], roles["tire"][0]
    controller, battery, caster = roles["controller"][0], roles["battery"][0], roles["caster"][0]

    body_d = p.get(motor, "body_diameter")
    motor_len = p.get(motor, "gear_length") + p.get(motor, "motor_length")
    spacing = p.get(motor, "mount_hole_spacing")
    boss_d = p.get(motor, "boss_diameter")
    shaft_l = p.get(motor, "shaft_length")
    offset = p.get(motor, "shaft_offset")
    conn = [p.get(motor, f"connector_{n}") for n in ("width", "height", "depth")]
    wheel_d, wheel_w = p.get(tire, "outer_diameter"), p.get(tire, "width")
    caster_h, caster_d = p.get(caster, "height"), p.get(caster, "body_diameter")
    track = request.get("track_mm")
    if not isinstance(track, (int, float)) or isinstance(track, bool) or not 40 <= track <= 600:
        raise DesignError("track_mm (40..600) is required", "missing_input", ["track_mm"])

    items = {"battery": _footprint(p, battery, "battery", 0), "controller": _footprint(p, controller, "controller", 0)}
    boards = [_footprint(p, cid, "board", i) for i, cid in enumerate(roles.get("board", []))]
    sensors = [_footprint(p, cid, "line_sensor", i) for i, cid in enumerate(roles.get("line_sensor", []))]
    pitch_sensor = request.get("line_sensor_pitch_mm")
    if sensors and not isinstance(pitch_sensor, (int, float)):
        p.missing.append("line_sensor_pitch_mm")
    p.require_complete()
    if offset != 0:
        raise DesignError("off-centre gearmotor shafts are not supported yet", "geometry")

    axis_z = wheel_d / 2
    plate_t = r["plate_thickness"]
    plate_top = axis_z - body_d / 2 - 0.5
    plate_bottom = plate_top - plate_t
    wall_t = r["motor_wall_thickness"]
    tire_inner = track / 2 - wheel_w / 2
    gap = r["tire_clearance"] + 0.5
    wall_outer = tire_inner - gap
    face_x = wall_outer - wall_t
    half_w = wall_outer
    motor_gap = 2 * (face_x - motor_len)
    if plate_bottom < r["min_ground_clearance"]:
        raise DesignError(f"ground clearance {plate_bottom:.1f} mm is below the rule; use a larger wheel "
                          f"or a thinner plate", "no_solution")
    if motor_gap < 2 * conn[2]:
        raise DesignError(f"motor rear gap {motor_gap:.1f} mm cannot take two connectors of depth {conn[2]:g} mm; "
                          f"increase track_mm by at least {2 * conn[2] - motor_gap:.1f} mm", "no_solution")
    if spacing / 2 - r["m3_counterbore"] / 2 < boss_d / 2 + r["boss_clearance"] + r["min_wall"] - 1e-9:
        raise DesignError("motor screw counterbores would break into the boss hole", "geometry")
    if caster_h > plate_bottom + 1e-9:
        raise DesignError(f"caster height {caster_h:g} mm exceeds the plate underside {plate_bottom:.1f} mm",
                          "no_solution")

    wall_half = body_d / 2 + 4.0
    wall_top = axis_z + body_d / 2 + 2.5
    motor_zone = wall_half
    strict = request.get("symmetry", "preferred") == "strict"
    deck = layout["controller"] == "deck"
    g = r["component_gap"]

    pillar_y = motor_zone + 5.0
    pillar_x = 0.0
    if deck:
        item = items["controller"]
        if layout["rotate_controller"]:
            item.size, item.rotated = (item.size[1], item.size[0], item.size[2]), True
        pillar_x = min(half_w - 5.0, max(item.size[0] / 2, 30.0))
    start = (pillar_y + 4.0 + g) if deck else (motor_zone + g)

    zone_items: dict[str, list[Item]] = {"front": [], "rear": []}
    if not deck:
        item = items["controller"]
        if layout["rotate_controller"]:
            item.size, item.rotated = (item.size[1], item.size[0], item.size[2]), True
        zone_items[layout["controller"]].append(item)
    zone_items[layout["battery"]].append(items["battery"])
    for board in sorted(boards, key=lambda b: (-b.size[0] * b.size[1], b.key)):
        zone_items[layout["boards"]].append(board)

    placed: list[tuple[Item, float, float]] = []
    ends = {}
    for zone, sign in (("front", 1.0), ("rear", -1.0)):
        rows, depth = _pack(zone_items[zone], half_w - r["edge_margin"], g, strict)
        for item, x, y in rows:
            placed.append((item, x, sign * (start + y)))
        end = start + (depth - g if depth else 0.0)
        ends[zone] = end

    caster_zone = layout["caster"]
    caster_y = (1 if caster_zone == "front" else -1) * (ends[caster_zone] + caster_d / 2 + 2.0)
    ends[caster_zone] += caster_d + 4.0

    sensor_places = []
    if sensors:
        depth = max(s.size[1] for s in sensors)
        width = max(s.size[0] for s in sensors)
        if len(sensors) > 1 and pitch_sensor < width + 0.5:
            raise DesignError("line sensors overlap at this pitch", "no_solution")
        if pitch_sensor * (len(sensors) - 1) + width > 2 * half_w:
            raise DesignError("line sensor array is wider than the base", "no_solution")
        sensor_y = ends["front"] + 2.0 + depth / 2
        ends["front"] = sensor_y + depth / 2
        for i, sensor in enumerate(sensors):
            x = (i - (len(sensors) - 1) / 2) * pitch_sensor
            if sensor.size[2] > plate_bottom - 1.0:
                raise DesignError("line sensor does not fit under the plate", "no_solution")
            sensor_places.append((sensor, x, sensor_y))

    y_front = ends["front"] + r["edge_margin"]
    y_rear = -(ends["rear"] + r["edge_margin"])

    design = Design(request, p, dict(layout))
    keepout: list[tuple] = []

    # ---- base plate, motor walls and ribs -------------------------------
    add = [kernel.box(-half_w, y_rear, plate_bottom, half_w, y_front, plate_top)]
    cuts = []
    for _, side in SIDES:
        x_in, x_out = sorted((side * face_x, side * wall_outer))
        add.append(kernel.box(x_in, -wall_half, plate_bottom, x_out, wall_half, wall_top))
        keepout.append(_rect(x_in, -wall_half, x_out, wall_half))
        for y_sign in (-1.0, 1.0):
            y0, y1 = sorted((y_sign * (body_d / 2 + 0.75), y_sign * wall_half))
            rib_in = face_x - min(12.0, face_x - 2.0)
            x0, x1 = sorted((side * rib_in, side * face_x))
            add.append(kernel.box(x0, y0, plate_top - 0.01, x1, y1, axis_z))
            keepout.append(_rect(x0, y0, x1, y1))
        for dz in (-spacing / 2, spacing / 2):
            cuts.append(kernel.cylinder((side * (face_x - 1), 0, axis_z + dz), (side, 0, 0),
                                        r["m3_clearance"] / 2, wall_t + 2))
            cuts.append(kernel.cylinder((side * wall_outer, 0, axis_z + dz), (-side, 0, 0),
                                        r["m3_counterbore"] / 2, r["m3_head_height"]))
        cuts.append(kernel.cylinder((side * (face_x - 1), 0, axis_z), (side, 0, 0),
                                    boss_d / 2 + r["boss_clearance"], wall_t + 2))

    # ---- motor cable pass-through ---------------------------------------
    slot_x = conn[0] + 2 * r["cable_margin"]
    slot_y = conn[1] + 2 * r["cable_margin"]
    if "cable_slot_mm" in request:             # user-fixed opening; checked, not corrected
        slot_x, slot_y = (float(v) for v in request["cable_slot_mm"])
    cuts.append(kernel.box(-slot_x / 2, -slot_y / 2, plate_bottom - 1, slot_x / 2, slot_y / 2, plate_top + 1))
    keepout.append(_rect(-slot_x / 2, -slot_y / 2, slot_x / 2, slot_y / 2))
    design.cable_passes.append({
        "name": "motor_leads", "centre": [0.0, 0.0], "connector": [conn[0], conn[1]],
        "z_range": [max(0.5, plate_bottom - 3.0), plate_top + 3.0], "motor_id": motor,
    })

    # ---- controller standoffs -------------------------------------------
    hole_px = p.get(controller, "hole_pitch_x") if "hole_pitch_x" in p.component(controller).params else None
    deck_bottom = wall_top + 3.0 + 1.0
    deck_top = deck_bottom + plate_t
    board_surface = deck_top if deck else plate_top

    def standoff_points(item: Item, cx: float, cy: float) -> list[tuple[float, float]]:
        if hole_px is None:
            return []
        px, py = hole_px, p.get(item.component_id, "hole_pitch_y")
        ox = p.get(item.component_id, "hole_pattern_offset_x")
        oy = p.get(item.component_id, "hole_pattern_offset_y")
        if item.rotated:
            px, py, ox, oy = py, px, -oy, ox
        return [(cx + ox + sx * px / 2, cy + oy + sy * py / 2) for sx in (-1, 1) for sy in (-1, 1)]

    standoffs: list[tuple[float, float]] = []
    controller_item = items["controller"]
    controller_at = (0.0, 0.0)
    if deck:
        standoffs = standoff_points(controller_item, 0.0, 0.0)
    else:
        for item, x, y in placed:
            if item.role == "controller":
                controller_at = (x, y)
                standoffs = standoff_points(item, x, y)

    if not deck:
        for x, y in standoffs:
            if controller_item.lift > 0:
                add.append(kernel.cylinder((x, y, plate_top - 0.01), (0, 0, 1), 4.0, controller_item.lift + 0.01))
            cuts.append(kernel.cylinder((x, y, plate_bottom - 1), (0, 0, 1), r["m3_pilot"] / 2,
                                        plate_t + controller_item.lift + 2))
            keepout.append(_rect(x - 4, y - 4, x + 4, y + 4))

    pillars = []
    if deck:
        pillars = [(sx * pillar_x, sy * pillar_y) for sx in (-1, 1) for sy in (-1, 1)]
        for x, y in pillars:
            add.append(kernel.cylinder((x, y, plate_top - 0.01), (0, 0, 1), 4.0, deck_bottom - plate_top + 0.01))
            cuts.append(kernel.cylinder((x, y, deck_bottom - 10), (0, 0, 1), r["m3_pilot"] / 2, 11))
            keepout.append(_rect(x - 4, y - 4, x + 4, y + 4))

    # ---- footprints that must stay free of grid holes --------------------
    for item, x, y in placed:
        keepout.append(_rect(x - item.size[0] / 2, y - item.size[1] / 2,
                             x + item.size[0] / 2, y + item.size[1] / 2))
    keepout.append(_rect(-caster_d / 2, caster_y - caster_d / 2, caster_d / 2, caster_y + caster_d / 2))
    for sensor, x, y in sensor_places:
        keepout.append(_rect(x - sensor.size[0] / 2, y - sensor.size[1] / 2,
                             x + sensor.size[0] / 2, y + sensor.size[1] / 2))

    # ---- split plan (decided before the grid so lap screws keep their room) --
    split = None
    if request.get("printer"):
        limits = [p.get(request["printer"], f"build_{n}") for n in "xyz"]
        p.require_complete()
        split = _plan_split((-half_w, y_rear, half_w, y_front), limits, keepout, motor_zone, r,
                            screw_holes=pillars + ([] if deck else standoffs))
        if split:
            reach_screw = r["m3_counterbore"] / 2 + r["min_wall"]
            for x, y in split["screws"]:
                keepout.append(_rect(x - reach_screw, y - reach_screw, x + reach_screw, y + reach_screw))

    # ---- extension hole grid --------------------------------------------
    grid_points = []
    if request.get("extension_grid", True):
        step = r["grid_pitch"]
        reach = r["grid_counterbore"] / 2 + r["min_wall"]
        columns = int((half_w - reach) // step) + 1
        xs = sorted({s * (i + 0.5) * step for i in range(columns) for s in (-1, 1)
                     if (i + 0.5) * step <= half_w - reach})
        ys = [j * step for j in range(math.ceil((y_rear + reach) / step), int((y_front - reach) // step) + 1)]
        # unless symmetry is free, a hole needs its mirror image to be clear too
        mirrored = [] if request.get("symmetry") == "free" else [(-k[2], k[1], -k[0], k[3]) for k in keepout]
        for x in xs:
            for y in ys:
                clear = all(math.hypot(x - min(max(x, k[0]), k[2]), y - min(max(y, k[1]), k[3])) >= reach
                            for k in keepout + mirrored)
                if clear and split:
                    # a bore must not straddle either edge of the half-lap
                    along = x if split["axis"] == 0 else y
                    clear = all(abs(along - (split["plane"] + s * r["split_lap"] / 2)) >= reach for s in (-1, 1))
                if clear:
                    grid_points.append((x, y))
        for x, y in grid_points:
            cuts.append(kernel.cylinder((x, y, plate_bottom - 1), (0, 0, 1), r["grid_bore"] / 2, plate_t + 2))
            depth = r["grid_counterbore_depth"]
            for z, direction in ((plate_bottom, 1), (plate_top, -1)):
                cuts.append(kernel.cylinder((x, y, z - direction * 0.5), (0, 0, direction),
                                            r["grid_counterbore"] / 2, depth + 0.5))

    # ---- wheel fenders ---------------------------------------------------
    fender_screws = []
    fenders = {}
    if request.get("wheel_cover", True):
        inner = wheel_d / 2 + r["fender_radial_clearance"]
        outer = inner + r["fender_thickness"]
        x_start = tire_inner - r["tire_clearance"] - 2.0
        x_end = track / 2 + wheel_w / 2 + 1.5
        foot_top = wall_top + 3.0
        for name, side in SIDES:
            def span(a, b):
                return sorted((side * a, side * b))
            x0, x1 = span(x_start, x_end)
            ring = kernel.cut(kernel.cylinder((x0, 0, axis_z), (1, 0, 0), outer, x1 - x0),
                              [kernel.cylinder((x0 - 1, 0, axis_z), (1, 0, 0), inner, x1 - x0 + 2)])
            clip = kernel.box(x0 - 1, -inner * math.sin(math.radians(60)), axis_z + inner * 0.5,
                              x1 + 1, inner * math.sin(math.radians(60)), axis_z + outer + 1)
            shell = kernel.common(ring, clip)
            w0, w1 = span(x_start, x_start + 2.0)
            web = kernel.box(w0, -6, wall_top, w1, 6, axis_z + inner + 0.6)
            f0, f1 = span(face_x, x_start + 2.0)
            foot = kernel.box(f0, -15, wall_top, f1, 15, foot_top)
            part = kernel.fuse([shell, web, foot])
            holes = []
            screw_x = side * (face_x + 2.5)
            for sy in (-11.0, 11.0):
                holes.append(kernel.cylinder((screw_x, sy, wall_top - 1), (0, 0, 1), r["m3_clearance"] / 2, 5))
                holes.append(kernel.cylinder((screw_x, sy, foot_top), (0, 0, 1), 3.1, outer))
                cuts.append(kernel.cylinder((screw_x, sy, wall_top - 10), (0, 0, 1), r["m3_pilot"] / 2, 11))
                fender_screws.append((screw_x, sy, foot_top))
            fenders[f"wheel_cover_{name}"] = kernel.cut(part, holes)

    base = kernel.cut(kernel.fuse(add), cuts)

    # ---- controller deck -------------------------------------------------
    deck_part = None
    if deck:
        half_x = max(controller_item.size[0] / 2, pillar_x + 5.0)
        half_y = max(controller_item.size[1] / 2, pillar_y + 5.0)
        if half_x > half_w:
            raise DesignError("controller deck is wider than the base", "no_solution")
        body = [kernel.box(-half_x, -half_y, deck_bottom, half_x, half_y, deck_top)]
        holes = []
        for x, y in standoffs:
            if controller_item.lift > 0:
                body.append(kernel.cylinder((x, y, deck_top - 0.01), (0, 0, 1), 4.0, controller_item.lift + 0.01))
            holes.append(kernel.cylinder((x, y, deck_bottom - 1), (0, 0, 1), r["m3_pilot"] / 2,
                                         plate_t + controller_item.lift + 2))
        for x, y in pillars:
            if any(math.hypot(x - sx, y - sy) < 6.0 for sx, sy in standoffs):
                raise DesignError("deck pillar collides with a board standoff", "geometry")
            holes.append(kernel.cylinder((x, y, deck_bottom - 1), (0, 0, 1), r["m3_clearance"] / 2, plate_t + 2))
            holes.append(kernel.cylinder((x, y, deck_top), (0, 0, -1), r["m3_counterbore"] / 2, 2.0))
        deck_part = kernel.cut(kernel.fuse(body), holes)

    design.printed["base_plate"] = base
    if deck_part is not None:
        design.printed["controller_deck"] = deck_part
    design.printed.update(fenders)
    if caster_h < plate_bottom - 1e-9:
        design.printed["caster_spacer"] = kernel.cylinder(
            (0, caster_y, caster_h), (0, 0, 1), caster_d / 2, plate_bottom - caster_h)

    # ---- component envelopes ---------------------------------------------
    def add_instance(key, component_id, role, shape, pose):
        design.instances.append(Instance(key, component_id, role, shape, pose,
                                         p.component(component_id).color))

    for name, side in SIDES:
        add_instance(f"motor:{name}", motor, "motor", _motor_shape(p, motor, face_x, side, axis_z),
                     {"face": [side * face_x, 0.0, axis_z], "direction": [side, 0.0, 0.0]})
        x0 = side * track / 2 - wheel_w / 2
        add_instance(f"tire:{name}", tire, "tire",
                     kernel.cylinder((x0, 0, axis_z), (1, 0, 0), wheel_d / 2, wheel_w),
                     {"centre": [side * track / 2, 0.0, axis_z], "side": side})
    for item, x, y in placed:
        z = plate_top + item.lift
        add_instance(item.key, item.component_id, item.role,
                     kernel.box(x - item.size[0] / 2, y - item.size[1] / 2, z,
                                x + item.size[0] / 2, y + item.size[1] / 2, z + item.size[2]),
                     {"centre": [x, y, z], "rotated": item.rotated})
    if deck:
        item = controller_item
        z = board_surface + item.lift
        add_instance(item.key, item.component_id, item.role,
                     kernel.box(-item.size[0] / 2, -item.size[1] / 2, z,
                                item.size[0] / 2, item.size[1] / 2, z + item.size[2]),
                     {"centre": [0.0, 0.0, z], "rotated": item.rotated})
    add_instance(f"caster:{caster}:0", caster, "caster",
                 kernel.cylinder((0, caster_y, 0), (0, 0, 1), caster_d / 2, caster_h),
                 {"centre": [0.0, caster_y, 0.0]})
    for sensor, x, y in sensor_places:
        z = plate_bottom - sensor.size[2]
        add_instance(sensor.key, sensor.component_id, "line_sensor",
                     kernel.box(x - sensor.size[0] / 2, y - sensor.size[1] / 2, z,
                                x + sensor.size[0] / 2, y + sensor.size[1] / 2, plate_bottom),
                     {"centre": [x, y, z]})

    design.facts = {
        "track_mm": track, "axis_z": axis_z, "plate_bottom": plate_bottom, "plate_top": plate_top,
        "face_x": face_x, "wall_outer": wall_outer, "motor_gap": motor_gap,
        "grid_holes": len(grid_points), "controller_at": list(controller_at),
        "fender_screws": fender_screws, "outline": [-half_w, y_rear, half_w, y_front],
    }
    if split:
        _apply_split(design, split)
    return design


def _plan_split(outline, limits, keepout, motor_zone, r, screw_holes=()) -> dict | None:
    """One half-lap split across the oversize direction, or None if it fits.

    A plate that is oversize in both X and Y is left whole; the build volume
    check then reports the failure.
    """
    x0, y0, x1, y1 = outline
    over_x, over_y = x1 - x0 > limits[0], y1 - y0 > limits[1]
    if over_x == over_y:
        return None
    axis = 0 if over_x else 1
    lap = r["split_lap"]
    lo, hi = (x0, x1) if axis == 0 else (y0, y1)
    first, last = hi - limits[axis] + lap / 2, lo + limits[axis] - lap / 2
    reach = r["m3_counterbore"] / 2 + r["min_wall"]

    def free(x, y):
        return (x0 + reach <= x <= x1 - reach and y0 + reach <= y <= y1 - reach and all(
            math.hypot(x - min(max(x, k[0]), k[2]), y - min(max(y, k[1]), k[3])) >= reach for k in keepout))

    middle = (lo + hi) / 2
    candidates = sorted(_frange(math.ceil(first), last, 1.0), key=lambda c: (abs(c - middle), c))
    if axis == 1:
        candidates = [c for c in candidates if abs(c) >= motor_zone + lap / 2 + 1]
    # the half-lap must not cut through a standoff or pillar screw hole
    candidates = [c for c in candidates if all(abs(pt[axis] - c) >= lap / 2 + 4.0 for pt in screw_holes)]
    other_lo, other_hi = (y0, y1) if axis == 0 else (x0, x1)
    for plane in candidates:
        points = [((plane, v) if axis == 0 else (v, plane))
                  for v in _frange(math.ceil(other_lo + reach), other_hi - reach, 1.0)]
        points = [pt for pt in points if free(*pt)]
        if not points:
            continue
        pick = [points[0], points[-1]]
        if math.dist(*pick) >= (other_hi - other_lo) * 0.4:
            return {"axis": axis, "plane": plane, "screws": pick}
    raise DesignError("no split line leaves room for two lap screws", "no_solution")


def _apply_split(design: Design, split: dict) -> None:
    """Cut the base plate into two halves with a screwed half-lap."""
    r = design.params.rules
    base = design.printed.pop("base_plate")
    axis, plane = split["axis"], split["plane"]
    lap, clear = r["split_lap"], r["split_clearance"]
    zb, zt = design.facts["plate_bottom"], design.facts["plate_top"]
    zm = (zb + zt) / 2
    far = 10000.0

    def slab(a, b, z_lo=-far, z_hi=far):
        if axis == 0:
            return kernel.box(a, -far, z_lo, b, far, z_hi)
        return kernel.box(-far, a, z_lo, far, b, z_hi)

    low = kernel.fuse([kernel.common(base, slab(-far, plane - lap / 2)),
                       kernel.common(base, slab(plane - lap / 2, plane + lap / 2 - clear, z_hi=zm - clear / 2))])
    high = kernel.cut(base, [slab(-far, plane + lap / 2, z_hi=zm + clear / 2),
                             slab(-far, plane - lap / 2 + clear)])
    cuts_low, cuts_high = [], []
    for x, y in split["screws"]:
        cuts_high.append(kernel.cylinder((x, y, zm - 1), (0, 0, 1), r["m3_clearance"] / 2, zt - zm + 2))
        cuts_high.append(kernel.cylinder((x, y, zt), (0, 0, -1), r["m3_counterbore"] / 2, 1.0))
        cuts_low.append(kernel.cylinder((x, y, zb - 1), (0, 0, 1), r["m3_pilot"] / 2, zm - zb + 2))
    names = ("base_left", "base_right") if axis == 0 else ("base_rear", "base_front")
    design.printed = {names[0]: kernel.cut(low, cuts_low), names[1]: kernel.cut(high, cuts_high),
                      **design.printed}
    design.facts["split"] = {"axis": "xy"[axis], "plane": plane,
                             "screws": [(x, y, zt) for x, y in split["screws"]]}


def _frange(start: float, stop: float, step: float):
    value = start
    while value <= stop + 1e-9:
        yield round(value, 3)
        value += step


def layouts() -> list[dict]:
    """Every discrete arrangement the search will try, in a stable order."""
    result = []
    for controller in ("rear", "deck", "front"):
        for rotate in (False, True):
            for battery in ("front", "rear"):
                for boards in ("front", "rear"):
                    for caster in ("rear", "front"):
                        result.append({"controller": controller, "rotate_controller": rotate,
                                       "battery": battery, "boards": boards, "caster": caster})
    return result
