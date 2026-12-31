"""Gate 1 POC: numeric dimensions, STEP/STL round trip, repeatability."""
import math
import struct

import pytest

from mechstudio.cad import features, kernel


def plate_with_holes():
    plate = kernel.box(-30, -20, 0, 30, 20, 4)
    tools = [kernel.cylinder((x, y, -1), (0, 0, 1), 1.7, 6) for x in (-24, 24) for y in (-12, 12)]
    tools.append(kernel.cylinder((0, 0, -1), (0, 0, 1), 2.4, 6))
    return kernel.cut(plate, tools)


def test_hole_diameters_and_positions_are_exact():
    holes = features.holes(plate_with_holes())
    assert sorted((h.diameter, h.point[0], h.point[1]) for h in holes) == [
        (3.4, -24, -12), (3.4, -24, 12), (3.4, 24, -12), (3.4, 24, 12), (4.8, 0, 0)]
    assert all(h.length == 4 and h.sweep_deg == 360 for h in holes)


def test_boss_is_not_reported_as_hole():
    boss = kernel.cylinder((0, 0, 0), (0, 0, 1), 4, 5)
    assert features.holes(boss) == []
    assert features.cylinders(boss)[0].concave is False


def test_volume_matches_closed_form():
    import math
    expected = 60 * 40 * 4 - 4 * math.pi * (4 * 1.7 ** 2 + 2.4 ** 2)
    assert kernel.volume(plate_with_holes()) == pytest.approx(expected, rel=1e-9)


def test_step_round_trip(tmp_path):
    shape = plate_with_holes()
    path = tmp_path / "plate.step"
    kernel.write_step(shape, path)
    loaded = kernel.read_step(path)
    assert kernel.size(loaded) == pytest.approx((60, 40, 4), abs=1e-6)
    assert kernel.volume(loaded) == pytest.approx(kernel.volume(shape), rel=1e-9)
    assert features.holes(loaded) == features.holes(shape)


def test_stl_is_closed_and_in_millimetres(tmp_path):
    path = tmp_path / "plate.stl"
    kernel.write_stl(plate_with_holes(), path, tolerance=0.02)
    data = path.read_bytes()
    count = struct.unpack_from("<I", data, 80)[0]
    assert len(data) == 84 + 50 * count
    edges, xs, signed = {}, [], 0.0
    for i in range(count):
        values = struct.unpack_from("<12f", data, 84 + 50 * i)
        a, b, c = (tuple(round(v, 4) for v in values[k:k + 3]) for k in (3, 6, 9))
        xs += [a[0], b[0], c[0]]
        signed += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                   + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
        for u, v in ((a, b), (b, c), (c, a)):
            edges[(u, v)] = edges.get((u, v), 0) + 1
    assert all(edges.get((v, u), 0) == n for (u, v), n in edges.items()), "open mesh"
    assert max(xs) - min(xs) == pytest.approx(60, abs=1e-3)
    assert signed == pytest.approx(kernel.volume(plate_with_holes()), rel=2e-3)


def test_repeatable_geometry():
    first, second = plate_with_holes(), plate_with_holes()
    assert kernel.volume(first) == kernel.volume(second)
    assert features.holes(first) == features.holes(second)


def test_interference_and_distance():
    a = kernel.box(0, 0, 0, 10, 10, 10)
    assert kernel.interference_volume(a, kernel.box(9, 0, 0, 12, 10, 10)) == pytest.approx(100)
    assert kernel.interference_volume(a, kernel.box(10, 0, 0, 12, 10, 10)) == 0
    assert kernel.min_distance(a, kernel.box(13, 0, 0, 15, 10, 10)) == pytest.approx(3)


def test_mesh_probe_agrees_with_exact_classifier():
    import random

    solid = kernel.solids(kernel.cut(plate_with_holes(), [kernel.cylinder((-40, 5, 2), (1, 0, 0), 1.3, 80)]))[0]
    exact, fast = features.SolidProbe(solid), features.MeshProbe(solid)
    generator = random.Random(7)
    points = [(generator.uniform(-31, 31), generator.uniform(-21, 21), generator.uniform(-0.5, 4.5))
              for _ in range(3000)]
    # also points 0.02 mm either side of bore surfaces, as used by the wall check
    for radius in (1.68, 1.72):
        points += [(24 + radius * math.cos(a / 7), 12 + radius * math.sin(a / 7), 0.7) for a in range(44)]
    disagreements = [p for p in points if exact.inside(p) != fast.inside(p)]
    # only points closer to the surface than the mesh deflection may differ
    assert all(kernel.surface_distance(solid, p) <= fast.deflection for p in disagreements)
    assert len(disagreements) <= 2


def test_corrupt_step_is_an_error(tmp_path):
    path = tmp_path / "bad.step"
    path.write_text("ISO-10303-21;\nHEADER;\ngarbage")
    with pytest.raises(kernel.CadError):
        kernel.read_step(path)


def test_point_classification_is_reused_but_never_across_shapes():
    plate = kernel.cut(kernel.box(0, 0, 0, 10, 10, 2), [kernel.cylinder((5, 5, -1), (0, 0, 1), 2, 4)])
    for _ in range(2):                      # the second round uses the kept classifier
        assert kernel.inside(plate, (1, 1, 1))
        assert not kernel.inside(plate, (5, 5, 1))          # in the hole
        assert not kernel.inside(plate, (1, 1, 3))
    moved = kernel.translate(plate, (20, 0, 0))             # a new shape gets its own answer
    assert kernel.inside(moved, (21, 1, 1)) and not kernel.inside(moved, (1, 1, 1))
    assert kernel.inside(plate, (1, 1, 1))
