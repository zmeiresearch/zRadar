"""ADCPath jitter FIFO + decimator (radar_gw/adc_path.JitterFeed): the overrun flag means a lost sample, not the normal
one-cycle wait of a sample that arrives 3 cycles after the previous one (2026-12-26, board 1 read overrun = True with
every output bit-exact)."""
import random
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gw"), str(ROOT / "sim"), str(Path(__file__).resolve().parent)]

from migen import Module  # noqa: E402
from migen.sim import run_simulation  # noqa: E402
from radarsim import fixedpoint  # noqa: E402
from simutil import fragment_for_sim  # noqa: E402

from radar_gw.adc_path import JitterFeed  # noqa: E402
from radar_gw.decimator import COEF_BITS, IN_BITS, OUT_BITS, Decimator, coefficients  # noqa: E402


class _Pair(Module):
    def __init__(self):
        self.submodules.feed = f = JitterFeed(n_channels=1)
        self.submodules.dec = d = Decimator(coefficients(), n_channels=1)
        self.comb += [d.valid.eq(f.source.valid), f.source.ready.eq(d.ready), d.x[0].eq(f.source.x0)]


def _run(x, spacings):
    """Strobe sample i after spacings[i] cycles; returns (outputs, feed overflow, decimator overrun)."""
    dut = _Pair()
    outs, flags = [], {}

    def tb():
        for xi, sp in zip(x, spacings):
            for _ in range(sp - 1):
                yield dut.feed.valid.eq(0)
                yield
                if (yield dut.dec.out_valid):
                    outs.append((yield dut.dec.out[0]))
            yield dut.feed.valid.eq(1)
            yield dut.feed.x[0].eq(int(xi))
            yield
            if (yield dut.dec.out_valid):
                outs.append((yield dut.dec.out[0]))
        yield dut.feed.valid.eq(0)
        for _ in range(60):
            yield
            if (yield dut.dec.out_valid):
                outs.append((yield dut.dec.out[0]))
        flags["overflow"] = (yield dut.feed.overflow)
        flags["dec_overrun"] = (yield dut.dec.overrun)
    run_simulation(fragment_for_sim(dut), tb())
    return outs, flags


def _jittered(n, rng):
    """Receiver strobes as on hardware: the ideal time 4i, seen at 4i or 4i + 1 (crossing jitter): spacings 3, 4, 5."""
    t = [4 * i + rng.choice((0, 1)) for i in range(n)]
    return [t[0] + 1] + [b - a for a, b in zip(t, t[1:])]


def test_jitter_is_absorbed_and_not_flagged():
    rng = random.Random(3)
    n = 8 * 30 + 127
    x = [rng.randint(-2048, 2047) for _ in range(n)]
    sp = _jittered(n, rng)
    assert min(sp[1:]) == 3                                  # the case that set the old flag
    outs, flags = _run(x, sp)
    ref = list(fixedpoint.fir_decimate_fixed(np.asarray(x), np.asarray(coefficients()), 8, in_bits=IN_BITS,
                                             coef_bits=COEF_BITS, acc_bits=40, out_bits=OUT_BITS).y)
    assert outs == ref
    assert flags["dec_overrun"] == 1                      # the old flag: fires on a normal wait
    assert flags["overflow"] == 0                         # the new one: nothing lost


def test_too_fast_samples_set_overflow():
    rng = random.Random(4)
    n = 200
    x = [rng.randint(-2048, 2047) for _ in range(n)]
    _, flags = _run(x, [3] * n)                           # 33 % above the decimator's rate: the FIFO fills
    assert flags["overflow"] == 1


def test_clear_resets_overflow():
    dut = JitterFeed(n_channels=1, depth=2)
    seen = {}

    def tb():
        yield dut.source.ready.eq(0)
        for _ in range(4):                                 # fill and overflow
            yield dut.valid.eq(1)
            yield
        yield dut.valid.eq(0)
        yield
        seen["set"] = (yield dut.overflow)
        yield dut.clear.eq(1)
        yield
        yield dut.clear.eq(0)
        yield
        seen["cleared"] = (yield dut.overflow)
    run_simulation(fragment_for_sim(dut), tb())
    assert seen == {"set": 1, "cleared": 0}
