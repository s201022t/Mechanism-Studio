"""T00-4: optional parts, breadboard mounting, two casters, competition limits."""
import csv
import dataclasses
import json
from pathlib import Path

import pytest

from mechstudio.app import server
from mechstudio.cad import kernel
from mechstudio.design import arm, base, search
from mechstudio.design.params import DesignError
from mechstudio.jobs import runner
from mechstudio.library.store import load_library
from mechstudio.verify.base import verify

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = load_library()
COMPACT = {"controller": "deck", "rotate_controller": False, "battery": "rear", "boards": "front", "caster": "rear"}


def request(counts=None, **changes):
    data = json.loads((ROOT / "examples" / "wro_two_wheel.json").read_text(encoding="utf-8"))
    for entry in data["components"]:
        entry["count"] = (counts or {}).get(entry["id"], entry["count"])
    data.update(changes)
    return data


def checks(design):
    return {c.id: c for c in verify(design).checks}


def test_zero_count_leaves_the_part_out_of_shapes_and_parts_list(tmp_path):
    data = request({"adafruit-ads7128": 0})
    result, design = search.evaluate(data, LIBRARY, COMPACT)
    assert result["report"]["geometric_fail_count"] == 0
    assert not [i for i in design.instances if i.component_id == "adafruit-ads7128"]
    assert not [w for w in design.wires if "ads7128" in json.dumps(w, default=str)]
    search.export(design, result, tmp_path)
    assert "ads7128" not in (tmp_path / "bom.csv").read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("counts", [{"dc-gearmotor-25mm-500rpm": 1}, {"lipo-3s-eletomo-2000": 0},
                                    {"misumi-bchljj8": 0}, {"misumi-bchljj8": 7}])
def test_required_counts_are_rejected_before_the_search_in_japanese(counts):
    message = server._invalid(request(counts))
    assert message and any("぀" <= c <= "鿿" for c in message)


def test_modules_ride_on_the_breadboard_and_stand_alone_without_it():
    design = base.generate(request(), LIBRARY, COMPACT)
    board = next(i for i in design.instances if i.component_id == "likenny-breadboard-170")
    modules = [i for i in design.instances if i.fixing == "plugged"]
    assert {m.component_id for m in modules} == {"mpu6050-breakout", "adafruit-ads7128"}
    top = kernel.bbox(board.shape)[1][2]
    assert all(kernel.bbox(m.shape)[0][2] >= top for m in modules)
    assert kernel.interference_volume(modules[0].shape, modules[1].shape) == 0
    found = checks(design)
    assert found["breadboard_mount"].geometric.value == "PASS" and found["header_fit"].status.value == "UNKNOWN"
    alone = base.generate(request({"likenny-breadboard-170": 0}), LIBRARY, COMPACT)
    assert not [i for i in alone.instances if i.fixing == "plugged"]


def test_modules_that_do_not_fit_are_reported_and_fixed_separately():
    data = request()
    data["overrides"]["likenny-breadboard-170.length_y"] = 20
    design = base.generate(data, LIBRARY, COMPACT)
    info = design.facts["breadboard"]
    assert len(info["mounted"]) == 1 and len(info["not_mounted"]) == 1
    assert info["not_mounted"][0] in checks(design)["breadboard_mount"].message


def test_two_casters_both_touch_the_ground():
    design = base.generate(request({"misumi-bchljj8": 2}), LIBRARY, COMPACT)
    casters = design.instance("caster")
    assert len(casters) == 2
    xs = sorted(c.pose["centre"][0] for c in casters)
    assert xs[0] == -xs[1] != 0
    found = checks(design)
    assert found["ground_contact"].geometric.value == "PASS"
    assert found["interference"].geometric.value == "PASS"


def test_bought_wheels_need_no_printed_coupler():
    design = base.generate(request(), LIBRARY, COMPACT)
    assert not [n for n in design.printed if n.startswith("wheel_") and not n.startswith("wheel_cover")]
    assert len(design.instance("coupler")) == 2
    assert checks(design)["wheel_coupling"].geometric.value == "PASS"


def test_start_size_is_a_hard_limit_of_the_chosen_competition():
    long_layout = {"controller": "rear", "rotate_controller": True, "battery": "rear", "boards": "rear",
                   "caster": "rear"}
    free = request()
    del free["competition"]
    length = search.plan(free, LIBRARY, long_layout)["length"]
    assert length > 250
    screened = search.plan(request(), LIBRARY, long_layout)
    assert not screened["ok"] and "250" in screened["message"]
    built = base.generate(free, LIBRARY, long_layout)       # the rule changes the verdict, not the shapes
    assert checks(built)["competition_rules"].status.value == "UNKNOWN"
    # building it anyway does not make it pass: the independent check fails it
    judged = dataclasses.replace(built, request=request())
    assert checks(judged)["wro_start_size"].geometric.value == "FAIL"
    assert server._invalid(request(competition="wro-2027-robomission/senior"))


def test_wide_robot_fails_the_start_size_check():
    design = base.generate(request(track_mm=240), LIBRARY, COMPACT)
    assert checks(design)["wro_start_size"].geometric.value == "FAIL"


def test_failed_candidates_are_never_offered(tmp_path):
    # a width limit is not screened before the build, so every candidate reaches the checks and fails there
    state = runner.run_job(request(max_size_mm=[10, 1000, 1000]), tmp_path, max_candidates=6, workers=2,
                           time_limit=900)
    built = [r for r in state["results"] if r["status"] == "ok"]
    assert built and all(r["report"]["geometric_fail_count"] > 0 for r in built)
    assert state["best"] is None and not (tmp_path / "best").exists()
    assert "条件を満たす案がありません" in state["message"]


def test_small_printer_is_split_or_refused():
    data = request()
    data["overrides"].update({"bambu-a1-mini.build_x": 60, "bambu-a1-mini.build_y": 60})
    try:
        design = base.generate(data, LIBRARY, COMPACT)
    except DesignError:
        return
    assert checks(design)["build_volume"].geometric.value == "FAIL"


def test_gripper_size_follows_the_object():
    data = json.loads((ROOT / "examples" / "arm_gripper_sg90.json").read_text(encoding="utf-8"))
    del data["stroke_mm"]
    data["object"] = {"width_mm": 50, "depth_mm": 20, "height_mm": 30}
    assert arm.from_object(data)["stroke_mm"] == 27           # 50 + 4 clearance + 2 x 0.8 ribs - 2 closed gap
    assert arm.from_object({**data, "object": {"width_mm": 10, "depth_mm": 10}})["stroke_mm"] == 20
    assert not [c for c in arm.generate(data, LIBRARY)["report"].checks if c.geometric.value == "FAIL"]
    with pytest.raises(DesignError):
        arm.from_object({**data, "object": {"width_mm": -1}})


def test_export_carries_an_evaluation_set_with_nothing_marked_done(tmp_path):
    result, design = search.evaluate(request(), LIBRARY, COMPACT)
    files = search.export(design, result, tmp_path)
    assert "evaluation/results.csv" in files and (tmp_path / "evaluation" / "fit_coupon.stl").exists()
    with (tmp_path / "evaluation" / "results.csv").open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    assert [r["ID"] for r in rows] == [f"H{n:02d}" for n in range(1, 16)]
    assert all(r["判定"] == "UNKNOWN" and r["実施状態"] == "未実施" for r in rows)
    assert "base_plate" in (tmp_path / "evaluation" / "manifest.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("target, carried", [
    ({"width_mm": 20, "depth_mm": 20, "height_mm": 30}, "PASS"),
    ({"width_mm": 30, "depth_mm": 30, "height_mm": 40, "shape": "cylinder"}, "PASS"),
])
def test_jaws_are_shaped_to_the_object(target, carried):
    data = json.loads((ROOT / "examples" / "wro_with_gripper.json").read_text(encoding="utf-8"))
    del data["arm"]["stroke_mm"]
    data["arm"]["object"] = target
    layout = {"controller": "deck", "rotate_controller": False, "battery": "rear", "boards": "front",
              "caster": "front", "arm_mount": "raised"}
    design = base.generate(data, LIBRARY, layout)
    found = checks(design)
    assert not [i for i, c in found.items() if c.geometric.value == "FAIL"]
    assert found["arm_grasp"].geometric.value == "PASS" and found["arm_carry"].geometric.value == carried
    travel = found["arm_grasp"].measured["jaw_travel"]
    assert travel["arm_finger_lower"] == pytest.approx(travel["arm_finger_upper"], abs=0.1)


def test_unknown_object_shape_is_rejected():
    with pytest.raises(DesignError):
        arm.from_object({"mechanism": "gripper", "object": {"width_mm": 20, "shape": "sphere"}})


def test_posts_hold_wires_from_the_deck_or_a_tab_too(monkeypatch):
    booleans, original = [], kernel._boolean
    monkeypatch.setattr(kernel, "_boolean", lambda *args: booleans.append(1) or original(*args))
    # the motor length this post case was found with: with the 56.5 mm motor no wire here needs a post
    asked = request()
    asked.setdefault("overrides", {})["dc-gearmotor-25mm-500rpm.motor_length"] = 31
    design = base.generate(asked, LIBRARY, {**COMPACT, "battery": "rear"})
    found = checks(design)
    # speed regression guard that does not depend on the load of the PC: 342 when written,
    # about 1000 when every post position was tried with a boolean against the whole plate
    assert len(booleans) < 500
    assert design.clips and found["cable_fixation"].status.value == "UNKNOWN"      # no post was judged bad
    assert found["cable_fixation"].measured
    assert found["interference"].geometric.value == "PASS" and found["insertion_paths"].geometric.value == "PASS"


def test_lift_with_a_tray_stays_inside_the_start_size():
    data = json.loads((ROOT / "examples" / "wro_with_gripper.json").read_text(encoding="utf-8"))
    data["arm"] = {"mechanism": "lift", "servo": data["arm"]["servo"], "horn": data["arm"].get("horn"),
                   "lift_mm": 40, "load_n": 1, "object": {"width_mm": 20, "depth_mm": 20, "height_mm": 30}}
    layout = {"controller": "deck", "rotate_controller": False, "battery": "rear", "boards": "front",
              "caster": "front", "arm_mount": "raised"}
    design = base.generate(data, LIBRARY, layout)
    found = checks(design)
    assert "arm_tray" in design.printed and "arm_tray" in design.animation
    assert not [i for i, c in found.items() if c.geometric.value == "FAIL"]
    assert found["arm_hold"].geometric.value == "PASS"
