"""Mount an arm mechanism on a base: one bolted-on unit, designed together with it.

The mechanism is generated and verified on its own first (that covers its inner
screws, assembly order and motion); here it is turned to face forward, placed on
the plate and handed to the base checks as part of the robot.
"""
from __future__ import annotations

import json
from functools import lru_cache

from ..cad import kernel
from . import animation, arm, link
from .fixtures import Fastener, standard_length
from .params import DesignError

STAGE = 7            # the finished unit goes on after the base is assembled
SAMPLES = 8          # poses kept as obstacles for the rest of the robot


@lru_cache(maxsize=4)
def _generate(payload: str, library_key: int):
    return arm.generate(json.loads(payload), _LIBRARIES[library_key])


_LIBRARIES: dict[int, dict] = {}


class Unit:
    def __init__(self, request: dict, library: dict):
        wanted = dict(request["arm"])
        wanted["overrides"] = {**request.get("overrides", {}), **wanted.get("overrides", {})}
        _LIBRARIES[id(library)] = library
        self.stage = _generate(json.dumps(wanted, sort_keys=True), id(library))
        built = self.stage.get("design")
        if built is None:
            raise DesignError(f"the arm has no mount: {wanted.get('servo')}.shaft_offset is unknown",
                              "missing_input", [f"{wanted.get('servo')}.shaft_offset"])
        self.built, self.request = built, wanted
        self.lift = wanted.get("mechanism") == "lift"
        self.turn = 90 if self.lift else 180          # the working side faces +y
        holes = [self._turned(x, y) for x, y in built.facts["mount_holes"]]
        self.holes = holes
        self.bottom = built.facts["plate_bottom"]
        # footprint of everything that stands still, turned to the mounted direction
        static = [s for n, s in self.stage["printed"].items()
                  if n != "pinion" and n not in getattr(built, "movers", {"crank", "upper_link", "coupler"})]
        static += [i.shape for i in built.instances]
        boxes = [kernel.bbox(kernel.rotate(s, (0, 0, 0), (0, 0, 1), self.turn)) for s in static]
        self.plate = (min(b[0][0] for b in boxes), min(b[0][1] for b in boxes),
                      max(b[1][0] for b in boxes), max(b[1][1] for b in boxes))
        parts = list(self.stage["printed"].values()) + [i.shape for i in built.instances]
        height = max(kernel.bbox(s)[1][2] for s in parts) - self.bottom
        self.size = (self.plate[2] - self.plate[0], self.plate[3] - self.plate[1], height)

    def _turned(self, x: float, y: float) -> tuple[float, float]:
        return (-y, x) if self.turn == 90 else (-x, -y)

    def poses(self):
        """(name, shape) of the moving parts at samples over the whole travel."""
        printed = self.stage["printed"]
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
            design.instances.append(Instance(inst.key, inst.component_id, inst.role, move(inst.shape),
                                             {"turn": self.turn}, inst.color, stage=STAGE,
                                             removal=((0, 0, 80),), fixing=inst.fixing))
        for screw in self.built.fasteners:
            direction = self._turned(*screw.direction[:2]) + (screw.direction[2],)
            design.fasteners.append(Fastener(f"arm_{screw.name}", point(screw.seat), direction, screw.length,
                                             STAGE, into=screw.into, grub=screw.grub, bench=True))
        top = plate_top - self.bottom + self.built.facts["plate_bottom"] + 4.0
        length = standard_length(top - plate_top + rules["min_engagement"])
        for i, (hx, hy) in enumerate(self.holes):
            design.fasteners.append(Fastener(f"arm_mount:screw_{i + 1}", (hx + dx, hy + dy, top), (0, 0, -1),
                                             length, STAGE + 0.5))
        design.motion = [(name, move(shape)) for name, shape in self.poses()]
        design.animation = animation.placed(animation.of(self.stage), self.turn, (dx, dy, dz), "arm_")
        design.extra_checks = list(self.stage["report"].checks)
        design.params.used.update(self.stage["params"].used)
