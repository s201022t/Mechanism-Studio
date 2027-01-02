"""Design request handling: component parameters, overrides and design rules."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..library.store import Component, Value

# Design choices, not measured facts. All can be overridden per request. Fit that
# depends on them stays UNKNOWN until a physical print confirms them.
DEFAULT_RULES = {
    "plate_thickness": 4.0, "motor_wall_thickness": 5.0, "min_wall": 1.2,
    "m3_clearance": 3.4, "m3_pilot": 2.6, "m3_head_diameter": 5.5, "m3_head_height": 3.0,
    "m3_counterbore": 6.2, "boss_clearance": 0.25, "tire_clearance": 1.5,
    "fender_radial_clearance": 3.0, "fender_thickness": 2.0, "cable_margin": 1.0,
    "component_gap": 3.0, "edge_margin": 3.0, "min_ground_clearance": 5.0,
    "min_shaft_engagement": 4.0, "min_tool_diameter": 5.0, "tool_length": 30.0,
    "grid_bore": 5.0, "grid_counterbore": 6.0, "grid_counterbore_depth": 0.8, "grid_pitch": 8.0,
    "split_lap": 20.0, "split_clearance": 0.2,
    "m3_grid_pitch": 8.0, "hex_key_diameter": 1.8, "lap_boss_height": 3.0, "wire_bend_target": 6.0, "window_rib": 3.0, "floor_rib": 4.0, "member_width": 7.0, "frame_rim": 4.0, "frame_pitch": 32.0, "min_engagement": 4.0,
    "corner_radius": 8.0, "header_gap": 2.5, "module_gap": 0.6,
}


class DesignError(Exception):
    """No design can be generated. ``kind`` separates the three causes."""

    def __init__(self, message: str, kind: str = "no_solution", missing: list[str] | None = None):
        super().__init__(message)
        self.kind = kind                       # missing_input | no_solution | geometry
        self.missing = missing or []


@dataclass
class Params:
    library: dict[str, Component]
    overrides: dict = field(default_factory=dict)
    rules: dict = field(default_factory=lambda: dict(DEFAULT_RULES))
    missing: list[str] = field(default_factory=list)
    used: dict[str, str] = field(default_factory=dict)   # name -> confidence

    def component(self, component_id: str) -> Component:
        if component_id not in self.library:
            raise DesignError(f"unknown component: {component_id}", "missing_input", [component_id])
        return self.library[component_id]

    def value(self, component_id: str, name: str) -> Value | None:
        key = f"{component_id}.{name}"
        if key in self.overrides:
            raw = self.overrides[key]
            if not isinstance(raw, dict):
                raw = {"value": raw}
            number = raw.get("value")
            if isinstance(number, bool) or not isinstance(number, (int, float)) or not 0 <= number < 1e5:
                raise DesignError(f"override {key} must be a non-negative number", "missing_input", [key])
            return Value(float(number), "mm", raw.get("confidence", "planning"),
                         raw.get("source", "design request"))
        found = self.component(component_id).params.get(name)
        return found if found and found.value is not None else None

    def get(self, component_id: str, name: str) -> float:
        """A required number. Absent values are collected, never guessed."""
        key = f"{component_id}.{name}"
        found = self.value(component_id, name)
        if found is None:
            if key not in self.missing:
                self.missing.append(key)
            return float("nan")
        self.used[key] = found.confidence
        return float(found.value)

    def require_complete(self) -> None:
        if self.missing:
            raise DesignError("required values are unknown: " + ", ".join(self.missing),
                              "missing_input", list(self.missing))

    def evidence(self, *keys: str) -> list[tuple[str, str]]:
        """(name, confidence) pairs for the check report."""
        result = []
        for key in keys:
            if key.startswith("rule:"):
                result.append((key, "design_rule"))
            else:
                component_id, name = key.rsplit(".", 1)
                found = self.value(component_id, name)
                result.append((key, found.confidence if found else "unknown"))
        return result


def make_rules_only(request: dict, library: dict, defaults: dict) -> tuple[Params, dict]:
    """Params plus a rule set for generators other than the base."""
    rules = dict(defaults)
    for key, value in request.get("rules", {}).items():
        if key not in rules or isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            raise DesignError(f"invalid design rule: {key}", "missing_input", [key])
        rules[key] = float(value)
    return Params(library, dict(request.get("overrides", {})), dict(rules)), rules
