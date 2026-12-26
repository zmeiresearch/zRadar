"""G1 buck sync + AD9508 reset in migen simulation (sys 50 MHz = 40 time units, ref 100 MHz = 20 units).

A stopped SYSCLK25 is modelled by freezing every ref-domain register (CEInserter): the same as a stopped clock.
Outside a CSR bank the LiteX CSR objects do not connect fields and storage, so the test drives/reads the field signals."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gw"))

from migen import CEInserter, ClockDomain, Module, Signal  # noqa: E402
from migen.sim import run_simulation  # noqa: E402

from radar_gw.clocking import PERIOD, BuckSync  # noqa: E402

SYS_HZ = 50e6
CLOCKS = {"sys": 40, "ref": 20}   # even periods: migen splits each into two integer halves


class Top(Module):
    def __init__(self):
        self.clock_domains.cd_sys = ClockDomain()
        self.clock_domains.cd_ref = ClockDomain()
        self.locked = Signal()
        self.submodules.bs = CEInserter(["ref"])(BuckSync(SYS_HZ, self.locked, measure_window_s=20e-6))


def _edges(trace):
    return [i for i in range(1, len(trace)) if trace[i] and not trace[i - 1]]


def _run(setup, n_ref=3000, freeze_at=None, clear_at_end=False):
    """Sample out_tps/out_6v5 every ref cycle; returns traces and the final register values."""
    top = Top()
    bs = top.bs
    tr = {"tps": [], "6v5": [], "rst": []}
    res = {}

    def sys_gen():
        yield top.locked.eq(1)
        yield from setup(bs)
        for _ in range(n_ref // 2 + 50):
            yield
        f = bs.status.fields
        res["status"] = 0
        for i, n in enumerate(("ref_locked", "ref_active", "tps_running", "v6v5_running", "ad9508_resetting")):
            res["status"] |= (yield getattr(f, n)) << i
        res["freq"] = yield bs.ref_freq.status
        res["ref_lost"] = yield f.ref_lost
        res["ref_losses"] = yield bs.ref_losses.status
        if clear_at_end:
            yield bs.clear.fields.ref_lost.eq(1)
            yield
            yield bs.clear.fields.ref_lost.eq(0)
            yield
            res["ref_lost_after_clear"] = yield f.ref_lost

    def ref_gen():
        yield bs.ce_ref.eq(1)
        for i in range(n_ref):
            if freeze_at is not None and i == freeze_at:
                yield bs.ce_ref.eq(0)
            tr["tps"].append((yield bs.out_tps))
            tr["6v5"].append((yield bs.out_6v5))
            tr["rst"].append((yield bs.out_ad9508_reset_n))
            yield

    run_simulation(top, {"sys": sys_gen(), "ref": ref_gen()}, clocks=CLOCKS)
    return tr, res


def _enable(duty_tps=50, duty_6v5=50, phase=50):
    def setup(bs):
        yield bs.duty_tps.storage.eq(duty_tps)
        yield bs.duty_6v5.storage.eq(duty_6v5)
        yield bs.phase_6v5.storage.eq(phase)
        yield bs.ctrl.fields.tps.eq(1)
        yield bs.ctrl.fields.v6v5.eq(1)
    return setup


def _duty(trace, start=1000):
    t = trace[start:start + 10 * PERIOD]
    return round(100 * sum(t) / len(t))


def test_idle_levels_until_enabled():
    tr, res = _run(lambda bs: iter(()), n_ref=750)
    assert set(tr["tps"][100:]) == {1} and set(tr["6v5"][100:]) == {0}
    assert res["status"] & 0b11 == 0b11                 # ref locked and active, but sync not enabled


def test_2mhz_duty_phase_and_frequency():
    tr, res = _run(_enable(duty_tps=47, duty_6v5=50, phase=25))     # odd percent rounds down to the 2 % step
    e_tps, e_6 = _edges(tr["tps"])[-5:], _edges(tr["6v5"])[-5:]
    assert {b - a for a, b in zip(e_tps, e_tps[1:])} == {PERIOD}     # 50 ref cycles = 500 ns = 2.000 MHz
    assert _duty(tr["tps"]) == 46 and _duty(tr["6v5"]) == 50
    assert (e_6[-1] - e_tps[-1]) % PERIOD == 12                  # 25 % -> 24 % = 12 counts
    assert res["status"] & 0b1111 == 0b1111
    assert abs(res["freq"] - 100_000_000) <= 800_000      # +-1 edge in the 20 us test window (0.1 s on hardware: 160 Hz)


def test_duty_clamped():
    tr, _ = _run(_enable(duty_tps=95, duty_6v5=2))
    assert _duty(tr["tps"]) == 70 and _duty(tr["6v5"]) == 20
    tr, _ = _run(_enable(duty_tps=5, duty_6v5=99))
    assert _duty(tr["tps"]) == 30 and _duty(tr["6v5"]) == 80


def test_ref_stop_returns_to_idle_quickly():
    # freeze during the low half of the TPS period: the pin must go back high within ~1.1 us (110 ref cycles), never 10 us
    freeze = 1500 + 30                                   # cnt ~30 of 50 at duty 50: output low
    tr, res = _run(_enable(), n_ref=4000, freeze_at=freeze)
    after = tr["tps"][freeze:]
    low = next(i for i, v in enumerate(after) if v)      # cycles until it is high again
    assert low * 10e-9 < 1.5e-6
    assert set(after[low:]) == {1} and set(tr["6v5"][freeze + low:]) == {0}
    assert res["status"] & 0b10 == 0                     # monitor: ref not active


def test_ad9508_reset_pulse():
    def setup(bs):
        yield bs.ad9508_reset.storage.eq(3)              # 3 us
        yield bs.ad9508_reset.re.eq(1)
        yield
        yield bs.ad9508_reset.re.eq(0)
    tr, res = _run(setup, n_ref=1000)
    low = len(tr["rst"]) - sum(tr["rst"])
    assert abs(low * 10e-9 - 3e-6) < 0.05e-6
    assert res["status"] & 0b10000 == 0                  # finished


def test_ref_loss_latched_and_counted():
    """A ref stop sets the latched ref_lost bit and counts one loss; a clear resets the bit. Start-up (before the first
    lock) is not a loss."""
    _, res = _run(_enable(), n_ref=4000)
    assert res["ref_lost"] == 0 and res["ref_losses"] == 0
    _, res = _run(_enable(), n_ref=4000, freeze_at=1500, clear_at_end=True)
    assert res["ref_lost"] == 1 and res["ref_losses"] == 1 and res["ref_lost_after_clear"] == 0
