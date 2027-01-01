"""Parametric two-wheel differential drive base.

Coordinates: X right, Y forward, Z up, ground at z = 0, wheel axis on y = 0.
Printed parts are built mirrored about x = 0.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from types import SimpleNamespace

from ..cad import kernel
from ..library.store import Component
from . import fixtures, frame, outline, ports, wheel, wiring
from .fixtures import Fastener
from .params import DEFAULT_RULES, DesignError, Params

SIDES = (("left", -1.0), ("right", 1.0))
COUPLER_ID = "wheel-coupler-4mm-hex12"


@dataclass
class Instance:
    key: str
    component_id: str
    role: str
    shape: object
    pose: dict
    color: str
    stage: int = 2                     # assembly order
    removal: tuple = ((0, 0, 60),)     # offsets from the seated position, nearest first
    fixing: str = "screwed"            # screwed | captured | adhesive | socket | tyre


@dataclass
class Design:
    request: dict
    params: Params
    layout: dict
    printed: dict = field(default_factory=dict)       # name -> solid shape
    instances: list[Instance] = field(default_factory=list)
    facts: dict = field(default_factory=dict)         # generator notes, not evidence
    cable_passes: list[dict] = field(default_factory=list)
    fasteners: list = field(default_factory=list)
    wires: list = field(default_factory=list)
    purchased: dict = field(default_factory=dict)       # name -> (shape, bom label)
    part_info: dict = field(default_factory=dict)       # printed name -> {stage, removal}
    motion: list = field(default_factory=list)          # (name, shape) of moving parts over their travel
    extra_checks: list = field(default_factory=list)    # results of sub-assemblies checked on their own
    animation: dict = field(default_factory=dict)       # printed name -> how it moves (viewer only)
    clips: list = field(default_factory=list)           # wire posts grown from the plate
    purchased_stage: dict = field(default_factory=dict)  # assembly order of bought strips, 2.5 if absent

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
    fixing: str = "screwed"
    plug: tuple = (0.0, 0.0)           # room in front of the connectors, per footprint axis

    def margin(self) -> tuple[float, float]:
        """Extra footprint its retention structure needs on each side."""
        base = self._fixing_margin()
        plug = (self.plug[1], self.plug[0]) if self.rotated else self.plug
        return (max(base[0], plug[0]), max(base[1], plug[1]))

    def _fixing_margin(self) -> tuple[float, float]:
        fence = fixtures.FIT + fixtures.FENCE_T
        if self.fixing == "captured" and self.role == "battery":
            return (fence, fence + fixtures.SLOT_W + 1.0)
        if self.fixing == "captured":
            clip = fixtures.FIT + fixtures.CLIP_W
            return (clip, fence) if self.clip_axis() == 0 else (fence, clip)
        if self.fixing == "adhesive":
            return (fence, fence)
        return (0.0, 0.0)

    def clip_axis(self) -> int:
        """Small boards are clipped front and back so that they can sit side by side."""
        return 0 if self.role == "controller" else 1

    def span(self, axis: int) -> float:
        return self.size[axis] + 2 * self.margin()[axis]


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
        if not isinstance(count, int) or isinstance(count, bool) or not 0 <= count <= 16:
            raise DesignError(f"{component.name} の個数は 0〜16 の整数で指定してください", "missing_input", [component.id])
        if count == 0:
            continue                            # left out of the design altogether
        role = entry.get("role") or {
            "motor": "motor", "wheel": "tire", "battery": "battery", "caster": "caster",
            "controller": "controller", "breadboard": "board", "adc": "board", "servo": "servo",
            "sensor": "board",
        }.get(component.category)
        if component.id == "maker-reflect-130181" and not entry.get("role"):
            role = "line_sensor"
        if role is None:
            raise DesignError(f"{component.name} はベースに載せる部品ではありません", "no_solution")
        if role == "controller" and roles.get("controller"):
            role = "board"                      # first controller is the main one
        roles.setdefault(role, []).extend([component.id] * count)
    for role, label in (("motor", "モータ"), ("tire", "ホイール")):
        if len(roles.get(role, [])) != 2:
            raise DesignError(f"独立2輪ベースには{label}が2個必要です(指定: {len(roles.get(role, []))}個)",
                              "missing_input", [role])
        if len(set(roles[role])) != 1:
            raise DesignError(f"左右の{label}は同じ部品にしてください", "no_solution")
    for role, label in (("battery", "バッテリー"), ("controller", "制御基板")):
        if len(roles.get(role, [])) != 1:
            raise DesignError(f"ベースには{label}が1個必要です(指定: {len(roles.get(role, []))}個)",
                              "missing_input", [role])
    casters = roles.get("caster", [])
    if not 1 <= len(casters) <= 6 or len(set(casters)) != 1:
        raise DesignError(f"キャスターは同じものを1〜6個指定してください(指定: {len(casters)}個)",
                          "missing_input", ["caster"])
    if roles.get("servo"):
        raise DesignError("サーボはアームの条件で指定します(ベースの部品には入れられません)", "no_solution")
    return roles


PLUG_ROOM = 9.0

# The motor plug leaves the can radially, at right angles to the line through the two
# mounting holes (owner, 2027-01-01). Turning the motor turns holes and plug together.
PLUGS = {"up": (0.0, 0.0, 1.0), "front": (0.0, 1.0, 0.0), "rear": (0.0, -1.0, 0.0), "down": (0.0, 0.0, -1.0)}


def motor_plug(request: dict, layout: dict, default: str) -> str:
    plug = layout.get("plug") or request.get("motor_plug") or default
    if plug not in PLUGS:
        raise DesignError("motor_plug は up / front / rear / down で指定してください", "missing_input", ["motor_plug"])
    return plug


def motor_holes(plug: str, spacing: float) -> list[tuple]:
    """(dy, dz) of the two mounting holes from the shaft: across the plug direction."""
    half = spacing / 2
    return [(-half, 0.0), (half, 0.0)] if plug in ("up", "down") else [(0.0, -half), (0.0, half)]


def _footprint(params: Params, component_id: str, role: str, index: int) -> Item:
    component = params.component(component_id)
    key = f"{role}:{component_id}:{index}"
    if component.category == "controller" and "board_x" in component.params:
        size = (params.get(component_id, "board_x"), params.get(component_id, "board_y"),
                params.get(component_id, "component_height") + params.get(component_id, "board_thickness"))
        # a plug needs its own depth plus room for the wire to turn away
        plug = [0.0, 0.0]
        for port in component.ports:
            if port["face"][1] != "z":
                axis = "xy".index(port["face"][1])
                plug[axis] = max(plug[axis], port["depth"] + PLUG_ROOM)
        if "hole_pitch_x" in component.params:
            return Item(key, component_id, role, size, params.get(component_id, "underside_height"),
                        plug=tuple(plug))
        return Item(key, component_id, role, size, fixing="captured", plug=tuple(plug))
    size = (params.get(component_id, "length_x"), params.get(component_id, "length_y"),
            params.get(component_id, "height"))
    if "hole_from_front" in component.params:          # one screw through the board, header pins behind
        size = (size[0], size[1] + params.get(component_id, "pin_length"), size[2])
        return Item(key, component_id, role, size, fixing="screwed_nut")
    fixing = "adhesive" if component.category == "breadboard" else "captured"
    return Item(key, component_id, role, size, fixing=fixing)


def _pack(items: list[Item], half_width: float, gap: float, mirrored: bool) -> tuple[list, float]:
    """Centred shelf packing. Returns [(item, x_centre, y_offset)] and total depth.

    ``mirrored`` keeps every row left/right symmetric: one part on the centre
    line, or two of the same part side by side.
    """
    rows: list[list[Item]] = []
    limit = 2 * half_width
    for item in items:
        if item.span(0) > limit and item.role != "arm":     # an arm cannot be turned
            item.size = (item.size[1], item.size[0], item.size[2])
            item.rotated = True
        if item.span(0) > limit:
            raise DesignError(f"{item.key} is wider than the base", "no_solution")
        row = rows[-1] if rows else None
        joins = not mirrored or (row is not None and len(row) == 1 and row[0].component_id == item.component_id
                                 and row[0].size == item.size)
        if row is not None and joins and item.role != "arm" and sum(i.span(0) + gap for i in row) + item.span(0) <= limit:
            row.append(item)
        else:
            rows.append([item])
    placed, depth = [], 0.0
    for row in rows:
        width = sum(i.span(0) for i in row) + gap * (len(row) - 1)
        row_depth = max(i.span(1) for i in row)
        x = -width / 2
        for item in row:
            placed.append((item, x + item.span(0) / 2, depth + item.span(1) / 2))
            x += item.span(0) + gap
        depth += row_depth + gap
    return placed, depth


def _on_breadboard(host: Item, modules: list[Item], gap: float):
    """Rows of modules on the breadboard. Returns ([(module, dx, dy)], names that do not fit)."""
    width, depth = host.size[0], host.size[1]
    chosen, left = [], []
    used = 0.0
    for module in modules:
        x, y, z = module.size
        if x < y:                                   # header rows run along the columns
            x, y = y, x
        if x <= width and used + y <= depth:
            module.size, module.rotated = (x, y, z), module.size[0] < module.size[1]
            chosen.append((module, used))
            used += y + gap
        else:
            left.append(module.key)
    total = used - gap if chosen else 0.0
    return [(m, 0.0, at - total / 2 + m.size[1] / 2) for m, at in chosen], left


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


def drive(design: Design, add_instance, roles: dict, face_x: float, wall_outer: float, track: float,
          axis_z: float, plug: str) -> None:
    """The two gear motors with their wheels, which every frame carries the same way."""
    p, r = design.params, design.params.rules
    motor, tire = roles["motor"][0], roles["tire"][0]
    wheel_d, wheel_w = p.get(tire, "outer_diameter"), p.get(tire, "width")
    rim_d = p.get(tire, "inner_diameter")
    shaft_d, flat_t = p.get(motor, "shaft_diameter"), p.get(motor, "dflat_thickness")
    tire_inner = track / 2 - wheel_w / 2
    bought = "hex_flats" in p.component(tire).params
    if bought:
        hex_flats, hex_depth = p.get(tire, "hex_flats"), p.get(tire, "hex_depth")
        seat_depth, hub_t = p.get(tire, "hex_seat_depth"), p.get(tire, "hub_thickness")
    shaft_l = p.get(motor, "shaft_length")
    for name, side in SIDES:
        add_instance(f"motor:{name}", motor, "motor", _motor_shape(p, motor, face_x, side, axis_z),
                     {"face": [side * face_x, 0.0, axis_z], "direction": [side, 0.0, 0.0], "plug": PLUGS[plug]},
                     stage=1.0 if side < 0 else 1.1,
                     removal=((-side * (shaft_l + 0.5), 0, 0), (-side * (shaft_l + 0.5), 0, 60.0)))
        x0, x1 = sorted((side * tire_inner, side * (tire_inner + wheel_w)))
        ring = kernel.cut(kernel.cylinder((x0, 0, axis_z), (1, 0, 0), wheel_d / 2, x1 - x0),
                          [kernel.cylinder((x0 - 1, 0, axis_z), (1, 0, 0), rim_d / 2, x1 - x0 + 2)])
        add_instance(f"tire:{name}", tire, "tire", ring,
                     {"centre": [side * track / 2, 0.0, axis_z], "side": side},
                     stage=6, removal=(), fixing="tyre")
        if bought:
            solid, set_screw, axle = wheel.coupler(side, wall_outer, tire_inner, seat_depth, hex_depth,
                                                   hex_flats, hub_t, axis_z, shaft_d, flat_t,
                                                   face_x + shaft_l, r, f"wheel_{name}")
            design.instances[-1].shape = wheel.bought_wheel(side, tire_inner, wheel_w, wheel_d, rim_d,
                                                            seat_depth, hex_depth, hex_flats, hub_t, axis_z)
            design.instances[-1].removal = ((side * 40.0, 0, 0),)
            add_instance(f"wheel_{name}", COUPLER_ID, "coupler", solid,
                         {"side": side}, stage=5, removal=((side * 40.0, 0, 0),), fixing="set_screw")
            design.fasteners += [axle, set_screw]
        else:
            solid, set_screw = wheel.wheel(side, tire_inner, wheel_w, rim_d, axis_z, shaft_d, flat_t,
                                           face_x + shaft_l, r, f"wheel_{name}")
            design.printed[f"wheel_{name}"] = solid
            design.part_info[f"wheel_{name}"] = {"stage": 5, "removal": ((side * 40.0, 0, 0),)}
            design.fasteners.append(set_screw)


def generate(request: dict, library: dict[str, Component], layout: dict, plan_only: bool = False):
    """Build one candidate for a layout. Raises DesignError when impossible.

    ``plan_only`` stops after the arithmetic placement and returns lower bounds
    for the outline and the number of plate pieces, without building solids.
    """
    if layout.get("frame"):
        from . import stack                     # builds on this module
        return stack.generate(request, library, layout, plan_only)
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
    rim_d = p.get(tire, "inner_diameter")
    shaft_d, flat_t = p.get(motor, "shaft_diameter"), p.get(motor, "dflat_thickness")
    caster_h, caster_d = p.get(caster, "height"), p.get(caster, "body_diameter")
    threaded = "thread_diameter" in p.component(caster).params
    if len(roles["caster"]) > 2:                 # this arrangement only; the frames carry up to six
        raise DesignError("板の配置はキャスター2個までです(3個以上は中央積層の骨格で生成します)", "no_solution")
    if threaded:
        thread_d, thread_l = p.get(caster, "thread_diameter"), p.get(caster, "thread_length")
        ball_d, ball_out = p.get(caster, "ball_diameter"), p.get(caster, "ball_protrusion")
    bought = "hex_flats" in p.component(tire).params       # wheel and tyre bought as one
    if bought:
        hex_flats, hex_depth = p.get(tire, "hex_flats"), p.get(tire, "hex_depth")
        seat_depth, hub_t = p.get(tire, "hex_seat_depth"), p.get(tire, "hub_thickness")
    thread = p.get(motor, "mount_thread")
    track = request.get("track_mm")
    if not isinstance(track, (int, float)) or isinstance(track, bool) or not 40 <= track <= 600:
        raise DesignError("トレッド(track_mm)は 40〜600 mm で指定してください", "missing_input", ["track_mm"])

    items = {"battery": _footprint(p, battery, "battery", 0), "controller": _footprint(p, controller, "controller", 0)}
    boards = [_footprint(p, cid, "board", i) for i, cid in enumerate(roles.get("board", []))]
    sensors = [_footprint(p, cid, "line_sensor", i) for i, cid in enumerate(roles.get("line_sensor", []))]
    pitch_sensor = request.get("line_sensor_pitch_mm")
    if sensors and not isinstance(pitch_sensor, (int, float)):
        p.missing.append("line_sensor_pitch_mm")
    p.require_complete()
    if offset != 0:
        raise DesignError("off-centre gearmotor shafts are not supported yet", "geometry")

    if thread not in fixtures.SCREWS:
        raise DesignError(f"motor screw M{thread:g} is not supported (M3 or M2.5)", "no_solution")
    clearance, head_d, head_h, counterbore = fixtures.SCREWS[thread]
    if thread == 3.0:
        clearance, head_h, counterbore = r["m3_clearance"], r["m3_head_height"], r["m3_counterbore"]
    axis_z = wheel_d / 2
    plate_t = r["plate_thickness"]
    plate_top = axis_z - body_d / 2 - 0.5
    plate_bottom = plate_top - plate_t
    wall_t = r["motor_wall_thickness"]
    tire_inner = track / 2 - wheel_w / 2
    gap = wheel.LIP_W + r["tire_clearance"] + 0.5
    wall_outer = tire_inner - gap
    face_x = wall_outer - wall_t
    half_w = wall_outer
    motor_gap = 2 * (face_x - motor_len)
    if plate_bottom < r["min_ground_clearance"]:
        raise DesignError(f"ground clearance {plate_bottom:.1f} mm is below the rule; use a larger wheel "
                          f"or a thinner plate", "no_solution")
    # the leads leave towards the controller; the other way round they cannot always get past it
    plug = motor_plug(request, layout, "front" if layout.get("controller") == "front" else "rear")
    if motor_gap < 1.0:                      # the plugs are inside the 56.5 mm; only the cans must not meet
        raise DesignError(f"左右のモータの後端が当たります(トレッド track_mm を {1.0 - motor_gap:.1f} mm 以上広げてください)",
                          "no_solution")
    if spacing / 2 - counterbore / 2 < boss_d / 2 + r["boss_clearance"] + r["min_wall"] - 1e-9:
        raise DesignError("motor screw counterbores would break into the boss hole", "geometry")
    if caster_h > plate_bottom + 1e-9:
        raise DesignError(f"caster height {caster_h:g} mm exceeds the plate underside {plate_bottom:.1f} mm",
                          "no_solution")

    if bought and not face_x + shaft_l + 3.0 <= tire_inner + seat_depth + hex_depth - 4.0:
        raise DesignError("the coupler cannot hold the axle screw beyond the motor shaft", "no_solution")
    if not 2 * (wheel.HUB_R + wheel.RIM_T + 2) < rim_d < wheel_d - 2 * wheel.LIP_H:
        raise DesignError(f"rim diameter {rim_d:g} mm cannot be printed inside a {wheel_d:g} mm tyre", "geometry")
    wall_half = body_d / 2 + 4.0
    wall_top = axis_z + body_d / 2 + 2.5
    motor_zone = wall_half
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

    # parts that plug into the breadboard ride on it and take no room of their own
    mounted: list[tuple[Item, float, float]] = []      # child, offset from the breadboard centre
    not_mounted: list[str] = []
    host = next((b for b in boards if p.component(b.component_id).category == "breadboard"), None)
    if host is not None and request.get("breadboard_mount", True):
        modules = sorted((b for b in boards if p.component(b.component_id).category in ("sensor", "adc")),
                         key=lambda b: (-b.size[0] * b.size[1], b.key))
        mounted, not_mounted = _on_breadboard(host, modules, r["module_gap"])
        boards = [b for b in boards if all(b is not child for child, _, _ in mounted)]

    zone_items: dict[str, list[Item]] = {"front": [], "rear": [], "deck": []}
    if not deck:
        if "deck" in (layout["battery"], layout["boards"]):
            raise DesignError("an upper level exists only with the controller on it", "no_solution")
        item = items["controller"]
        if layout["rotate_controller"]:
            item.size, item.rotated = (item.size[1], item.size[0], item.size[2]), True
        zone_items[layout["controller"]].append(item)
    zone_items[layout["battery"]].append(items["battery"])
    for board in sorted(boards, key=lambda b: (-b.size[0] * b.size[1], b.key)):
        zone_items[layout["boards"]].append(board)
    unit = None
    if request.get("arm"):
        from . import mount                     # imports the arm generator, which imports this module
        unit = mount.Unit(request, library)
    raised = bool(unit) and layout.get("arm_mount") == "raised"
    if unit:            # always the front-most row, so that it works ahead of the robot
        arm_item = Item("arm", "", "arm", unit.size, fixing="bolted")
    if unit and not raised:
        zone_items["front"].append(Item("arm", "", "arm", unit.size, fixing="bolted"))

    mirrored = request.get("symmetry") == "strict"
    placed: list[tuple[Item, float, float]] = []
    ends = {}
    for zone, sign in (("front", 1.0), ("rear", -1.0)):
        rows, depth = _pack(zone_items[zone], half_w - r["edge_margin"], g, mirrored)
        for item, x, y in rows:
            placed.append((item, x, sign * (start + y)))
        ends[zone] = start + (depth - g if depth else 0.0)

    # the upper level carries the controller over the axle and, on request, the
    # battery or the small boards in front of and behind it
    upper: list[tuple[Item, float, float]] = []
    deck_front = deck_rear = 0.0
    if deck:
        half = max(items["controller"].size[1] / 2 + items["controller"].margin()[1], pillar_y + 5.0)
        deck_front = deck_rear = half
        over = sorted(zone_items["deck"], key=lambda i: (-i.size[0] * i.size[1], i.key))
        for index, item in enumerate(over):
            if item.span(0) > 2 * half_w:
                item.size, item.rotated = (item.size[1], item.size[0], item.size[2]), True
            if index % 2 == 0:
                upper.append((item, 0.0, -(deck_rear + g + item.span(1) / 2)))
                deck_rear += g + item.span(1)
            else:
                upper.append((item, 0.0, deck_front + g + item.span(1) / 2))
                deck_front += g + item.span(1)
    arm_rise = 0.0
    if raised:          # on posts above the low parts in front, so that it shares their length
        tops = [item.lift + item.size[2] for item, _, _ in placed]
        if mounted:                                  # plugged modules stand on the breadboard
            tops.append(host.size[2] + r["header_gap"] + max(child.size[2] for child, _, _ in mounted))
        # room for plugs and wires underneath; more when the arm comes back over the small boards
        room = 18.0 if layout.get("sensors") == "inner" else 10.0
        arm_rise = max(tops + [fixtures.LIP_T]) + room
        half = arm_item.span(1) / 2
        floor = max(deck_front if deck else 0.0, motor_zone) + g + half     # clear of deck and motor walls
        placed.append((arm_item, 0.0, max(floor, ends["front"] - half)))     # it may overhang the plate
    if unit and deck and not raised:           # the arm is lowered in from above, so it must miss the deck
        for index, (item, x, y) in enumerate(placed):
            if item.role == "arm":
                extra = max(0.0, deck_front + g - (y - item.span(1) / 2))
                placed[index] = (item, x, y + extra)
                ends["front"] += extra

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

    # Parts under the plate may lie beneath parts on top of it, so they only
    # have to avoid the things that reach through: strap slots and each other.
    under: list[tuple] = [] if deck else [_rect(x - 4, y - 4, x + 4, y + 4) for x, y in standoffs]
    arm_at = next(((x, y) for item, x, y in placed if item.role == "arm"), None)
    arm_holes = []
    if unit:
        cx = (unit.plate[0] + unit.plate[2]) / 2
        cy = (unit.plate[1] + unit.plate[3]) / 2
        arm_holes = [(arm_at[0] + hx - cx, arm_at[1] + hy - cy) for hx, hy in unit.holes]
    for item, x, y in placed:
        if item.role == "battery":
            half = item.span(1) / 2 + 1.0
            under.append(_rect(-half_w, y - half, half_w, y + half))
        elif item.fixing == "captured":
            reach = item.size[item.clip_axis()] / 2 + fixtures.FIT + fixtures.CLIP_W / 2
            for way in (-1, 1):
                px, py = (x + way * reach, y) if item.clip_axis() == 0 else (x, y + way * reach)
                under.append(_rect(px - 4, py - 4, px + 4, py + 4))

    def overlaps(rect):
        return any(rect[0] < o[2] and o[0] < rect[2] and rect[1] < o[3] and o[1] < rect[3] for o in under)

    def outward(sign, start_at, half_x, half_y):
        y = start_at
        while overlaps(_rect(-half_x, sign * y - half_y, half_x, sign * y + half_y)):
            y += 1.0
        return sign * y

    # "inner" puts the line sensors next to the motors, under the boards, with the
    # caster beyond them, so that the three do not stand in line one after another
    inner_sensors = layout.get("sensors") == "inner"
    screwed_sensor = bool(sensors) and sensors[0].fixing == "screwed_nut"
    sensor_places, solid = [], []             # solid: where the plate itself is used by the sensors
    span = depth = sensor_y = 0.0

    def place_sensors():
        nonlocal span, depth, sensor_y
        fence = fixtures.FIT + fixtures.FENCE_T
        behind = 0.0                              # room for the plug and the slot its wire goes up through
        if screwed_sensor:
            if len({item.component_id for item in sensors}) > 1:
                raise DesignError("all line sensors must be the same part", "no_solution")
            spec = ports.port_specs(SimpleNamespace(params=p, request=request), sensors[0].component_id)["signal"]
            behind = spec["depth"] + 8.0
            fence = r["min_wall"] + fixtures.FIT / 2
        depth = max(s.size[1] for s in sensors) + (behind if screwed_sensor
                                                   else 2 * (fixtures.FIT + fixtures.CLIP_W))
        width = max(s.size[0] for s in sensors) + 2 * fence
        if len(sensors) > 1 and pitch_sensor < width + 0.5:
            raise DesignError("line sensors overlap at this pitch", "no_solution")
        span = pitch_sensor * (len(sensors) - 1) + width
        if span > 2 * half_w:
            raise DesignError("line sensor array is wider than the base", "no_solution")
        nearest = motor_zone + depth / 2 + g
        if not inner_sensors:
            nearest = max(nearest, ends["front"] - depth / 2)
        sensor_y = outward(1.0, nearest, span / 2, depth / 2)
        ends["front"] = max(ends["front"], sensor_y + depth / 2)
        for i, sensor in enumerate(sensors):
            x = (i - (len(sensors) - 1) / 2) * pitch_sensor
            if not screwed_sensor and sensor.size[2] + fixtures.LIP_T > plate_bottom - r["min_ground_clearance"]:
                raise DesignError("line sensor does not fit under the plate", "no_solution")
            sensor_places.append((sensor, x, sensor_y + behind / 2))
        if screwed_sensor:                        # the plug space under the plate is taken too
            under.append(_rect(-span / 2, sensor_y - depth / 2, span / 2, sensor_y + depth / 2))
            for item, x, y in sensor_places:
                front = y + item.size[1] / 2
                slot_y = front - item.size[1] - (behind - 8.0) - 4.0
                solid.append(_rect(x - item.size[0] / 2 - 2, front - 17, x + item.size[0] / 2 + 2, front + 2))
                solid.append(_rect(x - 6, slot_y - 5, x + 6, slot_y + 5))


    if sensors and inner_sensors:
        place_sensors()

    caster_zone = layout["caster"]
    caster_sign = 1.0 if caster_zone == "front" else -1.0
    caster_reach = caster_d / 2 + 4.0
    caster_count = len(roles["caster"])
    caster_x = 0.0
    if caster_count == 2:                  # side by side, as far apart as the walls allow
        caster_x = min(half_w - caster_reach - 2.0, 40.0)
        if caster_x < caster_reach:
            raise DesignError("the base is too narrow for two casters", "no_solution")
    caster_xs = [0.0] if caster_count == 1 else [-caster_x, caster_x]
    # a screw-in caster whose thread ends above the plate must not have a part over it
    thread_out = threaded and caster_h + thread_l > plate_top + 0.5
    before = len(under)
    if thread_out:
        for item, x, y in placed:
            if item.role == "arm" and raised:       # it stands on posts, well above the thread
                continue
            under.append(_rect(x - item.size[0] / 2, y - item.size[1] / 2,
                               x + item.size[0] / 2, y + item.size[1] / 2))
    caster_y = outward(caster_sign, max(motor_zone + caster_reach, ends[caster_zone] - caster_reach),
                       caster_x + caster_reach, caster_reach)
    del under[before:]
    for cx_ in caster_xs:
        under.append(_rect(cx_ - caster_reach, caster_y - caster_reach, cx_ + caster_reach, caster_y + caster_reach))
    ends[caster_zone] = max(ends[caster_zone], abs(caster_y) + caster_reach)

    if sensors and not inner_sensors:
        place_sensors()

    if unit:        # the arm goes as far forward as its screws allow, sharing the plate with parts under it
        index = next(i for i, (item, _, _) in enumerate(placed) if item.role == "arm")
        item, x, y = placed[index]
        half = item.span(1) / 2
        cx, cy = (unit.plate[0] + unit.plate[2]) / 2, (unit.plate[1] + unit.plate[3]) / 2
        taken = list(under)
        if screwed_sensor:          # plugs hang below the plate and do not get in the way of a pilot hole
            taken = [o for o in taken if o != _rect(-span / 2, sensor_y - depth / 2,
                                                    span / 2, sensor_y + depth / 2)] + solid

        def holes_at(at):
            return [(x + hx - cx, at + hy - cy) for hx, hy in unit.holes]

        if raised:          # the posts stand on the plate, so they must miss the parts on it too
            taken += [_rect(a - i.span(0) / 2, b - i.span(1) / 2, a + i.span(0) / 2, b + i.span(1) / 2)
                      for i, a, b in placed if i.role != "arm"]

        def free(at):
            return not any(rect[0] < a + 4 and a - 4 < rect[2] and rect[1] < b + 4 and b - 4 < rect[3]
                           for a, b in holes_at(at) for rect in taken)

        lowest = y                                  # never back into the parts behind it
        wanted = max(lowest, ends["front"] - half)
        candidates = [wanted - k for k in range(int(wanted - lowest) + 1)]
        candidates += [wanted + k for k in range(1, 120)]
        chosen = next((c for c in candidates if free(c)), None)
        if chosen is None:
            raise DesignError("the arm's screws collide with parts under the plate", "no_solution")
        placed[index] = (item, x, chosen)
        # posts need the plate only under themselves; a flat-bolted arm needs it under all of it
        ends["front"] = max(ends["front"], max(b for _, b in holes_at(chosen)) + 5.0 if raised else chosen + half)
        arm_at = (x, chosen)
        arm_holes = holes_at(chosen)

    y_front = ends["front"] + r["edge_margin"]
    y_rear = -(ends["rear"] + r["edge_margin"])
    limit = None
    if request.get("competition"):
        from ..verify import competition
        limit = competition.selected(request)[0]["start_size_mm"]
    if plan_only:
        extra = 1 if deck else 0
        overall = max(y_front, deck_front) - min(y_rear, -deck_rear)
        if unit:
            # The arm, lengthened as it will be built, reaches past the plate. Measured
            # only back to where a wheel, the caster or a part certainly is, so that
            # this stays a lower bound of the finished robot.
            ahead = arm_at[1] + unit.reaching(request, library, arm_at[1], y_front, plate_top + arm_rise,
                                              r["min_ground_clearance"], plate_top, check=False).extent()[1]
            behind = [-wheel_d / 2, caster_y - caster_d / 2]
            behind += [y - item.size[1] / 2 for item, _, y in [*placed, *sensor_places, *upper] if item.role != "arm"]
            if deck:
                behind.append(-controller_item.size[1] / 2)
            overall = max(overall, ahead - min(behind))
        # the plate can only be shorter than this by its rounded corners
        if limit and overall > limit[1] + 2.0:
            raise DesignError(f"大会の開始サイズ {limit[1]} mm を超えます(全長 約{overall:.0f} mm)", "no_solution")
        if request.get("printer"):
            limit_x, limit_y = (p.get(request["printer"], f"build_{n}") for n in "xy")
            p.require_complete()
            length, width = y_front - y_rear, 2 * half_w
            if (length > limit_y) != (width > limit_x):          # oversize both ways is never split
                long_, limit = (length, limit_y) if length > limit_y else (width, limit_x)
                extra += 1 if long_ <= 2 * limit - r["split_lap"] else 2
        # a rough centre of mass from the boxes: only used to decide what to try first
        weights = [(item.size[0] * item.size[1] * item.size[2] * (0.2 if item.role == "arm" else 1.0), y)
                   for item, _, y in placed]
        weights += [(item.size[0] * item.size[1] * item.size[2], y) for item, _, y in sensor_places]
        weights += [(caster_count * caster_d * caster_d * caster_h * 0.6, caster_y),
                    (2 * body_d * body_d * motor_len * 0.8, 0.0)]
        weights += [(item.size[0] * item.size[1] * item.size[2], y) for item, _, y in upper]
        if deck:
            weights.append((controller_item.size[0] * controller_item.size[1] * controller_item.size[2], 0.0))
        cy = sum(w * y for w, y in weights) / sum(w for w, _ in weights)
        balanced = min(0.0, caster_y) <= cy <= max(0.0, caster_y)
        return {"length": overall, "extra_parts": extra, "balanced": balanced}
    if unit:                # now that the front edge is known, lengthen the arm to work beyond it
        unit = unit.reaching(request, library, arm_at[1], y_front, plate_top + arm_rise,
                             r["min_ground_clearance"], plate_top)

    design = Design(request, p, dict(layout))
    keepout: list[tuple] = []
    plate = (plate_bottom, plate_top)
    fixings: list[fixtures.Fixing] = []
    footprints: list[tuple] = []   # where parts sit: no grid holes, windows allowed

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
        for back in (14.0, 30.0):
            if back + 3.0 < motor_len - 4.0:
                x0, x1 = sorted((side * (face_x - back - 3.0), side * (face_x - back)))
                top = axis_z - body_d / 2 * math.cos(math.radians(40))
                saddle = kernel.cut(kernel.box(x0, -body_d / 2 * 0.75, plate_top - 0.01, x1, body_d / 2 * 0.75, top),
                                    [kernel.cylinder((x0 - 1, 0, axis_z), (1, 0, 0), body_d / 2 + 0.2, x1 - x0 + 2)])
                add.append(saddle)
                keepout.append(_rect(x0, -body_d / 2 * 0.75, x1, body_d / 2 * 0.75))
        for dy, dz in motor_holes(plug, spacing):
            cuts.append(kernel.cylinder((side * (face_x - 1), dy, axis_z + dz), (side, 0, 0),
                                        clearance / 2, wall_t + 2))
            cuts.append(kernel.cylinder((side * wall_outer, dy, axis_z + dz), (-side, 0, 0),
                                        counterbore / 2, head_h))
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

    # ---- module retention ------------------------------------------------
    for item, x, y in placed:
        label = item.key.replace(":", "_").replace(".", "_")
        if item.role == "battery":
            fixings.append(fixtures.strap(label, x, y, item.size[0], item.size[1], item.size[2], plate, r))
        elif item.fixing == "captured":
            fixings.append(fixtures.clamp(label, x, y, item.size[0], item.size[1], item.size[2], plate, 1, r, 2.5,
                                          item.clip_axis()))
        elif item.fixing == "adhesive":
            fixings.append(fixtures.fences_only(x, y, item.size[0], item.size[1], item.size[2], plate))
    if controller_item.fixing == "captured" and deck:
        raise DesignError("a board without mounting holes cannot go on the deck yet", "no_solution")

    if unit:                    # pilot holes for the screws that hold the arm
        for x, y in arm_holes:
            if arm_rise:
                add.append(kernel.cylinder((x, y, plate_top - 0.01), (0, 0, 1), 4.0, arm_rise + 0.01))
            cuts.append(kernel.cylinder((x, y, plate_bottom - 1), (0, 0, 1), r["m3_pilot"] / 2,
                                        plate_t + arm_rise + 2))
        half_x, half_y = unit.size[0] / 2, unit.size[1] / 2
        if raised:
            keepout += [_rect(x - 5.0, y - 5.0, x + 5.0, y + 5.0) for x, y in arm_holes]
        else:
            keepout.append(_rect(arm_at[0] - half_x, arm_at[1] - half_y, arm_at[0] + half_x, arm_at[1] + half_y))

    upper_fixings: list[fixtures.Fixing] = []
    for item, x, y in upper:
        label = item.key.replace(":", "_").replace(".", "_")
        level = (deck_bottom, deck_top)
        if item.role == "battery":
            fixing = fixtures.strap(label, x, y, item.size[0], item.size[1], item.size[2], level, r)
        elif item.fixing == "captured":
            fixing = fixtures.clamp(label, x, y, item.size[0], item.size[1], item.size[2], level, 1, r, 3.1,
                                    item.clip_axis())
        else:
            fixing = fixtures.fences_only(x, y, item.size[0], item.size[1], item.size[2], level)
        for name in fixing.parts:
            fixing.info.setdefault(name, {"stage": 3.1, "removal": ((0, 0, 60),)})
        upper_fixings.append(fixing)
        design.purchased_stage.update({name: 3.3 for name in fixing.purchased})   # after what it holds

    # ---- footprints that must stay free of grid holes --------------------
    for item, x, y in placed:
        if item.role == "arm" and raised:
            continue
        footprints.append(_rect(x - item.span(0) / 2, y - item.span(1) / 2,
                             x + item.span(0) / 2, y + item.span(1) / 2))
    reach_c = caster_d / 2 + 4.0
    for index, at_x in enumerate(caster_xs):
        keepout.append(_rect(at_x - reach_c, caster_y - reach_c, at_x + reach_c, caster_y + reach_c))
        if threaded:
            spacer = "caster_spacer" if caster_count == 1 else f"caster_spacer_{index + 1}"
            fixings.append(fixtures.threaded_socket(at_x, caster_y, thread_d, thread_l, caster_h, plate, r, spacer))
        else:
            fixing = fixtures.caster_socket(at_x, caster_y, caster_d, caster_h, plate_bottom, r, 2)
            if caster_count == 2:
                fixing.fasteners = [replace(f, name=f.name.replace("caster:", f"caster{index + 1}:"))
                                    for f in fixing.fasteners]
            fixings.append(fixing)
    sensor_drop = 0.0
    sensor_face = None
    if screwed_sensor:
        sid = sensor_places[0][0].component_id
        wanted = request.get("sensor_ground_height_mm")
        if wanted is None:
            found = p.value(sid, "sensing_height")
            wanted = found.value if found else None
        if wanted is None:
            raise DesignError("line sensor height is unknown", "missing_input", [f"{sid}.sensing_height"])
        sensor_face = float(wanted)
        tall, board_t = sensor_places[0][0].size[2], p.get(sid, "board_thickness")
        near, far_ = p.get(sid, "sensing_distance_min") if "sensing_distance_min" in p.component(sid).params else 1.0, \
            p.get(sid, "sensing_distance_max") if "sensing_distance_max" in p.component(sid).params else 40.0
        if not max(near, 2.0) <= sensor_face <= far_:
            raise DesignError(f"sensor height {sensor_face:g} mm is outside the usable range", "no_solution")
        if plate_bottom - sensor_face - tall < fixtures.SHIMS * fixtures.SHIM_T + r["min_wall"]:
            raise DesignError(f"sensor height {sensor_face:g} mm leaves no room for its spacer", "no_solution")
        pin = p.get(sid, "pin_length")
        for sensor, x, y in sensor_places:
            label = sensor.key.replace(":", "_").replace(".", "_")
            front = y + sensor.size[1] / 2
            hole_y = front - p.get(sid, "hole_from_front")
            fixing = fixtures.board_screw_mount(label, x, hole_y, front, sensor.size[0] / 2, sensor_face,
                                                board_t, tall, plate, r)
            spec = ports.port_specs(SimpleNamespace(params=p, request=request), sid)["signal"]
            back = front - sensor.size[1]
            slot_y = back - spec["depth"] - 4.0
            fixing.cut.append(kernel.box(x - 6.0, slot_y - 5.0, plate_bottom - 1, x + 6.0, slot_y + 5.0, plate_top + 1))
            keepout.append(_rect(x - 6.0, slot_y - 5.0, x + 6.0, slot_y + 5.0))
            fixings.append(fixing)
        sensor_places_done, sensor_places = sensor_places, []
    else:
        sensor_places_done = []
    if sensor_places:
        wanted = request.get("sensor_ground_height_mm")
        if wanted is not None:
            sensor_drop = plate_bottom - sensor_places[0][0].size[2] - float(wanted)
            if sensor_drop < 0 or float(wanted) < r["min_ground_clearance"] + fixtures.LIP_T:
                raise DesignError(f"sensor height {wanted:g} mm is not reachable under this plate", "no_solution")
    for sensor, x, y in sensor_places:
        reach_x = sensor.size[0] / 2 + fixtures.FIT + fixtures.FENCE_T
        reach_y = sensor.size[1] / 2 + fixtures.FIT + fixtures.CLIP_W
        keepout.append(_rect(x - reach_x, y - reach_y, x + reach_x, y + reach_y))
        face = plate_bottom - sensor_drop
        label = sensor.key.replace(":", "_").replace(".", "_")
        fixing = fixtures.clamp(label, x, y, sensor.size[0], sensor.size[1], sensor.size[2],
                                (face, plate_top), -1, r, 2.5, 1)
        if sensor_drop > 0:          # integral pedestal that carries the sensor lower
            fixing.add.append(kernel.box(x - reach_x, y - reach_y, face, x + reach_x, y + reach_y,
                                         plate_bottom + 0.01))
        fixings.append(fixing)
        # the plug goes up through the plate
        spec = ports.port_specs(SimpleNamespace(params=p, request=request), sensor.component_id).get("signal")
        if spec and spec.get("face") == "+z":
            half_slot = spec["diameter"] / 2 + 2.0
            sx, sy = x + spec["at"][0], y + spec["at"][1]
            fixing.cut.append(kernel.box(sx - half_slot, sy - half_slot, face - 1,
                                         sx + half_slot, sy + half_slot, plate_top + 1))

    # ---- outline: only as wide and as long as what it carries needs --------
    strict_shape = request.get("symmetry") != "free"
    wanted = [_rect(-half_w, -wall_half, half_w, wall_half)] + list(keepout) + list(footprints)
    for fixing in fixings:
        for shape in fixing.add + fixing.cut:
            lo, hi = kernel.bbox(shape)
            wanted.append((lo[0], lo[1], hi[0], hi[1]))
    contour = outline.rounded_hull(wanted, r["edge_margin"], r["corner_radius"], half_w, strict_shape)
    _, y_rear, _, y_front = outline.bounds(contour)
    add[0] = kernel.prism_xy(contour, plate_bottom, plate_top)

    # ---- split plan (decided before the grid so lap screws keep their room) --
    split = None
    if request.get("printer"):
        limits = [p.get(request["printer"], f"build_{n}") for n in "xyz"]
        p.require_complete()
        split = _plan_split(outline.bounds(contour), limits, keepout, motor_zone, r,
                            screw_holes=pillars + ([] if deck else standoffs) + arm_holes
                            + [f.seat[:2] for fixing in fixings for f in fixing.fasteners if not f.grub],
                            contour=contour)
        if split:
            reach_screw = r["m3_counterbore"] / 2 + r["min_wall"]
            for x, y in split["screws"]:
                keepout.append(_rect(x - reach_screw, y - reach_screw, x + reach_screw, y + reach_screw))

    # ---- extension holes and lightening ----------------------------------
    # unless symmetry is free, a feature needs its mirror image to be clear too
    for fixing in fixings:          # the retention structures themselves
        for shape in fixing.add + fixing.cut + list(fixing.parts.values()) + [s for s, _ in fixing.purchased.values()]:
            lo, hi = kernel.bbox(shape)
            keepout.append((lo[0], lo[1], hi[0], hi[1]))

    def doubled(rects):
        return rects if request.get("symmetry") == "free" else \
            rects + [(-k[2], k[1], -k[0], k[3]) for k in rects]

    blocked = doubled(keepout)
    occupied = doubled(footprints)
    lap_edges = [plane + s * r["split_lap"] / 2 for plane in split["planes"] for s in (-1, 1)] if split else []

    def clear_of(x, y, reach, areas):
        if outline.depth_inside(contour, x, y) < reach - 1e-6:
            return False
        if any(math.hypot(x - min(max(x, k[0]), k[2]), y - min(max(y, k[1]), k[3])) < reach for k in areas):
            return False
        along = (x if split["axis"] == 0 else y) if split else 0.0
        return all(abs(along - edge) >= reach for edge in lap_edges)

    standard = request.get("extension_standard", "lego")
    if standard not in ("lego", "m3"):
        raise DesignError("extension_standard must be 'lego' or 'm3'", "missing_input", ["extension_standard"])
    bore = r["grid_bore"] if standard == "lego" else r["m3_clearance"]
    outer_bore = r["grid_counterbore"] if standard == "lego" else r["m3_clearance"]
    step = r["grid_pitch"] if standard == "lego" else r["m3_grid_pitch"]
    lightening = bool(request.get("lightening", True))

    grid_points = []
    if request.get("extension_grid", True):
        reach = outer_bore / 2 + r["min_wall"]
        columns = int((half_w - reach) // step) + 1
        xs = sorted({s * (i + 0.5) * step for i in range(columns) for s in (-1, 1)
                     if (i + 0.5) * step <= half_w - reach})
        ys = [j * step for j in range(math.ceil((y_rear + reach) / step), int((y_front - reach) // step) + 1)]
        for x in xs:
            for y in ys:
                framed = not lightening or outline.depth_inside(contour, x, y) < reach + 0.75 * step
                if framed and clear_of(x, y, reach, blocked + occupied):
                    grid_points.append((x, y))
        for x, y in grid_points:
            cuts.append(kernel.cylinder((x, y, plate_bottom - 1), (0, 0, 1), bore / 2, plate_t + 2))
            if standard == "lego":
                depth = r["grid_counterbore_depth"]
                for z, direction in ((plate_bottom, 1), (plate_top, -1)):
                    cuts.append(kernel.cylinder((x, y, z - direction * 0.5), (0, 0, direction),
                                                outer_bore / 2, depth + 0.5))

    # ---- wheel fenders ---------------------------------------------------
    fender_screws = []
    fenders = {}
    if request.get("wheel_cover", True):
        inner = wheel_d / 2 + r["fender_radial_clearance"]
        outer = inner + r["fender_thickness"]
        x_start = tire_inner - wheel.LIP_W - r["tire_clearance"] - 2.0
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
            f0, f1 = span(face_x - 0.6, x_start + 2.0)   # keeps material around the screw holes
            foot = kernel.box(f0, -15, wall_top, f1, 15, foot_top)
            part = kernel.fuse([shell, web, foot])
            holes = []
            screw_x = side * (face_x + 2.5)
            for sy in (-11.0, 11.0):
                holes.append(kernel.cylinder((screw_x, sy, wall_top - 1), (0, 0, 1), r["m3_clearance"] / 2, 5))
                holes.append(kernel.cylinder((screw_x, sy, foot_top), (0, 0, 1), 3.1, outer))
                cuts.append(kernel.cylinder((screw_x, sy, wall_top - 10), (0, 0, 1), r["m3_pilot"] / 2, 11))
                fender_screws.append(Fastener(f"wheel_cover_{name}:screw_{1 if sy < 0 else 2}",
                                              (screw_x, sy, foot_top), (0, 0, -1), 10, 4))
            fenders[f"wheel_cover_{name}"] = kernel.cut(part, holes)

    for fixing in fixings:
        add += fixing.add
        cuts += fixing.cut
    base = kernel.cut(kernel.fuse(add), cuts)
    voids: dict[str, list] = {}
    plain = {"base_plate": base}
    if lightening:
        rib = r["window_rib"]
        discs = [(x, y, outer_bore / 2 + frame.ISLAND) for x, y in grid_points]
        rails = []          # the edges of a half-lap stay solid from side to side
        for edge in lap_edges:
            rails.append((-half_w, edge - rib, half_w, edge + rib) if split["axis"] == 1 else
                         (edge - rib, y_rear, edge + rib, y_front))
        base, voids["base_plate"] = frame.lighten(base, contour, plate_bottom, plate_top, blocked, discs,
                                      r["frame_rim"], rib, r["frame_pitch"], rails,
                                      request.get("symmetry") != "free")

    # ---- controller deck -------------------------------------------------
    deck_part = None
    if deck:
        wanted = [_rect(-controller_item.size[0] / 2, -controller_item.size[1] / 2,
                        controller_item.size[0] / 2, controller_item.size[1] / 2)]
        wanted += [_rect(x - 4, y - 4, x + 4, y + 4) for x, y in pillars + standoffs]
        wanted += [_rect(x - item.span(0) / 2, y - item.span(1) / 2, x + item.span(0) / 2, y + item.span(1) / 2)
                   for item, x, y in upper]
        for fixing in upper_fixings:
            for shape in fixing.add + fixing.cut:
                lo, hi = kernel.bbox(shape)
                wanted.append((lo[0], lo[1], hi[0], hi[1]))
        deck_contour = outline.rounded_hull(wanted, 1.0, 5.0, None, strict_shape)
        if max(abs(x) for x, _ in deck_contour) > half_w + 1e-6:
            raise DesignError("controller deck is wider than the base", "no_solution")
        body = [kernel.prism_xy(deck_contour, deck_bottom, deck_top)]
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
        for fixing in upper_fixings:
            body += fixing.add
            holes += fixing.cut
        deck_part = kernel.cut(kernel.fuse(body), holes)
        plain["controller_deck"] = deck_part
        if lightening:
            used = [_rect(x - 4, y - 4, x + 4, y + 4) for x, y in pillars + standoffs]
            for fixing in upper_fixings:
                for shape in fixing.add + fixing.cut + [s for s, _ in fixing.purchased.values()]:
                    lo, hi = kernel.bbox(shape)
                    used.append((lo[0], lo[1], hi[0], hi[1]))
            deck_part, voids["controller_deck"] = frame.lighten(deck_part, deck_contour, deck_bottom, deck_top, doubled(used), [],
                                            r["frame_rim"], r["window_rib"], r["frame_pitch"],
                                            mirrored=request.get("symmetry") != "free")
        for i, (x, y) in enumerate(pillars):
            design.fasteners.append(Fastener(f"controller_deck:screw_{i + 1}", (x, y, deck_top - 2.0),
                                             (0, 0, -1), fixtures.standard_length(plate_t - 2.0 + 6.0), 3))

    design.printed["base_plate"] = base
    design.part_info["base_plate"] = {"stage": 0, "removal": ()}
    if deck_part is not None:
        design.printed["controller_deck"] = deck_part
        design.facts_deck = (deck_bottom, deck_top)
        design.part_info["controller_deck"] = {"stage": 3, "removal": ((0, 0, 40),)}
    for name, part in fenders.items():
        design.printed[name] = part
        design.part_info[name] = {"stage": 4, "removal": ((0, 0, 60),)}
    design.fasteners += fender_screws
    for fixing in fixings + upper_fixings:
        design.fasteners += fixing.fasteners
        design.purchased.update(fixing.purchased)
        for name, part in fixing.parts.items():
            design.printed[name] = part
            lower = kernel.bbox(part)[0][2] < plate_bottom - 0.5
            design.part_info[name] = fixing.info.get(name) or \
                {"stage": 2.5, "removal": ((0, 0, -40),) if lower else ((0, 0, 60),)}

    # motor screws and controller board screws
    for name, side in SIDES:
        for i, (dy, dz) in enumerate(motor_holes(plug, spacing)):
            seat_x = side * (wall_outer - head_h)
            design.fasteners.append(Fastener(f"motor_{name}:screw_{i + 1}", (seat_x, dy, axis_z + dz),
                                             (-side, 0.0, 0.0), 6, 1.2, into="component", thread=thread))
    if controller_item.fixing == "screwed":
        cz = board_surface + controller_item.lift + p.value(controller, "board_thickness").value
        for i, (x, y) in enumerate(standoffs):
            length = fixtures.standard_length(cz - board_surface - controller_item.lift + 6.0)
            design.fasteners.append(Fastener(f"controller:screw_{i + 1}", (x, y, cz), (0, 0, -1),
                                             length, 3.3 if deck else 2))

    # ---- component envelopes and printed wheels --------------------------
    def add_instance(key, component_id, role, shape, pose, **extra):
        design.instances.append(Instance(key, component_id, role, shape, pose,
                                         p.component(component_id).color, **extra))

    drive(design, add_instance, roles, face_x, wall_outer, track, axis_z, plug)
    for item, x, y in placed:
        if item.role == "arm":
            continue
        z = plate_top + item.lift
        add_instance(item.key, item.component_id, item.role,
                     kernel.box(x - item.size[0] / 2, y - item.size[1] / 2, z,
                                x + item.size[0] / 2, y + item.size[1] / 2, z + item.size[2]),
                     {"centre": [x, y, z], "rotated": item.rotated}, fixing=item.fixing)
    if deck:
        item = controller_item
        z = board_surface + item.lift
        add_instance(item.key, item.component_id, item.role,
                     kernel.box(-item.size[0] / 2, -item.size[1] / 2, z,
                                item.size[0] / 2, item.size[1] / 2, z + item.size[2]),
                     {"centre": [0.0, 0.0, z], "rotated": item.rotated}, stage=3.2, fixing=item.fixing)
    for item, x, y in upper:
        z = deck_top
        add_instance(item.key, item.component_id, item.role,
                     kernel.box(x - item.size[0] / 2, y - item.size[1] / 2, z,
                                x + item.size[0] / 2, y + item.size[1] / 2, z + item.size[2]),
                     {"centre": [x, y, z], "rotated": item.rotated}, stage=3.15, fixing=item.fixing)
    if mounted:
        carrier = next(i for i in design.instances if i.key == host.key)
        cx_, cy_, cz_ = carrier.pose["centre"]
        for child, dx, dy in mounted:
            z = cz_ + host.size[2] + r["header_gap"]
            add_instance(child.key, child.component_id, child.role,
                         kernel.box(cx_ + dx - child.size[0] / 2, cy_ + dy - child.size[1] / 2, z,
                                    cx_ + dx + child.size[0] / 2, cy_ + dy + child.size[1] / 2, z + child.size[2]),
                         {"centre": [cx_ + dx, cy_ + dy, z], "rotated": child.rotated, "on": host.key},
                         stage=carrier.stage + 0.05, fixing="plugged")
    for index, at_x in enumerate(caster_xs):
        if threaded:        # ball, hexagon and the core of the thread
            hexed = p.get(caster, "hex_flats")
            shape = kernel.fuse([
                kernel.cylinder((at_x, caster_y, 0), (0, 0, 1), ball_d / 2, ball_out + 0.01),
                fixtures.hexagon((at_x, caster_y, ball_out), "z", hexed, caster_h - ball_out),
                kernel.cylinder((at_x, caster_y, caster_h - 0.01), (0, 0, 1), thread_d / 2 - 0.55, thread_l)])
        else:
            shape = kernel.cylinder((at_x, caster_y, 0), (0, 0, 1), caster_d / 2, caster_h)
        add_instance(f"caster:{caster}:{index}", caster, "caster", shape,
                     {"centre": [at_x, caster_y, 0.0]}, removal=((0, 0, -40),), fixing="socket")
    for sensor, x, y in sensor_places_done:
        sid = sensor.component_id
        tall, board_t, pin = sensor.size[2], p.get(sid, "board_thickness"), p.get(sid, "pin_length")
        half, front = sensor.size[0] / 2, y + sensor.size[1] / 2
        back = front - sensor.size[1] + pin                  # end of the board; pins reach beyond it
        hole_y = front - p.get(sid, "hole_from_front")
        under_side = sensor_face + tall - board_t
        board = kernel.cut(kernel.box(x - half, back, under_side, x + half, front, sensor_face + tall),
                           [kernel.cylinder((x, hole_y, under_side - 1), (0, 0, 1),
                                            p.get(sid, "hole_diameter") / 2, board_t + 2)])
        shape = kernel.fuse([board,
                             kernel.box(x - 2.5, front - 3.5, sensor_face, x + 2.5, front - 0.5, under_side + 0.01),
                             kernel.box(x - 3.9, back + 0.5, sensor_face + 0.1, x + 3.9, back + 3.0, under_side + 0.01),
                             kernel.box(x - 3.0, back - pin, under_side - 1.2, x + 3.0, back + 0.51, under_side - 0.6)])
        add_instance(sensor.key, sid, "line_sensor", shape, {"centre": [x, y, sensor_face]},
                     stage=2, removal=((0, 0, -40),), fixing="screwed_nut")
    for sensor, x, y in sensor_places:
        top = plate_bottom - sensor_drop
        z = top - sensor.size[2]
        add_instance(sensor.key, sensor.component_id, "line_sensor",
                     kernel.box(x - sensor.size[0] / 2, y - sensor.size[1] / 2, z,
                                x + sensor.size[0] / 2, y + sensor.size[1] / 2, top),
                     {"centre": [x, y, z]}, removal=((0, 0, -40),), fixing="captured")

    design.facts = {
        "track_mm": track, "axis_z": axis_z, "plate_bottom": plate_bottom, "plate_top": plate_top,
        "face_x": face_x, "wall_outer": wall_outer, "motor_gap": motor_gap,
        "grid_holes": len(grid_points), "windows": sum(len(v) for v in voids.values()), "controller_at": list(controller_at),
        "extension_standard": standard, "outline": [-half_w, y_rear, half_w, y_front],
    }
    design.facts["breadboard"] = {"mounted": [c.key for c, _, _ in mounted], "not_mounted": not_mounted}
    if unit:
        unit.place(design, arm_at[0], arm_at[1], plate_top + arm_rise, plate_bottom)
        design.facts["arm"]["rise_mm"] = round(arm_rise, 1)
    design.voids = voids
    if split:
        _apply_split(design, split)
    wiring.route(design)
    from . import clips                     # uses the assembly bodies, which import this module's types

    clips.place(design)
    for name, part in design.printed.items():          # quick refusals for the interference checks
        source = "base_plate" if name.startswith("base_") else name
        if not voids.get(source):
            continue
        solid = plain[source]
        if name != source:                              # a piece of a split plate lies within its own box
            lo, hi = kernel.bbox(part)
            solid = kernel.common(solid, kernel.box(*lo, *hi))
        added = design.posts.get(name, ())
        kernel.enclose(part, kernel.fuse([solid, *added]) if added else solid)
    return design


def _plan_split(box, limits, keepout, motor_zone, r, screw_holes=(), contour=None) -> dict | None:
    """Half-lap splits across the oversize direction, or None if the plate fits.

    One split is used when a line with room for two lap screws exists, otherwise
    two. A plate that is oversize in both X and Y is left whole; the build volume
    check then reports the failure.
    """
    x0, y0, x1, y1 = box
    over_x, over_y = x1 - x0 > limits[0], y1 - y0 > limits[1]
    if over_x == over_y:
        return None
    axis = 0 if over_x else 1
    lap = r["split_lap"]
    lo, hi = (x0, x1) if axis == 0 else (y0, y1)
    limit = limits[axis]
    reach = r["m3_counterbore"] / 2 + r["min_wall"]
    other_lo, other_hi = (y0, y1) if axis == 0 else (x0, x1)

    def free(x, y):
        if contour is not None and outline.depth_inside(contour, x, y) < reach:
            return False
        return (x0 + reach <= x <= x1 - reach and y0 + reach <= y <= y1 - reach and all(
            math.hypot(x - min(max(x, k[0]), k[2]), y - min(max(y, k[1]), k[3])) >= reach for k in keepout))

    cache: dict[float, list | None] = {}

    def screws(plane):
        """Two lap screw positions far enough apart, or None."""
        if plane not in cache:
            cache[plane] = None
            # the half-lap must not cut through a motor wall or an existing screw hole
            if (axis == 0 or abs(plane) >= motor_zone + lap / 2 + 1) and \
                    all(abs(pt[axis] - plane) >= lap / 2 + 4.0 for pt in screw_holes):
                points = [((plane, v) if axis == 0 else (v, plane))
                          for v in _frange(math.ceil(other_lo + reach), other_hi - reach, 1.0)]
                points = [pt for pt in points if free(*pt)]
                if points and math.dist(points[0], points[-1]) >= (other_hi - other_lo) * 0.4:
                    cache[plane] = [points[0], points[-1]]
        return cache[plane]

    middle = (lo + hi) / 2
    for plane in sorted(_frange(math.ceil(hi - limit + lap / 2), lo + limit - lap / 2, 1.0),
                        key=lambda c: (abs(c - middle), c)):
        if screws(plane):
            return {"axis": axis, "planes": [plane], "screws": screws(plane)}

    best = None
    inner = [c for c in _frange(math.ceil(lo + lap + 4), hi - lap - 4, 1.0) if screws(c)]
    for first in inner:
        for second in inner:
            pieces = (first + lap / 2 - lo, second - first + lap, hi - second + lap / 2)
            if second - first >= lap + 10 and max(pieces) <= limit and (best is None or max(pieces) < best[0]):
                best = (max(pieces), first, second)
    if best:
        return {"axis": axis, "planes": list(best[1:]), "screws": screws(best[1]) + screws(best[2])}
    raise DesignError("no split line leaves room for two lap screws", "no_solution")


def _apply_split(design: Design, split: dict) -> None:
    """Cut the base plate into two or three pieces joined by screwed half-laps."""
    r = design.params.rules
    rest = design.printed.pop("base_plate")
    axis, planes = split["axis"], split["planes"]
    lap, clear = r["split_lap"], r["split_clearance"]
    zb, zt = design.facts["plate_bottom"], design.facts["plate_top"]
    zm = (zb + zt) / 2
    boss = r["lap_boss_height"]
    far = 10000.0

    def slab(a, b, z_lo=-far, z_hi=far):
        if axis == 0:
            return kernel.box(a, -far, z_lo, b, far, z_hi)
        return kernel.box(-far, a, z_lo, far, b, z_hi)

    pieces = []
    for index, plane in enumerate(planes):
        screws = split["screws"][2 * index:2 * index + 2]
        low = kernel.fuse([kernel.common(rest, slab(-far, plane - lap / 2)),
                           kernel.common(rest, slab(plane - lap / 2, plane + lap / 2 - clear, z_hi=zm - clear / 2))])
        rest = kernel.cut(rest, [slab(-far, plane + lap / 2, z_hi=zm + clear / 2),
                                 slab(-far, plane - lap / 2 + clear)])
        # Half the plate is too thin to hold a screw, so each lap screw gets a boss. It stands on
        # top, on the upper half, and the screw comes from below: a boss under the plate would be
        # the lowest thing on it and the whole piece would print hanging in the air.
        rest = kernel.fuse([rest] + [kernel.cylinder((x, y, zt - 0.01), (0, 0, 1),
                                                     r["m3_counterbore"] / 2 + r["min_wall"] - 0.5, boss + 0.01)
                                     for x, y in screws])
        rest = kernel.cut(rest, [kernel.cylinder((x, y, zm - 1), (0, 0, 1), r["m3_pilot"] / 2,
                                                 zt - zm + boss + 2) for x, y in screws])
        cuts = [kernel.cylinder((x, y, zb - 1), (0, 0, 1), r["m3_clearance"] / 2, zm - zb + 2) for x, y in screws]
        cuts += [kernel.cylinder((x, y, zb), (0, 0, 1), r["m3_counterbore"] / 2, 1.0) for x, y in screws]
        pieces.append(kernel.cut(low, cuts))
    pieces.append(rest)

    ends = ("base_left", "base_right") if axis == 0 else ("base_rear", "base_front")
    names = [ends[0], ends[1]] if len(pieces) == 2 else [ends[0], "base_middle", ends[1]]
    design.printed = {**dict(zip(names, pieces)), **design.printed}
    design.facts["split"] = {"axis": "xy"[axis], "plane": planes[0], "planes": planes}
    del design.part_info["base_plate"]
    for name in names:
        design.part_info[name] = {"stage": 0, "removal": ()}
    for i, (x, y) in enumerate(split["screws"]):
        design.fasteners.append(Fastener(f"split:screw_{i + 1}", (x, y, zb + 1.0), (0, 0, 1),
                                         fixtures.standard_length(zt - zb - 1.0 + boss), 0))


def _frange(start: float, stop: float, step: float):
    value = start
    while value <= stop + 1e-9:
        yield round(value, 3)
        value += step


ARCHITECTURES = ("plate", "stack", "auto")


def layouts(request: dict | None = None) -> list[dict]:
    """Every discrete arrangement the search will try, in a stable order.

    ``architecture``: "plate" (parts set out on a plate, the default when a request
    does not say), "stack" (battery low in the middle under the controller, motor
    and side walls as one frame) or "auto" (both, ranked together).
    """
    architecture = (request or {}).get("architecture", "plate")
    if architecture not in ARCHITECTURES:
        raise DesignError("architecture must be 'plate', 'stack' or 'auto'", "missing_input", ["architecture"])
    stacked = []
    if architecture == "stack" or (architecture == "auto" and not (request or {}).get("arm")):
        from . import stack
        stacked = stack.layouts()
    if architecture == "stack":
        return stacked
    result = []
    for controller in ("rear", "deck", "front"):
        levels = ("front", "rear", "deck") if controller == "deck" else ("front", "rear")
        for rotate in (False, True):
            for battery in levels:
                for boards in levels:
                    for caster in ("rear", "front"):
                        result.append({"controller": controller, "rotate_controller": rotate,
                                       "battery": battery, "boards": boards, "caster": caster})
    if request and request.get("arm") and architecture == "auto":
        from . import stack              # the arm takes the deck: only with the controller standing behind
        stacked = [l for l in stack.layouts() if l["frame"] == "box" and l["controller"] == "rear"
                   and l["battery"] != "top"]
    if request and request.get("arm"):
        result = [{**layout, "arm_mount": mount} for layout in result for mount in ("raised", "level")]
        # with an arm ahead, length matters: also try the sensors next to the motors
        result += [{**layout, "sensors": "inner"} for layout in result if layout["boards"] != "rear"]
    return stacked + result
