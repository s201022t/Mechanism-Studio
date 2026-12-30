"""Analyse the reference STEP models and summarise design habits.

Output is evidence about geometry only. Feature names such as "M3 candidate"
are size-based candidates that the owner must confirm.

    python -m mechstudio.analysis.reference references/models reports/reference_analysis
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter
from itertools import combinations
from pathlib import Path

from ..cad import features, kernel

# Diameter windows (mm) that merely suggest a purpose.
CANDIDATES = [
    ("m2_range", 1.6, 2.4), ("m2.5_range", 2.4, 2.8), ("m3_tap_or_insert_range", 2.45, 2.79),
    ("m3_clearance_range", 2.95, 3.65), ("lego_technic_range", 4.7, 5.0),
]


def candidate_labels(diameter: float) -> list[str]:
    return [name for name, lo, hi in CANDIDATES if lo <= diameter <= hi]


def hole_spacings(holes: list[features.Cylinder], limit: int = 12) -> list[list]:
    """Most frequent centre distances between parallel, equal-diameter holes."""
    counts: Counter = Counter()
    groups: dict[tuple, list] = {}
    for hole in holes:
        groups.setdefault((round(hole.diameter, 1), hole.axis), []).append(hole)
    for (diameter, axis), group in groups.items():
        for a, b in combinations(group, 2):
            delta = [b.point[i] - a.point[i] for i in range(3)]
            along = sum(delta[i] * axis[i] for i in range(3))
            distance = sum((delta[i] - along * axis[i]) ** 2 for i in range(3)) ** 0.5
            if 2.0 < distance < 60.0:
                counts[(diameter, round(distance, 1))] += 1
    return [[d, s, n] for (d, s), n in counts.most_common(limit)]


def analyse(path: Path) -> dict:
    started = time.perf_counter()
    shape = kernel.read_step(path)
    parts = kernel.solids(shape)
    holes = features.holes(shape)
    lo, hi = kernel.bbox(shape)
    histogram = Counter(round(h.diameter, 2) for h in holes)
    return {
        "file": path.name,
        "solid_count": len(parts),
        "all_solids_valid": all(kernel.is_valid(p) for p in parts),
        "bbox_size_mm": [round(hi[i] - lo[i], 3) for i in range(3)],
        "volume_mm3": round(sum(kernel.volume(p) for p in parts), 1),
        "solids": [{"size_mm": [round(v, 2) for v in kernel.size(p)],
                    "volume_mm3": round(kernel.volume(p), 1)} for p in parts],
        "complete_holes": [
            {"diameter_mm": d, "count": n, "candidates": candidate_labels(d)}
            for d, n in sorted(histogram.items())],
        "hole_spacings_diameter_distance_count": hole_spacings(holes),
        "mirror_symmetry_ratio_xyz": [
            round(features.mirror_symmetry(shape, i), 3) for i in range(3)],
        "seconds": round(time.perf_counter() - started, 2),
    }


def to_markdown(results: list[dict]) -> str:
    lines = [
        "# 参照STEPモデル解析",
        "",
        "`python -m mechstudio.analysis.reference` による自動生成。**幾何の測定値のみ**であり、"
        "穴の用途(M3・LEGO等)は直径からの候補にすぎず未確定。参照モデルは正解データではない。",
        "",
        "対称率は表面サンプルを外接箱中心で鏡映した一致率の概算(分解能はモデル長の約1/150以上)で、合否判定には使わない。",
        "",
        "| ファイル | ソリッド数 | 外接寸法 mm | 体積 cm³ | 対称率 X/Y/Z | 主な完全円穴 (径×個数) |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        sym = "/".join(f"{v:.2f}" for v in r["mirror_symmetry_ratio_xyz"])
        top = sorted(r["complete_holes"], key=lambda h: -h["count"])[:4]
        lines.append("| {} | {} | {} | {:.1f} | {} | {} |".format(
            r["file"], r["solid_count"], "×".join(f"{v:g}" for v in r["bbox_size_mm"]),
            r["volume_mm3"] / 1000, sym,
            ", ".join(f"φ{h['diameter_mm']:g}×{h['count']}" for h in top)))
    total: Counter = Counter()
    spacing: Counter = Counter()
    for r in results:
        for h in r["complete_holes"]:
            total[h["diameter_mm"]] += h["count"]
        for d, s, n in r["hole_spacings_diameter_distance_count"]:
            spacing[(d, s)] += n
    lines += ["", "## 全モデル合算の穴径", "", "| 直径 mm | 個数 | 寸法範囲による候補 |", "|---|---|---|"]
    for d, n in total.most_common(14):
        lines.append(f"| {d:g} | {n} | {', '.join(candidate_labels(d)) or '—'} |")
    lines += ["", "## 頻出する同径穴の中心間距離", "", "| 穴径 mm | 中心間 mm | 出現数 |", "|---|---|---|"]
    for (d, s), n in spacing.most_common(14):
        lines.append(f"| {d:g} | {s:g} | {n} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    source = Path(argv[0] if argv else "references/models")
    out = Path(argv[1] if len(argv) > 1 else "reports/reference_analysis")
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for path in sorted(source.glob("*.st*p")):
        result = analyse(path)
        results.append(result)
        print(f"{path.name}: {result['solid_count']} solids, {result['seconds']} s", flush=True)
    (out / "analysis.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "analysis.md").write_text(to_markdown(results), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
