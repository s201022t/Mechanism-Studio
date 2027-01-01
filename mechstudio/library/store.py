"""Component records: every number carries a unit, evidence level and source."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_DIR = Path(__file__).parent / "components"
CONFIDENCE = frozenset({
    "datasheet", "measured", "prototype_verified",          # can support PASS
    "user_reported", "listing", "identity_candidate",       # cannot
    "derived",                                              # worked out from other values: cannot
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
        if port.get("face") not in {"+x", "-x", "+y", "-y", "+z", "-z", "radial"} or len(port.get("at", [])) != 3:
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


def load_library(directory: Path | str | None = None) -> dict[str, Component]:
    """One directory, or by default the shipped parts overlaid with the user's."""
    if directory is None:
        shipped, own = _read_dir(DEFAULT_DIR), _read_dir(user_dir())
        return {**shipped, **{i: _updated(c, shipped.get(i)) for i, c in own.items()}}
    return _read_dir(directory)


# Shipped defaults that were later corrected. A user record still holding exactly
# the old value at the old evidence level never chose it, so it follows the correction.
RETIRED = {("dc-gearmotor-25mm-500rpm", "motor_length"): (31.0, "user_reported")}


def _updated(own: Component, shipped: Component | None) -> Component:
    for (component_id, name), (value, confidence) in RETIRED.items():
        found = own.params.get(name)
        if own.id == component_id and shipped and found and (found.value, found.confidence) == (value, confidence):
            own.params[name] = shipped.params[name]
    # the shipped motor plug used to be assumed to leave along the shaft axis; a user copy of that follows
    if shipped and own.id == "dc-gearmotor-25mm-500rpm" and any(
            p.get("name") == "leads" and p.get("face") == "-x" and p.get("confidence") == "assumed" for p in own.ports):
        own.ports[:] = [dict(p) for p in shipped.ports]
    return own


def _read_dir(directory: Path | str) -> dict[str, Component]:
    library: dict[str, Component] = {}
    for path in sorted(Path(directory).glob("*.json")):
        component = parse_component(json.loads(path.read_text(encoding="utf-8")))
        if component.id in library:
            raise LibraryError(f"duplicate component id: {component.id}")
        library[component.id] = component
    return library


# ---- user parts ---------------------------------------------------------------
# Parts entered or edited by the user live apart from the shipped ones. A user
# file with a shipped part's id replaces it; deleting that file brings the
# shipped record back.

_RESERVED = {"con", "prn", "aux", "nul"} | {f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10)}


def user_dir() -> Path:
    return Path(os.environ.get("MECHSTUDIO_USER_DIR") or Path(__file__).resolve().parents[2] / "user_components")


def origins() -> dict[str, str]:
    """id -> builtin | user | override."""
    shipped = set(_read_dir(DEFAULT_DIR))
    own = set(_read_dir(user_dir()))
    return {i: "override" if i in shipped & own else "user" if i in own else "builtin" for i in shipped | own}


def save_component(data: dict) -> Component:
    """Validate and store a user part. Nothing is written if it is invalid."""
    component = parse_component(data)
    if component.id.split(".")[0] in _RESERVED or len(component.id) > 80:
        raise LibraryError(f"this id cannot be used as a file name: {component.id!r}")
    directory = user_dir()
    directory.mkdir(parents=True, exist_ok=True)
    temp = directory / f"{component.id}.tmp"
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(directory / f"{component.id}.json")
    return component


def delete_component(component_id: str) -> None:
    if origins().get(component_id) not in ("user", "override"):
        raise LibraryError(f"{component_id!r} is not a user part; shipped parts cannot be deleted")
    (user_dir() / f"{component_id}.json").unlink()
