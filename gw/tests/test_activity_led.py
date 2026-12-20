"""ActivityLED: a one-cycle trigger lights the LED for exactly `stretch` cycles; a new trigger restarts the count."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gw"))

from migen import Signal  # noqa: E402
from migen.sim import run_simulation  # noqa: E402

from radar_gw.soc import ActivityLED  # noqa: E402


def test_stretch_and_retrigger():
    pad, trig = Signal(), Signal()
    dut = ActivityLED(pad, trig, 5)
    seen = []

    def gen():
        for cyc in range(20):
            yield trig.eq(cyc in (2, 9))
            yield
            seen.append((yield pad))

    run_simulation(dut, gen())
    # trigger sampled at cycle 2 -> on for 5 cycles; retrigger at 9 -> on for 5 more; idle otherwise
    assert seen == [0, 0, 0, 1, 1, 1, 1, 1, 0, 0, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0]
