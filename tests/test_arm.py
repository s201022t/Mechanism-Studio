import json
import math
from pathlib import Path

import pytest

from mechstudio.cad import kernel
from mechstudio.core.verification import Report, Status
from mechstudio.design import animation, arm, search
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


def test_stage_is_held_together(stage):
    c = checks(stage)
    for name in ("rack_retention", "end_stops", "retention", "screw_engagement", "screw_seats",
                 "tool_access", "insertion_paths"):
        assert c[name].geometric is Status.PASS, f"{name}: {c[name].message}"
    assert set(stage["printed"]) == {"frame", "rack", "pinion", "servo_clamp"}
    assert c["horn_coupling"].status is Status.UNKNOWN
    assert len(stage["facts"]["mount_holes"]) == 4


def _resweep(stage, printed):
    report = Report()
    built = stage["design"]
    arm._sweep(report, stage["params"], "sg90-yffsfdc", printed, stage["components"], built,
               stage["facts"]["used_stroke_mm"], stage["facts"]["pitch_radius_mm"], math.pi)
    return {c.id: c for c in report.checks}


def test_open_ended_slot_loses_the_end_stops(stage):
    facts = stage["facts"]
    lo = kernel.bbox(stage["printed"]["frame"])[0][2]
    slot = kernel.box(-facts["guide_length"], -1.7, lo - 1, facts["guide_length"], 1.7, -19.0)
    printed = {**stage["printed"], "frame": kernel.cut(stage["printed"]["frame"], [slot])}
    assert _resweep(stage, printed)["end_stops"].geometric is Status.FAIL


def test_guide_without_lips_does_not_retain_the_rack(stage):
    root = kernel.bbox(stage["printed"]["rack"])[0][2]
    above = kernel.box(-60, -6, root + 1.6, 60, 6, 0)
    printed = {**stage["printed"], "frame": kernel.cut(stage["printed"]["frame"], [above])}
    check = _resweep(stage, printed)["rack_retention"]
    assert check.geometric is Status.FAIL and "+z" in check.message


def test_unknown_shaft_position_builds_no_mount_and_says_so():
    result = arm.generate(request(overrides={}), LIBRARY)
    assert checks(result)["servo_mount"].status is Status.UNKNOWN
    assert "frame" not in result["printed"]


GEOMETRY = ("solid_validity", "motion_clearance", "retention", "screw_engagement", "screw_seats",
            "tool_access", "insertion_paths")


@pytest.mark.parametrize("name", ["arm_slider_sg90", "arm_gripper_sg90", "arm_lift_sg90"])
def test_other_mechanisms_pass_their_geometry_checks(name, tmp_path):
    wanted = json.loads((ROOT / f"examples/{name}.json").read_text(encoding="utf-8"))
    result = arm.generate(wanted, LIBRARY)
    c = checks(result)
    for check in GEOMETRY + ("stroke",):
        assert c[check].geometric is Status.PASS, f"{check}: {c[check].message}"
    if name == "arm_gripper_sg90":
        assert c["jaw_range"].geometric is Status.PASS
        assert c["jaw_range"].measured[1] == pytest.approx(2.0, abs=0.01)
    assert not result["report"].approved_for_manufacturing
    files = search.export_mechanism(result, wanted, {}, tmp_path)
    assert "bom.csv" in files and all((tmp_path / f).stat().st_size for f in files)


def test_engine_chooses_gear_size_only_when_not_given():
    wanted = request(stroke_mm=40)
    del wanted["teeth"]
    result = arm.generate(wanted, LIBRARY)
    assert result["facts"]["teeth_chosen_by_engine"] and result["facts"]["teeth"] == 26     # 40 mm needs 25.5
    assert checks(result)["stroke"].geometric is Status.PASS


@pytest.mark.parametrize("name", ["arm_gripper_sg90", "arm_lift_sg90"])
def test_viewer_motion_matches_the_checked_motion(name):
    """The pose shown at the end of the playback is the one the solids can reach."""
    result = arm.generate(json.loads((ROOT / f"examples/{name}.json").read_text(encoding="utf-8")), LIBRARY)
    moves = animation.of(result)
    assert set(moves) <= set(result["printed"])
    if name == "arm_lift_sg90":
        angle = moves["coupler"]["orbit"]["to"]          # rotation about +Y, so negative lifts
        length = moves["coupler"]["orbit"]["arm"][0]
        assert -2 * length * math.sin(angle) == pytest.approx(result["facts"]["lift_mm"], abs=0.02)
    else:
        assert moves["finger_lower"]["slide"][0] == pytest.approx(-moves["finger_upper"]["slide"][0])
        assert moves["finger_lower"]["slide"][0] == pytest.approx(result["facts"]["used_stroke_mm"])


@pytest.mark.parametrize("target", [{"width_mm": 20, "depth_mm": 20, "height_mm": 30},
                                    {"shape": "cylinder", "width_mm": 40, "height_mm": 50}])
def test_lift_tray_keeps_the_object_and_clears_the_lift(target):
    data = json.loads((ROOT / "examples" / "arm_lift_sg90.json").read_text(encoding="utf-8"))
    stage_ = arm.generate({**data, "object": target}, load_library())
    found = {c.id: c for c in stage_["report"].checks}
    assert "tray" in stage_["printed"]
    assert not [i for i, c in found.items() if c.geometric.value == "FAIL"]
    assert found["hold"].geometric.value == "PASS"
    assert found["drive_force"].status.value == "UNKNOWN" and "N·mm" in found["drive_force"].message
    assert found["drive_force"].required > data["load_n"]           # the moving parts weigh something too


def test_a_tray_without_lips_does_not_count_as_holding():
    data = json.loads((ROOT / "examples" / "arm_lift_sg90.json").read_text(encoding="utf-8"))
    target = {"width_mm": 20, "depth_mm": 20, "height_mm": 30}
    built = arm.generate({**data, "object": target}, load_library(), check=False)["design"]
    x, y, z = built.facts["holder"]["centre"]
    lo, hi = kernel.bbox(built.printed["tray"])
    flat = kernel.cut(built.printed["tray"], [kernel.box(lo[0] - 1, lo[1] - 1, z, hi[0] + 1, hi[1] + 1, hi[2] + 1)])
    built.printed["tray"] = flat
    report = Report()
    arm._check_holder(report, built, target, [], 40.0, 8)
    assert report.checks[0].geometric.value == "FAIL"
