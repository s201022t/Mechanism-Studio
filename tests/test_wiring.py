"""Wire routing and its independent check, on the WRO base example."""
import copy
import json
from pathlib import Path

import pytest

from mechstudio.cad import kernel
from mechstudio.core.verification import Report
from mechstudio.design import base, ports
from mechstudio.library.store import LibraryError, load_library, parse_component
from mechstudio.verify import assembly, wiring

ROOT = Path(__file__).parents[1]
LIBRARY = load_library()


@pytest.fixture(scope="module")
def design():
    request = json.loads((ROOT / "examples" / "wro_two_wheel.json").read_text(encoding="utf-8"))
    return base.generate(request, LIBRARY, base.layouts()[0])


def run(design):
    report = Report()
    everything, _ = assembly.bodies_of(design)
    wiring.check_routes(design, report, everything)
    return {c.id: c for c in report.checks}


def with_wire(design, **change):
    broken = copy.copy(design)
    broken.wires = [dict(design.wires[0], **change)] + design.wires[1:]
    return broken


def test_every_connection_is_routed_but_not_approved(design):
    expected = ports.connections(design)
    assert len(design.wires) == len(expected) == 9     # 2 motors, 1 battery, 4 sensors, 2 boards
    checks = run(design)
    assert checks["cable_route"].geometric == "PASS", checks["cable_route"].message
    assert checks["cable_clearance"].geometric == "PASS", checks["cable_clearance"].message
    # connector positions are assumptions and no cable has a measured bend radius
    assert checks["cable_route"].status == "UNKNOWN"
    assert checks["cable_bend"].status == "UNKNOWN"
    assert "cable_fixation" in checks


def test_wire_through_a_solid_is_detected(design):
    first = design.wires[0]
    a, b = first["points"][0], first["points"][-1]
    through_plate = [a, (0.0, a[1], design.facts["plate_bottom"] + 2), b]
    check = run(with_wire(design, points=through_plate))["cable_clearance"]
    assert check.geometric == "FAIL" and first["name"] in check.message


def test_wire_that_stops_short_is_detected(design):
    check = run(with_wire(design, points=design.wires[0]["points"][:-4]))["cable_route"]
    assert check.geometric == "FAIL"


def test_missing_route_is_detected(design):
    check = run(with_wire(design, points=[], problem="no_path"))["cable_route"]
    assert check.geometric == "FAIL" and "no_path" in check.message


def test_a_measured_bend_radius_is_enforced(design):
    broken = copy.copy(design)
    broken.wires = [dict(w, bend_radius=60.0) for w in design.wires]
    assert run(broken)["cable_bend"].geometric == "FAIL"


def test_bend_radius_measurement():
    arc = [(10 * __import__("math").cos(t / 20), 10 * __import__("math").sin(t / 20), 0.0) for t in range(32)]
    assert wiring.bend_radius(arc) == pytest.approx(10, rel=0.03)
    assert wiring.bend_radius([(0, 0, 0), (10, 0, 0), (20, 0, 0)]) == float("inf")


def test_controller_keeps_room_in_front_of_its_terminals(design):
    controller = design.instance("controller")[0]
    wires = [w for w in design.wires if w["to"] == controller.key and w.get("to_port", "").startswith("motor")]
    assert len(wires) == 2
    lo, hi = kernel.bbox(controller.shape)
    for wire in wires:
        end = wire["points"][-1]
        assert not all(lo[i] < end[i] < hi[i] for i in range(3))


def test_port_data_is_validated():
    bad = {"id": "x", "name": "x", "category": "sensor", "params": {},
           "ports": [{"name": "p", "face": "up", "at": [0, 0, 0], "depth": 1, "diameter": 1, "confidence": "assumed"}]}
    with pytest.raises(LibraryError):
        parse_component(bad)
