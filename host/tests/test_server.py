"""radard (UI phase U0) against the simulated carrier: API, commands, WebSocket, lock file; simulator vs the drivers."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from radarhost import adc  # noqa: E402
from radarhost.afe5801 import AFE5801  # noqa: E402
from radarhost.board import Board  # noqa: E402
from radarhost.regs import Regs  # noqa: E402
from radarhost.server import lock  # noqa: E402
from radarhost.server.app import create_app  # noqa: E402
from radarhost.server.device import CarrierDevice  # noqa: E402
from radarhost.simboard import SIM_CSR, SimTransport  # noqa: E402
from radarhost.slot import Slot  # noqa: E402


def _regs(seed=0):
    return Regs(SimTransport(seed=seed), SIM_CSR)


@pytest.fixture
def client():
    dev = CarrierDevice(_regs(), "simulated carrier")
    dev.connect()
    with TestClient(create_app(dev, poll_s=0.05)) as c:
        yield c


def test_sim_answers_the_drivers():
    regs = _regs(seed=3)
    b = Board(regs)
    b.check()
    assert b.clocks()["ref_locked"]
    assert Slot(regs, 3).read_id() == {"type": 1, "rev": 3, "serial": 1}
    assert abs(Slot(regs, 1).temperature() - 28.7) < 0.01
    with pytest.raises(IOError):
        Slot(regs, 2).read_id()                                   # empty slot: no ACK
    afe = AFE5801(regs)
    rep = adc.bringup(regs, afe)
    assert rep["align"]["lsb_first"] == 1 and rep["spi_readback"][1] == rep["spi_readback"][2]
    r = adc.reset_clocks(b, afe, (0, 7))
    assert 0.02 < r["ref_back_s"] < 0.2 and b.clocks()["ref_losses"] == 1 and not b.ref_lost()


def test_info_lists_typed_commands(client):
    info = client.get("/api/info").json()
    assert info["kind"] == "carrier" and info["slots"] == [1, 2, 3]
    names = {c["name"]: c for c in info["commands"]}
    assert {"slot.reset", "clock.ad9508_reset", "afe.bringup"} <= set(names)
    assert names["slot.reset"]["confirm"] and "slot" in names["slot.reset"]["args"]["properties"]
    assert "/api/slot/reset" in client.get("/openapi.json").json()["paths"]


def test_state_has_cards_and_clocks(client):
    st = client.get("/api/state").json()
    assert st["link"]["ok"] and st["clocks"]["ref_locked"]
    assert st["slots"]["3"]["id"]["name"] == "LO" and st["slots"]["1"]["temp_c"] == 28.7
    assert st["slots"]["2"]["present"] is False and st["slots"]["2"]["id"] is None


def test_commands_and_errors(client):
    r = client.post("/api/afe/bringup", json={"channels": [7, 5], "gain": 13})
    assert r.status_code == 200 and r.json()["result"]["align"]["lsb_first"] == 1
    r = client.post("/api/slot/reset", json={"slot": 3, "reprogram": True})
    assert r.json()["result"] == {"board_type": 1, "lmx_locked": True}
    r = client.post("/api/slot/reset", json={"slot": 2})
    assert r.status_code == 409 and "no card" in r.json()["error"]
    assert client.post("/api/slot/gpio", json={"slot": 9, "pin": 0, "value": True}).status_code == 422
    r = client.post("/api/clock/ad9508_reset", json={})
    assert r.status_code == 200
    ev = client.get("/api/events").json()
    assert [e["cmd"] for e in ev][-4:] == ["afe.bringup", "slot.reset", "slot.reset", "clock.ad9508_reset"]
    assert ev[-2]["ok"] is False


def test_recovery_needs_afe_setup(client):
    r = client.post("/api/clock/ad9508_reset", json={"recover": True})
    assert r.status_code == 409 and "AFE" in r.json()["error"]


def test_websocket_hello_state_command_event(client):
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["t"] == "hello" and hello["info"]["kind"] == "carrier"
        ws.send_json({"t": "cmd", "id": 7, "name": "board.leds", "args": {"usr0": True}})
        seen = set()
        for _ in range(50):
            m = ws.receive_json()
            seen.add(m["t"])
            if m["t"] == "reply":
                assert m["id"] == 7 and m["ok"]
            if {"reply", "event", "state"} <= seen:
                break
        assert {"reply", "event", "state"} <= seen


def test_lock_file(tmp_path):
    p = tmp_path / "radard.lock"
    assert lock.holder(p) is None
    lock.acquire("http://x:8180", "sim", p)
    assert lock.holder(p)["pid"] == os.getpid()
    p.write_text('{"pid": 999999999, "url": "u", "target": "t"}')     # stale: process gone
    assert lock.holder(p) is None
    lock.acquire("http://x:8180", "sim", p)
    lock.release(p)
    assert not p.exists()


# --- U2: live run, recording and replay through radard (simulated stream over UDP loopback, ~2 frames/s) -------------
def _free_udp_port():
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _wait(cond, timeout=20.0):
    import time
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        v = cond()
        if v:
            return v
        time.sleep(0.1)
    raise AssertionError("timed out")


@pytest.fixture
def run_client(tmp_path):
    dev = CarrierDevice(_regs(), "simulated carrier", rec_dir=tmp_path)
    dev.connect()
    with TestClient(create_app(dev, poll_s=0.2)) as c:
        yield c
        c.post("/api/run/stop", json={})
        c.post("/api/replay/stop", json={})


def test_live_run_record_and_replay(run_client):
    c = run_client
    r = c.post("/api/run/start", json={"udp_port": _free_udp_port()})
    assert r.status_code == 200 and r.json()["result"]["dst"] == "127.0.0.1"
    assert c.post("/api/replay/start", json={"name": "x"}).status_code == 409            # busy
    st = _wait(lambda: (s := c.get("/api/state").json()["run"])["frames_processed"] >= 2 and s)
    assert st["mode"] == "live" and st["assembler"]["lost"] == 0 and st["last"]["ok"]
    ranges = sorted(d["range_m"] for d in st["last"]["detections"])
    assert ranges and 20 < ranges[0] < 32                                                 # the walker at 22-28 m
    assert c.post("/api/record/start", json={"name": "t1", "max_frames": 2}).status_code == 200
    _wait(lambda: c.get("/api/state").json()["run"]["saved"])
    r = c.post("/api/run/stop", json={})
    assert r.status_code == 200 and r.json()["result"]["saved"].endswith("t1.npz")
    _wait(lambda: c.get("/api/state").json()["run"]["mode"] is None, 3.0)     # /api/state is the poller's latest snapshot
    assert [x["name"] for x in c.post("/api/record/list", json={}).json()["result"]] == ["t1"]
    r = c.post("/api/replay/start", json={"name": "t1", "speed": 0, "loop": False})
    assert r.status_code == 200 and r.json()["result"]["frames"] == 2
    st = _wait(lambda: (s := c.get("/api/state").json()["run"])["mode"] is None and s["frames_processed"] == 2 and s)
    assert sorted(d["range_m"] for d in st["last"]["detections"])[0] < 32


def test_record_needs_live_run_and_safe_names(run_client):
    c = run_client
    assert c.post("/api/record/start", json={}).status_code == 409
    r = c.post("/api/replay/start", json={"name": "../etc/passwd"})
    assert r.status_code == 422 and "letters" in r.json()["error"]


# --- U3: binary plot messages ------------------------------------------------------------------------------------------
def test_pack_unpack_alignment():
    import numpy as np
    from radarhost.server.plots import pack, unpack
    a, b = np.arange(7, dtype=np.uint8), np.linspace(0, 1, 5, dtype=np.float32)
    msg = pack({"kind": "x", "note": "é"}, [("a", a), ("b", b)])
    hdr, arr = unpack(msg)
    assert hdr["kind"] == "x" and all(p["offset"] % 8 == 0 for p in hdr["parts"])
    assert np.array_equal(arr["a"], a) and np.array_equal(arr["b"], b)


def test_raw_capture_command_and_plot(client):
    import numpy as np
    from radarhost.server.plots import unpack
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"t": "sub", "raw": True})
        r = client.post("/api/capture/raw", json={})
        assert r.status_code == 200
        summ = {x["ch"]: x for x in r.json()["result"]}
        assert abs(summ[7]["peak_hz"] - 0.55e6) < 10e3 and summ[7]["peak_dbfs"] > -20 and summ[1]["rms"] < 2
        for _ in range(50):
            m = ws.receive()
            if m.get("bytes"):
                hdr, arr = unpack(m["bytes"])
                break
        assert hdr["kind"] == "raw" and arr["samples"].shape == (8, 4096) and arr["spectrum"].shape == (8, 2049)
        assert [x["ch"] for x in hdr["summary"]] == list(range(1, 9))
        k = int(np.argmax(arr["spectrum"][6, 3:])) + 3
        assert abs(k * 25e6 / 4096 - 0.55e6) < 10e3


def test_rd_plot_only_for_subscribers(run_client):
    from radarhost.server.plots import unpack
    c = run_client
    with c.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"t": "sub", "rd_hz": 5})
        c.post("/api/run/start", json={"udp_port": _free_udp_port()})
        hdr = None
        for _ in range(400):
            m = ws.receive()
            if m.get("bytes"):
                hdr, arr = unpack(m["bytes"])
                break
        assert hdr and hdr["kind"] == "rd" and arr["rd"].shape == (256, 256) and arr["profile"].shape == (256,)
        assert hdr["range_m"][0] == 0 and 370 < hdr["range_m"][1] < 380 and hdr["db_hi"] > hdr["db_lo"]
        assert hdr["dets"] and all(0 <= d[0] < 256 and 0 <= d[1] < 256 for d in hdr["dets"])
