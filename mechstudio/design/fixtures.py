"""Retention structures. Each one physically captures a part; the verifier
confirms that by trying to move the part.

Conventions: plate occupies z0..z1. ``side`` is +1 for parts on top of the plate
and -1 for parts hanging under it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..cad import kernel

FIT = 0.3               # gap between a part and its locating fence
FENCE_T = 1.6
FENCE_LEG = 6.0
FENCE_H = 4.0
CLIP_W = 9.0            # clip boss footprint
LIP = 1.5               # how far a clip reaches over the part
LIP_T = 2.0
CLIP_FLOOR = 2.0        # material under the clip screw head
STRAP_W = 10.0
STRAP_T = 1.0
SLOT_W = 2.5
STANDARD_LENGTHS = (4, 5, 6, 8, 10, 12, 16, 20, 25, 30)
NUT_FLATS, NUT_T = 5.5, 2.4            # M3 hexagon nut (ISO 4032)
SHIM_T, SHIMS = 0.6, 2                 # sensor height adjustment
PEG_D = 2.0
# thread: (clearance hole, head diameter, head height, counterbore)
SCREWS = {3.0: (3.4, 5.5, 3.0, 6.2), 2.5: (2.9, 4.5, 2.5, 5.2)}


@dataclass
class Fastener:
    """A metric screw, M3 unless ``thread`` says otherwise. ``seat`` is under the head; ``direction`` points into the joint."""
    name: str
    seat: tuple[float, float, float]
    direction: tuple[float, float, float]
    length: float
    stage: int
    into: str = "plastic"       # plastic | component
    grub: bool = False          # headless set screw
    bench: bool = False         # driven while the sub-assembly is still on the bench
    thread: float = 3.0
    on_part: bool = False       # the head bears on a purchased part, not on printed material

    def shape(self, rules: dict):
        radius = rules["m3_pilot"] / 2 - 0.05 if self.thread == 3.0 else self.thread / 2 - 0.25
        shank = kernel.cylinder(self.seat, self.direction, radius, self.length)
        if self.grub:
            return shank
        back = tuple(-c for c in self.direction)
        head = kernel.cylinder(self.seat, back, self.head(rules)[0] / 2, self.head(rules)[1])
        return kernel.fuse([head, shank])

    def head(self, rules: dict) -> tuple[float, float]:
        if self.thread == 3.0:
            return rules["m3_head_diameter"], rules["m3_head_height"]
        return SCREWS[self.thread][1], SCREWS[self.thread][2]

    @property
    def designation(self) -> str:
        return f"M{self.thread:g}x{self.length:g}{' set screw' if self.grub else ''}"


@dataclass
class Fixing:
    add: list = field(default_factory=list)       # fused into the plate
    cut: list = field(default_factory=list)       # removed from the plate
    parts: dict = field(default_factory=dict)     # extra printed parts
    fasteners: list = field(default_factory=list)
    purchased: dict = field(default_factory=dict)  # name -> (shape, bom label)
    info: dict = field(default_factory=dict)       # part name -> assembly stage and removal path


def standard_length(wanted: float) -> float:
    return next((n for n in STANDARD_LENGTHS if n >= wanted - 1e-9), STANDARD_LENGTHS[-1])


def _zspan(a: float, b: float) -> tuple[float, float]:
    return (a, b) if a < b else (b, a)


def corner_fences(cx, cy, sx, sy, base_z, side, height, leg_x, leg_y) -> list:
    """Four L-shaped corners around a footprint, standing ``height`` from base_z."""
    z0, z1 = _zspan(base_z - side * 0.01, base_z + side * height)
    hx, hy = sx / 2 + FIT, sy / 2 + FIT
    result = []
    for ix in (-1, 1):
        for iy in (-1, 1):
            corner_x, corner_y = cx + ix * hx, cy + iy * hy
            xa, xb = sorted((corner_x, corner_x + ix * FENCE_T))
            ya, yb = sorted((corner_y - iy * leg_y, corner_y + iy * FENCE_T))
            result.append(kernel.box(xa, ya, z0, xb, yb, z1))
            xa, xb = sorted((corner_x - ix * leg_x, corner_x + ix * FENCE_T))
            ya, yb = sorted((corner_y, corner_y + iy * FENCE_T))
            result.append(kernel.box(xa, ya, z0, xb, yb, z1))
    return result


def clamp(name: str, cx, cy, sx, sy, height, plate, side, rules, stage, axis: int) -> Fixing:
    """Fences plus two screw-down clips on the faces normal to ``axis``.

    The part occupies sx by sy and ``height`` away from the plate surface.
    """
    z0, z1 = plate
    surface = z1 if side > 0 else z0
    far = surface + side * height
    along, across = (sx, sy) if axis == 0 else (sy, sx)
    leg_across = max(2.0, min(FENCE_LEG, (across - CLIP_W) / 2 - 0.5))
    legs = (FENCE_LEG, leg_across) if axis == 0 else (leg_across, FENCE_LEG)
    legs = (min(legs[0], sx / 2 - 1), min(legs[1], sy / 2 - 1))
    fixing = Fixing(add=corner_fences(cx, cy, sx, sy, surface, side, min(FENCE_H, height), *legs))

    def box_at(a0, a1, b0, b1, za, zb):
        za, zb = _zspan(za, zb)
        a0, a1 = sorted((a0, a1))
        if axis == 0:
            return kernel.box(cx + a0, cy + b0, za, cx + a1, cy + b1, zb)
        return kernel.box(cx + b0, cy + a0, za, cx + b1, cy + a1, zb)

    for index, way in enumerate((-1, 1)):
        edge = way * along / 2
        inner = edge + way * FIT
        outer = inner + way * CLIP_W
        top = far + side * LIP_T
        boss = box_at(inner, outer, -CLIP_W / 2, CLIP_W / 2, surface, top)
        lip = box_at(edge - way * LIP, inner, -CLIP_W / 2, CLIP_W / 2, far, top)
        centre = (inner + outer) / 2
        hx, hy = (cx + centre, cy) if axis == 0 else (cx, cy + centre)
        seat_z = surface + side * CLIP_FLOOR
        cuts = [kernel.cylinder((hx, hy, surface - side), (0, 0, side), rules["m3_clearance"] / 2,
                                CLIP_FLOOR + 1.5),
                kernel.cylinder((hx, hy, seat_z), (0, 0, side), rules["m3_counterbore"] / 2,
                                abs(top - seat_z) + 1)]
        part = f"clip_{name}_{index + 1}"
        fixing.parts[part] = kernel.cut(kernel.fuse([boss, lip]), cuts)
        fixing.cut.append(kernel.cylinder((hx, hy, z0 - 1), (0, 0, 1), rules["m3_pilot"] / 2, z1 - z0 + 2))
        length = standard_length(CLIP_FLOOR + (z1 - z0))
        fixing.fasteners.append(Fastener(f"{part}:screw", (hx, hy, seat_z), (0, 0, -side), length, stage))
    return fixing


def strap(name: str, cx, cy, sx, sy, height, plate, rules) -> Fixing:
    """Corner fences and two hook-and-loop straps through slots in the plate."""
    z0, z1 = plate
    fixing = Fixing(add=corner_fences(cx, cy, sx, sy, z1, 1, min(6.0, height), FENCE_LEG, min(FENCE_LEG, sy / 2 - 1)))
    reach = sy / 2 + FIT + FENCE_T + SLOT_W / 2 + 0.2
    spread = max(STRAP_W, sx / 2 - FENCE_LEG - STRAP_W)
    top = z1 + height
    for index, way in enumerate((-1, 1)):
        x = cx + way * spread
        for iy in (-1, 1):
            y = cy + iy * reach
            fixing.cut.append(kernel.box(x - STRAP_W / 2 - 0.5, y - SLOT_W / 2, z0 - 1,
                                         x + STRAP_W / 2 + 0.5, y + SLOT_W / 2, z1 + 1))
        x0, x1 = x - STRAP_W / 2, x + STRAP_W / 2
        band = [kernel.box(x0, cy - reach - STRAP_T / 2, top, x1, cy + reach + STRAP_T / 2, top + STRAP_T),
                kernel.box(x0, cy - reach - STRAP_T / 2, z0 - STRAP_T, x1, cy + reach + STRAP_T / 2, z0)]
        for iy in (-1, 1):
            y = cy + iy * reach
            band.append(kernel.box(x0, y - STRAP_T / 2, z0 - STRAP_T, x1, y + STRAP_T / 2, top + STRAP_T))
        fixing.purchased[f"strap_{name}_{index + 1}"] = (kernel.fuse(band), "hook-and-loop strap 10 mm")
    return fixing


def fences_only(cx, cy, sx, sy, height, plate) -> Fixing:
    """Lateral location for a part that is held down by its own adhesive."""
    return Fixing(add=corner_fences(cx, cy, sx, sy, plate[1], 1, min(FENCE_H, height),
                                    min(FENCE_LEG, sx / 2 - 1), min(FENCE_LEG, sy / 2 - 1)))


def caster_socket(cx, cy, diameter, height, plate_bottom, rules, stage) -> Fixing:
    """A ring around the top of the caster body with two radial set screws."""
    bore = diameter / 2 + FIT / 2
    outer = bore + 3.4
    depth = min(8.0, height - 4.0)
    z_low = height - depth
    ring = kernel.cut(kernel.cylinder((cx, cy, z_low), (0, 0, 1), outer, plate_bottom - z_low + 0.01),
                      [kernel.cylinder((cx, cy, z_low - 1), (0, 0, 1), bore, height - z_low + 1)])
    fixing = Fixing(add=[ring])
    z = z_low + depth / 2
    for index, way in enumerate((-1, 1)):
        fixing.cut.append(kernel.cylinder((cx + way * (bore - 1), cy, z), (way, 0, 0),
                                          rules["m3_pilot"] / 2, outer - bore + 2))
        fixing.fasteners.append(Fastener(f"caster:set_screw_{index + 1}",
                                         (cx + way * (diameter / 2 + 4.0), cy, z), (-way, 0, 0),
                                         4, stage, grub=True))
    return fixing


def hexagon(centre, axis: str, flats: float, length: float):
    """Hexagonal prism of ``length`` from ``centre`` along +z or +x (a flat pair faces y)."""
    cx, cy, cz = centre
    half, far = flats / 2, flats
    if axis == "z":
        slab = kernel.box(cx - far, cy - half, cz, cx + far, cy + half, cz + length)
        turn = (0, 0, 1)
    else:
        slab = kernel.box(cx, cy - half, cz - far, cx + length, cy + half, cz + far)
        turn = (1, 0, 0)
    result = slab
    for angle in (60, 120):
        result = kernel.common(result, kernel.rotate(slab, centre, turn, angle))
    return result


SPACER_FROM = 0.4        # mm; from two print layers up, the gap under the plate is a part of its own


def threaded_socket(cx, cy, thread, length, height, plate, rules, name: str = "caster_spacer") -> Fixing:
    """A blind pilot that a screw-in caster threads into, with a washer setting its height.

    The washer is a separate part: fused to the plate it would be the lowest thing on
    it and the whole plate would print hanging in the air. The caster clamps it, and
    so has that much less thread in the plate.
    """
    z0, z1 = plate
    outer = thread / 2 + 4.0
    add, parts, info, start = [], {}, {}, height
    if z0 - height >= SPACER_FROM:
        parts[name] = kernel.cut(kernel.cylinder((cx, cy, height), (0, 0, 1), outer, z0 - height),
                                 [kernel.cylinder((cx, cy, height - 1), (0, 0, 1), thread / 2 + FIT / 2,
                                                  z0 - height + 2)])
        info[name] = {"stage": 1.9, "removal": ((0, 0, -40),)}      # before the caster that clamps it
        start = z0
    else:
        add.append(kernel.cylinder((cx, cy, height), (0, 0, 1), outer, z0 - height + 0.01))
    if height + length > z1:             # a collar above the plate covers the end of the thread
        add.append(kernel.cylinder((cx, cy, z1 - 0.01), (0, 0, 1), thread / 2 + 2.0, height + length - z1 + 0.5))
    return Fixing(add=add, parts=parts, info=info, cut=[kernel.cylinder((cx, cy, start - 0.01), (0, 0, 1),
                                                             thread / 2 - 0.5, height + length - start + 0.01)])


def board_screw_mount(name, cx, hole_y, front_y, half_x, face, board_t, height, plate, rules) -> Fixing:
    """A board hanging under the plate on one M3 screw into a captive nut.

    A spacer sets the height, its side rails stop the board turning, two pegs stop
    the spacer turning, and two thin shims can be removed or added.
    """
    z0, z1 = plate
    top = face + height                        # back of the board
    stack = z0 - top
    block = stack - SHIMS * SHIM_T
    hole_r = rules["m3_clearance"] / 2
    back_y = front_y - 15.4
    front_y = front_y + 1.2                    # material around the front peg
    pegs = [(cx, front_y - 2.5), (cx, hole_y - 5.7)]
    wall = rules["min_wall"]
    body = [kernel.box(cx - half_x - FIT / 2 - wall, back_y, top, cx + half_x + FIT / 2 + wall, front_y, top + block)]
    for way in (-1, 1):                        # rails beside the board
        xa, xb = sorted((cx + way * (half_x + FIT / 2), cx + way * (half_x + FIT / 2 + wall)))
        body.append(kernel.box(xa, back_y, top - board_t, xb, front_y, top + 0.01))
    body += [kernel.cylinder((x, y, top + block - 0.01), (0, 0, 1), PEG_D / 2, SHIMS * SHIM_T + 1.5)
             for x, y in pegs]
    fixing = Fixing()
    fixing.parts[f"spacer_{name}"] = kernel.cut(kernel.fuse(body), [kernel.cylinder(
        (cx, hole_y, top - 1), (0, 0, 1), hole_r, block + 2)])
    for index in range(SHIMS):
        z = top + block + index * SHIM_T
        shim = kernel.box(cx - half_x - wall, back_y, z, cx + half_x + wall, front_y, z + SHIM_T)
        cuts = [kernel.cylinder((cx, hole_y, z - 1), (0, 0, 1), hole_r, SHIM_T + 2)]
        cuts += [kernel.cylinder((x, y, z - 1), (0, 0, 1), PEG_D / 2 + 0.15, SHIM_T + 2) for x, y in pegs]
        fixing.parts[f"shim_{name}_{index + 1}"] = kernel.cut(shim, cuts)
        # pushed up from below: the upper shim first, then the next, the spacer, and the board
        fixing.info[f"shim_{name}_{index + 1}"] = {"stage": 1.5 - index / 10, "removal": ((0, 0, -40),)}
    fixing.info[f"spacer_{name}"] = {"stage": 1.6, "removal": ((0, 0, -40),)}
    fixing.cut.append(kernel.cylinder((cx, hole_y, z0 - 1), (0, 0, 1), hole_r, z1 - z0 + 2))
    fixing.cut += [kernel.cylinder((x, y, z0 - 0.01), (0, 0, 1), PEG_D / 2 + 0.15, 1.8) for x, y in pegs]
    fixing.cut.append(hexagon((cx, hole_y, z1 - NUT_T), "z", NUT_FLATS + 0.3, NUT_T + 1))
    nut = kernel.cut(hexagon((cx, hole_y, z1 - NUT_T), "z", NUT_FLATS, NUT_T),
                     [kernel.cylinder((cx, hole_y, z1 - NUT_T - 1), (0, 0, 1), rules["m3_pilot"] / 2, NUT_T + 2)])
    fixing.purchased[f"nut_{name}"] = (nut, "M3 nut")
    seat = face + height - board_t
    grip = z1 - seat                           # head to the top face of the nut
    length = next((n for n in reversed(STANDARD_LENGTHS) if n <= grip + 1e-9), STANDARD_LENGTHS[0])
    fixing.fasteners.append(Fastener(f"{name}:screw", (cx, hole_y, seat), (0, 0, 1), length, 2.6,
                                     into="nut", on_part=True))
    return fixing
