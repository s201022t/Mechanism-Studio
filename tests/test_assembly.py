"""Retention, screw and assembly checks: each must pass a good case and fail a broken one."""
from types import SimpleNamespace

import pytest

from mechstudio.cad import kernel
from mechstudio.core.verification import Report
from mechstudio.design import fixtures
from mechstudio.design.base import Instance
from mechstudio.design.params import DEFAULT_RULES
from mechstudio.verify import assembly

RULES = dict(DEFAULT_RULES)
PLATE = (10.0, 14.0)


def build(fixing, part, kind="captured", drop=()):
    """A plate with one retention structure and one part, as a minimal design."""
    plate = kernel.box(-40, -40, PLATE[0], 40, 40, PLATE[1])
    plate = kernel.cut(kernel.fuse([plate] + fixing.add), fixing.cut)
    printed = {"plate": plate}
    info = {"plate": {"stage": 0, "removal": ()}}
    for name, shape in fixing.parts.items():
        if name in drop:
            continue
        printed[name] = shape
        info[name] = {"stage": 2.5, "removal": ((0, 0, 60),)}
    fasteners = [f for f in fixing.fasteners if f.name.split(":")[0] not in drop]
    instance = Instance("part", "x", "module", part, {}, "#888888", fixing=kind)
    return SimpleNamespace(printed=printed, part_info=info, instances=[instance], fasteners=fasteners,
                           purchased=dict(fixing.purchased), params=SimpleNamespace(rules=RULES), facts={})


def run(design, check):
    report = Report()
    everything, _ = assembly.bodies_of(design)
    if check is assembly.check_fasteners:
        check(design, report)
    else:
        check(design, report, everything)
    return {c.id: c for c in report.checks}


def module():
    return kernel.box(-10, -8, PLATE[1], 10, 8, PLATE[1] + 5)


def clamped(**kwargs):
    return build(fixtures.clamp("m", 0, 0, 20, 16, 5, PLATE, 1, RULES, 2.5, 0), module(), **kwargs)


def test_clamp_retains_part_and_passes_screw_checks():
    design = clamped()
    assert run(design, assembly.check_retention)["retention"].geometric == "PASS"
    screws = run(design, assembly.check_fasteners)
    assert screws["screw_engagement"].geometric == "PASS", screws["screw_engagement"].message
    assert screws["screw_seats"].geometric == "PASS", screws["screw_seats"].message
    assert run(design, assembly.check_tool_access)["tool_access"].geometric == "PASS"
    assert run(design, assembly.check_insertion)["insertion_paths"].geometric == "PASS"


def test_missing_clip_is_detected():
    check = run(clamped(drop=("clip_m_2",)), assembly.check_retention)["retention"]
    assert check.geometric == "FAIL" and "+z(片側)" in check.message


def test_missing_pilot_hole_is_detected():
    fixing = fixtures.clamp("m", 0, 0, 20, 16, 5, PLATE, 1, RULES, 2.5, 0)
    fixing.cut = []
    check = run(build(fixing, module()), assembly.check_fasteners)["screw_engagement"]
    assert check.geometric == "FAIL"


def test_obstructed_screwdriver_is_detected():
    design = clamped()
    design.printed["roof"] = kernel.box(-40, -40, 30, 40, 40, 32)
    design.part_info["roof"] = {"stage": 1, "removal": ((0, 0, 60),)}
    assert run(design, assembly.check_tool_access)["tool_access"].geometric == "FAIL"


def test_part_that_cannot_be_inserted_is_detected():
    design = clamped()
    design.printed["roof"] = kernel.box(-6, -6, 24, 6, 6, 26)
    design.part_info["roof"] = {"stage": 0, "removal": ()}
    check = run(design, assembly.check_insertion)["insertion_paths"]
    assert check.geometric == "FAIL" and "roof" in check.message


def test_strap_holds_battery_down():
    battery = kernel.box(-30, -10, PLATE[1], 30, 10, PLATE[1] + 16)
    fixing = fixtures.strap("b", 0, 0, 60, 20, 16, PLATE, RULES)
    assert run(build(fixing, battery), assembly.check_retention)["retention"].geometric == "PASS"
    fixing.purchased = {}
    check = run(build(fixing, battery), assembly.check_retention)["retention"]
    assert check.geometric == "FAIL" and "+z" in check.message


@pytest.mark.parametrize("kind, result", [("adhesive", "PASS"), ("captured", "FAIL")])
def test_fences_alone_only_count_for_adhesive_parts(kind, result):
    fixing = fixtures.fences_only(0, 0, 20, 16, 5, PLATE)
    checks = run(build(fixing, module(), kind=kind), assembly.check_retention)
    assert checks["retention"].geometric == result
    if kind == "adhesive":
        assert checks["retention_adhesive"].geometric == "UNKNOWN"


def _example():
    import json
    from pathlib import Path
    from mechstudio.design import base
    from mechstudio.library.store import load_library

    request = json.loads((Path(__file__).parents[1] / "examples" / "wro_two_wheel.json").read_text(encoding="utf-8"))
    return base, load_library(), request


@pytest.fixture(scope="module")
def generated():
    base, library, request = _example()
    return base.generate(request, library, base.layouts()[0])


def test_generated_base_passes_every_assembly_check(generated):
    from mechstudio.verify import base as verify_base

    checks = {c.id: c for c in verify_base.verify(generated).checks}
    for name in ("retention", "wheel_coupling", "screw_engagement", "screw_seats", "tool_access",
                 "insertion_paths", "interference", "hole_wall", "tire_clearance", "ground_clearance"):
        assert checks[name].geometric == "PASS", f"{name}: {checks[name].message}"
    # friction-only holds must stay visible as unknown, never silently pass
    assert checks["retention_friction"].status == "UNKNOWN"


def test_smooth_shaft_bore_is_reported_as_free_spinning(generated):
    wheel = assembly._hub(generated, "wheel_right")          # bought coupler or printed wheel
    axis_z = generated.facts["axis_z"]
    lo, hi = kernel.bbox(wheel)
    bore = kernel.cylinder((lo[0] - 1, 0, axis_z), (1, 0, 0), 2.6, 12)
    broken = SimpleNamespace(**{**generated.__dict__, "printed": {**generated.printed,
                                                               "wheel_right": kernel.cut(wheel, [bore])}})
    broken.instance = generated.instance
    report = Report()
    assembly.check_wheel_keying(broken, report, [])
    assert report.checks[0].geometric == "FAIL" and "right" in report.checks[0].message


def test_m3_extension_holes_and_sensor_height():
    base, library, request = _example()
    request.update(extension_standard="m3", sensor_ground_height_mm=7.0)
    design = base.generate(request, library, base.layouts()[0])
    assert design.facts["extension_standard"] == "m3" and design.facts["grid_holes"] > 0
    for sensor in design.instance("line_sensor"):
        assert kernel.bbox(sensor.shape)[0][2] == pytest.approx(7.0, abs=0.01)


@pytest.mark.parametrize("change", [{"sensor_ground_height_mm": 1.0}, {"extension_standard": "imperial"},
                                    {"overrides": {"tamiya-53468.inner_diameter": 75}}])
def test_impossible_requests_are_rejected(change):
    base, library, request = _example()
    for key, value in change.items():
        request[key] = {**request[key], **value} if isinstance(value, dict) else value
    with pytest.raises(base.DesignError):
        base.generate(request, library, base.layouts()[0])


def test_unknown_rim_diameter_is_requested_not_guessed():
    base, library, request = _example()
    for part in request["components"]:          # a bare tyre whose bead diameter nobody has measured
        if part["id"] == "tamiya-53468":
            part["id"] = "tamiya-54994"
    request["overrides"]["tamiya-54994.outer_diameter"] = 62
    with pytest.raises(base.DesignError) as error:
        base.generate(request, library, base.layouts()[0])
    assert any("inner_diameter" in str(item) for item in [*error.value.missing, error.value])


def test_screws_from_below_stay_clear_of_board_screws():
    """Regression: sensor clip screws met the controller screws in this layout."""
    from mechstudio.verify import base as verify_base

    base, library, request = _example()
    layout = {"controller": "front", "rotate_controller": False, "battery": "rear", "boards": "rear", "caster": "rear"}
    checks = {c.id: c for c in verify_base.verify(base.generate(request, library, layout)).checks}
    assert checks["interference"].geometric == "PASS", checks["interference"].message
    assert checks["hole_wall"].geometric == "PASS", checks["hole_wall"].message
