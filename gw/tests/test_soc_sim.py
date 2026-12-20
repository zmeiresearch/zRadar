"""G0 gateware (+ G1 without SYSCLK25) in migen simulation: UARTbone frames from the host encoder (host/radarhost/uartbone.py) into the RX pin,
replies decoded from the TX pin; registers by name from the csr.csv of the same build."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gw"), str(ROOT / "host")]

from litex.build.generic_platform import Pins, Subsignal  # noqa: E402
from litex.build.generic_platform import GenericPlatform  # noqa: E402
from litex.soc.integration import export  # noqa: E402
from migen import Constant  # noqa: E402
from migen.sim import run_simulation  # noqa: E402

from radar_gw.housekeeping import API_VERSION, MAGIC  # noqa: E402
from radar_gw.soc import RadarSoC  # noqa: E402
from radarhost import uartbone  # noqa: E402
from radarhost.regs import load_csr  # noqa: E402

CLK = 1e6 * 16     # simulated sys clock; UART at CLK / 16 keeps the bit time short
BAUD = 1_000_000
BIT = int(CLK / BAUD)

_io = [("sys_clk", 0, Pins(1)), ("serial", 0, Subsignal("tx", Pins(1)), Subsignal("rx", Pins(1))),
       ("user_led", 0, Pins(1)), ("user_led", 1, Pins(1)), ("user_led_n", 0, Pins(1)), ("btn_reset_n", 0, Pins(1)),
       ("pg_all", 0, Pins(1)), ("sync_tps", 0, Pins(1)), ("sync_6v5", 0, Pins(1)), ("ad9508_reset_n", 0, Pins(1)),
       ("ad9508_sync_n", 0, Pins(1))]


class _Plat(GenericPlatform):
    def __init__(self):
        GenericPlatform.__init__(self, "SIM", _io)
        self.variant = "carrier"


@pytest.fixture(scope="module")
def soc_and_map(tmp_path_factory):
    plat = _Plat()
    soc = RadarSoC(plat, sys_clk_freq=CLK, uart_baud=BAUD, git_hash=0xDEADBEEF, dirty=1, sim=True)
    out = tmp_path_factory.mktemp("gw")
    soc.finalize()
    (out / "csr.csv").write_text(export.get_csr_csv(csr_regions=soc.csr_regions, constants=soc.constants,
                                                    mem_regions=soc.mem_regions))
    pads = {name: plat.lookup_request(name, 0) for name in
            ("serial", "user_led", "btn_reset_n", "pg_all", "sync_tps", "sync_6v5", "ad9508_reset_n")}
    pads["user_led1"] = plat.lookup_request("user_led", 1)
    pads["btn_reset_n"].reset = Constant(1)           # pulled up on the board (R505 10 k): released from time zero
    pads["serial"].rx.reset = Constant(1)
    return soc, pads, load_csr(out / "csr.csv")[0]


def _send(rx, data):
    for byte in data:
        for bit in [0] + [(byte >> i) & 1 for i in range(8)] + [1]:
            yield rx.eq(bit)
            for _ in range(BIT):
                yield


def _recv(tx, n, timeout=200_000):
    out = []
    for _ in range(n):
        t = 0
        while (yield tx):
            yield
            t += 1
            assert t < timeout, "no reply"
        for _ in range(BIT + BIT // 2):
            yield
        byte = 0
        for i in range(8):
            byte |= (yield tx) << i
            for _ in range(BIT):
                yield
        out.append(byte)
    return bytes(out)


def test_g0_registers_over_uartbone(soc_and_map):
    soc, pads, regs = soc_and_map
    ser = pads["serial"]
    seen = {}

    def tb():
        yield pads["btn_reset_n"].eq(1)
        yield ser.rx.eq(1)
        yield pads["pg_all"].eq(1)
        for _ in range(50):
            yield

        def read(name):
            yield from _send(ser.rx, uartbone.encode_read(regs[name].addr))
            return uartbone.decode_words((yield from _recv(ser.tx, 4)))[0]

        def write(name, v):
            yield from _send(ser.rx, uartbone.encode_write(regs[name].addr, [v]))
            for _ in range(20):
                yield

        seen["magic"] = yield from read("hk_magic")
        seen["api"] = yield from read("hk_api")
        seen["git"] = yield from read("hk_git_hash")
        seen["dirty"] = yield from read("hk_dirty")
        seen["status_pg"] = yield from read("hk_status")
        yield from write("hk_scratch", 0xCAFEF00D)
        seen["scratch"] = yield from read("hk_scratch")
        yield from write("hk_leds", 0b10)
        seen["leds_pins"] = (yield pads["user_led"]) | ((yield pads["user_led1"]) << 1)
        yield pads["btn_reset_n"].eq(0)           # press
        for _ in range(20):
            yield
        seen["status_btn"] = yield from read("hk_status")
        yield pads["btn_reset_n"].eq(1)
        for _ in range(20):
            yield
        seen["presses"] = yield from read("hk_btn_presses")
        # G1 without SYSCLK25 (the 'ref' domain is not clocked here): enabling the sync must leave the idle levels
        yield from write("clk_ctrl", 0b11)
        for _ in range(200):
            yield
        seen["clk_status"] = yield from read("clk_status")
        seen["sync_tps"] = yield pads["sync_tps"]
        seen["sync_6v5"] = yield pads["sync_6v5"]
        seen["ad9508_reset_n"] = yield pads["ad9508_reset_n"]

    run_simulation(soc, tb(), clocks={"sys": 10})
    assert seen["magic"] == MAGIC and seen["api"] == API_VERSION
    assert seen["git"] == 0xDEADBEEF and seen["dirty"] == 1
    assert seen["scratch"] == 0xCAFEF00D
    assert seen["leds_pins"] == 0b10
    assert seen["status_pg"] == 0b10                  # PG_ALL high, button released
    assert seen["status_btn"] == 0b11 and seen["presses"] == 1
    assert (seen["sync_tps"], seen["sync_6v5"], seen["ad9508_reset_n"]) == (1, 0, 1)
    assert seen["clk_status"] & 0b1111 == 0               # no ref lock, no ref activity, neither sync running
