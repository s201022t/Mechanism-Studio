"""Centre of mass and support polygon against numbers worked out by hand."""
import pytest

from mechstudio.design import stability
from mechstudio.library.store import load_library


def part(mass, x, y, z=10.0, high=None):
    return {"low": mass, "high": mass if high is None else high, "at": (x, y, z), "basis": "measured"}


def test_centre_of_mass_and_its_interval():
    parts = [part(100, 0, 0), part(300, 0, 40)]
    assert stability.extreme(parts, 1, 1) == stability.extreme(parts, 1, -1) == pytest.approx(30)
    parts = [part(100, 0, 0, high=200), part(100, 0, 40, high=300)]
    assert stability.extreme(parts, 1, 1) == pytest.approx((100 * 0 + 300 * 40) / 400)
    assert stability.extreme(parts, 1, -1) == pytest.approx((200 * 0 + 100 * 40) / 300)


def test_margin_and_tipping_reach_on_a_triangle():
    triangle = stability.hull([(-80, 0), (80, 0), (0, -60), (0, 0)])
    assert len(triangle) == 3
    assert stability.margin(triangle, (0, -20)) == pytest.approx(20)      # from the line of the axle
    assert stability.margin(triangle, (0, 5)) == pytest.approx(-5)
    assert stability.reach(triangle, (0, -20), (0, 1)) == pytest.approx(20)
    assert stability.reach(triangle, (0, -20), (0, -1)) == pytest.approx(40)


def test_a_shipped_default_that_was_corrected_follows_in_a_saved_part(tmp_path, monkeypatch):
    import json
    from mechstudio.library.store import DEFAULT_DIR

    own = json.loads((DEFAULT_DIR / "dc-gearmotor-25mm-500rpm.json").read_text(encoding="utf-8"))
    monkeypatch.setenv("MECHSTUDIO_USER_DIR", str(tmp_path))
    for stored, confidence, expected in [(31.0, "user_reported", 37.5), (31.0, "measured", 31.0),
                                         (33.0, "user_reported", 33.0)]:
        own["params"]["motor_length"] = {"value": stored, "unit": "mm", "confidence": confidence, "source": "x"}
        (tmp_path / "dc-gearmotor-25mm-500rpm.json").write_text(json.dumps(own), encoding="utf-8")
        assert load_library()["dc-gearmotor-25mm-500rpm"].params["motor_length"].value == expected
