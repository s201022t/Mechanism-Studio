"""Component records: every number carries a unit, evidence level and source."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_DIR = Path(__file__).parent / "components"
CONFIDENCE = frozenset({
    "datasheet", "measured", "prototype_verified",          # can support PASS
    "user_reported", "listing", "identity_candidate",       # cannot
    "drawing_reading", "planning", "assumed", "design_rule", "unknown",
})
CATEGORIES = frozenset({"controller", "motor", "wheel", "servo", "sensor", "adc", "battery",
                        "caster", "breadboard", "mechanical", "printer"})


class LibraryError(ValueError):
    pass


@dataclass(frozen=True)
class Value:
    value: float | None
    unit: str
    confidence: str
    source: str = ""
    note: str = ""


@dataclass
class Component:
    id: str
    name: str
    category: str
    manufacturer: str | None
    part_number: str | None
    revision: str | None
    params: dict[str, Value] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    color: str = "#8899aa"
    ports: list[dict] = field(default_factory=list)    # where wires leave the part


def _parse_ports(owner: str, raw: list) -> list[dict]:
    names = set()
    for port in raw:
        name = port.get("name")
        if not name or name in names:
            raise LibraryError(f"{owner}: every port needs a unique name")
        names.add(name)
        if port.get("face") not in {"+x", "-x", "+y", "-y", "+z", "-z"} or len(port.get("at", [])) != 3:
            raise LibraryError(f"{owner}.{name}: port needs a face and a 3D position")
        if port.get("confidence") not in CONFIDENCE:
            raise LibraryError(f"{owner}.{name}: port needs an evidence level")
        if any(not isinstance(port.get(k), (int, float)) or port[k] <= 0 for k in ("depth", "diameter")):
            raise LibraryError(f"{owner}.{name}: depth and diameter must be positive")
        radius = port.get("bend_radius")
        if radius is not None and (not isinstance(radius, (int, float)) or radius <= 0):
            raise LibraryError(f"{owner}.{name}: bend_radius must be positive or null (unknown)")
    return raw


def parse_component(data: dict) -> Component:
    for key in ("id", "name", "category", "params"):
        if key not in data:
            raise LibraryError(f"component is missing '{key}'")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", data["id"]):
        raise LibraryError(f"invalid component id: {data['id']!r}")
    if data["category"] not in CATEGORIES:
        raise LibraryError(f"{data['id']}: unknown category {data['category']!r}")
    params = {}
    for name, raw in data["params"].items():
        value = raw.get("value")
        confidence = raw.get("confidence", "unknown")
        if confidence not in CONFIDENCE:
            raise LibraryError(f"{data['id']}.{name}: unknown confidence {confidence!r}")
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < 1e5:
                raise LibraryError(f"{data['id']}.{name}: value must be a non-negative number")
            if confidence == "unknown":
                raise LibraryError(f"{data['id']}.{name}: a value needs an evidence level")
            if "unit" not in raw:
                raise LibraryError(f"{data['id']}.{name}: missing unit")
            if confidence in {"datasheet", "measured", "prototype_verified"} and not raw.get("source"):
                raise LibraryError(f"{data['id']}.{name}: verified values need a source")
        else:
            confidence = "unknown"
        params[name] = Value(value, raw.get("unit", "mm"), confidence,
                             raw.get("source", ""), raw.get("note", ""))
    return Component(data["id"], data["name"], data["category"], data.get("manufacturer"),
                     data.get("part_number"), data.get("revision"), params,
                     data.get("notes", []), data.get("color", "#8899aa"), _parse_ports(data["id"], data.get("ports", [])))


def load_library(directory: Path | str = DEFAULT_DIR) -> dict[str, Component]:
    library: dict[str, Component] = {}
    for path in sorted(Path(directory).glob("*.json")):
        component = parse_component(json.loads(path.read_text(encoding="utf-8")))
        if component.id in library:
            raise LibraryError(f"duplicate component id: {component.id}")
        library[component.id] = component
    return library
