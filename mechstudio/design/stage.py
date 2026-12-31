"""Everything that holds the rack-and-pinion together: frame, guide, servo mount.

Frame: the pinion axis is the Y axis, the rack runs along X below it, the servo
sits behind (+y). The guide captures the rack in a T slot and a screw running in
a slot through the guide floor is both the end stop at each end of the stroke.
The mounting holes follow the same 8 mm pitch as the base extension holes.
"""
from __future__ import annotations

import math

from types import SimpleNamespace

from ..cad import kernel
from . import frame as lighten
from .base import Instance
from .fixtures import FIT, Fastener, standard_length

FLANGE = 1.5            # rack flange beyond the gear face, each side
FLANGE_H = 2.0
PLATE_T = 4.0
HEAD_ROOM = 4.0         # under the guide, for the end stop screw head
POST_T = 6.0            # servo cradle walls
RIB = 1.5
PITCH = 8.0
MOUNT_CLEAR_FRONT = 11.5   # guide wall to mounting hole: finger arms plus driver
MOUNT_CLEAR_BACK = 5.5


CARRIAGE_W = 16.0       # carriage / finger root along the rack
NECK = 4.0              # finger neck beside the screws, so that a driver can reach them
PAD_T = 4.0             # gripper jaw thickness
PAD_HALF_Z = 6.0        # half height over which the jaws overlap
CLOSED_GAP = 2.0
PAD_LENGTH = 6.0        # jaw length along the object without ribs
RIB_WIDTH = 1.5


def closed_gap(rib: float) -> float:
    """Gap between the jaw faces when fully closed: the ribs of the two jaws must not meet."""
    return max(CLOSED_GAP, 2 * rib + 0.4)


def guide_length(stroke: float) -> float:
    return max(stroke + 18.0, 26.0)


def rack_start(kind: str, stroke: float, default: float) -> float:
    """Sliders and grippers need the rack end to stay outside the guide."""
    if kind == "rack":
        return default
    return -(guide_length(stroke) / 2 + stroke + CARRIAGE_W + NECK + 1.0)


def _attachment(kind: str, x0: float, stroke: float, bottom: float, root: float, outer: float,
                flange_half: float, face_half: float, rules: dict, reach: float = 0.0, drop: float = 0.0,
                gap: float = CLOSED_GAP):
    """The part screwed to the free end of the lower rack, and its two screws."""
    pilot, through = rules["m3_pilot"] / 2, rules["m3_clearance"] / 2
    z_screw = (bottom + root) / 2
    front = -flange_half - 4.0
    plate_top = root if kind == "gripper" else root + 24.0
    body = [kernel.box(x0, front, bottom, x0 + CARRIAGE_W, -flange_half - 0.2, plate_top),
            kernel.box(x0, -flange_half - 0.25, bottom + FLANGE_H + 0.2, x0 + CARRIAGE_W, -face_half, root)]
    cuts, screws, rack_cuts = [], [], []
    for index, x in enumerate((x0 + 4.0, x0 + CARRIAGE_W - 4.0)):
        seat_y = front + 2.0
        cuts.append(kernel.cylinder((x, front - 1, z_screw), (0, 1, 0), through, -front + 2))
        cuts.append(kernel.cylinder((x, front - 1, z_screw), (0, 1, 0), rules["m3_counterbore"] / 2,
                                    seat_y - front + 1))
        rack_cuts.append(kernel.cylinder((x, -flange_half - 1, z_screw), (0, 1, 0), pilot, 2 * flange_half + 2))
        screws.append(((x, seat_y, z_screw), (0, 1, 0), standard_length(flange_half + 4.0 - 2.0 + 3.0), index))
    if kind == "slider":
        for x in (x0 + 4.0, x0 + CARRIAGE_W - 4.0):
            for z in (root + 8.0, root + 16.0):
                cuts.append(kernel.cylinder((x, front - 1, z), (0, 1, 0), through, -front + 2))
    if kind == "gripper":
        pad_right = -(2 * stroke + gap) / 2                 # jaw face when fully open
        arm_front, arm_back = -outer - 7.0 - reach, -outer - 1.0 - reach
        neck = x0 + CARRIAGE_W
        body.append(kernel.box(neck - 0.01, arm_front, bottom, neck + NECK, -flange_half - 0.2, root))
        body.append(kernel.box(neck, arm_front, bottom, pad_right, arm_back, root))
        body.append(kernel.box(pad_right - PAD_T, arm_front, min(bottom, -drop), pad_right, arm_back, PAD_HALF_Z))
    return kernel.cut(kernel.fuse(body), cuts), screws, rack_cuts


class Cradle:
    """Holds a servo lying with its shaft along -y, its front face at y = yb.

    Floor, two walls with end ribs and a screwed bar over the top; no servo
    tab holes are assumed.
    """

    def __init__(self, servo_id, servo_body, offset, yb, plate_top, params, rules):
        lx, ly, height = servo_body
        body_cx = -offset
        x_left = body_cx - lx / 2 - FIT
        x_right = body_cx + lx / 2 + FIT
        y_back = yb + height + FIT
        ymid = yb + height / 2
        pilot, through = rules["m3_pilot"] / 2, rules["m3_clearance"] / 2
        self.x_range = (x_left - POST_T, x_right + POST_T)
        self.y_back = y_back
        self.add = [kernel.box(x_left, yb, plate_top - 0.01, x_right, yb + height, -ly / 2 - 0.05)]
        for x0, x1, inward in ((x_left - POST_T, x_left, RIB), (x_right, x_right + POST_T, -RIB)):
            self.add.append(kernel.box(x0, yb - FIT - 1.6, plate_top - 0.01, x1, y_back + 1.6, ly / 2))
            edge = x1 if inward > 0 else x0
            a, b = sorted((edge, edge + inward))
            for y0, y1 in ((yb - FIT - 1.6, yb - FIT), (y_back, y_back + 1.6)):
                self.add.append(kernel.box(a - 0.01, y0, plate_top - 0.01, b + 0.01, y1, ly / 2))
        screw_x = (x_left - POST_T / 2, x_right + POST_T / 2)
        self.cuts = [kernel.cylinder((x, ymid, ly / 2 - 9), (0, 0, 1), pilot, 10) for x in screw_x]
        bar = kernel.box(screw_x[0] - POST_T / 2, ymid - 4.5, ly / 2, screw_x[1] + POST_T / 2, ymid + 4.5, ly / 2 + 4.0)
        seat_z = ly / 2 + 2.0
        clamp_cuts = []
        for x in screw_x:
            clamp_cuts.append(kernel.cylinder((x, ymid, ly / 2 - 1), (0, 0, 1), through, 6))
            clamp_cuts.append(kernel.cylinder((x, ymid, seat_z), (0, 0, 1), rules["m3_counterbore"] / 2, 4))
        self.clamp = kernel.cut(bar, clamp_cuts)
        # notches for the lead: which side it leaves on is not measured, so both walls get one
        lead_y = yb + height / 2 + 10.0
        for x0, x1 in ((x_left - POST_T, x_left), (x_right, x_right + POST_T)):
            self.cuts.append(kernel.box(x0 - 2, lead_y - 3.0, -ly / 2 + 1.0, x1 + 2, lead_y + 3.0, ly / 2 + 1))
        self.fasteners = [Fastener(f"servo_clamp:screw_{i + 1}", (x, ymid, seat_z), (0, 0, -1), 8, 3)
                          for i, x in enumerate(screw_x)]
        self.instance = Instance(f"servo:{servo_id}", servo_id, "servo",
                                 kernel.box(body_cx - lx / 2, yb, -ly / 2, body_cx + lx / 2, yb + height, ly / 2),
                                 {"centre": [body_cx, ymid, -ly / 2]}, params.component(servo_id).color,
                                 stage=2, removal=((0, 0, 50),), fixing="captured")


def horn_hub(part, horn, yb, start_y, max_radius, face_w, rules):
    """Extend a driven part back to the servo horn and cut the horn pocket.

    Returns (part, built, note).
    """
    if not horn:
        return part, False, "ホーン寸法が未指定のため、ホーンの受けを作っていません"
    need = ("length", "width", "thickness", "height")
    if any(not isinstance(horn.get(k), (int, float)) or horn[k] <= 0 for k in need):
        return part, False, "horn の length/width/thickness/height が必要です"
    hub_end = yb - horn["height"] + horn["thickness"]
    hub_r = horn["length"] / 2 + rules["min_wall"]
    if hub_end > yb - 2.0 or hub_r > max_radius or hub_end <= start_y:
        return part, False, "このホーン寸法ではハブが固定部と干渉します"
    hub = kernel.cylinder((0, start_y - 0.01, 0), (0, 1, 0), hub_r, hub_end - start_y + 0.01)
    pocket = kernel.box(-horn["length"] / 2 - FIT / 2, hub_end - horn["thickness"], -horn["width"] / 2 - FIT / 2,
                        horn["length"] / 2 + FIT / 2, hub_end + 1, horn["width"] / 2 + FIT / 2)
    bore = kernel.cylinder((0, -face_w, 0), (0, 1, 0), rules["pinion_bore"] / 2, face_w + hub_end + 1)
    return (kernel.cut(kernel.fuse([part, hub]), [pocket, bore]), True,
            "ホーンを受ける溝を作成(寸法は入力値)。軸方向の抜け止めとホーンねじは未確認")


def build(servo_id: str, servo_body: tuple, offset: float, horn: dict | None, params, rules: dict,
          pinion, rack, stroke: float, root: float, bottom: float, face_w: float, kind: str = "rack",
          reach: float = 0.0, drop: float = 0.0, jaw: tuple = (PAD_LENGTH, 0.0), upright: dict | None = None) -> dict:
    lx, ly, height = servo_body
    clear, wall = rules["guide_clearance"], rules["guide_wall"]
    half = face_w / 2
    flange_half = half + FLANGE
    groove_half = flange_half + clear
    outer = groove_half + wall
    floor_top = bottom - clear
    floor_bottom = floor_top - wall
    plate_top = floor_bottom - HEAD_ROOM
    plate_bottom = plate_top - PLATE_T
    length = guide_length(stroke)
    lip_z = bottom + FLANGE_H + clear
    pilot, through = rules["m3_pilot"] / 2, rules["m3_clearance"] / 2

    # ---- moving parts ------------------------------------------------------
    stop_x = -stroke / 2
    (rack_x0, _, _), (rack_x1, _, _) = kernel.bbox(rack)
    flanged = kernel.fuse([rack, kernel.box(rack_x0, -flange_half, bottom, rack_x1, flange_half, bottom + FLANGE_H)])
    stop_length = standard_length(wall + clear + 4.0)
    stop_tip = floor_bottom + stop_length
    rack = kernel.cut(flanged, [kernel.cylinder((stop_x, 0, bottom - 1), (0, 0, 1), pilot, stop_tip - bottom + 1.1)])

    attachment, attach_screws = None, []
    if kind != "rack":
        attachment, attach_screws, rack_cuts = _attachment(kind, rack_x0, stroke, bottom, root, outer,
                                                           flange_half, half, rules, reach, drop,
                                                           closed_gap(jaw[1]))
        rack = kernel.cut(rack, rack_cuts)

    yb = outer + 4.0                       # front face of the servo body
    pinion, has_horn, horn_note = horn_hub(pinion, horn, yb, half, abs(root) - 0.5, face_w, rules)

    # ---- frame -------------------------------------------------------------
    cradle = Cradle(servo_id, servo_body, offset, yb, plate_top, params, rules)
    y_back = cradle.y_back
    plate_x0 = min(-length / 2, cradle.x_range[0]) - PITCH
    plate_x1 = max(length / 2, cradle.x_range[1]) + PITCH
    # mounting holes on the 8 mm grid, in front of everything that moves and behind
    # the servo cradle, so that a driver reaches them on the finished mechanism
    front_y = math.floor((-outer - MOUNT_CLEAR_FRONT) / PITCH) * PITCH
    back_y = math.ceil((y_back + MOUNT_CLEAR_BACK) / PITCH) * PITCH
    plate_x0 = math.floor(plate_x0 / PITCH) * PITCH - PITCH / 2     # holes 4 mm in from the edge, on the grid
    plate_x1 = math.ceil(plate_x1 / PITCH) * PITCH + PITCH / 2
    add = [kernel.box(plate_x0, front_y - PITCH / 2, plate_bottom, plate_x1, back_y + PITCH / 2, plate_top)]
    # guide: floor, walls with a T groove, lips
    guide = kernel.box(-length / 2, -outer, floor_bottom, length / 2, outer, root)
    guide = kernel.cut(guide, [
        kernel.box(-length, -groove_half, floor_top, length, groove_half, lip_z),
        kernel.box(-length, -half - clear, floor_top, length, half + clear, root + 1),
        kernel.box(stop_x - through, -through, floor_bottom - 1, stop_x + stroke + through, through, floor_top + 1),
    ])
    add.append(guide)
    head_r = rules["m3_head_diameter"] / 2
    pier = stroke / 2 + head_r + 0.6
    for way in (-1, 1):
        a, b = sorted((way * pier, way * length / 2))
        add.append(kernel.box(a, -outer, plate_top - 0.01, b, outer, floor_bottom + 0.01))
    add += cradle.add
    cuts = [kernel.box(-pier, -outer + 0.01, plate_bottom - 1, pier, outer - 0.01, plate_top + 0.005)]
    cuts += cradle.cuts
    mounts = [(x, y) for x in (plate_x0 + PITCH / 2, plate_x1 - PITCH / 2) for y in (front_y, back_y)]
    # stood on end by the pick mechanism, the screws come from behind and take hold in this plate
    hole = pilot if upright else through
    cuts += [kernel.cylinder((x, y, plate_bottom - 1), (0, 0, 1), hole, PLATE_T + 2) for x, y in mounts]
    posts_top = None
    if kind == "gripper":                  # posts that carry the upper guide
        posts_top = -floor_bottom
        post_x = length / 2 + 0.01
        for way in (-1, 1):
            a, b = sorted((way * post_x, way * (post_x - 5.0)))
            for y0, y1 in ((-outer - 0.01, -groove_half), (groove_half, outer + 0.01)):
                add.append(kernel.box(a, y0, root - 0.01, b, y1, -root))
    frame = kernel.cut(kernel.fuse(add), cuts)
    frame = lighten.mount_plate(frame, (plate_x0, front_y - PITCH / 2, plate_x1, back_y + PITCH / 2),
                                plate_bottom, plate_top, add[1:] + cradle.cuts, mounts, rules)

    clamp, fasteners, servo = cradle.clamp, list(cradle.fasteners), cradle.instance
    fasteners.append(Fastener("rack:stop_screw", (stop_x, 0, floor_bottom), (0, 0, 1), stop_length, 1.5))
    printed = {"frame": frame, "rack": rack, "servo_clamp": clamp, "pinion": pinion}
    info = {}
    movers = {"rack": 1}
    name = {"slider": "carriage", "gripper": "finger_lower"}.get(kind)
    if name:
        printed[name] = attachment
        movers[name] = 1
        info[name] = {"stage": 5, "removal": ((0, -30.0, 0),)}
        for seat, way, screw_length, index in attach_screws:
            fasteners.append(Fastener(f"{name}:screw_{index + 1}", seat, way, screw_length, 5.5))
    if kind == "gripper":
        # upper guide, rack and finger are the lower ones turned half a turn about the pinion's y axis,
        # which keeps the front face at the front and makes the jaws approach each other
        def turn(shape):
            return kernel.rotate(shape, (0, 0, 0), (0, 1, 0), 180)

        top = kernel.box(-length / 2, -outer, floor_bottom, length / 2, outer, root)
        top = kernel.cut(top, [
            kernel.box(-length, -groove_half, floor_top, length, groove_half, lip_z),
            kernel.box(-length, -half - clear, floor_top, length, half + clear, root + 1)])
        top = turn(top)
        printed["top_guide"] = top
        printed["rack_upper"] = turn(kernel.cut(rack, []))
        upper_finger = turn(attachment)
        if drop > PAD_HALF_Z:          # turning put the long pad upward; both jaws must hang down
            pad_x = (2 * stroke + closed_gap(jaw[1])) / 2
            front, back = -outer - 7.0 - reach, -outer - 1.0 - reach
            upper_finger = kernel.fuse([upper_finger,
                                        kernel.box(pad_x, front, -drop, pad_x + PAD_T, back, -PAD_HALF_Z + 0.01)])
        printed["finger_upper"] = upper_finger
        # fit the jaws to the object: a longer face toward the tip, and a rib at each end of it
        length_y, rib = jaw
        extra = length_y - PAD_LENGTH
        tip, back = -outer - 7.0 - reach - extra, -outer - 1.0 - reach
        low, face = -max(drop, PAD_HALF_Z), (2 * stroke + closed_gap(rib)) / 2
        for name, side in (("finger_lower", -1), ("finger_upper", 1)):     # side: which way the jaw lies
            added = []
            x0, x1 = sorted((side * face, side * (face + PAD_T)))
            if extra > 0:
                added.append(kernel.box(x0, tip, low, x1, tip + extra + 0.01, PAD_HALF_Z))
            if upright:          # stood on end by the pick mechanism: a deep face, ribs along the jaw
                hz = upright["half_z"]
                added.append(kernel.box(x0, tip, -hz, x1, back, hz))
                r0, r1 = sorted((side * (face - rib), side * (face + 0.01)))
                added += [kernel.box(r0, tip, c - RIB_WIDTH / 2, r1, back, c + RIB_WIDTH / 2) for c in upright["at"]]
            elif rib > 0:
                r0, r1 = sorted((side * (face - rib), side * (face + 0.01)))
                added += [kernel.box(r0, y, low, r1, y + RIB_WIDTH, PAD_HALF_Z) for y in (tip, back - RIB_WIDTH)]
            if added:
                printed[name] = kernel.fuse([printed[name], *added])
        movers.update(rack_upper=-1, finger_upper=-1)
        info.update({"top_guide": {"stage": 0, "removal": ()},
                     "rack_upper": {"stage": 1, "removal": ((-(length + stroke + 60.0), 0, 0),)},
                     "finger_upper": {"stage": 5, "removal": ((0, -30.0, 0),)}})
        for screw in [f for f in fasteners if f.name.startswith("finger_lower:")]:
            x, y, z = screw.seat
            fasteners.append(Fastener(screw.name.replace("lower", "upper"), (-x, y, -z), screw.direction,
                                      screw.length, screw.stage))
        printed["frame"] = kernel.fuse([printed["frame"], printed.pop("top_guide")])
        info.pop("top_guide")
    design = SimpleNamespace(
        printed=printed, movers=movers,
        part_info={"frame": {"stage": 0, "removal": ()},
                   "rack": {"stage": 1, "removal": ((length + stroke + 40.0, 0, 0),)},
                   "servo_clamp": {"stage": 2.5, "removal": ((0, 0, 60),)},
                   "pinion": {"stage": 4, "removal": ((0, -30.0, 0),)}, **info},
        instances=[servo], fasteners=fasteners, purchased={}, params=params,
        facts={"mount_holes": mounts, "guide_length": length, "stop_x": stop_x, "plate_bottom": plate_bottom,
               "horn_note": horn_note, "horn": has_horn, "jaw_back_y": -outer - 1.0,
               "jaw_front_y": -outer - 7.0 - reach - (jaw[0] - PAD_LENGTH), "jaw_rib": jaw[1], "jaw_half_open": (2 * stroke + closed_gap(jaw[1])) / 2,
               "jaw_low_z": -max(drop, PAD_HALF_Z), "rack_ends": [rack_x0, rack_x1]},
    )
    return design
