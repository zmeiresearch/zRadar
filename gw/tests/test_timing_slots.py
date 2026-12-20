"""G5 chirp timing and slot GPIO in migen simulation (ref domain only; sys-written settings driven directly)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gw"), str(Path(__file__).resolve().parent)]

from migen import ClockDomain, Module, Signal  # noqa: E402
from migen.sim import run_simulation  # noqa: E402

from radar_gw.slots import SRC_MUTE, SRC_REG, SRC_TRIG, SRC_TX, Slot  # noqa: E402
from radar_gw.timing import ChirpTiming  # noqa: E402
from simutil import fragment_for_sim  # noqa: E402


class Top(Module):
    def __init__(self):
        self.clock_domains.cd_sys = ClockDomain("sys")
        self.clock_domains.cd_ref = ClockDomain("ref")
        self.submodules.t = ChirpTiming()
        self.ref_ok = Signal(reset=1)
        self.submodules.s = Slot(None, 40e6, self.t, self.ref_ok, sim=True)


def test_chirp_grid_mute_window_and_frames():
    top = Top()
    t = top.t
    tr = []

    def sys_gen():
        for csr, v in ((t.period, 50), (t.trig_len, 3), (t.unmute_start, 0), (t.unmute_end, 40), (t.win_start, 6),
                       (t.chirps, 3), (t.frames, 2)):
            yield csr.storage.eq(v)
        for _ in range(5):
            yield
        yield t.ctrl.fields.run.eq(1)
        for _ in range(250):
            yield

    def ref_gen():
        for _ in range(500):
            tr.append(((yield t.trig), (yield t.mute), (yield t.tx), (yield t.win_start_pulse), (yield t.chirp_start),
                       (yield t.chirp_no), (yield t.frame_no), (yield t.running)))
            yield

    run_simulation(fragment_for_sim(top), {"sys": sys_gen(), "ref": ref_gen()}, clocks={"sys": 50, "ref": 20})
    starts = [i for i, r in enumerate(tr) if r[4]]
    assert len(starts) == 6                                        # 2 frames x 3 chirps, then it stops
    assert {b - a for a, b in zip(starts, starts[1:])} == {50}
    for k, s0 in enumerate(starts):
        assert [tr[s0 + d][0] for d in range(5)] == [1, 1, 1, 0, 0]          # trigger 3 cycles
        assert all(tr[s0 + d][1] == 0 for d in range(40)) and tr[s0 + 40][1] == 1   # unmuted 0..39
        assert tr[s0 + 6][3] == 1 and sum(tr[s0 + d][3] for d in range(50)) == 1     # window start at 6
        assert tr[s0][2] == (k % 3) % 2                                       # Tx = parity of the chirp number
    end = starts[-1] + 60
    assert tr[end][7] == 0 and tr[end][1] == 1 and tr[end][0] == 0                   # stopped, muted, no trigger


def test_gpio_sources_and_release_without_ref():
    top = Top()
    s, t = top.s, top.t
    res = {}

    def sys_gen():
        yield
        res["oe0"] = yield s.oe                                      # high-Z after configuration
        yield s.gpio_src.storage.eq(SRC_TRIG | (SRC_MUTE << 3) | (SRC_REG << 6) | (SRC_TX << 9))
        yield s.gpio_out.storage.eq(0b000100)
        yield s.gpio_oe.storage.eq(0b001111)
        for csr, v in ((t.period, 40), (t.trig_len, 2), (t.unmute_end, 20)):
            yield csr.storage.eq(v)
        yield t.ctrl.fields.run.eq(1)
        for _ in range(60):
            yield
        res["oe1"] = yield s.oe
        yield top.ref_ok.eq(0)
        yield
        yield
        res["oe2"] = yield s.oe

    seen = []

    def ref_gen():
        for _ in range(150):
            seen.append(((yield s.out) & 0xF, (yield t.trig), (yield t.mute), (yield t.tx)))
            yield

    run_simulation(fragment_for_sim(top), {"sys": sys_gen(), "ref": ref_gen()}, clocks={"sys": 50, "ref": 20})
    assert res["oe0"] == 0 and res["oe1"] == 0b001111 and res["oe2"] == 0
    # pin 0 = trigger, pin 1 = mute, pin 2 = register (1), pin 3 = Tx, one ref cycle after the timing signals
    for (o, *_), (_, trig, mute, tx) in zip(seen[101:], seen[100:]):
        assert o == (trig | (mute << 1) | (1 << 2) | (tx << 3))
