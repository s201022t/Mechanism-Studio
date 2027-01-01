"""Every place that can refuse a candidate, read from the code, with its classification.

    python -X utf8 tools/list_rules.py --job out/t007/job.json --out docs/REJECTION_RULES.md

Generator refusals are the ``DesignError`` raises; checks are the ``report.add``
calls of the verifiers. The classification is kept here: an entry the tables do
not match is listed as 未分類, so a new rule cannot slip in unnoticed.
"""
import argparse
import ast
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ["mechstudio/design/base.py", "mechstudio/design/stack.py", "mechstudio/design/arm.py",
           "mechstudio/design/pick.py", "mechstudio/design/mount.py", "mechstudio/verify/base.py",
           "mechstudio/verify/assembly.py", "mechstudio/verify/wiring.py", "mechstudio/verify/competition.py"]
# kind, basis  -- kinds: 必須(規則/指定), 物理(干渉・組立・機能), 未対応(生成器の制限), 入力, 設計値(根拠の弱い閾値), 情報
MISSING = ("入力", "値や指定がないと計算できない")
UNSUPPORTED = ("未対応", "生成器がその形を作れない。物理的に不可能という意味ではない")
PHYSICAL = ("物理", "部品や印刷物が重なる・入らない・固定できない")
RAISES = [   # (pattern in the raise's source, kind, basis, note)
    (r"connector|端子", *PHYSICAL, "端子の寸法は仮値(未実測)"),
    (r"missing_input|条件|指定してください|required|unknown_component|unknown component", *MISSING, ""),
    (r"大会の開始サイズ", "必須", "WRO 2026 の開始サイズ(mechstudio/library/rules/)", "大会指定があるときだけ"),
    (r"この骨格にない電池の位置|上面は制御基板|隔壁が入りません|下向きの端子|立てた制御基板が|横向きで入りません|アームの一体化|アームのねじが天板",
     *UNSUPPORTED, "その配置だけを外す"),
    (r"電池の溝が", "設計値", "最低地上高 5 mm などの設計規則", "実機の床と段差で見直す"),
    (r"controller は top", *MISSING, ""),
    (r"対応していません|未対応|not supported|unsupported|must be the same|ネジ固定のラインセンサ|固定穴のある|left.*right|左右の",
     *UNSUPPORTED, ""),
    (r"2個までです|電池を引き出す道|前後に分けられません|並びきりません|横向きで入りません|横梁に分けられません|too narrow for two casters|cannot go on the deck|exists only with",
     *UNSUPPORTED, "その配置だけを外す。他の配置は探索を続ける"),
    (r"ground clearance|sensor height|usable range|最低地上高", "設計値", "最低地上高 5 mm などの設計規則", "実機の床と段差で見直す"),
    (r"counterbore|caster height|キャスターのねじ|axle screw|rim diameter|overlap|wider|collide|入りません|届きません|届く幅|近すぎ|does not fit|no room|no split|not reachable",
     *PHYSICAL, ""),
    (r"shorter than one tooth|even number of teeth|ベースに載せる部品では", *UNSUPPORTED, ""),
]
CHECKS = {   # check id (or prefix) -> kind, basis
    "solid_validity": PHYSICAL, "component_count": ("必須", "指定した個数を全て載せる"),
    "motor_mount_holes": PHYSICAL, "controller_holes": PHYSICAL, "interference": PHYSICAL,
    "tire_clearance": ("設計値", "タイヤの隙間 1.5 mm"), "track": ("必須", "指定トレッドを変えない"),
    "shaft_engagement": ("設計値", "軸のかかり 4 mm"), "hole_wall": ("設計値", "穴の周囲の肉 1.2 mm"),
    "cable_pass_": PHYSICAL, "cable_": ("物理", "配線の径と端子の大きさは仮値"), "wire_": PHYSICAL,
    "ground_clearance": ("設計値", "最低地上高 5 mm"), "ground_contact": PHYSICAL,
    "support_balance": ("物理", "全質量の範囲で必ず倒れる場合だけ不合格。それ以外は未確定"),
    "dynamic_stability": ("情報", "加速度の指定がないので判定しない"),
    "caster_contact": ("情報", "接地の公差は実物で確認"), "motor_plug_direction": ("情報", "端子の向きは実物で確認"),
    "build_volume": ("必須", "造形機の造形範囲"), "max_size": ("必須", "指定の最大外形"),
    "symmetry": ("必須", "左右対称を「厳密」にしたときだけ不合格にする"),
    "strength": ("情報", "解析していない"), "print_fit": ("情報", "試し刷りが必要"),
    "motor_plug_envelope": ("情報", "端子の胴からの張り出しは未実測"),
    "breadboard_mount": PHYSICAL, "header_fit": ("情報", "穴位置は実物で確認"),
    "line_sensor_height": ("情報", "適正距離の確認は実機"), "insertion_paths": ("物理", "直線で挿入できる経路がない"),
    "screw_": PHYSICAL, "tool_": ("設計値", "工具径と長さの設計値"), "retention": PHYSICAL, "arm_": PHYSICAL,
    "pick_": PHYSICAL, "grip_": PHYSICAL, "motion_": PHYSICAL, "competition": ("必須", "WRO 2026 の規定"),
    "start_size": ("必須", "WRO 2026 の開始サイズ"), "motor_count": ("必須", "WRO 2026 のモータ数"),
    "competition_rules": ("必須", "WRO 2026 の規定"), "wro_": ("必須", "WRO 2026 の規定"),
    "expanded_size": ("必須", "WRO 2026 の規定"), "retention_": ("情報", "固定の強さは実機で確認"),
    "wheel_coupling": PHYSICAL, "stroke": ("必須", "指定した移動量"), "drive_speed": ("情報", "モータの特性が未登録"),
    "drive_force": ("情報", "トルクが未登録なら判定しない"), "hold": ("情報", "保持力は実機で確認"),
    "horn_coupling": ("情報", "ホーン形状は実物で確認"), "joint_wear": ("情報", "耐久は実機"),
    "moving_lead": ("情報", "可動部の配線は実機"), "servo_mount": ("情報", "サーボの寸法が未確定"),
    "rack_retention": PHYSICAL, "undercut": ("設計値", "歯形の設計値"), "end_stops": PHYSICAL,
    "jaw_range": PHYSICAL, "floor_clearance": ("設計値", "床とのすきま"),
}


# the owner's three classes; "生成器の制限" is neither: nothing says the design is impossible
GROUP = {"必須": "HARD", "物理": "HARD", "設計値": "HARD(設計値)", "未対応": "生成器の制限", "入力": "UNKNOWN(入力待ち)",
         "情報": "UNKNOWN(不合格にしない)"}
SOFT = [("全長", "短いほど上位"), ("部品点数", "全長が同じなら少ないほど上位"),
        ("安定余裕", "10 mm 未満は不足分を全長に加算。倒れる可能性があれば +30 mm"),
        ("転倒する加速度", "3 m/s² 未満は 1 m/s² ごとに +5 mm"), ("高さ", "70 mm を超える 1 mm ごとに +0.3 mm"),
        ("利用者の評価", "評価した骨格系統を 1 点あたり 3 mm 上下")]


def entries():
    for name in SOURCES:
        text = (ROOT / name).read_text(encoding="utf-8")
        tree = ast.parse(text)
        owner = {}
        for node in ast.walk(tree):              # outer functions first, inner ones overwrite
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for child in ast.walk(node):
                    owner[child] = node.name
        for node in ast.walk(tree):
            source = ast.get_source_segment(text, node) if isinstance(node, (ast.Raise, ast.Call)) else None
            if isinstance(node, ast.Raise) and source and "DesignError" in source:
                yield "raise", name, node.lineno, owner.get(node, ""), source
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add" \
                    and getattr(node.func.value, "id", "") == "report" and node.args:
                first = node.args[0]
                if isinstance(first, ast.Constant):
                    key = first.value
                elif isinstance(first, ast.JoinedStr) and isinstance(first.values[0], ast.Constant):
                    key = first.values[0].value
                else:
                    key = "(可変)"
                yield "check", name, node.lineno, owner.get(node, ""), key


def classify(kind: str, item: str):
    if kind == "check":
        for prefix in sorted(CHECKS, key=len, reverse=True):
            if item == prefix or (prefix.endswith("_") and item.startswith(prefix)):
                return (*CHECKS[prefix], "")
        return "未分類", "", ""
    for pattern, sort, basis, note in RAISES:
        if re.search(pattern, item):
            return sort, basis, note
    return "未分類", "", ""


def seen(job: Path):
    """How often each refusal and failed check occurred in one search."""
    refusals, failed = Counter(), Counter()
    for result in json.loads(job.read_text(encoding="utf-8"))["results"]:
        if result.get("status") == "rejected":
            refusals[re.sub(r"[0-9.]+", "#", result.get("message", ""))] += 1
        elif result.get("status") == "ok":
            failed.update(c["id"] for c in result["report"]["checks"] if c.get("geometric") == "FAIL")
    return refusals, failed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    refusals, failed = seen(Path(args.job)) if args.job else (Counter(), Counter())
    cell = lambda text: " ".join(str(text).split()).replace("|", "\\|")
    lines = ["# 候補を落とす条件の一覧(自動生成: `tools/list_rules.py`)", "",
             "分類: **必須**(大会規定・指定条件)、**物理**(干渉・組立・機能)、**未対応**(生成器の制限。他の配置は探索を続ける)、"
             "**設計値**(根拠が弱く、実機で見直す閾値)、**入力**、**情報**(不合格にはしない)。", "",
             "## 探索1回で実際に起きた数", "", "| 生成の拒否(数値は # に置換) | 件数 |", "|---|---|"]
    lines += [f"| {cell(m)} | {n} |" for m, n in refusals.most_common()]
    lines += ["", "| 不合格になった検査 | 件数 |", "|---|---|"] + [f"| {k} | {n} |" for k, n in failed.most_common()]
    lines += ["", "## T00-7で撤廃・緩和した制約", "",
              "| 以前 | 今 | 理由 |", "|---|---|---|",
              "| 体積重心が車輪とキャスターの間になければ不合格 | 質量の幅と接地点の多角形で、必ず倒れる場合だけ不合格 | 購入部品は体積から質量が分からず、印刷部品を無視していた |",
              "| キャスターは1〜2個 | 1〜6個(板の配置は2個まで) | 個数だけで棄却する根拠がない |",
              "| 中央積層は電池がモータ間に入る場合だけ | 入らなければモータの後ろに横置き | 局所の配置不能を全体の不能にしない |",
              "| 端子2個分の奥行きがないモータ間隔は不合格 | 端子は胴の後端で半径方向。向きは固定穴と連動して選ぶ | 56.5 mm は端子込み(所有者回答) |",
              "| 制御基板は上面、電池は間か後ろ | 基板は上面・後ろ立て・前立て、電池は間・後ろ・前・上面 | 配置を固定しない |",
              "", "残る根拠の弱い条件は「設計値」の行です。端子の大きさ(仮値8 mm)に依存する不合格は、実物の端子を測ると変わる可能性があります。"]
    lines += ["", "## SOFT(順位を決めるだけで、落とさない)", "", "| 項目 | 扱い |", "|---|---|"] + [f"| {a} | {b} |" for a, b in SOFT]
    lines += ["", "探索は、全長の下限が現在の最良(上の加算を含む)を超える候補を「skipped」にします。落としたのではなく、上位になれないため計算しません。"]
    lines += ["", "## 生成の拒否(DesignError)", "", "| 場所 | 区分 | 根拠の種類 | 根拠 | 補足 | 内容 |", "|---|---|---|---|---|---|"]
    checks = []
    for kind, name, line, function, item in sorted(entries(), key=lambda e: (e[1], e[2])):
        sort, basis, note = classify(kind, item)
        where = f"{name.removeprefix('mechstudio/')}:{line} `{function}`"
        if kind == "raise":
            message = re.search(r"DesignError\(\s*f?[\"'](.*?)[\"']\s*[,)]", " ".join(item.split()))
            lines.append(f"| {where} | {GROUP.get(sort, sort)} | {sort} | {basis} | {note} | {cell(message.group(1) if message else item)[:90]} |")
        else:
            checks.append(f"| {item} | {where} | {GROUP.get(sort, sort)} | {sort} | {basis} |")
    lines += ["", "## 検査(report.add)", "", "| ID | 場所 | 区分 | 根拠の種類 | 根拠 |", "|---|---|---|---|---|", *checks, ""]
    Path(args.out).write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print("unclassified:", [l[:150] for l in lines if "| 未分類 |" in l])


if __name__ == "__main__":
    main()
