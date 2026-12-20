"""carrier_pins.py against the carrier netlist (when hw-check has produced it) and the pin rules of the platform."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gw"))

import gen_pins  # noqa: E402
from radar_gw import carrier_pins as cp  # noqa: E402
from radar_gw import platform  # noqa: E402

NETLIST = ROOT / "hw/_out/radar_carrier/radar_carrier.xml"


@pytest.mark.skipif(not NETLIST.exists(), reason="carrier netlist not generated (hw-check)")
def test_matches_netlist():
    assert gen_pins.render(*gen_pins.build(NETLIST)) == (ROOT / "gw/radar_gw/carrier_pins.py").read_text(), \
        "carrier schematic changed: rerun python3 -I gw/gen_pins.py"


def test_known_pins():
    # spot checks against design/I9_SODIMM_ASSIGN.md and the FT2232H wiring (BDBUS0 TXD -> R70 -> L18 = FPGA RX)
    assert cp.SINGLE["UART_TX"][0] == "L20" and cp.SINGLE["UART_RX"][0] == "L18"
    assert cp.SINGLE["SYNC_TPS"][0] == "T18" and cp.SINGLE["PG_ALL"][0] == "K18"
    assert cp.LVDS["AFE.DCLK"]["true_ball"] == "G3" and cp.LVDS["SYSCLK25"]["true_ball"] == "J20"
    assert platform.INVERTED_LANES == (0, 1, 6)       # D1, D2, D7 routed with _P on the complement ball


def test_no_ball_used_twice():
    from litex.build.generic_platform import Pins, Subsignal
    balls = []

    def walk(items):
        for it in items:
            if isinstance(it, Pins):
                balls.extend(it.identifiers)
            elif isinstance(it, Subsignal):
                walk(it.constraints)
    for r in platform.CARRIER_IO + platform._module_io():
        walk(r[2:])
    dup = {b for b in balls if balls.count(b) > 1}
    assert dup == {"P4", "P5", "N5"}                  # only the PHY reset/MDIO/MDC shared by the two stock eth resources
