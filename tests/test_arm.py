import json
import math
from pathlib import Path

import pytest

from mechstudio.cad import kernel
from mechstudio.core.verification import Status
from mechstudio.design import arm
from mechstudio.design.params import DesignError
from mechstudio.library.store import load_library

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = load_library()


def request(**changes):
    data = json.loads((ROOT / "examples/arm_rack_sg90.json").read_text(encoding="utf-8"))
    data.update(changes)
    return data


def checks(result):
    return {c.id: c for c in result["report"].checks}


@pytest.fixture(scope="module")
def stage():
    return arm.generate(request(), LIBRARY)


def test_stroke_and_motion(stage):
    c = checks(stage)
    assert stage["facts"]["travel_mm"] == pytest.approx(math.pi * 24 * 180 / 360, abs=1e-3)
    assert c["stroke"].geometric is Status.PASS
    assert c["stroke"].status is Status.UNKNOWN, "advertised angle is not evidence"
    assert c["motion_gear_mesh"].geometric is Status.PASS
    assert c["motion_clearance"].geometric is Status.PASS
    assert not stage["report"].approved_for_manufacturing


def test_negative_control_wrong_phase_collides(stage):
    """The sweep method must see a collision when the gear is mis-phased."""
    half_tooth = 360 / 24 / 2
    bad = kernel.rotate(stage["printed"]["pinion"], (0, 0, 0), (0, 1, 0), half_tooth)
    assert kernel.interference_volume(bad, stage["printed"]["rack"]) > 1.0


def test_pinion_tip_circle_is_module_times_teeth_plus_two(stage):
    def outside(radius):
        ring = kernel.cut(kernel.cylinder((0, -3, 0), (0, 1, 0), 20, 6),
                          [kernel.cylinder((0, -4, 0), (0, 1, 0), radius, 8)])
        return kernel.interference_volume(stage["printed"]["pinion"], ring)

    assert outside(13.001) == pytest.approx(0, abs=1e-6)     # m * (z + 2) / 2 = 13
    assert outside(12.95) > 0.05


def test_t09_insufficient_stroke_fails_without_changing_request():
    wanted = request(teeth=16, stroke_mm=30)
    result = arm.generate(wanted, LIBRARY)
    c = checks(result)["stroke"]
    assert c.status is Status.FAIL and c.required == 30
    assert result["facts"]["required_teeth"] == 20
    assert wanted["teeth"] == 16 and wanted["stroke_mm"] == 30


def test_t10_force_unknown_without_torque_and_fail_when_weak():
    assert checks(arm.generate(request(), LIBRARY))["drive_force"].status is Status.UNKNOWN
    weak = request(load_n=50, overrides={"sg90-yffsfdc.torque": 150})
    assert checks(arm.generate(weak, LIBRARY))["drive_force"].status is Status.FAIL


def test_unknown_servo_is_not_guessed():
    with pytest.raises(DesignError) as error:
        arm.generate(request(servo="geekservo-2kg"), LIBRARY)
    assert error.value.kind == "missing_input"
    assert "geekservo-2kg.angle_range" in error.value.missing
