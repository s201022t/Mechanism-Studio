"""Mount an arm mechanism on a base: one bolted-on unit, designed together with it.

The mechanism is generated and verified on its own first (that covers its inner
screws, assembly order and motion); here it is turned to face forward, placed on
the plate and handed to the base checks as part of the robot.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache

from ..cad import kernel
from . import animation, arm, link, pick
from .fixtures import Fastener, standard_length
from .params import DesignError

STAGE = 7            # the finished unit goes on after the base is assembled
SAMPLES = 8          # poses kept as obstacles for the rest of the robot


@lru_cache(maxsize=32)          # screening asks for one arm per layout position
def _generate(payload: str, library_key: int, check: bool):
    return arm.generate(json.loads(payload), _LIBRARIES[library_key], check)


_LIBRARIES: dict[int, dict] = {}


class Unit:
    def __init__(self, request: dict, library: dict, check: bool = False):
        wanted = dict(request["arm"])
        wanted["overrides"] = {**request.get("overrides", {}), **wanted.get("overrides", {})}
        _LIBRARIES[id(library)] = library
        self.stage = _generate(json.dumps(wanted, sort_keys=True), id(library), check)
        built = self.stage.get("design")
        if built is None:
            raise DesignError(f"the arm has no mount: {wanted.get('servo')}.shaft_offset is unknown",
                              "missing_input", [f"{wanted.get('servo')}.shaft_offset"])
        self.built, self.request = built, wanted
        self.kind = wanted.get("mechanism", "rack")
        self.lift = self.kind in ("lift", "pick")      # both swing fore and aft about a pivot
        # the working side faces +y: a rack or carriage travels fore and aft unless asked to work sideways
        forward = wanted.get("direction", "forward")
        if forward not in ("forward", "side"):
            raise DesignError("arm.direction must be 'forward' or 'side'", "missing_input", ["arm.direction"])
        self.turn = 90 if self.lift else {"rack": 90, "slider": 270}.get(self.kind, 180)
        if forward == "side" and self.kind in ("rack", "slider"):
            self.turn = 180
        holes = [self._turned(x, y) for x, y in built.facts["mount_holes"]]
        self.holes = holes
        self.bottom = built.facts["plate_bottom"]
        # footprint of everything that stands still, turned to the mounted direction
        moving = {"crank", "upper_link", "coupler", "tray"} | set(getattr(built, "movers", ()))
        moving |= set(built.facts.get("pick", {}).get("carried", ())) | {"pinion"}
        static = [s for n, s in self.stage["printed"].items() if n not in moving]
        static += [i.shape for i in built.instances if not i.key.endswith(":gripper")]
        boxes = [kernel.bbox(kernel.rotate(s, (0, 0, 0), (0, 0, 1), self.turn)) for s in static]
        self.plate = (min(b[0][0] for b in boxes), min(b[0][1] for b in boxes),
                      max(b[1][0] for b in boxes), max(b[1][1] for b in boxes))
        parts = list(self.stage["printed"].values()) + [i.shape for i in built.instances]
        height = max(kernel.bbox(s)[1][2] for s in parts) - self.bottom
        self.size = (self.plate[2] - self.plate[0], self.plate[3] - self.plate[1], height)

    def _turned(self, x: float, y: float) -> tuple[float, float]:
        return {90: (-y, x), 180: (-x, -y), 270: (y, -x)}[self.turn]

    def extent(self) -> tuple[float, float]:
        """How far the whole arm, as assembled, reaches behind and ahead of the centre it is placed by."""
        shapes = list(self.stage["printed"].values()) + [i.shape for i in self.built.instances]
        boxes = [kernel.bbox(kernel.rotate(s, (0, 0, 0), (0, 0, 1), self.turn)) for s in shapes]
        centre = (self.plate[1] + self.plate[3]) / 2
        return min(b[0][1] for b in boxes) - centre, max(b[1][1] for b in boxes) - centre

    def hanging_back(self) -> float | None:
        """The rearmost point of what reaches below the mounting plate, from the plate centre."""
        cy = (self.plate[1] + self.plate[3]) / 2
        found = []
        for shape in list(self.stage["printed"].values()) + [i.shape for i in self.built.instances]:
            shape = kernel.rotate(shape, (0, 0, 0), (0, 0, 1), self.turn)
            low, high = kernel.bbox(shape)
            if low[2] >= self.bottom - 0.5:
                continue
            below = kernel.common(shape, kernel.box(low[0] - 1, low[1] - 1, low[2] - 1,
                                                    high[0] + 1, high[1] + 1, self.bottom - 0.5))
            if kernel.volume(below) > 0.5:
                found.append(kernel.bbox(below)[0][1] - cy)
        return min(found) if found else None

    def reaching(self, request: dict, library: dict, centre_y: float, front_y: float,
                 plate_top: float, ground_clearance: float, plate_surface: float | None = None,
                 check: bool = True) -> "Unit":
        """The same arm, lengthened so that its working end passes the front of the base."""
        if self.kind == "pick":                     # the fingers hang down to where the object stands
            wanted = dict(request["arm"])
            wanted.setdefault("floor_below_mm", round(plate_top, 2))
            if plate_surface is not None:          # the gripper hangs ahead of the plate, just above its level
                wanted.setdefault("keep_above_mm", round(plate_surface + 2.0, 2))
            return Unit({**request, "arm": wanted}, library, check=check)
        if self.lift:
            return Unit(request, library, check=check)
        facts = self.built.facts
        dy = centre_y - (self.plate[1] + self.plate[3]) / 2
        wanted = dict(request["arm"])
        travel = self.stage["facts"]["used_stroke_mm"]
        if self.kind == "gripper":
            if "reach_mm" not in wanted:            # far enough that the object stands clear of the plate
                depth = float((wanted.get("object") or {}).get("depth_mm", 20.0))
                back = front_y + 2.0 + max(0.0, depth / 2 - 3.0)
                wanted["reach_mm"] = round(max(0.0, back - (dy - facts["jaw_back_y"])), 1)
            if "jaw_drop_mm" not in wanted:         # down to the ground clearance, where objects stand
                axis_height = plate_top - self.bottom
                wanted["jaw_drop_mm"] = round(max(0.0, axis_height - ground_clearance - 0.5), 1)
        elif self.turn != 180 and "reach_mm" not in wanted:
            tip = facts["rack_ends"][1] + travel if self.kind == "rack" else -facts["rack_ends"][0]
            wanted["reach_mm"] = round(max(0.0, front_y + 10.0 - dy - tip), 1)
        return Unit({**request, "arm": wanted}, library, check=check)

    def poses(self):
        """(name, shape) of the moving parts at samples over the whole travel."""
        printed = self.stage["printed"]
        if self.kind == "pick":
            swing = self.stage["facts"]["swing_deg"]
            moving = pick.fingers(self.built)
            for closed in (0.0, self.built.facts["pick"]["travel"]):
                for i, (_, moved) in enumerate(pick.poses(self.built, swing, SAMPLES, closed)):
                    for name, shape in moved.items():
                        if closed and name not in moving:
                            continue              # already given: closing the jaws does not move it
                        yield f"motion:{name}:{i}:{closed > 0:d}", shape
            return
        if self.lift:
            swing = self.stage["facts"]["swing_deg"]
            for i, (_, moved) in enumerate(link.poses(self.built, swing, SAMPLES)):
                for name, shape in moved.items():
                    yield f"motion:{name}:{i}", shape
            return
        travel = self.stage["facts"]["used_stroke_mm"]
        rules = self.built.params.rules
        for i in range(SAMPLES + 1):
            s = travel * i / SAMPLES
            for name, way in self.built.movers.items():
                yield f"motion:{name}:{i}", kernel.translate(printed[name], (s * way, 0, 0))
                for screw in self.built.fasteners:
                    if screw.name.split(":")[0] == name:
                        yield f"motion:{screw.name}:{i}", kernel.translate(screw.shape(rules), (s * way, 0, 0))

    def place(self, design, x: float, y: float, plate_top: float, plate_bottom: float) -> None:
        from .base import Instance

        rules = design.params.rules
        dx = x - (self.plate[0] + self.plate[2]) / 2
        dy = y - (self.plate[1] + self.plate[3]) / 2
        dz = plate_top - self.bottom

        def move(shape):
            return kernel.translate(kernel.rotate(shape, (0, 0, 0), (0, 0, 1), self.turn), (dx, dy, dz))

        def point(p):
            u, v = self._turned(p[0], p[1])
            return (u + dx, v + dy, p[2] + dz)

        for name, shape in self.stage["printed"].items():
            design.printed[f"arm_{name}"] = move(shape)
            design.part_info[f"arm_{name}"] = {"stage": STAGE, "removal": ((0, 0, 80),)}
        for inst in self.built.instances:
            pose = {"turn": self.turn}
            if "frame" in inst.pose:
                origin, *axes = inst.pose["frame"]
                pose = {"frame": [point(origin)] + [(*self._turned(a[0], a[1]), a[2]) for a in axes]}
            design.instances.append(Instance(inst.key, inst.component_id, inst.role, move(inst.shape),
                                             pose, inst.color, stage=STAGE,
                                             removal=((0, 0, 80),), fixing=inst.fixing))
        for screw in self.built.fasteners:
            direction = self._turned(*screw.direction[:2]) + (screw.direction[2],)
            design.fasteners.append(Fastener(f"arm_{screw.name}", point(screw.seat), direction, screw.length,
                                             STAGE, into=screw.into, grub=screw.grub, bench=True))
        top = plate_top - self.bottom + self.built.facts["plate_bottom"] + 4.0
        plate_surface = design.facts["plate_top"]                 # the posts, if any, stand on it
        length = standard_length(top - plate_surface - (plate_top - plate_surface) + rules["min_engagement"])
        for i, (hx, hy) in enumerate(self.holes):
            design.fasteners.append(Fastener(f"arm_mount:screw_{i + 1}", (hx + dx, hy + dy, top), (0, 0, -1),
                                             length, STAGE + 0.5))
        design.motion = [(name, move(shape)) for name, shape in self.poses()]
        design.animation = animation.placed(animation.of(self.stage), self.turn, (dx, dy, dz), "arm_")
        design.extra_checks = list(self.stage["report"].checks)
        design.facts["arm"] = {"mechanism": self.kind, "turn": self.turn,
                               "reach_mm": self.request.get("reach_mm", 0.0),
                               "jaw_drop_mm": self.request.get("jaw_drop_mm", 0.0),
                               "object": self.request.get("object")}
        if self.kind == "gripper":
            f = self.built.facts
            design.facts["arm"]["jaw"] = {
                "x": dx, "y": sorted((dy - f["jaw_back_y"] + self.request.get("reach_mm", 0.0),
                                      dy - f["jaw_front_y"])),
                "z_low": dz + f["jaw_low_z"], "half_open": f["jaw_half_open"],
                "stroke": self.stage["facts"]["used_stroke_mm"], "rib": f["jaw_rib"]}
        if self.kind == "pick":
            f = self.built.facts
            info, length = f["pick"], f["link_length"]
            s = math.radians(info["swing_deg"])

            def turned(v):                          # a direction, not a position
                u, w = self._turned(v[0], v[1])
                return [u, w, v[2]]

            raised = []
            for i in range(9):
                a = -s + 2 * s * i / 8
                raised.append(turned((length * (math.cos(a) - math.cos(s)), 0.0, length * (math.sin(a) + math.sin(s)))))
            design.facts["arm"]["pick"] = {
                "object_at": list(point(info["object_at"])), "low": turned(info["low_shift"]), "raised": raised,
                "travel": info["travel"], "carried": [f"arm_{n}" for n in info["carried"]],
                "screws": [f"arm_{n}" for n in info["riders"]], "servo": self.built.instances[-1].key,
                "close": {f"arm_{n}": turned((0.0, way, 0.0)) for n, way in info["ways"].items()}}
        design.params.used.update(self.stage["params"].used)
