"""The owner's opinion of candidates, kept on this computer.

A rating only changes the order of candidates that pass every shape check: it
never hides a failed check, relaxes a limit or stands in for a hardware test.
Something not rated is left out of the averages, not counted as zero.
"""
from __future__ import annotations

import base64
import json
import time
from pathlib import Path

from ..design import search

CRITERIA = ("placement", "size", "frame", "assembly", "expansion", "appeal")   # 配置 小型 骨格 組立 拡張 使いたさ
PNG = b"\x89PNG\r\n\x1a\n"


def load(directory: Path) -> list[dict]:
    try:
        lines = (Path(directory) / "ratings.jsonl").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    found = []
    for line in lines:
        try:
            found.append(json.loads(line))
        except ValueError:
            continue
    return found


def save(directory: Path, job: dict, key: str, scores: dict, comment: str, image: str = "",
         version: str = "") -> dict:
    """Record one rating with everything needed to find the same candidate again."""
    result = next((r for r in job.get("results", []) if r.get("key") == key and r.get("status") == "ok"), None)
    if result is None:
        raise ValueError("評価する候補がありません")
    given = {k: v for k, v in scores.items() if k in CRITERIA}
    if len(given) != len(scores) or any(not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 5
                                        for v in given.values()):
        raise ValueError("評価は項目ごとに 1〜5 の整数です")
    if not given and not comment.strip():
        raise ValueError("点数か感想を入力してください")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    record = {"at": stamp, "candidate": key, "family": search.family(result["layout"]), "layout": result["layout"],
              "request": job.get("request"), "metrics": result.get("metrics"), "version": version,
              "scores": given, "comment": comment[:4000], "image": ""}
    if image.startswith("data:image/png;base64,"):
        content = base64.b64decode(image.split(",", 1)[1], validate=True)
        if not content.startswith(PNG):
            raise ValueError("画像の形式が正しくありません")
        record["image"] = f"{stamp}-{key}.png"
        (directory / record["image"]).write_bytes(content)
    with (directory / "ratings.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def preferences(directory: Path) -> dict[str, float]:
    """Mean score of each family of frames, and of each placement decision, that has been rated at all."""
    totals: dict[str, list[int]] = {}
    for record in load(directory):
        for key in (record.get("family", ""), *search.features(record.get("layout", {}))):
            totals.setdefault(key, []).extend(record.get("scores", {}).values())
    return {family: round(sum(v) / len(v), 2) for family, v in totals.items() if family and v}
