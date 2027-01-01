"""The gripper on a lift: it reaches an object, closes, raises it and lets go (on the solids)."""
import json
from pathlib import Path

import pytest

from mechstudio.cad import kernel
from mechstudio.design import arm, base, pick, search
from mechstudio.design.params import DesignError
from mechstudio.library.store import load_library
from mechstudio.verify.base import verify

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = load_library()
LAYOUT = {"controller": "deck", "rotate_controller": False, "battery": "rear", "boards": "front",
          "caster": "front", "arm_mount": "raised"}
# the short arrangement: line sensors next to the motors, under the boards, caster beyond them
SHORT = {**LAYOUT, "battery": "front", "sensors": "inner"}


def request(name="arm_pick_sg90", **target):
    data = json.loads((ROOT / "examples" / f"{name}.json").read_text(encoding="utf-8"))
    if target:
        data["object"] = target
    return data


@pytest.fixture(scope="module")
def mechanism():
    return arm.generate(request(), LIBRARY)


def test_pick_sequence_and_both_motions_pass(mechanism):
    found = {c.id: c for c in mechanism["report"].checks}
    assert not [i for i, c in found.items() if c.geometric.value == "FAIL"]
    for name in ("motion_clearance", "pick_sequence", "pick_fore_aft", "floor_clearance",
                 "grip_motion_clearance", "grip_motion_gear_mesh"):
        assert found[name].geometric.value == "PASS", name
    assert found["pick_sequence"].measured["raised_mm"] == pytest.approx(30, abs=0.1)
    # what geometry cannot show is never reported as passed
    for name in ("pick_hold", "moving_lead", "drive_force"):
        assert found[name].status.value == "UNKNOWN", name


@pytest.mark.parametrize("target", [
    {"shape": "cylinder", "width_mm": 40, "height_mm": 50},
    {"width_mm": 30, "depth_mm": 30, "height_mm": 15},
])
def test_other_objects_are_picked_up(target):
    found = {c.id: c for c in arm.generate(request(**target), LIBRARY)["report"].checks}
    assert not [i for i, c in found.items() if c.geometric.value == "FAIL"]
    assert found["pick_sequence"].geometric.value == found["pick_fore_aft"].geometric.value == "PASS"


def test_missing_object_is_asked_for_not_guessed():
    data = request()
    del data["object"]
    with pytest.raises(DesignError):
        arm.generate(data, LIBRARY)


def test_on_the_robot_it_passes_and_the_check_sees_jaws_that_miss():
    """One test on purpose: the robot takes about a minute to build, so it is built once."""
    design = base.generate(request("wro_with_pick"), LIBRARY, SHORT)
    report = verify(design)
    found = {c.id: c for c in report.checks}
    assert not [i for i, c in found.items() if c.geometric.value == "FAIL"]
    assert found["arm_grasp"].geometric.value == found["arm_carry"].geometric.value == "PASS"
    assert found["wro_start_size"].geometric.value == "PASS"
    assert not report.approved_for_manufacturing
    # the screening counts the arm's overhang, and never says longer than what is built
    bound = search.plan(request("wro_with_pick"), LIBRARY, SHORT)["length"]
    actual = search.metrics(design)["size_mm"][1]
    assert actual - 15 < bound <= actual + 0.05, (bound, actual)
    assert actual < 230 < search.plan(request("wro_with_pick"), LIBRARY, LAYOUT)["length"] + 5
    # the battery is under the deck now: it still comes out to either side, lifted over the plate's lips
    battery = design.instance("battery")[0]
    others = [*design.printed.values(), *(i.shape for i in design.instances if i is not battery)]
    for side in (1, -1):
        path = [(0, 0, 6)] + [(side * d, 0, 6) for d in range(4, 141, 4)]
        assert not any(kernel.interference_volume(kernel.translate(battery.shape, at), s) > 0.5
                       for at in path for s in others)
    # nothing under a plate lifts it off the bed: only screw recesses and the lap tongue hang
    from mechstudio.cad import printfiles
    hanging = {n: printfiles.overhang(*printfiles.welded(s))[0]
               for n, s in design.printed.items() if n.startswith("base_")}
    assert hanging and all(v < 2500 for v in hanging.values()), hanging
    assert "caster_spacer" in design.printed
    # negative control: with the jaws closing too little the robot-level check must say so
    design.facts["arm"]["pick"]["travel"] -= 2.0
    assert {c.id: c for c in verify(design).checks}["arm_grasp"].geometric.value == "FAIL"


def test_animation_closes_before_it_raises(mechanism):
    moves = mechanism["animation"]
    first, second = moves["finger_lower"]["steps"]
    assert first["window"][1] <= second["window"][0] and "slide" in first and "orbit" in second


def test_print_orientation_puts_the_wide_face_down_and_leaves_a_good_part_alone():
    from mechstudio.cad import printfiles

    table = kernel.fuse([kernel.box(8, 8, 0, 12, 12, 10), kernel.box(0, 0, 10, 20, 20, 13)])
    turned, turn, area = printfiles.print_orientation(table)
    assert turn is not None and area == 0
    assert kernel.volume(turned) == pytest.approx(kernel.volume(table), rel=1e-6)
    flat = kernel.box(0, 0, 0, 20, 10, 3)
    assert printfiles.print_orientation(flat)[1:] == (None, 0)
