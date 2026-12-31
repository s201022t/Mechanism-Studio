"""The hardware evaluation set written next to every export.

It fixes what was evaluated (files with their hashes, part values, rules) and
gives empty record sheets. Nothing here is a result: every item starts as not
done and UNKNOWN until the owner records a measurement with its evidence.
"""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
from pathlib import Path

from ..cad import kernel

ROOT = Path(__file__).resolve().parents[2]
ITEMS = [
    ("H01", "指定箇所をノギス等で測り登録値と比較", "設計公差内、未確定寸法が解消"),
    ("H02", "開始姿勢(配線含む)と展開姿勢の外形を3軸測定", "開始姿勢が対象大会の規定内"),
    ("H03", "全造形部品をA1 miniのプロファイルで実スライス", "全プレートが範囲内、エラーなし、サポート除去可能"),
    ("H04", "試験片で公差を確認後、全部品を印刷", "反り・割れ・寸法が事前基準内"),
    ("H05", "部品表と組立手順どおりに組立", "追加加工や追加部品なしで組み立てられる"),
    ("H06", "軸・ハブ・モータ・基板・電池・センサ・キャスター・接合部を確認", "固定、工具の入り、はめあいが事前基準内"),
    ("H07", "電源OFFで全可動域と配線・端子・タイヤを確認", "接触・挟み込み・引張りがない"),
    ("H08", "全部品装着時の質量、重心、接地を測定", "大会の質量制限と事前の安定性基準内"),
    ("H09", "平面で低速から直進・旋回・停止", "事前に指定した誤差内、空転・浮き・干渉なし"),
    ("H10", "アームの開始・終端・中間姿勢と負荷時の動作", "要求する可動域・荷重・時間内"),
    ("H11", "対象物の取得・搬送・解放・復帰", "事前に指定した成功率以上、破損なし"),
    ("H12", "通常の使い方で反復し、途中と終了後に点検", "指定回数で割れ・緩み・性能低下が許容内"),
    ("H13", "CADの予測と実機の寸法・質量・可動域・時間を比較", "事前の公差内、差を説明できる"),
    ("H14", "不合格の原因を修正し、該当試験と関連試験を再実施", "必須項目がすべて合格"),
    ("H15", "別のWindows PCで配布版の起動・生成・出力・再起動", "手順どおりに完了"),
]


def _git() -> str:
    try:
        done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10)
        return done.stdout.strip() if done.returncode == 0 else "不明(配布版)"
    except (OSError, subprocess.SubprocessError):
        return "不明(配布版)"


def _sheet(path: Path, header: list, rows: list) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def coupon(rules: dict):
    """A small test piece with the hole sizes the design relies on."""
    body = kernel.box(0, 0, 0, 62, 18, 4)
    cuts = []
    for x, diameter in ((6, rules["m3_pilot"]), (14, rules["m3_clearance"]), (24, rules["grid_bore"]),
                        (36, 7.0), (50, rules["m3_counterbore"])):
        cuts.append(kernel.cylinder((x, 9, -1), (0, 0, 1), diameter / 2, 6))
    cuts.append(kernel.cylinder((24, 9, 4 - rules["grid_counterbore_depth"]), (0, 0, 1),
                                rules["grid_counterbore"] / 2, 2))
    return kernel.cut(body, cuts)


def write(design, result: dict, out: Path, files: list[str]) -> list[str]:
    folder = out / "evaluation"
    folder.mkdir(parents=True, exist_ok=True)
    rules = design.params.rules
    hashes = {name: hashlib.sha256((out / name).read_bytes()).hexdigest() for name in files}
    request = design.request
    lines = ["# 実機評価 manifest", "", "評価ID:", "実施日:", "担当:",
             f"Git SHA: {_git()}", f"候補ID: {result.get('key', '')}",
             f"大会規定: {request.get('competition', '指定なし')}", f"造形機: {request.get('printer', '指定なし')}",
             "プリンタ設定・材料:", "対象物・荷重:", "事前合格基準(公差・回数・成功率・速度):", "証跡の保存先:",
             "製造承認: 未承認", "", "## 設計条件", "```json",
             json.dumps(request, ensure_ascii=False, indent=1), "```", "", "## 出力ファイルのSHA256", ""]
    lines += [f"- {digest}  {name}" for name, digest in sorted(hashes.items())]
    (folder / "manifest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _sheet(folder / "results.csv",
           ["ID", "手順", "合格基準", "実施状態", "判定", "期待値", "実測値", "単位", "証跡", "問題・理由", "担当",
            "日時", "修正コミット"],
           [[i, step, accept, "未実施", "UNKNOWN", "", "", "", "", "", "", "", ""] for i, step, accept in ITEMS])
    rows = []
    for name, confidence in sorted(design.params.used.items()):
        if confidence in ("datasheet", "measured", "prototype_verified"):
            continue
        component, item = name.rsplit(".", 1)
        value = design.params.value(component, item)
        rows.append([component, item, value.value if value else "", "", value.unit if value else "mm",
                     confidence, "ノギス(角度は分度器)", "", ""])
    _sheet(folder / "measurements.csv",
           ["部品ID", "項目", "設計値", "実測値", "単位", "設計値の根拠", "測定方法", "公差", "証跡"], rows)
    _sheet(folder / "attempts.csv",
           ["試験ID", "試行番号", "日時", "条件", "期待値", "実測値", "単位", "判定", "証跡", "備考"], [])
    piece = coupon(rules)
    kernel.write_step(piece, folder / "fit_coupon.step")
    kernel.write_stl(piece, folder / "fit_coupon.stl")
    (folder / "README.md").write_text(
        "# 実機評価セット\n\n手順の詳細は docs/HARDWARE_CHECK.md。最初に fit_coupon を印刷し、左から "
        f"φ{rules['m3_pilot']}(ネジ下穴), φ{rules['m3_clearance']}(通し穴), φ{rules['grid_bore']}"
        f"(拡張穴+φ{rules['grid_counterbore']}座ぐり), φ7(M8下穴), φ{rules['m3_counterbore']}(ネジ頭)の"
        "はまりを確認して記録してください。写真と動画は photos/ videos/ に置き、results.csv に相対パスを書きます。\n",
        encoding="utf-8")
    return [f"evaluation/{p.name}" for p in sorted(folder.iterdir())]
