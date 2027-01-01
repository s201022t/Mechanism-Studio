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
BOX = {"frame": "box", "boards": "front", "caster": "front", "battery": "front"}
BEAM = {**BOX, "frame": "beam"}


def asked(**changes):
    data = json.loads((ROOT / "examples" / "wro_two_casters.json").read_text(encoding="utf-8"))
    data.update(changes)
    return data


@pytest.fixture(scope="module", params=[BOX, BEAM], ids=["box", "beam"])
def built(request):                                     # pytest's own "request" here
    return search.evaluate(asked(), LIBRARY, request.param)


def test_stack_frame_passes_every_shape_check(built):
    result, design = built
    assert result["status"] == "ok", result.get("message")
    failed = [c["id"] for c in result["report"]["checks"] if c["geometric"] == "FAIL"]
    assert not failed
    assert not result["report"]["approved_for_manufacturing"]      # unknown values still block it
    length, height = result["metrics"]["size_mm"][1:]
    assert length <= 140 and height <= 70 and result["metrics"]["part_count"] <= 5
    assert design.facts["architecture"] == "stack"


def test_battery_lies_under_the_controller_between_the_motors(built):
    design = built[1]
    at = {i.component_id: i for i in design.instances}
    battery, controller = at["lipo-3s-eletomo-2000"], at["cytron-motion-2350-pro"]
    (x0, _, _), (x1, _, z1) = kernel.bbox(battery.shape)
    assert (x0 + x1) / 2 == pytest.approx(0, abs=0.1)               # in the middle
    assert z1 < kernel.bbox(controller.shape)[0][2]                 # wholly under the controller
    assert all(kernel.bbox(i.shape)[1][0] < x0 or kernel.bbox(i.shape)[0][0] > x1      # a motor on each side
               for i in design.instances if i.role == "motor")


def test_floor_is_turned_onto_its_flat_face_for_printing(built):
    design = built[1]
    assert design.facts["print_flipped"] == ["base_plate"]
    turned, turns = search.oriented({"base_plate": design.printed["base_plate"]}, ("base_plate",))
    assert turns["base_plate"]["print_turn"]["degrees"] == 180


@pytest.mark.parametrize("changes", [
    {"components": [{**e, "count": 1} if e["id"] == "misumi-bchljj8" else e for e in asked()["components"]]},
    {"arm": json.loads((ROOT / "examples" / "wro_with_gripper.json").read_text(encoding="utf-8"))["arm"]},
], ids=["one-caster", "arm"])
def test_unsupported_requests_are_refused_not_bent_to_fit(changes):
    with pytest.raises(DesignError):
        base.generate(asked(**changes), LIBRARY, BOX)


def test_auto_offers_both_ways_and_leaves_arms_to_the_plate():
    assert {search.family(l) for l in base.layouts(asked())} == {"plate", "stack-box", "stack-beam"}
    assert {search.family(l) for l in base.layouts(asked(arm={"mechanism": "gripper"}))} == {"plate"}
    assert {search.family(l) for l in base.layouts()} == {"plate"}
    with pytest.raises(DesignError):
        base.layouts(asked(architecture="tower"))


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


def test_ratings_are_stored_with_the_candidate_and_unrated_items_left_out(tmp_path):
    job = {"request": {"name": "t"}, "results": [{"key": "a" * 16, "status": "ok", "layout": BOX, "metrics": {}}]}
    picture = "data:image/png;base64," + base64.b64encode(ratings.PNG + b"x").decode()
    saved = ratings.save(tmp_path, job, "a" * 16, {"placement": 4, "frame": 2}, "", picture, "v1")
    ratings.save(tmp_path, job, "a" * 16, {}, "コメントだけ")
    assert (tmp_path / saved["image"]).read_bytes().startswith(ratings.PNG)
    assert ratings.preferences(tmp_path) == {"stack-box": 3.0}
    assert [r["version"] for r in ratings.load(tmp_path)] == ["v1", ""]
    for bad in ({"placement": 0}, {"placement": 6}, {"speed": 3}, {"placement": True}):
        with pytest.raises(ValueError):
            ratings.save(tmp_path, job, "a" * 16, bad, "")
    with pytest.raises(ValueError):
        ratings.save(tmp_path, job, "b" * 16, {"placement": 3}, "")
    with pytest.raises(ValueError):
        ratings.save(tmp_path, job, "a" * 16, {}, "  ")
