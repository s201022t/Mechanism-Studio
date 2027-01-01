"""The central-stack frame (checked on the solids), and the owner's ratings of candidates."""
import base64
import json
from pathlib import Path

import pytest

from mechstudio.cad import kernel
from mechstudio.design import base, search
from mechstudio.design.params import DesignError
from mechstudio.jobs import ratings
from mechstudio.library.store import load_library

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = load_library()
BOX = {"frame": "box", "boards": "front", "caster": "front", "battery": "behind"}
BEAM = {**BOX, "frame": "beam", "boards": "rear", "caster": "split"}


def asked(casters=2, **changes):
    data = json.loads((ROOT / "examples" / "wro_two_casters.json").read_text(encoding="utf-8"))
    for entry in data["components"]:
        if entry["id"] == "misumi-bchljj8":
            entry["count"] = casters
    data.update(changes)
    return data


@pytest.fixture(scope="module", params=[(BOX, 2), (BEAM, 4)], ids=["box-2", "beam-4"])
def built(request):                                     # pytest's own "request" here
    layout, casters = request.param
    return search.evaluate(asked(casters), LIBRARY, layout)


def test_stack_frame_passes_every_shape_check(built):
    result, design = built
    assert result["status"] == "ok", result.get("message")
    failed = [c["id"] for c in result["report"]["checks"] if c["geometric"] == "FAIL"]
    assert not failed
    assert not result["report"]["approved_for_manufacturing"]      # unknown values still block it
    length, height = result["metrics"]["size_mm"][1:]
    assert length <= 170 and height <= 70 and result["metrics"]["part_count"] <= 6
    assert design.facts["architecture"] == "stack"


def test_battery_lies_under_the_controller_behind_the_motors(built):
    design = built[1]
    at = {i.component_id: i for i in design.instances}
    battery, controller = at["lipo-3s-eletomo-2000"], at["cytron-motion-2350-pro"]
    (x0, y0, _), (x1, y1, z1) = kernel.bbox(battery.shape)
    assert (x0 + x1) / 2 == pytest.approx(0, abs=0.1)               # in the middle
    assert z1 < kernel.bbox(controller.shape)[0][2]                 # wholly under the controller
    assert y1 < min(kernel.bbox(i.shape)[0][1] for i in design.instances if i.role == "motor")


def test_a_thin_wall_stands_between_the_motors_and_the_plugs_clear_it(built):
    result, design = built
    wall = kernel.bbox(design.printed["motor_partition"])
    left, right = [kernel.bbox(i.shape) for i in design.instances if i.role == "motor"]
    assert left[1][0] < wall[0][0] and wall[1][0] < right[0][0]
    assert wall[1][0] - wall[0][0] <= 1.0
    # the way the plug has to leave is reported as something to check, never as passed
    found = {c["id"]: c["status"] for c in result["report"]["checks"]}
    assert found["motor_plug_envelope"] == "UNKNOWN"


def test_casters_on_both_sides_widen_the_support(built):
    result, design = built
    found = result["metrics"]["stability"]
    casters = [i.pose["centre"][1] for i in design.instances if i.role == "caster"]
    if min(casters) < 0 < max(casters):
        assert found["margin_mm"] > 15 and min(found["tip_limit_ms2"].values()) > 3
    assert found["mass_g"][0] < found["mass_g"][1] and found["measured_parts"] == 0
    checks = {c["id"]: c["status"] for c in result["report"]["checks"]}
    assert checks["support_balance"] == "UNKNOWN"                   # unweighed parts never pass it


def test_floor_is_turned_onto_its_flat_face_for_printing(built):
    design = built[1]
    assert design.facts["print_flipped"] == ["base_plate"]
    turned, turns = search.oriented({"base_plate": design.printed["base_plate"]}, ("base_plate",))
    assert turns["base_plate"]["print_turn"]["degrees"] == 180


@pytest.mark.parametrize("count", [1, 3, 5, 6])
def test_one_to_six_casters_are_placed_symmetrically_on_the_floor(count):
    layout = {**BOX, "caster": "split"} if count == 5 else BOX     # an odd one behind would block the pack
    design = base.generate(asked(count), LIBRARY, layout)
    at = [tuple(i.pose["centre"][:2]) for i in design.instances if i.role == "caster"]
    assert len(at) == count
    assert sorted((round(x, 3), round(y, 3)) for x, y in at) == sorted((round(-x, 3), round(y, 3)) for x, y in at)


@pytest.mark.parametrize("changes", [
    {"casters": 7},
    {"arm": json.loads((ROOT / "examples" / "wro_with_gripper.json").read_text(encoding="utf-8"))["arm"]},
], ids=["seven-casters", "arm"])
def test_unsupported_requests_are_refused_not_bent_to_fit(changes):
    with pytest.raises(DesignError):
        base.generate(asked(**changes), LIBRARY, BOX)


def test_auto_offers_both_ways_and_gives_an_arm_only_a_free_deck():
    assert {search.family(l) for l in base.layouts(asked())} == {"plate", "stack-box", "stack-beam"}
    with_arm = base.layouts(asked(arm={"mechanism": "gripper"}))
    assert {search.family(l) for l in with_arm} == {"plate", "stack-box"}
    assert all(l["controller"] == "rear" and l["battery"] != "top" for l in with_arm if l.get("frame"))
    assert {search.family(l) for l in base.layouts()} == {"plate"}
    with pytest.raises(DesignError):
        base.layouts(asked(architecture="tower"))


def test_a_battery_that_does_not_fit_between_long_motors_only_rules_out_that_place():
    with pytest.raises(DesignError, match="モータの間"):
        base.generate(asked(), LIBRARY, {**BOX, "battery": "rear"})
    assert base.generate(asked(), LIBRARY, BOX)
    short = asked(overrides={**asked()["overrides"], "dc-gearmotor-25mm-500rpm.motor_length": 31})
    assert base.generate(short, LIBRARY, {**BOX, "battery": "front", "caster": "front"})


def result(length, fails=0, layout=None):
    return {"layout": layout or {}, "cost_mm3": 0, "signature": "",
            "report": {"geometric_fail_count": fails},
            "metrics": {"size_mm": [197, length, 70], "part_count": 5, "printed_volume_cm3": 80,
                        "cable_length_mm": 900, "unsupported_mm": 100}}


def test_ratings_reorder_but_never_excuse_a_failure():
    liked = {"plate": 5.0}
    plate, stack = result(144), result(140, layout=BOX)
    assert search.score(stack) < search.score(plate)                                # by size alone
    assert search.score(plate, preferences=liked) < search.score(stack, preferences=liked)
    assert search.score(result(120, fails=1), preferences=liked) > search.score(stack, preferences=liked)
    assert search.liking(BOX, liked) == 0                                           # unrated is not zero
    assert search.score(result(200), preferences=liked) > search.score(stack, preferences=liked)


def test_a_rating_speaks_for_the_same_placement_in_another_frame():
    liked = {"stack-box": 5.0, "seat=top": 5.0, "pack=behind": 5.0}
    beam = {**BOX, "frame": "beam"}
    assert search.liking(beam, liked) == pytest.approx(search.PREFERENCE_MM)     # half of a family's weight
    assert search.liking(BOX, liked) > search.liking(beam, liked) > search.liking({**beam, "battery": "ahead",
                                                                                    "controller": "rear"}, liked) == 0
    assert search.liking({"controller": "deck", "battery": "deck"}, liked) == 0  # plates have no such positions


def test_ratings_are_stored_with_the_candidate_and_unrated_items_left_out(tmp_path):
    job = {"request": {"name": "t"}, "results": [{"key": "a" * 16, "status": "ok", "layout": BOX, "metrics": {}}]}
    picture = "data:image/png;base64," + base64.b64encode(ratings.PNG + b"x").decode()
    saved = ratings.save(tmp_path, job, "a" * 16, {"placement": 4, "frame": 2}, "", picture, "v1")
    ratings.save(tmp_path, job, "a" * 16, {}, "コメントだけ")
    assert (tmp_path / saved["image"]).read_bytes().startswith(ratings.PNG)
    assert ratings.preferences(tmp_path) == {"stack-box": 3.0, "seat=top": 3.0, "pack=behind": 3.0}
    assert [r["version"] for r in ratings.load(tmp_path)] == ["v1", ""]
    for bad in ({"placement": 0}, {"placement": 6}, {"speed": 3}, {"placement": True}):
        with pytest.raises(ValueError):
            ratings.save(tmp_path, job, "a" * 16, bad, "")
    with pytest.raises(ValueError):
        ratings.save(tmp_path, job, "b" * 16, {"placement": 3}, "")
    with pytest.raises(ValueError):
        ratings.save(tmp_path, job, "a" * 16, {}, "  ")


def test_a_design_that_may_tip_ranks_behind_a_longer_steady_one():
    def candidate(length, margin):
        return {"report": {"geometric_fail_count": 0}, "layout": {},
                "metrics": {"size_mm": [197, length, 70], "part_count": 5, "unsupported_mm": 0,
                            "printed_volume_cm3": 75, "cable_length_mm": 800, "stability": {"margin_mm": margin}}}
    assert search.score(candidate(147, 32)) < search.score(candidate(129, -5))
    assert search.score(candidate(129, 12)) < search.score(candidate(147, 32))
    # and a longer layout is still built when the shorter best one may tip
    bound = {"length": 147.0, "extra_parts": 0}
    assert not search.cannot_beat(bound, candidate(129, -5), 5)
    assert search.cannot_beat(bound, candidate(129, 12), 5)
