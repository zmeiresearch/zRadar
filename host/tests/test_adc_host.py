"""Host G3/G4 helpers without hardware: AFE SPI framing and shadow registers, sample unpacking."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from radarhost.adc import decimated_vectors, unpack_pairs  # noqa: E402
from radarhost.afe5801 import AFE5801  # noqa: E402


class FakeAFERegs:
    """Mimics the SPI master CSRs and an AFE register file with readout (0[1])."""

    def __init__(self):
        self.mosi, self.miso, self.afe, self.frames = 0, 0, {}, []

    def write(self, name, v):
        if name == "afe_spi_mosi":
            self.mosi = v
        elif name == "afe_spi_control" and v & 1:
            assert (v >> 8) & 0xFF == 24
            a, d = self.mosi >> 16, self.mosi & 0xFFFF
            self.frames.append((a, d))
            readout = self.afe.get(0, 0) & 2
            self.miso = self.afe.get(a, 0) if (readout and a != 0) else 0
            if not (readout and a != 0):
                self.afe[a] = d

    def read(self, name):
        return {"afe_spi_status": 1, "afe_spi_miso": self.miso}[name]


def test_write_read_and_shadow():
    r = FakeAFERegs()
    afe = AFE5801(r)
    afe.write(7, 0x0008)
    afe.update(7, 0b10, 0b10)                  # keeps 0x0008, adds bit 1
    assert r.afe[7] == 0x000A
    assert afe.read(7) == 0x000A
    assert r.afe[0] & 2 == 0                   # readout switched off again


def test_setup_gain_and_power_down():
    r = FakeAFERegs()
    afe = AFE5801(r)
    afe.setup(coarse_gain=31, channels=(0, 7))
    assert r.afe[0x9A] & 0x3F == 31 and r.afe[0x99] & 8 and r.afe[0] & 4 == 0
    assert (r.afe[1] >> 2) & 0xFF == 0b01111110 and r.afe[1] & (1 << 11)
    assert (r.afe[7] >> 2) & 3 == 0b10


def test_unpack():
    w = np.array([[0x0001FFFF, 0x80007FFF]], dtype=np.uint32)
    assert unpack_pairs(w).tolist() == [[-1, 32767], [1, -32768]]
    payload = np.arange(8, dtype=np.uint32) | (np.arange(8, dtype=np.uint32) + 100) << 16
    v = decimated_vectors(payload)
    assert v.shape == (2, 8) and v[0].tolist() == [0, 100, 1, 101, 2, 102, 3, 103]
