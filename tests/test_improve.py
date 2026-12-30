"""The adoption gate, resumption and stop, with a stand-in for the slow CAD evaluation."""
import json

import pytest

from mechstudio.design.params import DEFAULT_RULES
from mechstudio.jobs import improve


def summary(clean=3, solved=6, length=200.0, fails=0):
    return {"clean": clean, "solved": solved, "best": [fails, length, 18, 0.0, 180.0, 900.0]}


def test_locked_rules_are_not_tunable():
    used_by_checks = {"min_wall", "tire_clearance", "min_ground_clearance", "min_engagement", "min_tool_diameter",
                      "min_shaft_engagement", "tool_length", "hex_key_diameter", "m3_head_diameter", "cable_margin"}
    assert not used_by_checks & set(improve.TUNABLE)
    assert set(improve.TUNABLE) <= set(DEFAULT_RULES)
    for name in ("split_lap", "window_rib", "wire_bend_target"):      # never weaker than the default
        assert min(improve.TUNABLE[name]) >= DEFAULT_RULES[name]


@pytest.mark.parametrize("new,adopt", [
    (summary(length=190.0), True),
    (summary(clean=4), True),
    (summary(), False),                              # no change
    (summary(length=190.0, clean=2), False),         # smaller but less robust
    (summary(length=190.0, fails=1), False),
    (summary(length=190.0, solved=5), False),
])
def test_adoption_gate(new, adopt):
    assert improve.compare({"a": summary()}, {"a": new})[0] is adopt


def test_one_regressing_benchmark_rejects_a_gain_elsewhere():
    current = {"a": summary(), "b": summary()}
    assert improve.compare(current, {"a": summary(length=150.0), "b": summary(length=201.0)})[0] is False


def fake(rules, should_stop):
    """A wider split lap helps; a smaller gap helps one benchmark and hurts the other."""
    length = 200.0 - (5.0 if rules.get("split_lap") == 24.0 else 0.0)
    gap = rules.get("component_gap", 3.0)
    return {"a": summary(length=length + (gap - 3.0)), "b": summary(length=length - (gap - 3.0))}


def test_run_adopts_only_the_real_gain_and_keeps_history(tmp_path):
    state = improve.run(tmp_path, minutes=1, evaluate=fake)
    assert state["status"] == "completed"
    assert improve.adopted_rules(tmp_path) == {"split_lap": 24.0}
    assert any(not h["adopted"] and h["rule"] == "component_gap" for h in state["history"])
    again = improve.run(tmp_path, minutes=1, evaluate=fake)
    assert again["adopted"] == {"split_lap": 24.0} and len(again["history"]) > len(state["history"]) - 1


def test_stop_and_tampered_rules(tmp_path):
    def stopping(rules, should_stop):
        (tmp_path / "control").write_text("stop", encoding="utf-8")
        return fake(rules, should_stop)

    assert improve.run(tmp_path, minutes=1, evaluate=stopping)["status"] == "stopped"
    (tmp_path / "adopted.json").write_text(json.dumps({"min_wall": 0.1, "split_lap": 1}), encoding="utf-8")
    assert improve.adopted_rules(tmp_path) == {}


def test_a_gain_that_hurts_unseen_requests_is_rolled_back(tmp_path):
    def unseen(rules, should_stop):
        return {"eval": summary(length=210.0 if rules.get("split_lap") == 24.0 else 200.0)}

    state = improve.run(tmp_path, minutes=1, evaluate=fake, evaluate_holdout=unseen)
    assert state["adopted"] == {} and improve.adopted_rules(tmp_path) == {}
    assert any("取り消し" in h["reason"] for h in state["history"])
    assert not state["evaluation"]["worse"]


def test_training_and_evaluation_requests_are_different():
    train = {json.dumps(r, sort_keys=True) for _, r, _ in improve.benchmarks()}
    held = {json.dumps(r, sort_keys=True) for _, r, _ in improve.holdout()}
    assert held and not train & held


def test_between_equal_designs_better_supported_wires_win_over_less_plastic():
    from mechstudio.design import search

    def result(loose, volume, length=200.0):
        return {"report": {"geometric_fail_count": 0},
                "metrics": {"size_mm": [1, length, 1], "part_count": 20, "unsupported_mm": loose,
                            "printed_volume_cm3": volume, "cable_length_mm": 900.0}}

    assert search.score(result(50.0, 170.0)) < search.score(result(300.0, 168.0))
    assert search.score(result(300.0, 168.0, 190.0)) < search.score(result(0.0, 170.0))      # size still first
