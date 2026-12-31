"""Servo driven parallel four-bar lift.

Both links turn about axes along Y (the lower one on the servo horn, the upper
one on a screw in the frame), so the end plate keeps its attitude while it rises.
"""
from __future__ import annotations

import math
from types import SimpleNamespace

from ..cad import kernel
from . import frame as lighten
from .fixtures import Fastener
from .stage import PITCH, PLATE_T, Cradle, horn_hub

LINK_T = 6.0            # along y
LINK_W = 8.0
END_R = 4.5
GAP = 0.3
PIVOT_SPACING = 24.0
MIN_LINK = 30.0
MAX_SWING = 45.0        # degrees each way; beyond this the lift gains little
TAB_T = 6.0             # tray tab behind the end plate flange, holds the screw thread
FLOOR_T = 3.0           # tray floor
LIP_T = 1.6
FIT = 0.5               # gap on each side between the object and the lips


def size(lift: float, angle_range: float) -> tuple[float, float]:
    """(link length, swing each way in degrees) for a vertical travel of ``lift``."""
    swing = min(MAX_SWING, angle_range / 2)
    length = max(MIN_LINK, lift / (2 * math.sin(math.radians(swing))))
    swing = math.degrees(math.asin(min(1.0, lift / (2 * length))))
    return length, swing


def tray(flange_x: float, flange_back: float, mid_y: float, z: float, holes: list, target: dict, pilot: float):
    """(solid, object centre on its floor, lip height) of a carrier for one object.

    A tab lies behind the end plate flange and takes the screws; a floor reaches
    forward from it with a lip on all four sides. The parallel links keep it level.
    """
    width = float(target["width_mm"])
    depth = width if target.get("shape") == "cylinder" else float(target.get("depth_mm", width))
    lip = min(10.0, max(3.0, 0.25 * float(target.get("height_mm", 20.0))))
    inner_x, inner_y = depth + 2 * FIT, width + 2 * FIT
    outer_x, outer_y = inner_x + 2 * LIP_T, inner_y + 2 * LIP_T
    mid_y = min(mid_y, flange_back + outer_y / 2 - 2.0)        # the floor must meet the tab
    z0 = z - 10.0
    floor = kernel.box(flange_x, mid_y - outer_y / 2, z0, flange_x + outer_x, mid_y + outer_y / 2, z0 + FLOOR_T + lip)
    pocket = kernel.box(flange_x + LIP_T, mid_y - inner_y / 2, z0 + FLOOR_T,
                        flange_x + LIP_T + inner_x, mid_y + inner_y / 2, z0 + FLOOR_T + lip + 1)
    tab = kernel.box(holes[0][0] - 6.0, flange_back, z0, flange_x + 0.01, flange_back + TAB_T, z + 10.0)
    solid = kernel.cut(kernel.fuse([kernel.cut(floor, [pocket]), tab]),
                       [kernel.cylinder((x, flange_back - 1, h), (0, 1, 0), pilot, TAB_T + 2) for x, h in holes])
    return solid, (flange_x + LIP_T + inner_x / 2, mid_y, z0 + FLOOR_T), lip


def build(servo_id: str, servo_body: tuple, offset: float, horn: dict | None, params, rules: dict,
          length: float, target: dict | None = None) -> SimpleNamespace:
    lx, ly, height = servo_body
    pilot, through = rules["m3_pilot"] / 2, rules["m3_clearance"] / 2
    half = LINK_T / 2
    yb = 12.0                                     # servo front face
    d = PIVOT_SPACING

    def link(z):
        bar = kernel.fuse([kernel.box(0, -half, z - LINK_W / 2, length, half, z + LINK_W / 2),
                           kernel.cylinder((0, -half, z), (0, 1, 0), END_R, LINK_T),
                           kernel.cylinder((length, -half, z), (0, 1, 0), END_R, LINK_T)])
        return kernel.cut(bar, [kernel.cylinder((length, -half - 1, z), (0, 1, 0), pilot, LINK_T + 2)])

    crank, has_horn, horn_note = horn_hub(link(0.0), horn, yb, half, d - END_R - 2.0, LINK_T, rules)
    upper = kernel.cut(link(d), [
        kernel.cylinder((0, -half - 1, d), (0, 1, 0), through, LINK_T + 2),
        kernel.cylinder((0, -half - 1, d), (0, 1, 0), rules["m3_counterbore"] / 2, 3.0)])

    plate_top = -max(ly / 2 + 3.0, length * math.sin(math.radians(MAX_SWING)) + LINK_W)
    cradle = Cradle(servo_id, servo_body, offset, yb, plate_top, params, rules)
    plate_bottom = plate_top - PLATE_T

    # end plate in front of the links, with a flange of holes on the 8 mm pitch
    front, back = -half - GAP - 4.0, -half - GAP
    flange_x = length + 20.0
    coupler = kernel.fuse([kernel.box(length - END_R - 1.0, front, -6.0, length + END_R + 1.0, back, d + 6.0),
                           kernel.box(length + END_R, front, d / 2 - 10.0, flange_x, back, d / 2 + 10.0)])
    cuts, coupler_screws = [], []
    seat_y = front + 2.0
    for index, z in enumerate((0.0, d)):
        cuts.append(kernel.cylinder((length, front - 1, z), (0, 1, 0), through, back - front + 2))
        cuts.append(kernel.cylinder((length, front - 1, z), (0, 1, 0), rules["m3_counterbore"] / 2, seat_y - front + 1))
        coupler_screws.append(Fastener(f"coupler:screw_{index + 1}", (length, seat_y, z), (0, 1, 0), 8, 5))
    for z in (d / 2 - PITCH / 2, d / 2 + PITCH / 2):
        cuts.append(kernel.cylinder((length + 13.0, front - 1, z), (0, 1, 0), through, back - front + 2))
    coupler = kernel.cut(coupler, cuts)

    # frame: base plate, servo cradle, and a column that carries the upper pivot
    column_x1 = -(END_R + 8.0)
    column_x0 = column_x1 - 7.0
    y0, y1 = half + GAP, yb - 2.2
    plate_x0 = min(column_x0, cradle.x_range[0]) - PITCH
    plate_x1 = max(cradle.x_range[1], 16.0) + PITCH
    # front mounting holes clear of the links and end plate, so a driver reaches them on a finished lift
    plate_y0 = math.floor((front - 5.5) / PITCH) * PITCH - PITCH / 2
    plate_y1 = cradle.y_back + PITCH
    add = [kernel.box(plate_x0, plate_y0, plate_bottom, plate_x1, plate_y1, plate_top),
           kernel.box(column_x0, y0, plate_top - 0.01, column_x1, y1, d + 5.0),
           kernel.box(column_x1 - 0.01, y0, d - 5.0, 5.0, y1, d + 5.0)] + cradle.add
    cuts = [kernel.cylinder((0, y0 - 1, d), (0, 1, 0), pilot, y1 - y0 + 2)] + cradle.cuts
    mounts = [(x, y) for x in (plate_x0 + 4.0, plate_x1 - 4.0) for y in (plate_y0 + 4.0, plate_y1 - 4.0)]
    cuts += [kernel.cylinder((x, y, plate_bottom - 1), (0, 0, 1), through, PLATE_T + 2) for x, y in mounts]
    frame = kernel.cut(kernel.fuse(add), cuts)
    frame = lighten.mount_plate(frame, (plate_x0, plate_y0, plate_x1, plate_y1), plate_bottom, plate_top,
                                add[1:] + cradle.cuts, mounts, rules)

    pivot = Fastener("upper_link:screw_1", (0.0, -half + 2.0, d), (0, 1, 0), 10, 4.5)
    printed = {"frame": frame, "servo_clamp": cradle.clamp, "crank": crank, "upper_link": upper, "coupler": coupler}
    part_info = {"frame": {"stage": 0, "removal": ()},
                 "servo_clamp": {"stage": 2.5, "removal": ((0, 0, 60),)},
                 "crank": {"stage": 4, "removal": ((0, -30.0, 0),)},
                 "upper_link": {"stage": 4, "removal": ((0, -30.0, 0),)},
                 "coupler": {"stage": 5, "removal": ((0, -30.0, 0),)}}
    fasteners = cradle.fasteners + [pivot] + coupler_screws
    holder = None
    if target and target.get("width_mm"):
        holes = [(length + 13.0, d / 2 - PITCH / 2), (length + 13.0, d / 2 + PITCH / 2)]
        printed["tray"], centre, lip = tray(flange_x, back, (front + back) / 2, d / 2, holes, target, pilot)
        part_info["tray"] = {"stage": 6, "removal": ((0, 40.0, 0),)}
        fasteners += [Fastener(f"tray:screw_{i + 1}", (x, front, h), (0, 1, 0), 10, 6) for i, (x, h) in enumerate(holes)]
        holder = {"centre": centre, "lip": lip}
    return SimpleNamespace(
        printed=printed, part_info=part_info, instances=[cradle.instance], fasteners=fasteners,
        purchased={}, params=params,
        facts={"mount_holes": mounts, "link_length": round(length, 3), "pivot_spacing": d,
               "plate_bottom": plate_bottom, "horn_note": horn_note, "horn": has_horn, "holder": holder})


def poses(built, swing: float, steps: int):
    """Yield the moving parts (with the screws riding on them) through the swing."""
    length, d = built.facts["link_length"], built.facts["pivot_spacing"]
    rules = built.params.rules
    riders = {name: [f.shape(rules) for f in built.fasteners if f.name.startswith(name + ":")]
              for name in ("coupler", "tray")}
    for i in range(steps + 1):
        angle = -swing + 2 * swing * i / steps
        a = math.radians(angle)
        shift = (length * (math.cos(a) - 1), 0.0, length * math.sin(a))
        moved = {"crank": kernel.rotate(built.printed["crank"], (0, 0, 0), (0, 1, 0), -angle),
                 "upper_link": kernel.rotate(built.printed["upper_link"], (0, 0, d), (0, 1, 0), -angle),
                 "coupler": kernel.translate(built.printed["coupler"], shift)}
        if "tray" in built.printed:
            moved["tray"] = kernel.translate(built.printed["tray"], shift)
        for name, screws in riders.items():
            for index, screw in enumerate(screws):
                moved[f"{name}_screw_{index}"] = kernel.translate(screw, shift)
        yield angle, moved
