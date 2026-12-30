"""Build a folder that runs on another Windows PC without installing anything.

It copies this machine's CPython runtime, the CAD kernel wheel and the
application. Nothing is downloaded. Run it with the project's venv:

    .venv\\Scripts\\python tools\\build_dist.py [--zip]
"""
from __future__ import annotations

import argparse
import shutil
import sys
import sysconfig
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_FILES = ("python.exe", "pythonw.exe", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt")
RUNTIME_PACKAGES = ("OCP", "cadquery_ocp_novtk", "cadquery_ocp_proxy")   # what the app imports
SKIP_LIB = ("site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "__pycache__")

START = """@echo off
cd /d "%~dp0app"
start "" http://127.0.0.1:8765/
"%~dp0python\\python.exe" -X utf8 -m mechstudio serve --port 8765
pause
"""

README = """Mechanism Studio (配布版)
start.cmd をダブルクリックするとブラウザで画面が開きます。黒いウィンドウを閉じると終了します。
出力と作業記録は app\\out に、追加した部品は app\\user_components に保存されます。
同梱ソフトウェアのライセンス: app\\THIRD_PARTY_LICENSES.md、python\\LICENSE.txt、
python\\Lib\\site-packages\\cadquery_ocp_novtk(Open CASCADE の対応ソースの案内を含む)。
生成される形状は製造承認されたものではありません。画面の未確定項目を確認してください。
"""


def copy_tree(source: Path, target: Path, skip=()) -> None:
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(*skip, "*.pyc"))


def build(out: Path) -> Path:
    base = Path(sys.base_prefix)
    packages = Path(sysconfig.get_paths()["purelib"])
    version = f"{sys.version_info.major}{sys.version_info.minor}"
    if out.exists():
        shutil.rmtree(out)
    python = out / "python"
    python.mkdir(parents=True)
    for name in RUNTIME_FILES + (f"python{version}.dll",):
        shutil.copy2(base / name, python / name)
    copy_tree(base / "DLLs", python / "DLLs")
    copy_tree(base / "Lib", python / "Lib", SKIP_LIB)
    site = python / "Lib" / "site-packages"
    site.mkdir()
    for entry in packages.iterdir():
        if entry.name.startswith(RUNTIME_PACKAGES):
            copy_tree(entry, site / entry.name, ("__pycache__",))
    # isolated: ignore the other PC's Python settings and packages entirely
    (python / f"python{version}._pth").write_text("Lib\nDLLs\nLib\\site-packages\n..\\app\n", encoding="ascii")

    app = out / "app"
    copy_tree(ROOT / "mechstudio", app / "mechstudio", ("__pycache__",))
    copy_tree(ROOT / "examples", app / "examples")
    shutil.copy2(ROOT / "THIRD_PARTY_LICENSES.md", app / "THIRD_PARTY_LICENSES.md")
    (out / "start.cmd").write_text(START, encoding="ascii", newline="\r\n")
    (out / "README.txt").write_text(README, encoding="utf-8-sig", newline="\r\n")
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "MechanismStudio")
    parser.add_argument("--zip", action="store_true")
    args = parser.parse_args()
    started = time.monotonic()
    out = build(args.out)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"{out}  {size / 1e6:.0f} MB  {time.monotonic() - started:.0f} s")
    if args.zip:
        archive = shutil.make_archive(str(out), "zip", out.parent, out.name)
        print(f"{archive}  {Path(archive).stat().st_size / 1e6:.0f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
