import base64
import json
import sys
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sensor_gui as gui

ROW = {"subnet": "198.51.100.0/24", "w": 1797962460, "proba": 0.791802654364864, "alarm": 1, "has_history": True,
       "n_unique_dst": 7, "n_unique_src": 1, "total_pkts": 20314, "n_flows": 19924,
       "scored_at": "2026-12-22T18:04:31.615522+00:00", "threshold": 0.5833}


def test_describe():
    status, title, text = gui.describe(ROW)
    assert (status, title) == ("alarm", "Terindikasi carpet bombing")
    for part in ("23-12-2026 pukul 01:01\u201301:02 WIB", "7 host tujuan", "1 alamat sumber", "20.314 paket", "0,7918", "0,5833"):
        assert part in text
    assert gui.describe({**ROW, "alarm": 0, "has_history": False})[0] == "warmup"
    assert gui.describe({**ROW, "alarm": 0, "proba": 0.2})[0] == "clear"


def test_read_rows_newest_first_and_skips_broken(tmp_path, monkeypatch):
    path = tmp_path / "scores.jsonl"
    assert gui.read_rows(path, 5) == []
    lines = [json.dumps({**ROW, "w": ROW["w"] + 60 * i}) for i in range(5)]
    path.write_text("\n".join([*lines, "[]", "{}", lines[0][:40]]))
    assert [r["w"] - ROW["w"] for r in gui.read_rows(path, 3)] == [240, 180, 120]
    monkeypatch.setattr(gui, "TAIL_BYTES", 2 * len(lines[0]))
    assert len(gui.read_rows(path, 9)) == 1


@pytest.fixture
def url(tmp_path, monkeypatch):
    monkeypatch.setattr(gui, "service_state", lambda name: "active")
    for name in ("scores", "alerts"):
        (tmp_path / f"{name}.jsonl").write_text(json.dumps(ROW) + "\n")
    with gui.Server(("127.0.0.1", 0), tmp_path, "rahasia") as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_port}"
        server.shutdown()


def get(url, password):
    token = base64.b64encode(f"admin:{password}".encode()).decode()
    return urlopen(Request(url, headers={"Authorization": f"Basic {token}"}), timeout=5)


def test_http(url):
    with get(url + "/api/status", "rahasia") as response:
        data = json.load(response)
    assert data["alerts"][0]["status"] == data["scores"][0]["status"] == "alarm"
    with get(url + "/", "rahasia") as response:
        assert b"RN-D39" in response.read()
    for path, password, code in (("/", "salah", 401), ("/api/status", "salah", 401), ("/../scores.jsonl", "rahasia", 404)):
        with pytest.raises(HTTPError) as error:
            get(url + path, password)
        assert error.value.code == code
