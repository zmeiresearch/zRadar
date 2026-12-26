"""AFE5801 driver over the gateware's SPI master (gw/radar_gw/afe.py). Register facts: SLOS591D, design/CARRIER_DESIGN_INPUT.md §5.

SPI frame: 24 bits, 8-bit address + 16-bit data, MSB first. The AFE registers are write-only unless 0[1]
REGISTER_READOUT_ENABLE is set; then a transfer to address A shifts the content of A out on SDOUT (data part).
Writes replace all 16 bits, so the driver keeps a shadow copy of every register it touched.
"""
import time

PATTERNS = {"none": 0, "sync": 1, "deskew": 2, "custom": 3, "ones": 4, "toggle": 5, "zeros": 6, "ramp": 7}


class AFE5801:
    def __init__(self, regs, timeout=0.1):
        self.regs = regs
        self.timeout = timeout
        self.shadow = {}

    # --- SPI ------------------------------------------------------------------------------------------------------
    def _xfer(self, word24):
        self.regs.write("afe_spi_mosi", word24 & 0xFFFFFF)
        self.regs.write("afe_spi_control", 1 | (24 << 8))          # start, length 24
        t0 = time.monotonic()
        while not self.regs.read("afe_spi_status") & 1:
            if time.monotonic() - t0 > self.timeout:
                raise TimeoutError("AFE SPI transfer did not finish")
        return self.regs.read("afe_spi_miso") & 0xFFFFFF

    def write(self, addr, value):
        self._xfer((addr & 0xFF) << 16 | (value & 0xFFFF))
        self.shadow[addr] = value & 0xFFFF

    def update(self, addr, mask, value):
        """Read-modify-write on the shadow copy (registers default to 0 after reset)."""
        self.write(addr, (self.shadow.get(addr, 0) & ~mask) | (value & mask))

    def read(self, addr):
        reg0 = self.shadow.get(0, 0)
        self._xfer(0 << 16 | (reg0 | 0b10))                       # REGISTER_READOUT_ENABLE
        v = self._xfer((addr & 0xFF) << 16) & 0xFFFF
        self._xfer(0 << 16 | (reg0 & ~0b10))
        return v

    # --- control ---------------------------------------------------------------------------------------------------
    def reset(self, us=10):
        """RESET pulse (required after power-up, SLOS591D), then the shadow copies are back to defaults."""
        self.regs.write("afe_reset_us", us)
        time.sleep(max(us * 1e-6, 1e-3))
        self.shadow.clear()

    def power_down(self, on):
        self.regs.write("afe_ctrl", int(bool(on)))

    def setup(self, coarse_gain=13, internal_ac_coupling=1, channels=(0, 7)):
        """Register settings of CARRIER_DESIGN_INPUT.md §5 (owner 2026-12-04): LOW_FREQUENCY_NOISE_SUPPRESSION 1[11] = 1,
        FILTER_BW 7[3:2] = 7.5 MHz, STATIC_PGA with COARSE_GAIN (13 = +8 dB sensitive, 31 = +26 dB robust; gain =
        -5 dB + value); unused channels and their LVDS powered down (1[9:2], 2[10:3]). `channels` are 0-based AFE channels
        (ch1 = 0 ... ch8 = 7). INTERNAL_AC_COUPLING 7[1] = 1, DC-coupled VGA (owner, 2026-12-26, step 7: with 0 the internal coupling rings at
        ~33 kHz); `internal_ac_coupling` is the bit value, None leaves it untouched."""
        pdn = 0xFF & ~sum(1 << c for c in channels)
        self.update(1, 1 << 11 | 0xFF << 2, 1 << 11 | pdn << 2)
        self.update(2, 0xFF << 3, pdn << 3)
        self.update(7, 0b11 << 2, 0b10 << 2)
        if internal_ac_coupling is not None:
            self.update(7, 1 << 1, int(bool(internal_ac_coupling)) << 1)
        self.update(0, 1 << 2, 1 << 2)                            # TGC_REGISTER_WREN: reach the TGC bank
        self.update(0x99, 1 << 3, 1 << 3)                         # STATIC_PGA
        self.update(0x9A, 0x3F, coarse_gain)
        self.update(0, 1 << 2, 0)

    def pattern(self, name, custom=0):
        """LVDS test pattern 2[15:13] (none, sync, deskew, custom, ones, toggle, zeros, ramp); custom value 5[13:0]."""
        if name == "custom":
            self.write(5, custom & 0x3FFF)
        self.update(2, 0b111 << 13, PATTERNS[name] << 13)
