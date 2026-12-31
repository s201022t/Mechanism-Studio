"""The frame cut out of plates, and the quick refusal of interference that relies on it."""
import pytest

from mechstudio.cad import kernel
from mechstudio.design import frame, outline
from mechstudio.verify.base import _shared_with_mirror

SQUARE = [(-60.0, -40.0), (60.0, -40.0), (60.0, 40.0), (-60.0, 40.0)]
USED = (10.0, -8.0, 26.0, 8.0)
DISC = (-30.0, 10.0, 5.0)


def plate():
    return kernel.box(-60, -40, 0, 60, 40, 4)


def framed():
    return frame.lighten(plate(), SQUARE, 0, 4, [USED], [DISC], rim=4.0, rib=3.0, pitch=32.0)


def test_inset_moves_every_side_inwards():
    assert outline.bounds(outline.clip(SQUARE, SQUARE, 4.0)) == (-56.0, -36.0, 56.0, 36.0)
    assert outline.clip(SQUARE, SQUARE, 45.0) == []
    assert outline.area(outline.clip(SQUARE, SQUARE)) == 120 * 80


def test_frame_keeps_the_rim_and_used_areas_in_one_piece():
    result, voids = framed()
    assert voids and kernel.is_valid(result) and len(kernel.solids(result)) == 1
    assert kernel.volume(result) < 0.6 * kernel.volume(plate())
    x0, y0, x1, y1 = USED
    for x in (x0 + 0.1, (x0 + x1) / 2, x1 - 0.1):
        for y in (y0 + 0.1, (y0 + y1) / 2, y1 - 0.1):
            assert kernel.inside(result, (x, y, 2.0))
    for x, y in ((DISC[0], DISC[1]), (-58.0, 0.0), (58.0, 0.0), (0.0, 38.0), (0.0, -38.0)):
        assert kernel.inside(result, (x, y, 2.0))


def test_quick_refusal_gives_the_same_volumes():
    result, _ = framed()
    probes = [kernel.box(x, y, 1, x + 6, y + 6, 8) for x in range(-66, 66, 11) for y in (-33, -9, 1, 20, 38)]
    exact = [kernel.interference_volume(result, p) for p in probes]
    assert any(v == 0.0 for v in exact) and any(v > 1.0 for v in exact)
    kernel.enclose(result, plate())
    assert [kernel.interference_volume(result, p) for p in probes] == pytest.approx(exact, abs=1e-9)
    assert [kernel.interference_volume(p, result) for p in probes] == pytest.approx(exact, abs=1e-9)


def test_symmetry_shortcut_gives_the_same_volume_as_every_pair():
    parts = [kernel.cut(kernel.box(-30, 0, 0, 24, 20, 4), [kernel.cylinder((9, 10, -1), (0, 0, 1), 5, 6)]),
             kernel.box(10, 5, 2, 40, 25, 8), kernel.box(-38, 5, 2, -12, 15, 8), kernel.box(-3, 30, 0, 3, 36, 3)]
    every_pair = sum(kernel.interference_volume(part, kernel.mirror_x(other)) for part in parts for other in parts)
    assert _shared_with_mirror(parts) == pytest.approx(every_pair, rel=1e-9)
