"""Printed wheel for a purchased tyre, keyed to a D shaft with a radial set screw."""
from __future__ import annotations


from ..cad import kernel
from .fixtures import Fastener

LIP_W = 1.0
LIP_H = 1.2
RIM_T = 2.5
HUB_R = 7.0
BORE_FIT = 0.1          # diametral clearance on the shaft


def wheel(side: float, inner_x: float, width: float, rim_d: float, axis_z: float, shaft_d: float,
          flat_t: float, shaft_tip_x: float, rules: dict, name: str):
    """Returns (solid, set screw). x values are given for the right hand side."""
    rim_r = rim_d / 2
    start = inner_x - LIP_W
    end = inner_x + width + LIP_W

    def tube(x0, x1, r_out, r_in):
        a, b = sorted((side * x0, side * x1))
        return kernel.cut(kernel.cylinder((a, 0, axis_z), (1, 0, 0), r_out, b - a),
                          [kernel.cylinder((a - 1, 0, axis_z), (1, 0, 0), r_in, b - a + 2)])

    def rod(x0, x1, radius):
        a, b = sorted((side * x0, side * x1))
        return kernel.cylinder((a, 0, axis_z), (1, 0, 0), radius, b - a)

    body = [tube(start, end, rim_r, rim_r - RIM_T),
            tube(start, inner_x, rim_r + LIP_H, rim_r - RIM_T),
            tube(inner_x + width, end, rim_r + LIP_H, rim_r - RIM_T),
            rod(start, inner_x + 10.0, HUB_R)]
    a, b = sorted((side * (inner_x + 7.0), side * (inner_x + 10.0)))
    spoke = kernel.box(a, -3.0, axis_z + HUB_R - 1.5, b, 3.0, axis_z + rim_r - RIM_T + 0.5)
    body += [kernel.rotate(spoke, (0, 0, axis_z), (1, 0, 0), angle) for angle in (36, 108, 180, 252, 324)]

    bore_r = (shaft_d + BORE_FIT) / 2
    flat_z = axis_z - shaft_d / 2 + flat_t + BORE_FIT / 2
    bore = rod(start - 1, shaft_tip_x + 0.5, bore_r)
    a, b = sorted((side * (start - 2), side * (shaft_tip_x + 1.0)))
    bore = kernel.cut(bore, [kernel.box(a, -shaft_d, flat_z, b, shaft_d, axis_z + shaft_d)])

    screw_x = side * (inner_x + 2.0)
    cuts = [bore,
            kernel.cylinder((screw_x, 0, axis_z), (0, 0, 1), rules["m3_pilot"] / 2, HUB_R + 1),
            kernel.cylinder((screw_x, 0, axis_z + rim_r - RIM_T - 1), (0, 0, 1),
                            rules["m3_clearance"] / 2 + 0.3, RIM_T + LIP_H + 2)]
    solid = kernel.cut(kernel.fuse(body), cuts)
    # the set screw presses on the shaft flat
    tip = axis_z - shaft_d / 2 + flat_t
    length = 5.0
    screw = Fastener(f"{name}:set_screw", (screw_x, 0.0, tip + length), (0.0, 0.0, -1.0), length, 5, grub=True)
    return solid, screw


def engagement(shaft_tip_x: float, inner_x: float) -> float:
    return round(shaft_tip_x - (inner_x - LIP_W), 3)


