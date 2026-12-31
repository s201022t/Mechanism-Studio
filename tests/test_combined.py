"""A base and an arm designed together."""
import json
from pathlib import Path

import pytest

from mechstudio.core.verification import Status
from mechstudio.design import base, search
from mechstudio.library.store import load_library

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = load_library()
REQUEST = json.loads((ROOT / "examples/wro_with_gripper.json").read_text(encoding="utf-8"))
DECK = {"controller": "deck", "rotate_controller": False, "battery": "rear", "boards": "front", "caster": "front",
        "arm_mount": "raised"}


@pytest.fixture(scope="module")
def combined():
    return search.evaluate(REQUEST, LIBRARY, DECK)


def test_arm_is_part_of_the_robot_and_passes_geometry(combined, tmp_path):
    result, design = combined
    assert result["status"] == "ok", result.get("message")
    checks = {c["id"]: c for c in result["report"]["checks"]}
    failed = {i: c["message"] for i, c in checks.items() if c["geometric"] == Status.FAIL.value}
    assert set(failed) <= {"support_balance"}, failed
    assert checks["arm_on_base_motion"]["geometric"] == "PASS"
    assert checks["arm_motion_clearance"]["geometric"] == "PASS"
    assert checks["arm_reach"]["geometric"] == "PASS" and checks["arm_grasp"]["geometric"] == "PASS"
    assert checks["arm_grip_force"]["status"] == "UNKNOWN"
    assert sum(1 for s in design.fasteners if s.name.startswith("arm_mount:")) == 4
    servo_wire = next(w for w in design.wires if w["from"].startswith("servo:"))
    assert servo_wire["points"] and not servo_wire["problem"]
    assert result["report"]["approved_for_manufacturing"] is False
    search.export(design, result, tmp_path)
    bom = (tmp_path / "bom.csv").read_text(encoding="utf-8-sig")
    assert "sg90-yffsfdc" in bom and (tmp_path / "arm_finger_upper.step").stat().st_size


def test_moving_part_that_hits_the_base_is_reported(combined):
    from mechstudio.cad import kernel
    from mechstudio.verify.base import verify

    _, design = combined
    motion = design.motion
    try:
        name, shape = motion[0]
        design.motion = [(name, kernel.translate(shape, (0, 0, -80)))] + motion[1:]
        checks = {c.id: c for c in verify(design).checks}
        assert checks["arm_on_base_motion"].geometric is Status.FAIL
    finally:
        design.motion = motion


def test_arm_without_a_measured_shaft_cannot_be_mounted():
    wanted = json.loads(json.dumps(REQUEST))
    del wanted["overrides"]["sg90-yffsfdc.shaft_offset"]
    result, _ = search.evaluate(wanted, LIBRARY, DECK)
    assert result["status"] == "rejected" and result["missing"] == ["sg90-yffsfdc.shaft_offset"]


def test_long_robot_is_split_twice_and_every_piece_fits():
    from mechstudio.cad import kernel

    layout = {"controller": "rear", "rotate_controller": False, "battery": "front", "boards": "front", "caster": "front"}
    free = {k: v for k, v in REQUEST.items() if k != "competition"}      # longer than a competition allows
    design = base.generate(free, LIBRARY, layout)
    assert len(design.facts["split"]["planes"]) == 2
    pieces = [n for n in design.printed if n.startswith("base_")]
    assert sorted(pieces) == ["base_front", "base_middle", "base_rear"]
    for name in pieces:
        assert len(kernel.solids(design.printed[name])) == 1
        assert max(kernel.size(design.printed[name])) <= 180 + 1e-6
    assert sum(1 for s in design.fasteners if s.name.startswith("split:")) == 4


@pytest.mark.parametrize("target, reason", [({"width_mm": 60, "depth_mm": 20, "height_mm": 30}, "開き"),
                                            ({"width_mm": 20, "depth_mm": 20, "height_mm": 4}, "届かない")])
def test_object_the_gripper_cannot_take_is_reported(target, reason):
    wanted = json.loads(json.dumps(REQUEST))
    wanted["arm"]["object"] = target
    result, _ = search.evaluate(wanted, LIBRARY, DECK)
    grasp = next(c for c in result["report"]["checks"] if c["id"] == "arm_grasp")
    assert grasp["geometric"] == "FAIL" and reason in grasp["message"]
