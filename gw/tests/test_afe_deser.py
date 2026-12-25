"""G3 LVDS deserializer in migen simulation: an AFE serializer model (12 bits MSB first, 2 bits per DCLK cycle, FCLK lane
0xFC0, lanes D1/D2/D7 inverted as routed) at an arbitrary bit phase; the host-style alignment search finds the offset with
FCLK = 0xFC0, then the ramp pattern checker sees no errors and the words decode (inversion undone). dclk 150 MHz = 20 units,
ref 100 MHz = 30 units."""
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gw"))

from migen import ClockDomain, Module, Signal  # noqa: E402
from migen.sim import run_simulation  # noqa: E402

from radar_gw.afe import FCLK_WORD, N_LANES, Deser  # noqa: E402

INVERTED = (0, 1, 6)
INV_MASK = sum(1 << i for i in INVERTED)


def lane_bits(lane, n_words, phase):
    """Bit stream (time order) of one lane: `phase` junk bits, then words MSB first."""
    out = [1, 0, 1, 1, 0, 0, 1, 0, 1, 1, 1][:phase]
    for k in range(n_words):
        w = FCLK_WORD if lane == 8 else (100 * lane + k) & 0xFFF
        out += [(w >> (11 - b)) & 1 for b in range(12)]
    if lane in INVERTED:
        out = [1 - b for b in out]
    return out


class Top(Module):
    def __init__(self):
        self.clock_domains.cd_dclk = ClockDomain("dclk")
        self.clock_domains.cd_ref = ClockDomain("ref")
        self.bits = [Signal(2, name=f"b{i}") for i in range(N_LANES)]
        self.submodules.d = Deser(self.bits, invert_default=INV_MASK)


def _sim(phase, n_words=320, inject_error_at=None, start=None):   # long enough for the 12-step search + 400 checked cycles
    top = Top()
    d = top.d
    if start is not None:                            # arbitrary dclk start-up state (no reset in that domain)
        rng = random.Random(start)
        ph_c, sel_c, lanes = d._dclk_state
        ph_c.reset, sel_c.reset = rng.randrange(6), rng.randrange(2)
        for ph_l, sel_x in lanes:
            ph_l.reset, sel_x.reset = rng.randrange(6), rng.randrange(2)
    streams = [lane_bits(i, n_words, phase) for i in range(N_LANES)]
    if inject_error_at is not None:
        streams[3][inject_error_at] ^= 1
    res = {}

    def dclk_gen():
        n = len(streams[0]) // 2
        for c in range(n):
            for i in range(N_LANES):
                yield top.bits[i].eq(streams[i][2 * c] | (streams[i][2 * c + 1] << 1))   # Q0 = earlier bit
            yield

    def ref_gen():
        def wait(n):
            for _ in range(n):
                yield
        yield from wait(30)
        found = []
        for off in range(12):                        # host alignment search
            yield d.cfg.storage.eq((INV_MASK << 9) | off)
            yield from wait(40)
            if (yield d.fclk.status) == FCLK_WORD:
                found.append(off)
        res["found"] = found
        if found:
            yield d.cfg.storage.eq((INV_MASK << 9) | found[0])
            yield d.pattern.storage.eq(1)            # ramp
            yield d.clear.storage.eq(1)
            yield from wait(20)
            yield d.clear.storage.eq(0)
            yield from wait(400)
            res["errors"], res["words"] = [], []
            for i in range(8):
                res["errors"].append((yield d._errors[i].status))
                res["words"].append((yield d._lane_word[i].status))

    run_simulation(top, {"dclk": dclk_gen(), "ref": ref_gen()}, clocks={"dclk": 20, "ref": 30})
    return res


def test_alignment_and_ramp_any_phase():
    for phase in (0, 5, 11):
        r = _sim(phase)
        assert len(r["found"]) == 1, (phase, r["found"])
        assert r["errors"] == [0] * 8, (phase, r["errors"])
        # each lane counts up from 100 * lane: the low bits identify the lane, inversion is undone
        assert [(w - 100 * i) & 0xFFF < 320 for i, w in enumerate(r["words"])] == [True] * 8


def test_error_counter_sees_a_flipped_bit():
    r = _sim(3, inject_error_at=12 * 180 + 3 + 5)   # one bit in a late word of lane 3 (inside the checked span)
    assert r["errors"][3] >= 1 and sum(r["errors"][i] for i in range(8) if i != 3) == 0


def test_lanes_capture_together_from_any_start_state():
    """Board 1, 2026-12-25: per-lane phase counters aligned only by their initial values started out of step on hardware.
    The receiver must align itself whatever the dclk flip-flops start with."""
    for seed in range(6):
        r = _sim(7, start=seed)
        assert len(r["found"]) == 1, (seed, r["found"])
        assert r["errors"] == [0] * 8, (seed, r["errors"])
        assert [(w - 100 * i) & 0xFFF < 320 for i, w in enumerate(r["words"])] == [True] * 8
