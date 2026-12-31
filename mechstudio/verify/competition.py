"""Competition limits, taken only from a profile that cites the official rules."""
from __future__ import annotations

import json
from pathlib import Path

from ..cad import kernel
from ..core.verification import Report, Status

RULES = Path(__file__).resolve().parents[1] / "library" / "rules"
PLA_DENSITY = 1.24          # g/cm3, planning value: solid print, so an upper figure for the printed parts


def profiles() -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(RULES.glob("*.json"))}


def selected(request: dict) -> tuple[dict, str] | None:
    """(profile, age group) named by request["competition"], e.g. "wro-2026-robomission/senior"."""
    name = request.get("competition")
    if not name:
        return None
    from ..design.params import DesignError

    key, _, group = str(name).partition("/")
    profile = profiles().get(key)
    if profile is None or group not in profile["age_groups"]:
        raise DesignError(f"大会規定の指定が不明です: {name}", "missing_input", ["competition"])
    return profile, group


def check(design, report: Report) -> None:
    found = selected(design.request)
    if not found:
        report.add("competition_rules", "大会規定", Status.UNKNOWN, "大会が指定されていないため規定は未検査")
        return
    profile, group = found
    source = f"{profile['document']} {profile['url']}"
    shapes = list(design.printed.values()) + [i.shape for i in design.instances]
    lo, hi = kernel.bbox(kernel.compound(shapes))
    lo, hi = list(lo), list(hi)
    for wire in design.wires:
        for point in wire.get("points", []):
            lo = [min(lo[i], point[i]) for i in range(3)]
            hi = [max(hi[i], point[i]) for i in range(3)]
    lo[2] = min(lo[2], 0.0)
    size = [round(hi[i] - lo[i], 1) for i in range(3)]
    limit = profile["start_size_mm"]
    weak = [(f"{i.component_id} の寸法", c) for i in design.instances
            for c in [_weakest(design.params, i.component_id)] if c]
    report.add("wro_start_size", f"開始姿勢が {' × '.join(map(str, limit))} mm 以内(配線経路を含む)",
               all(size[i] <= limit[i] + 1e-6 for i in range(3)),
               f"{source} 規定 {profile['start_size_rule']}。ケーブル実物のたるみは含まない",
               measured=size, required=limit, inputs=sorted(set(weak)))

    swept = [shape for _, shape in design.motion]
    if swept:
        lo2, hi2 = kernel.bbox(kernel.compound(shapes + swept))
        report.add("expanded_size", "展開姿勢の外形(開始後は制限なし)", Status.NOT_APPLICABLE,
                   f"規定 {profile['start_size_rule']}",
                   measured=[round(hi2[i] - lo2[i], 1) for i in range(3)], critical=False)

    motors = sum(1 for i in design.instances if i.role in ("motor", "servo"))
    allowed = profile["age_groups"][group]["max_motors"]
    report.add("wro_motor_count", f"モータ数(サーボを含む)が {profile['age_groups'][group]['name']} の上限内",
               motors <= allowed, f"規定 {profile['motor_rule']}", measured=motors, required=allowed)

    printed = sum(kernel.volume(s) for s in design.printed.values()) / 1000 * PLA_DENSITY
    report.add("wro_weight", f"総質量が {profile['max_weight_g']} g 以内", Status.UNKNOWN,
               f"規定 {profile['max_weight_rule']}。印刷部品は中実PLAで約 {printed:.0f} g(上限側の目安)。"
               "購入部品の質量が未登録のため総質量は不明", measured=round(printed), required=profile["max_weight_g"])


def _weakest(params, component_id: str) -> str | None:
    for name, confidence in params.used.items():
        if name.startswith(component_id + ".") and confidence not in ("datasheet", "measured", "prototype_verified"):
            return confidence
    return None
