"""G4 decimator bit-exact against the simulator's golden reference (sim/radarsim/fixedpoint.fir_decimate_fixed)."""
import random
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gw"), str(ROOT / "sim")]

from migen.sim import run_simulation  # noqa: E402
from radarsim import fixedpoint  # noqa: E402

from radar_gw.decimator import COEF_BITS, IN_BITS, OUT_BITS, Decimator, coefficients  # noqa: E402


def _run(xs, gaps, restart_at=None):
    h = coefficients()
    dut = Decimator(h, n_channels=len(xs))
    outs = [[] for _ in xs]
    sats = []

    def tb():
        n = len(xs[0])
        i = 0
        cyc = 0
        while i < n or cyc < 40:
            if i < n and gaps[i] == 0:
                if restart_at is not None and i == restart_at:
                    yield dut.start.eq(1)
                    yield
                    yield dut.start.eq(0)
                yield dut.valid.eq(1)
                for ch in range(len(xs)):
                    yield dut.x[ch].eq(int(xs[ch][i]))
                i += 1
                gaps_left = 0
            else:
                yield dut.valid.eq(0)
                if i < n:
                    gaps[i] -= 1
                else:
                    cyc += 1
            yield
            if (yield dut.out_valid):
                for ch in range(len(xs)):
                    outs[ch].append((yield dut.out[ch]))
                sats.append((yield dut.sat[0]))
        yield dut.valid.eq(0)
    run_simulation(dut, tb())
    return h, outs, sats


def _ref(h, x):
    return fixedpoint.fir_decimate_fixed(np.asarray(x), np.asarray(h), 8, in_bits=IN_BITS, coef_bits=COEF_BITS,
                                         acc_bits=40, out_bits=OUT_BITS).y


def test_bit_exact_two_channels_with_jitter():
    rng = random.Random(7)
    n = 8 * 40 + 127
    x0 = [rng.randint(-2048, 2047) for _ in range(n)]                       # full-scale noise (saturates sometimes)
    t = np.arange(n)
    x1 = list(np.round(1500 * np.sin(2 * np.pi * 0.01 * t) + rng.gauss(0, 1)).astype(int).clip(-2048, 2047))
    gaps = [3 + rng.choice([0, 0, 0, 1, 2]) for _ in range(n)]              # 4 cycles per sample (the real rate) or more
    gaps[0] = 1
    h, outs, _ = _run([x0, x1], gaps)
    for ch, x in enumerate((x0, x1)):
        ref = list(_ref(h, x))
        assert outs[ch] == ref, (ch, len(outs[ch]), len(ref))


def test_restart_counts_from_the_new_start():
    rng = random.Random(3)
    n1, n2 = 200, 8 * 20 + 127
    x = [rng.randint(-1500, 1500) for _ in range(n1 + n2)]
    gaps = [3] * (n1 + n2)
    gaps[0] = 1
    h, outs, _ = _run([x], gaps, restart_at=n1)
    first = list(_ref(h, x[:n1]))
    second = list(_ref(h, x[n1:]))
    assert outs[0] == first + second
