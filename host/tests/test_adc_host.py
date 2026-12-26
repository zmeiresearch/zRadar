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
    assert r.afe[7] & 2                         # INTERNAL_AC_COUPLING = 1: DC-coupled VGA (step 7 decision)


def test_unpack():
    w = np.array([[0x0001FFFF, 0x80007FFF]], dtype=np.uint32)
    assert unpack_pairs(w).tolist() == [[-1, 32767], [1, -32768]]
    payload = np.arange(8, dtype=np.uint32) | (np.arange(8, dtype=np.uint32) + 100) << 16
    v = decimated_vectors(payload)
    assert v.shape == (2, 8) and v[0].tolist() == [0, 100, 1, 101, 2, 102, 3, 103]


class FakeStep6Regs(FakeAFERegs):
    """FakeAFERegs + the receiver CSRs: aligned only at offset 5, swap 1, msb first; lanes in `dead` always count errors."""

    GOOD = 5 | 1 << 4

    def __init__(self, dead=()):
        super().__init__()
        self.cfg, self.words, self.dead = 0, 0, set(dead)

    def write(self, name, v):
        if name == "adc_deser_cfg":
            self.cfg = v
        elif name.startswith("adc_deser_") or name == "afe_reset_us":
            pass
        else:
            super().write(name, v)

    def read(self, name):
        good = (self.cfg & 0x3F) == self.GOOD
        if name == "adc_deser_cfg":
            return self.cfg
        if name == "adc_deser_fclk":
            return 0xFC0 if good else 0x3F0
        if name == "adc_deser_words_count":
            self.words += 1000
            return self.words
        if name.startswith("adc_deser_errors"):
            return 0 if good and int(name[-1]) not in self.dead else 7
        if name.startswith("adc_deser_word") or name == "adc_deser_pattern":
            return 0
        return super().read(name)


def test_step6_bringup_sequence():
    from radarhost import adc
    r = FakeStep6Regs()
    rep = adc.bringup(r, AFE5801(r), channels=(0, 7), coarse_gain=13)
    assert rep["spi_readback"][1] == rep["spi_readback"][2]
    assert rep["align"]["offset"] == 5 and rep["align"]["swap"] == 1 and rep["align"]["lsb_first"] == 0
    assert (r.afe[1] >> 2) & 0xFF == 0b01111110          # setup ran after the alignment
    assert r.afe[5] == 0                                  # read-back scratch value cleared


def test_step6_spi_failure_is_reported():
    import pytest
    from radarhost import adc

    class Broken(FakeStep6Regs):
        def read(self, name):
            return 0 if name == "afe_spi_miso" else super().read(name)
    r = Broken()
    with pytest.raises(RuntimeError, match="step 6 SPI"):
        adc.bringup(r, AFE5801(r))


def test_align_ignores_lanes_not_checked():
    import pytest
    from radarhost import adc
    r = FakeStep6Regs(dead=(2, 3))                       # e.g. LVDS outputs powered down
    with pytest.raises(RuntimeError):
        adc.align(r, AFE5801(r), settle_s=0)
    assert adc.align(r, AFE5801(r), settle_s=0, lanes=(0, 7))["offset"] == 5


def test_align_lsb_first_expects_reversed_fclk():
    """Board 1, 2026-12-25: the AFE5801 sends LSB first; the receiver bit-reverses the FCLK lane too, so the aligned FCLK
    word reads 0x03F. A 0xFC0 at another LSB-first offset is a misaligned window (its ramps count errors)."""
    from radarhost import adc

    class LsbFirst(FakeStep6Regs):
        GOOD = 8 | 1 << 5                                 # offset 8, swap 0, lsb first

        def read(self, name):
            if name == "adc_deser_fclk":
                c = self.cfg & 0x3F
                return 0x03F if c == self.GOOD else (0xFC0 if c == 2 | 1 << 5 else 0x7E0)
            return super().read(name)
    r = LsbFirst()
    got = adc.align(r, AFE5801(r), settle_s=0)
    assert (got["offset"], got["swap"], got["lsb_first"]) == (8, 0, 1)
