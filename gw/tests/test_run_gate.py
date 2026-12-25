"""ADCPath per-run gating (radar_gw/adc_path.RunGate) against the unregistered form it replaced (2026-12-25):
fwd = out_valid & ~start & ((n_out == 0) | (outcnt < n_out)) (an output in the start cycle belongs to the previous
run: dropped), outcnt cleared by start and counting outputs, first_pending set by
start and cleared by the first forwarded output. Random outputs and starts, n_out constant per run (a change of n_out acts
one cycle later by design)."""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "gw"))

from migen import Module, Signal  # noqa: E402
from migen.sim import run_simulation  # noqa: E402

from radar_gw.adc_path import RunGate  # noqa: E402


class _Top(Module):
    def __init__(self, n_out):
        self.out_valid, self.start = Signal(), Signal()
        self.n_out = Signal(16, reset=n_out)
        self.submodules.g = RunGate(self.out_valid, self.start, self.n_out)


@pytest.mark.parametrize("n_out", [0, 1, 3, 7])
def test_matches_unregistered_gating(n_out):
    rng = random.Random(n_out)
    top = _Top(n_out)
    mism = []

    def gen():
        outcnt, first = 0xFFFF, 0       # model state (old logic; exhausted until the first start)
        for cyc in range(3000):
            ov = int(rng.random() < 0.25)
            st = int(rng.random() < 0.02)
            yield top.out_valid.eq(ov)
            yield top.start.eq(st)
            yield                        # inputs visible to the design this cycle
            exp_fwd = ov & (1 - st) & int(n_out == 0 or outcnt < n_out)
            got_fwd, got_first = (yield top.g.fwd), (yield top.g.first_pending)
            if (got_fwd, got_first) != (exp_fwd, first):
                mism.append((cyc, ov, st, (got_fwd, got_first), (exp_fwd, first)))
            # model update at the clock edge
            if st:
                outcnt, first = 0, 1
            elif ov:
                outcnt = min(outcnt + 1, 0xFFFF)     # saturating
                if exp_fwd:
                    first = 0

    run_simulation(top, gen())
    assert not mism, mism[:5]
