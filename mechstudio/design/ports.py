"""Where wires leave each part, placed in the coordinates of a finished design.

A port is given in the part's own frame: ``at`` is measured from the centre of
the footprint (x, y) and from the underside (z); ``face`` is the direction the
wire leaves. For motors x points along the output shaft.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..cad import kernel

FACES = {"+x": (1, 0, 0), "-x": (-1, 0, 0), "+y": (0, 1, 0), "-y": (0, -1, 0),
         "+z": (0, 0, 1), "-z": (0, 0, -1)}


@dataclass
class Port:
    instance: str
    component_id: str
    name: str
    exit: tuple            # where the wire leaves the connector
    direction: tuple
    connector: tuple       # (centre, size) of the space the plug needs
    diameter: float
    bend_radius: float | None      # None: the cable has not been measured
    confidence: str

    @property
    def key(self) -> str:
        return f"{self.instance}.{self.name}"


def port_specs(design, component_id: str) -> dict:
    specs = {p["name"]: dict(p) for p in design.params.component(component_id).ports}
    for key, change in (design.request.get("ports") or {}).items():
        owner, _, name = key.rpartition(".")
        if owner == component_id:
            specs.setdefault(name, {"name": name}).update(change)
    return specs


def place(design, instance, name: str) -> Port | None:
    spec = port_specs(design, instance.component_id).get(name)
    if spec is None or any(spec.get(k) is None for k in ("face", "at", "depth", "diameter")):
        return None
    lo, hi = kernel.bbox(instance.shape)
    u, v, w = spec["at"]
    if spec["face"] == "radial":                 # a motor plug: out of the side of the can, at its back end
        return _radial(design, instance, name, spec)
    normal = FACES[spec["face"]]
    if "frame" in instance.pose:                 # a part set in a mechanism at an angle of its own
        origin, ex, ey, ez = instance.pose["frame"]
        point = tuple(origin[i] + u * ex[i] + v * ey[i] + w * ez[i] for i in range(3))
        normal = tuple(normal[0] * ex[i] + normal[1] * ey[i] + normal[2] * ez[i] for i in range(3))
    elif instance.role == "motor":
        way = instance.pose["direction"][0]
        axis_z = instance.pose["face"][2]
        # the back of the can is the end away from the shaft; x grows toward the shaft
        length = design.params.get(instance.component_id, "gear_length") \
            + design.params.get(instance.component_id, "motor_length")
        back = instance.pose["face"][0] - way * length
        point = (back + way * u, v, axis_z + w)
        normal = (normal[0] * way, normal[1], normal[2])
    else:
        cx, cy, base = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]
        turn = instance.pose.get("turn")          # part of a sub-assembly turned about Z
        if turn == 90:
            u, v, normal = -v, u, (-normal[1], normal[0], normal[2])
        elif turn == 270:
            u, v, normal = v, -u, (normal[1], -normal[0], normal[2])
        elif turn == 180:
            u, v, normal = -u, -v, (-normal[0], -normal[1], normal[2])
        if instance.pose.get("rotated"):
            u, v = -v, u
            normal = (-normal[1], normal[0], normal[2])
        point = (cx + u, cy + v, base + w)
    depth = float(spec["depth"])
    width = float(spec.get("width", spec["diameter"] + 1))
    height = float(spec.get("height", spec["diameter"] + 1))
    centre = tuple(point[i] + normal[i] * depth / 2 for i in range(3))
    size = tuple(depth if normal[i] else (width if i == (0 if normal[1] or normal[2] else 1) else height)
                 for i in range(3))
    return Port(instance.key, instance.component_id, name,
                tuple(point[i] + normal[i] * depth for i in range(3)), tuple(float(c) for c in normal),
                (centre, size), float(spec["diameter"]),
                None if spec.get("bend_radius") is None else float(spec["bend_radius"]),
                spec.get("confidence", "assumed"))


def _radial(design, instance, name: str, spec: dict) -> Port:
    p, cid = design.params, instance.component_id
    extent = {}
    for key in ("width", "height", "depth"):      # the request or the library may give the measured plug
        found = p.value(cid, f"connector_{key}")
        extent[key] = found.value if found else float(spec.get(key, spec["depth"]))
    way = instance.pose["direction"][0]
    plug = instance.pose["plug"]
    face, _, axis_z = instance.pose["face"]
    back = face - way * (p.get(cid, "gear_length") + p.get(cid, "motor_length"))
    x = back + way * extent["height"] / 2
    radius = p.get(cid, "body_diameter") / 2
    point = (x, plug[1] * radius, axis_z + plug[2] * radius)
    centre = tuple(point[i] + plug[i] * extent["depth"] / 2 for i in range(3))
    size = (extent["height"], extent["depth"] if plug[1] else extent["width"],
            extent["depth"] if plug[2] else extent["width"])
    return Port(instance.key, cid, name, tuple(point[i] + plug[i] * extent["depth"] for i in range(3)),
                tuple(float(c) for c in plug), (centre, size), float(spec["diameter"]),
                None if spec.get("bend_radius") is None else float(spec["bend_radius"]),
                spec.get("confidence", "assumed"))


def connections(design) -> list[tuple]:
    """(source instance, port name, target instance, acceptable target ports)."""
    by_role: dict[str, list] = {}
    for inst in design.instances:
        by_role.setdefault(inst.role, []).append(inst)
    controller = by_role["controller"][0]
    boards = by_role.get("board", [])
    adc = next((b for b in boards if "in1" in port_specs(design, b.component_id)), None)
    result = [(m, "leads", controller, ("motor_a", "motor_b")) for m in by_role.get("motor", [])]
    result += [(b, "leads", controller, ("power",)) for b in by_role.get("battery", [])]
    for index, sensor in enumerate(sorted(by_role.get("line_sensor", []), key=lambda s: kernel.bbox(s.shape)[0][0])):
        if adc is not None:
            result.append((sensor, "signal", adc, (f"in{index + 1}",)))
        else:
            result.append((sensor, "signal", controller, ("gpio",)))
    result += [(s, "leads", controller, ("gpio",)) for s in by_role.get("servo", [])]
    result += [(b, "bus", controller, ("maker_a", "maker_b")) for b in boards
               if design.params.component(b.component_id).category != "breadboard"]
    return result
