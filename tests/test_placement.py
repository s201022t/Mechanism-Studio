"""Free placement of board and pack, the motor plug tied to the mounting holes, stability with a load."""
import heapq
import json
import math
from pathlib import Path

import pytest

from mechstudio.cad import kernel
from mechstudio.design import base, ports, search, stability, stack, wiring
from mechstudio.design.params import DesignError
from mechstudio.core.verification import Report, Status
from mechstudio.verify.base import _check_controller_level
from test_stack import BOX, LIBRARY, asked

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("plug,axis", [("up", 1), ("down", 1), ("front", 2), ("rear", 2)])
def test_mounting_holes_follow_the_plug(plug, axis):
    first, second = base.motor_holes(plug, 17.0)
    across = 0 if axis == 1 else 1                  # (dy, dz): side by side for up/down
    assert abs(first[across] - second[across]) == pytest.approx(17.0)
    assert first[1 - across] == second[1 - across] == 0


def test_the_plug_is_at_the_back_of_the_can_and_adds_nothing_to_the_motor():
    design = base.generate(asked(), LIBRARY, BOX)
    motor = design.instance("motor")[0]
    port = ports.place(design, motor, "leads")
    assert port.direction == motor.pose["plug"]
    low, high = kernel.bbox(motor.shape)
    centre, size = port.connector
    assert low[0] - 0.01 <= centre[0] - size[0] / 2 and centre[0] + size[0] / 2 <= high[0] + 0.01


def test_no_layout_stands_or_tilts_the_controller():
    assert all(l.get("controller", "top") == "top" for l in stack.layouts())
    for seat in ("rear", "front", "left"):                  # also when asked for by hand or by an old job
        with pytest.raises(DesignError):
            base.generate(asked(), LIBRARY, {**BOX, "controller": seat})


@pytest.mark.parametrize("axis,degrees", [((1, 0, 0), 90), ((1, 0, 0), 180), ((0, 1, 0), 8)],
                         ids=["standing", "upside-down-frame", "tilted"])
def test_the_checker_itself_refuses_a_board_that_is_not_level(axis, degrees):
    design = base.generate(asked(), LIBRARY, BOX)
    board, = design.instance("controller")
    centre = board.pose["centre"]
    if degrees == 180:                                      # the outline stays flat; the component side does not
        board.pose["frame"] = [centre, [1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]]
    else:
        board.shape = kernel.rotate(board.shape, tuple(centre), axis, degrees)
    report = Report()
    _check_controller_level(design, report)
    assert report.checks[0].status == Status.FAIL


def test_a_pack_on_its_long_edge_fits_between_the_motors_under_a_level_board():
    result, design = search.evaluate(asked(), LIBRARY, {**BOX, "battery": "edge", "caster": "front"})
    assert result["status"] == "ok", result.get("message")
    assert not [c["id"] for c in result["report"]["checks"] if c["geometric"] == "FAIL"]
    pack, = design.instance("battery")
    (x0, _, z0), (x1, _, z1) = kernel.bbox(pack.shape)
    assert (x1 - x0, z1 - z0) == pytest.approx((16.0, 20.0))        # stood on its 16 mm edge
    left, right = sorted(kernel.bbox(m.shape) for m in design.instance("motor"))
    assert left[1][0] < x0 and x1 < right[0][0]
    assert z1 < kernel.bbox(design.instance("controller")[0].shape)[0][2]


def test_the_pack_on_edge_is_refused_when_the_motors_leave_no_room():
    with pytest.raises(DesignError, match="track_mm|トレッド"):
        base.generate(asked(track_mm=168), LIBRARY, {**BOX, "battery": "edge"})


def test_a_pack_ahead_of_the_motors_balances_two_casters():
    design = base.generate(asked(), LIBRARY, {**BOX, "battery": "ahead", "caster": "split"})
    pack, = design.instance("battery")
    motors = design.instance("motor")
    assert kernel.bbox(pack.shape)[0][1] > max(kernel.bbox(m.shape)[1][1] for m in motors)
    found = stability.evaluate(design)
    assert found["margin_mm"] > 10 and min(found["tip_limit_ms2"].values()) > 3


class _Plain:
    """Only what the stability evaluation reads."""

    def __init__(self, request, facts):
        self.request, self.facts, self.instances = request, facts, []


@pytest.mark.parametrize("symmetry", ["preferred", "strict"])
def test_the_base_with_a_pack_ahead_prints_flat_and_its_casters_can_be_set(symmetry):
    result, design = search.evaluate(asked(symmetry=symmetry), LIBRARY, {**BOX, "battery": "ahead", "caster": "split"})
    checks = {c["id"]: c for c in result["report"]["checks"]}
    assert not [c for c in checks.values() if c["geometric"] == "FAIL"]
    assert checks["print_support"]["geometric"] == "PASS"
    low, high = result["metrics"]["stability"]["drive_load"]
    set_low, set_high = result["metrics"]["stability"]["drive_load_adjusted"]
    assert low <= set_low <= set_high <= high and set_low > 0.5       # the washer taken out keeps the wheels loaded
    assert sum("_washer_" in name for name in design.purchased) == 4


def test_the_base_with_a_pack_behind_has_no_ceiling_to_bridge():
    request = asked()
    request["components"] = [c for c in request["components"] if c["id"] != "maker-reflect-130181"]
    result, design = search.evaluate(request, LIBRARY, {**BOX, "battery": "behind", "boards": "rear", "caster": "rear"})
    checks = {c["id"]: c for c in result["report"]["checks"]}
    assert not [c for c in checks.values() if c["geometric"] == "FAIL"]
    assert checks["print_support"]["geometric"] == "PASS"             # ledges under the pack, no floor across it


def test_a_carried_object_moved_outwards_costs_margin():
    part = lambda name, at: {"name": name, "role": "x", "low": 100.0, "high": 100.0, "basis": "bounds", "at": at}
    parts = [part("body", (0.0, 0.0, 30.0)), part("arm", (0.0, 20.0, 60.0))]
    design = _Plain({"arm": {"load_n": 1.0, "object": {"height_mm": 20}}},
                    {"arm": {"pick": {"carried": ["arm"], "screws": [], "servo": "none",
                                      "object_at": (0.0, 30.0, 0.0), "raised": [(0, 0, 0), (0, 25.0, 40.0)]}}})
    poses = stability.arm_poses(design, parts)
    assert len(poses) == 2 and poses[0][-1]["low"] == pytest.approx(1000 / stability.G)
    square = [(-50.0, -50.0), (50.0, -50.0), (50.0, 50.0), (-50.0, 50.0)]
    empty = stability.state(parts, square)
    loaded = [stability.state(p, square) for p in poses]
    assert min(s["margin"] for s in loaded) < empty["margin"]
    assert loaded[1]["limits"]["sudden_stop"] < empty["limits"]["sudden_stop"]
    assert not stability.arm_poses(_Plain({"arm": {}}, design.facts), parts)      # no mass, no claim


@pytest.mark.parametrize("seed", range(4))
def test_route_search_finds_what_a_plain_tuple_search_finds(seed):
    import random
    rnd = random.Random(seed)
    grid = wiring.Grid((0, 0, 0), (40, 40, 25))
    nx, ny, nz = grid.n
    blocked = {(rnd.randrange(nx), rnd.randrange(ny), rnd.randrange(nz)) for _ in range(nx * ny * nz // 3)}
    start, goal, floor = (0, 0, 2), (nx - 1, ny - 1, nz - 2), 1

    def plain():
        queue, best, parent = [(math.dist(start, goal), 0.0, start, None)], {start: 0.0}, {start: None}
        while queue:
            _, cost, cell, heading = heapq.heappop(queue)
            if cell == goal:
                path = []
                while cell is not None:
                    path.append(cell)
                    cell = parent[cell]
                return path[::-1]
            if cost > best[cell]:
                continue
            for move in wiring.MOVES:
                nxt = tuple(cell[i] + move[i] for i in range(3))
                if nxt != goal and (nxt in blocked or nxt[2] < floor
                                    or not all(0 <= nxt[i] < grid.n[i] for i in range(3))):
                    continue
                total = cost + math.sqrt(sum(map(abs, move)))
                total += 0.0 if heading is None or move == heading else wiring.TURN_COST
                if total < best.get(nxt, 1e18):
                    best[nxt], parent[nxt] = total, cell
                    heapq.heappush(queue, (total + math.dist(nxt, goal) * 1.6, total, nxt, move))

    assert wiring._search(grid, blocked, start, goal, floor) == plain()
