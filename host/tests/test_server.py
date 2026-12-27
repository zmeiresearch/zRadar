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
