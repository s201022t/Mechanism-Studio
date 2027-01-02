"""The grillage solver against beam theory, before anything is judged with it."""
import math

from mechstudio.design import structure


def strip(length, width, step, hole=None):
    solid = lambda x, y: not (hole and hole(x, y))
    return structure.sample(solid, 0.0, 0.0, length, width, step)


def test_cantilever_tip_deflection():
    points, beams = strip(100.0, 10.0, 10.0)
    t, load = 3.0, 2.0
    fixed = [k for k in points if k[0] == 0]
    # hold the rotations of the root too: a clamped end is two held columns close together
    points, beams = structure.sample(lambda x, y: True, 0.0, 0.0, 101.0, 10.0, 1.0)
    fixed = [k for k, (x, _) in points.items() if x <= 1.0]
    tip = [k for k, (x, _) in points.items() if x >= 100.9]
    found = structure.solve(points, beams, t, fixed, {k: load / len(tip) for k in tip})
    span = 100.0
    expected = load * span ** 3 / (3 * structure.E_PLA * 10.0 * t ** 3 / 12)
    mean = sum(found[k] for k in tip) / len(tip)
    assert math.isclose(mean, expected, rel_tol=0.05)


def test_simply_supported_centre_load():
    points, beams = strip(100.0, 8.0, 2.0)
    ends = [k for k, (x, _) in points.items() if x in (0.0, 100.0)]
    middle = [k for k, (x, _) in points.items() if x == 50.0]
    found = structure.solve(points, beams, 4.0, ends, {k: 3.0 / len(middle) for k in middle})
    expected = 3.0 * 100.0 ** 3 / (48 * structure.E_PLA * 8.0 * 4.0 ** 3 / 12)
    assert math.isclose(max(found.values()), expected, rel_tol=0.03)


def test_a_pocket_makes_it_softer():
    def deflection(hole):
        points, beams = structure.sample(lambda x, y: not (hole and hole(x, y)), 0, 0, 80, 40, 4.0)
        ends = [k for k, (x, _) in points.items() if x in (0.0, 80.0)]
        centre = structure.nearest(points, 40, 4)
        return structure.solve(points, beams, 3.0, ends, {centre: 2.0})[centre]

    assert deflection(lambda x, y: 20 < x < 60 and 10 < y < 30) > 1.1 * deflection(None)
