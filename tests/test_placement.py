"""Free placement of board and pack, the motor plug tied to the mounting holes, stability with a load."""
import heapq
import json
import math
from pathlib import Path

import pytest

from mechstudio.cad import kernel
from mechstudio.design import base, ports, search, stability, stack, wiring
from mechstudio.design.params import DesignError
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


def test_board_and_pack_are_chosen_independently():
    found = {(l["controller"], l["battery"]) for l in stack.layouts()}
    assert ("top", "top") not in found
    assert {c for c, _ in found} == {"top", "rear", "front"}
    assert {b for _, b in found} >= {"behind", "ahead", "top"}


def test_a_pack_ahead_of_the_motors_balances_two_casters():
    layout = {**BOX, "controller": "top", "battery": "ahead", "caster": "split"}
    design = base.generate(asked(), LIBRARY, layout)
    pack, = design.instance("battery")
    motors = design.instance("motor")
    assert kernel.bbox(pack.shape)[0][1] > max(kernel.bbox(m.shape)[1][1] for m in motors)
    found = stability.evaluate(design)
    assert found["margin_mm"] > 10 and min(found["tip_limit_ms2"].values()) > 3


def test_a_position_that_does_not_exist_is_refused_with_a_reason():
    with pytest.raises(DesignError):
        base.generate(asked(), LIBRARY, {**BOX, "controller": "top", "battery": "top"})
    with pytest.raises(DesignError):
        base.generate(asked(), LIBRARY, {**BOX, "controller": "left"})


class _Plain:
    """Only what the stability evaluation reads."""

    def __init__(self, request, facts):
        self.request, self.facts, self.instances = request, facts, []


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


def test_the_arm_stands_on_the_deck_and_the_front_casters_move_under_it():
    request = json.loads((ROOT / "examples" / "wro_with_pick_frame.json").read_text(encoding="utf-8"))
    result, design = search.evaluate(request, LIBRARY, {"frame": "box", "controller": "rear", "battery": "ahead",
                                                        "boards": "front", "caster": "front"})
    assert result["status"] == "ok", result.get("message")
    assert not [c["id"] for c in result["report"]["checks"] if c["geometric"] == "FAIL"]
    length = result["metrics"]["size_mm"][1]
    assert length <= 220 and result["metrics"]["part_count"] <= 19
    found = result["metrics"]["stability"]
    assert found["arm_poses"] == 9 and found["margin_mm"] > 5           # holding the object, over the whole lift
    top = kernel.bbox(design.printed["controller_deck"])[1][2]
    assert kernel.bbox(design.printed["arm_frame"])[0][2] > kernel.bbox(design.printed["base_plate"])[1][2]
    assert top < kernel.bbox(design.printed["arm_frame"])[1][2]


@pytest.mark.parametrize("changes", [{"controller": "top"}, {"battery": "top"}, {"frame": "beam"}])
def test_the_arm_is_refused_where_something_else_takes_the_deck(changes):
    request = json.loads((ROOT / "examples" / "wro_with_pick_frame.json").read_text(encoding="utf-8"))
    layout = {"frame": "box", "controller": "rear", "battery": "ahead", "boards": "front", "caster": "front"}
    with pytest.raises(DesignError):
        base.generate(request, LIBRARY, {**layout, **changes})
