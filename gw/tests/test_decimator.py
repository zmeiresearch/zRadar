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


def test_run_gate_forwards_only_the_new_run():
    """Decimator + adc_path.RunGate on the decimator's run_start: after a restart the forwarded outputs are exactly the new
    run's, the first one flagged, at every restart phase. Board 1, 2026-12-25: gated on the raw start, an output of the old
    run finishing just after it was forwarded as the new run's first (the whole chirp shifted by one output)."""
    from migen import Module, Signal
    from radar_gw.adc_path import RunGate
    rng = random.Random(5)
    n2 = 8 * 12 + 127
    for n1 in range(200, 208):                       # restart at every phase of the 8-sample output period
        x = [rng.randint(-1500, 1500) for _ in range(n1 + n2)]
        h = coefficients()
        second = [int(v) for v in _ref(h, x[n1:])]

        class Top(Module):
            def __init__(self):
                self.submodules.dec = Decimator(h, n_channels=1)
                self.n_out = Signal(16, reset=len(second))
                self.submodules.gate = RunGate(self.dec.out_valid, self.dec.run_start, self.n_out)
        top = Top()
        dec, gate = top.dec, top.gate
        fwd = []

        def tb():
            for i, v in enumerate(x):
                if i == n1:
                    yield dec.start.eq(1)
                yield dec.valid.eq(1)
                yield dec.x[0].eq(v)
                for k in range(4):                   # one sample per 4 cycles, as on hardware
                    yield
                    if k == 0:
                        yield dec.start.eq(0)
                        yield dec.valid.eq(0)
                    if (yield gate.fwd):
                        fwd.append(((yield dec.out[0]), (yield gate.first_pending)))
            yield dec.valid.eq(0)
            for _ in range(60):
                yield
                if (yield gate.fwd):
                    fwd.append(((yield dec.out[0]), (yield gate.first_pending)))

        run_simulation(top, tb())
        got = [v for v, _ in fwd]
        assert got == second, (n1, got[:3], second[:3])     # nothing before the run (no start yet), nothing stale
        assert fwd[0][1] == 1 and all(f == 0 for _, f in fwd[1:]), n1
