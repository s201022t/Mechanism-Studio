"""Run the tests in parallel processes, in tiers. Standard library only.

    python -X utf8 tools/run_tests.py smoke      # imports, library, kernel: seconds
    python -X utf8 tools/run_tests.py unit       # no full robot is generated
    python -X utf8 tools/run_tests.py affected   # what the changes against origin/main can reach
    python -X utf8 tools/run_tests.py full       # every collected test (required before a push)
    python -X utf8 tools/run_tests.py release    # full, then the representative designs

Options: --jobs N (processes at once, default 4), --base REF (for "affected").

A unit of work is one test file; a test that took longer than HEAVY seconds last
time runs as a unit of its own. Units are started longest first. A unit whose
tests start their own worker processes counts as several.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out" / "perf"
HEAVY = 25.0
SMOKE = ["test_cad_poc.py", "test_library.py"]
UNIT = SMOKE + ["test_improve.py", "test_wiring.py::test_port_data_is_validated",
                "test_combined.py::test_library_loads_and_unknowns_stay_null",
                "test_combined.py::test_unverified_input_downgrades_pass_but_never_hides_fail",
                "test_combined.py::test_library_rejects_unsupported_numbers"]
# test ids that start a process pool -> how many processes they keep busy
POOLS = {"test_failed_candidates_are_never_offered": 2, "test_job_time_limit_then_resume": 2}
# changed path -> test files that can be affected; anything not matched means the full suite
AFFECTS = [
    (r"^(docs/|out/|[^/]*\.md$)", []),
    (r"^mechstudio/app/static/", ["test_core_jobs_server.py", "test_library.py"]),
    (r"^mechstudio/app/server\.py$", ["test_core_jobs_server.py", "test_library.py", "test_t004.py"]),
    (r"^mechstudio/jobs/improve\.py$", ["test_improve.py"]),
    (r"^mechstudio/library/step_import\.py$", ["test_library.py"]),
    (r"^mechstudio/analysis/", ["test_cad_poc.py"]),
    (r"^tools/", []),
]


def collect() -> list[str]:
    found = subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "--collect-only", "-q"], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8")
    ids = [line.strip() for line in found.stdout.splitlines() if line.startswith("tests/")]
    if found.returncode or not ids:
        raise SystemExit("collection failed:\n" + found.stdout + found.stderr)
    return ids


def changed(base: str) -> list[str]:
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    return sorted(set(git("diff", "--name-only", base) + git("ls-files", "--others", "--exclude-standard")))


def select(tier: str, ids: list[str], base: str) -> tuple[list[str], str]:
    def matching(patterns):
        return [i for i in ids if any(i.removeprefix("tests/").startswith(p) for p in patterns)]

    if tier == "smoke":
        return matching(SMOKE), "smoke"
    if tier == "unit":
        return matching(UNIT), "unit"
    if tier in ("full", "release"):
        return ids, tier
    wanted: set[str] = set()
    for path in changed(base):
        if re.match(r"^tests/test_\w+\.py$", path):
            wanted.add(path.removeprefix("tests/"))
            continue
        rule = next((tests for pattern, tests in AFFECTS if re.match(pattern, path)), None)
        if rule is None:
            return ids, f"full ({path} can affect anything)"
        wanted.update(rule)
    return matching(sorted(wanted)), f"affected: {sorted(wanted) or 'nothing'}"


def durations() -> dict:
    found: dict = {}
    for path in (ROOT / "tests" / "durations.json", OUT / "durations.json"):
        if path.exists():
            found.update(json.loads(path.read_text(encoding="utf-8")))
    return found


def units(ids: list[str], known: dict, jobs: int) -> list[dict]:
    grouped: dict[str, list[str]] = {}
    for test in ids:
        name = test.split("::", 1)[1].split("[")[0]
        alone = known.get(test, 0) >= HEAVY or name in POOLS
        grouped.setdefault(test if alone else test.split("::")[0], []).append(test)
    made = [{"ids": group, "seconds": sum(known.get(t, 3.0) for t in group),
             "weight": min(jobs, max(POOLS.get(t.split("::", 1)[1].split("[")[0], 1) for t in group))}
            for group in grouped.values()]
    return sorted(made, key=lambda u: (-u["weight"], -u["seconds"]))     # wide units first, or they wait to the end


def run(selected: list[str], jobs: int) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    logs = OUT / "units"
    logs.mkdir(exist_ok=True)
    waiting = units(selected, durations(), jobs)
    running: list[tuple] = []
    passed, failed, started = 0, [], time.perf_counter()
    # only the call itself counts: a test charged with its module's fixture would look heavy, be run
    # alone, build the fixture again there and so stay "heavy" for good
    measured = {test: 0.0 for test in selected}
    number = 0
    while waiting or running:
        free = jobs - sum(u["weight"] for u, *_ in running)
        for unit in list(waiting):
            if unit["weight"] <= free:
                waiting.remove(unit)
                number += 1
                log = (logs / f"{number}.log").open("w+", encoding="utf-8")
                process = subprocess.Popen(
                    [sys.executable, "-X", "utf8", "-m", "pytest", "-q", "--durations=0", "-rfE",
                     f"--basetemp={ROOT / '.pytest_tmp' / str(number)}", *unit["ids"]],
                    cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONUTF8": "1"})
                running.append((unit, process, log))
                free -= unit["weight"]
        time.sleep(0.3)
        for item in list(running):
            unit, process, log = item
            if process.poll() is None:
                continue
            running.remove(item)
            log.seek(0)
            text = log.read()
            log.close()
            for line in text.splitlines():
                timing = re.match(r"([\d.]+)s call\s+(tests/\S.*?)\s*$", line)
                if timing:
                    measured[timing[2]] = round(measured.get(timing[2], 0) + float(timing[1]), 1)
            count = re.search(r"(\d+) passed", text)
            count = int(count[1]) if count else 0
            passed += count
            if process.returncode or count != len(unit["ids"]):
                failed.append((unit["ids"], text))
            print(f"[{time.perf_counter() - started:6.0f}s] {'ok ' if process.returncode == 0 else 'NG '}"
                  f"{count}/{len(unit['ids'])} {unit['ids'][0].removeprefix('tests/')}", flush=True)
    wall = time.perf_counter() - started
    known = {**durations(), **measured}
    (OUT / "durations.json").write_text(json.dumps(dict(sorted(known.items())), indent=1), encoding="utf-8")
    for ids, text in failed:
        print(f"\n===== FAILED UNIT {ids[0]} =====\n{text[-4000:]}")
    print(f"\n{passed} passed of {len(selected)} selected, {len(failed)} failed unit(s), {wall:.0f} s, {jobs} jobs")
    return 1 if failed or passed != len(selected) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tier", choices=["smoke", "unit", "affected", "full", "release"])
    parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 2)))
    parser.add_argument("--base", default="origin/main")
    args = parser.parse_args()
    selected, why = select(args.tier, collect(), args.base)
    print(f"{why}: {len(selected)} tests", flush=True)
    code = run(selected, args.jobs) if selected else 0
    if args.tier == "release" and code == 0:
        code = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "tools" / "make_representatives.py")],
                              cwd=ROOT).returncode
    return code


if __name__ == "__main__":
    sys.exit(main())
