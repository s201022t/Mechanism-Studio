import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from mechstudio.app import server
from mechstudio.core.verification import Report, Status
from mechstudio.jobs import runner
from mechstudio.library.store import LibraryError, load_library, parse_component

ROOT = Path(__file__).resolve().parents[1]


def test_unverified_input_downgrades_pass_but_never_hides_fail():
    report = Report()
    assert report.add("a", "a", True, inputs=[("x", "user_reported")]).status is Status.UNKNOWN
    assert report.add("b", "b", False, inputs=[("x", "user_reported")]).status is Status.FAIL
    assert report.add("c", "c", True, inputs=[("x", "datasheet")]).status is Status.PASS
    assert not report.approved_for_manufacturing
    assert not Report().approved_for_manufacturing, "no checks is not approval"


def test_library_loads_and_unknowns_stay_null():
    library = load_library()
    assert library["tamiya-54994"].params["outer_diameter"].value is None
    assert library["cytron-motion-2350-pro"].params["hole_pitch_x"].value == 72.0


@pytest.mark.parametrize("param", [
    {"value": 5, "unit": "mm", "confidence": "measured"},              # no source
    {"value": 5, "unit": "mm"},                                        # no evidence level
    {"value": 5, "confidence": "planning"},                            # no unit
    {"value": "5", "unit": "mm", "confidence": "planning"},
])
def test_library_rejects_unsupported_numbers(param):
    with pytest.raises(LibraryError):
        parse_component({"id": "x", "name": "x", "category": "motor", "params": {"d": param}})


def request(**changes):
    data = json.loads((ROOT / "examples/wro_two_wheel.json").read_text(encoding="utf-8"))
    data.update(changes)
    return data


def test_job_time_limit_then_resume(tmp_path):
    first = runner.run_job(request(), tmp_path, time_limit=0, max_candidates=2, workers=1)
    assert first["status"] == "time_limit" and first["done"] == 0
    second = runner.run_job(request(), tmp_path, time_limit=600, max_candidates=2, workers=2)
    assert second["status"] == "completed" and second["done"] == 2 and second["best"]
    assert (tmp_path / "best" / "report.json").exists()
    third = runner.run_job(request(), tmp_path, time_limit=600, max_candidates=2, workers=1)
    assert [r["key"] for r in third["results"]] == [r["key"] for r in second["results"]]


def test_job_reports_missing_input_and_stops_early(tmp_path):
    data = request()
    del data["overrides"]["cytron-motion-2350-pro.board_thickness"]
    state = runner.run_job(data, tmp_path, max_candidates=4, workers=1)
    assert state["status"] == "needs_input" and state["done"] < 4 and state["best"] is None


@pytest.fixture()
def base_url(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "JOBS", tmp_path)
    instance = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=instance.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{instance.server_port}"
    instance.shutdown()
    instance.server_close()


def status_of(url, **options):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, **options), timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def test_server_serves_ui_and_library(base_url):
    for path in ("/", "/app.js", "/vendor/three.module.min.js", "/api/library", "/api/examples"):
        assert status_of(base_url + path) == 200, path


def test_server_rejects_foreign_origin_traversal_and_form_posts(base_url):
    assert status_of(base_url + "/api/library", headers={"Host": "evil.example"}) == 403
    assert status_of(base_url + "/api/jobs", data=b"{}", method="POST",
                     headers={"Content-Type": "text/plain"}) == 403
    assert status_of(base_url + "/api/jobs", data=b"{}", method="POST",
                     headers={"Content-Type": "application/json", "Origin": "http://evil.example"}) == 403
    assert status_of(base_url + "/..%2f..%2fserver.py") == 404
    assert status_of(base_url + "/../server.py") == 404
    assert status_of(base_url + "/api/jobs/../../x") == 404


def test_exporting_an_arm_writes_the_same_set_as_a_base(tmp_path):
    from mechstudio.jobs import worker

    request = json.loads((ROOT / "examples" / "arm_gripper_sg90.json").read_text(encoding="utf-8"))
    state = runner.run_job(request, tmp_path)
    worker.export(tmp_path, state["best"])
    out = tmp_path / f"export-{state['best']}"
    for name in ("bom.csv", "report.json", "plate.3mf", "assembly.md", "export_check.json"):
        assert (out / name).stat().st_size > 0, name
    assert json.loads((out / "export_check.json").read_text(encoding="utf-8"))["passed"]
