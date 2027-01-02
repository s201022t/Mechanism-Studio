"""Assembly instructions generated from the order the verifier checked."""
from __future__ import annotations

from collections import Counter

WAYS = {(0, 0, 1): "上から下ろす", (0, 0, -1): "下から差し込む", (1, 0, 0): "右側から入れる", (-1, 0, 0): "左側から入れる",
        (0, 1, 0): "前側から入れる", (0, -1, 0): "後ろ側から入れる"}


def _way(removal) -> str:
    """How a part goes in: the reverse of the last leg of its removal path."""
    if not removal:
        return "土台にする"
    last = removal[-1]
    axis = max(range(3), key=lambda i: abs(last[i]))
    direction = tuple((1 if last[axis] > 0 else -1) if i == axis else 0 for i in range(3))
    return WAYS[direction]


def _screw_way(direction) -> str:
    axis = max(range(3), key=lambda i: abs(direction[i]))
    names = (("左へ向けて", "右へ向けて"), ("後ろへ向けて", "前へ向けて"), ("下へ向けて", "上へ向けて"))
    return names[axis][direction[axis] > 0]


def assembly_steps(design) -> list[str]:
    """One line per step, in order. ``design`` needs part_info, instances, fasteners and purchased."""
    events: dict[float, dict] = {}

    def at(stage):
        return events.setdefault(round(float(stage), 2), {"parts": [], "screws": []})

    for name, info in getattr(design, "part_info", {}).items():
        at(info.get("stage", 0))["parts"].append((f"印刷部品 {name}", _way(info.get("removal", ()))))
    for inst in design.instances:
        label = design.params.library[inst.component_id].name if hasattr(inst, "component_id") else inst.key
        at(getattr(inst, "stage", 2))["parts"].append(
            (f"{label}({getattr(inst, 'key', '')})", _way(getattr(inst, "removal", ((0, 0, 1),)))))
    for screw in design.fasteners:
        if not screw.bench:
            at(screw.stage)["screws"].append((screw.designation, _screw_way(screw.direction), screw.name, screw.into))
    for name, (_, label) in getattr(design, "purchased", {}).items():
        at(getattr(design, "purchased_stage", {}).get(name, 2.5))["parts"].append((f"{label}({name})", "所定の位置に付ける"))

    lines = []
    for stage in sorted(events):
        event = events[stage]
        for name, way in event["parts"]:
            lines.append(f"{name} を{way}。")
        grouped = Counter((designation, way, name.split(":")[0], into)
                          for designation, way, name, into in event["screws"])
        for (designation, way, owner, into), count in sorted(grouped.items()):
            target = {"nut": "(ナットで受ける)", "component": "(部品のネジ穴に締める)"}.get(into, "")
            lines.append(f"{designation} を {count} 本、{way}締める: {owner}{target}。")
    return lines


def assembly_manual(design, title: str) -> str:
    lines = [f"# 組立手順: {title}", "",
             "順番は組立経路の検査(差し込み経路と工具空間)に使ったものと同じです。実機での確認はしていません。", ""]
    lines += ["STL・3MFは、宙に浮く面が少なくなる向きへ回して出力します(baseの板はそのまま)。STEPは組付け位置のままです。"
              "実際の造形可否とサポートの要否はスライサーと試し刷りで確認してください。", ""]
    if any(screw.bench for screw in design.fasteners):
        lines += ["アームは単体で組み立ててから、本体へ載せます。アーム内部のネジは下の一覧に含みません。", ""]
    lines += [f"{number}. {text}" for number, text in enumerate(assembly_steps(design), start=1)]
    if any(n.startswith("caster") and "_washer_" in n for n in getattr(design, "purchased", {})):
        lines += ["", "## キャスターの高さ調整", "",
                  "キャスターと座の間に0.5 mm座金を2枚入れると、車輪と全キャスターが同じ高さで接地する設計です。"
                  "前後両方にキャスターがある場合は、重心が寄っていない側の座金を1枚抜いて、駆動輪が浮かないようにします。"
                  "平らな板の上で紙を挟んで確認してください。"]
    if getattr(design, "wires", None):
        lines += ["", "## 配線の通し方", ""]
        lines += [f"- {w['name']} → {w['to']} ({w.get('to_port', '')}): 長さ約 {w['length']:.0f} mm"
                  for w in design.wires if w.get("points")]
        lines += ["", f"台座のクリップ柱({len(getattr(design, 'clips', []))}本)へ上から押し込んで固定します。"]
    return "\n".join(lines) + "\n"
