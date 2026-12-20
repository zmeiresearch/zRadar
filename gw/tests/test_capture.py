"""G4 raw capture: arm from sys, samples written in ref, read back over the wishbone bus (depth reduced to 16)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gw"), str(Path(__file__).resolve().parent)]

from migen import ClockDomain, Module, Signal  # noqa: E402
from migen.sim import run_simulation  # noqa: E402

from radar_gw.capture import RawCapture  # noqa: E402
from simutil import fragment_for_sim  # noqa: E402

DEPTH = 16


class Top(Module):
    def __init__(self):
        self.clock_domains.cd_sys = ClockDomain("sys")
        self.clock_domains.cd_ref = ClockDomain("ref")
        self.valid = Signal()
        self.data = [Signal((12, True), name=f"d{i}") for i in range(8)]
        self.submodules.cap = RawCapture(self.valid, self.data, depth=DEPTH)


def _val(n, ch):
    return ((n * 37 + ch * 5) % 4096) - 2048          # signed 12-bit, both signs


def test_capture_and_readback():
    top = Top()
    cap = top.cap
    got = {}

    def ref_gen():
        n = 0
        for cyc in range(600):
            if cyc % 4 == 0:
                yield top.valid.eq(1)
                for ch in range(8):
                    yield top.data[ch].eq(_val(n, ch))
                n += 1
            else:
                yield top.valid.eq(0)
            yield

    def sys_gen():
        for _ in range(10):
            yield
        yield cap.ctrl.fields.arm.eq(1)
        yield
        yield cap.ctrl.fields.arm.eq(0)
        for _ in range(150):
            yield
        words = []
        for a in range(4 * DEPTH):
            words.append((yield from cap.bus.read(a)))
        got["words"] = words

    run_simulation(fragment_for_sim(top), {"sys": sys_gen(), "ref": ref_gen()}, clocks={"sys": 50, "ref": 20})
    w = got["words"]
    # find the first captured sample index from pair 0 (capture starts at an arbitrary sample after arming)
    lo0 = w[0] & 0xFFFF
    lo0 = lo0 - 65536 if lo0 >= 32768 else lo0
    n0 = next(n for n in range(200) if _val(n, 0) == lo0)
    for pair in range(4):
        for k in range(DEPTH):
            word = w[pair * DEPTH + k]
            lo, hi = word & 0xFFFF, word >> 16
            lo, hi = (lo - 65536 if lo >= 32768 else lo), (hi - 65536 if hi >= 32768 else hi)
            assert (lo, hi) == (_val(n0 + k, 2 * pair), _val(n0 + k, 2 * pair + 1)), (pair, k)
