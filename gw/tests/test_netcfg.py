"""NetConfig: build defaults active after configuration; staged IP/MAC take effect only on apply, both in the same cycle."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gw"))

from migen.sim import run_simulation  # noqa: E402

from radar_gw.netcfg import NetConfig, parse_mac  # noqa: E402


def test_parse_mac():
    assert parse_mac("10:e2:d5:00:00:02") == 0x10E2D5000002
    assert parse_mac("10-E2-D5-00-00-0A") == 0x10E2D500000A
    assert parse_mac("0x10e2d5000003") == 0x10E2D5000003
    with pytest.raises(ValueError):
        parse_mac("10:e2:d5:00:00")


def test_defaults_staging_and_apply():
    dut = NetConfig("192.168.1.50", 0x10E2D5000001)
    res = {}

    def gen():
        yield
        res["default"] = ((yield dut.ip_address), (yield dut.mac_address), (yield dut.active_ip.status))
        # stage a new IP and only half of a new MAC (as a multi-word CSR write in progress): nothing changes yet
        yield dut.ip.storage.eq(0x0A000032)
        yield dut.mac.storage.eq(0x10E2D5000001 | 0xFF << 24)
        for _ in range(3):
            yield
        res["staged"] = ((yield dut.ip_address), (yield dut.mac_address))
        yield dut.mac.storage.eq(0x10E2D5FF0002)
        yield dut.apply.fields.apply.eq(1)
        yield
        yield dut.apply.fields.apply.eq(0)
        yield
        res["applied"] = ((yield dut.ip_address), (yield dut.mac_address), (yield dut.active_mac.status))

    run_simulation(dut, gen())
    assert res["default"] == (0xC0A80132, 0x10E2D5000001, 0xC0A80132)
    assert res["staged"] == (0xC0A80132, 0x10E2D5000001)
    assert res["applied"] == (0x0A000032, 0x10E2D5FF0002, 0x10E2D5FF0002)
