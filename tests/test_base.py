"""Acceptance IDs refer to docs/ACCEPTANCE_TESTS.md. Uses the real part records;
unknown dimensions are the planning values stated in examples/wro_two_wheel.json."""
import copy
import json
from pathlib import Path

import pytest

from mechstudio.cad import features, kernel
from mechstudio.core.verification import Status
from mechstudio.design import base, search
from mechstudio.design.params import DesignError
from mechstudio.library.store import load_library
from mechstudio.verify.base import verify

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = load_library()
LAYOUT = {"controller": "rear", "rotate_controller": False, "battery": "front",
          "boards": "front", "caster": "rear"}


def request(**changes):
    data = json.loads((ROOT / "examples/wro_two_wheel.json").read_text(encoding="utf-8"))
    data.update(changes)
    return data


def checks(report):
    return {c.id: c for c in report.checks}


@pytest.fixture(scope="module")
def design():
    return base.generate(request(), LIBRARY, LAYOUT)


@pytest.fixture(scope="module")
def report(design):
    return verify(design)


def test_t01_candidate_has_no_geometric_failure_but_is_not_approved(report):
    assert [c.id for c in report.geometric_failures] == []
    assert not report.approved_for_manufacturing
    assert report.count(Status.UNKNOWN) > 0
    for check in report.checks:
        if check.status is Status.PASS:
            assert check.unverified_inputs == []


def test_printed_parts_are_mirror_symmetric():
    strict = verify(base.generate(request(symmetry="strict"), LIBRARY, LAYOUT))
    assert checks(strict)["symmetry"].measured > 0.9999
    assert checks(strict)["symmetry"].geometric is Status.PASS


def test_controller_holes_match_datasheet(design):
    holes = features.holes(design.printed["base_rear"]) + features.holes(design.printed["base_front"])
    pilots = [h for h in holes if h.diameter == 2.6 and abs(abs(h.point[0]) - 36) < 0.01]
    assert sorted({h.point[0] for h in pilots}) == [-36, 36]
    ys = sorted({h.point[1] for h in pilots})
    assert ys[-1] - ys[0] >= 48 - 0.01
    assert any(abs((b - a) - 48) < 0.01 for a in ys for b in ys)


def test_purchased_parts_are_not_printed(design):
    structures = ("base_", "wheel_left", "wheel_right", "wheel_cover_", "controller_deck", "clip_", "spacer_", "shim_",
                  "caster_spacer")
    assert all(name.startswith(structures) for name in design.printed), sorted(design.printed)


def test_t13_split_halves_fit_the_printer(design):
    assert design.facts["split"]["axis"] == "y"
    for name, shape in design.printed.items():
        assert all(v <= 180 for v in kernel.size(shape)), name
    a, b = design.printed["base_rear"], design.printed["base_front"]
    assert kernel.interference_volume(a, b) == pytest.approx(0, abs=1e-6)


def test_t02_motor_hole_spacing_follows_part_data():
    changed = request()
    changed["overrides"]["dc-gearmotor-25mm-500rpm.mount_hole_spacing"] = 19
    result = verify(base.generate(changed, LIBRARY, LAYOUT))
    check = checks(result)["motor_mount_holes"]
    assert check.geometric is Status.PASS
    assert set(check.measured.values()) == {19.0}


def test_t03_track_moves_tyres_mounts_and_holes():
    d = base.generate(request(track_mm=184), LIBRARY, LAYOUT)
    c = checks(verify(d))
    assert c["track"].measured == 184
    assert d.facts["wall_outer"] == pytest.approx(77)     # tyre face - rim lip - clearance - 0.5
    assert c["motor_mount_holes"].geometric is Status.PASS


def test_t07_opening_smaller_than_connector_fails(design):
    bad = base.generate(request(cable_slot_mm=[10, 5]), LIBRARY, LAYOUT)
    assert checks(verify(bad))["cable_pass_motor_leads"].status is Status.FAIL


def test_t17_size_limit_is_a_hard_constraint():
    limited = base.generate(request(max_size_mm=[180, 180, 100]), LIBRARY, LAYOUT)
    assert checks(verify(limited))["max_size"].status is Status.FAIL


def test_t18_missing_instance_fails(design):
    broken = copy.copy(design)
    broken.instances = [i for i in design.instances if i.key != "motor:left"]
    assert checks(verify(broken))["component_count"].status is Status.FAIL


def test_verifier_detects_a_filled_motor_hole(design):
    broken = copy.copy(design)
    face_x, z = design.facts["face_x"], design.facts["axis_z"] + 8.5
    plug = kernel.cylinder((face_x, 0, z), (1, 0, 0), 3.2, 5)
    name = next(n for n in design.printed
                if kernel.min_distance(design.printed[n], plug) < 1e-3 and n.startswith("base"))
    broken.printed = dict(design.printed, **{name: kernel.fuse([design.printed[name], plug])})
    assert checks(verify(broken))["motor_mount_holes"].status is Status.FAIL


def test_verifier_detects_an_obstruction(design):
    broken = copy.copy(design)
    bx, by, bz = design.instance("battery")[0].pose["centre"]
    block = kernel.box(bx - 5, by - 5, bz - 2, bx + 5, by + 5, bz + 6)
    broken.printed = dict(design.printed, extra=block)
    assert checks(verify(broken))["interference"].geometric is Status.FAIL


def test_t21_regeneration_is_identical(design):
    again = base.generate(request(), LIBRARY, LAYOUT)
    assert search.geometry_signature(again) == search.geometry_signature(design)
    assert {n: round(kernel.volume(s), 6) for n, s in again.printed.items()} == \
           {n: round(kernel.volume(s), 6) for n, s in design.printed.items()}


def test_t23_impossible_track_is_explained():
    with pytest.raises(DesignError) as error:
        base.generate(request(track_mm=120), LIBRARY, LAYOUT)
    assert error.value.kind == "no_solution" and "track_mm" in str(error.value)


def test_unknown_dimension_is_requested_not_guessed():
    missing = request()
    del missing["overrides"]["cytron-motion-2350-pro.board_thickness"]
    with pytest.raises(DesignError) as error:
        base.generate(missing, LIBRARY, LAYOUT)
    assert error.value.kind == "missing_input"
    assert "cytron-motion-2350-pro.board_thickness" in error.value.missing


def test_exports_reload_with_same_volume(design, tmp_path):
    search.export(design, {"layout": LAYOUT}, tmp_path)
    for name, shape in design.printed.items():
        loaded = kernel.read_step(tmp_path / f"{name}.step")
        assert kernel.volume(loaded) == pytest.approx(kernel.volume(shape), rel=1e-6)
        assert (tmp_path / f"{name}.stl").stat().st_size > 1000
    assert not list(tmp_path.glob("motor*"))
    assert "dc-gearmotor-25mm-500rpm,2" in (tmp_path / "bom.csv").read_text(encoding="utf-8-sig")


def test_reexport_leaves_no_part_of_an_earlier_candidate(design, tmp_path):
    search.export(design, {"layout": LAYOUT}, tmp_path)
    (tmp_path / "keep.step").write_text("owner file")
    other = copy.copy(design)
    other.printed = {"only_part": kernel.box(0, 0, 0, 5, 5, 5)}
    search.export(other, {"layout": LAYOUT}, tmp_path)
    assert sorted(p.name for p in tmp_path.glob("*.step")) == ["keep.step", "only_part.step"]


def test_strict_symmetry_pairs_identical_boards_side_by_side():
    data = request(symmetry="strict", breadboard_mount=False)      # independent boards
    for entry in data["components"]:
        if entry["id"] == "adafruit-ads7128":
            entry["count"] = 2
    built = base.generate(data, LIBRARY, {**LAYOUT, "controller": "deck", "battery": "rear", "boards": "rear"})
    boards = [i.pose["centre"] for i in built.instances if i.component_id == "adafruit-ads7128"]
    assert boards[0][0] == -boards[1][0] != 0 and boards[0][1] == boards[1][1]
    assert checks(verify(built))["symmetry"].measured > 0.9999


@pytest.mark.parametrize("layout", [
    {"controller": "deck", "rotate_controller": False, "battery": "front", "boards": "rear", "caster": "front"},
    {"controller": "deck", "rotate_controller": False, "battery": "rear", "boards": "front", "caster": "rear"},
])
def test_wire_posts_never_cut_into_their_own_wire(layout):
    found = checks(verify(base.generate(request(), LIBRARY, layout)))
    assert "<- base" not in found["cable_clearance"].message
