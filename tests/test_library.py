"""User parts: add, override, delete, STEP import and the HTTP interface."""
import base64
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from mechstudio.app import server
from mechstudio.cad import kernel
from mechstudio.library import step_import, store


@pytest.fixture(autouse=True)
def own_parts(tmp_path, monkeypatch):
    monkeypatch.setenv("MECHSTUDIO_USER_DIR", str(tmp_path / "parts"))


def part(**changes):
    data = {"id": "my-board", "name": "自作基板", "category": "sensor",
            "params": {n: {"value": v, "unit": "mm", "confidence": "planning"}
                       for n, v in (("length_x", 20), ("length_y", 12), ("height", 5))}}
    data.update(changes)
    return data


def test_add_override_and_delete():
    store.save_component(part())
    assert store.origins()["my-board"] == "user" and store.load_library()["my-board"].params["length_x"].value == 20
    shipped = json.loads((store.DEFAULT_DIR / "tamiya-54994.json").read_text(encoding="utf-8"))
    shipped["name"] = "changed"
    store.save_component(shipped)
    assert store.origins()["tamiya-54994"] == "override" and store.load_library()["tamiya-54994"].name == "changed"
    store.delete_component("tamiya-54994")
    assert store.load_library()["tamiya-54994"].name != "changed"
    store.delete_component("my-board")
    assert "my-board" not in store.load_library()


@pytest.mark.parametrize("bad", [
    {"id": "../escape"}, {"id": "con"}, {"category": "rocket"},
    {"params": {"height": {"value": -1, "unit": "mm", "confidence": "planning"}}},
    {"params": {"height": {"value": 3, "unit": "mm", "confidence": "measured"}}},     # no source
])
def test_invalid_part_is_not_written(bad):
    with pytest.raises(store.LibraryError):
        store.save_component(part(**bad))
    assert not list(store.user_dir().glob("*"))


def test_shipped_part_cannot_be_deleted():
    with pytest.raises(store.LibraryError):
        store.delete_component("tamiya-54994")


def board_step(path):
    holes = [kernel.cylinder((x, y, -1), (0, 0, 1), 1.6, 4) for x in (5, 35) for y in (4, 26)]
    kernel.write_step(kernel.cut(kernel.box(0, 0, 0, 40, 30, 1.6), holes), path)


def test_step_import_reads_outline_and_hole_pattern(tmp_path):
    board_step(tmp_path / "b.step")
    found = step_import.draft(str(tmp_path / "b.step"), "b.step")
    assert found["size"] == pytest.approx([40, 30, 1.6], abs=1e-3)
    assert found["pattern"]["hole_pitch_x"]["value"] == pytest.approx(30)
    assert found["pattern"]["hole_pitch_y"]["value"] == pytest.approx(22)
    assert found["pattern"]["hole_diameter"]["value"] == pytest.approx(3.2)
    assert found["params"]["length_x"]["confidence"] == "drawing_reading"


def test_http_interface(tmp_path):
    web = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{web.server_port}/api/library"

    def post(path, body):
        request = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=200) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    try:
        assert post("", {"component": part()}) == (200, {"id": "my-board"})
        with urllib.request.urlopen(base, timeout=30) as response:
            listed = {c["id"]: c for c in json.load(response)}
        assert listed["my-board"]["origin"] == "user"
        assert post("", {"component": part(category="rocket")})[0] == 400
        assert post("/delete", {"id": "tamiya-54994"})[0] == 400
        assert post("/delete", {"id": "my-board"})[0] == 200
        board_step(tmp_path / "b.step")
        data = base64.b64encode((tmp_path / "b.step").read_bytes()).decode()
        status, found = post("/import", {"filename": "..\\b.step", "data": data})
        assert status == 200 and found["size"] == pytest.approx([40, 30, 1.6], abs=1e-3)
        assert post("/import", {"filename": "x.step", "data": base64.b64encode(b"hello").decode()})[0] == 400
    finally:
        web.shutdown()
        web.server_close()
