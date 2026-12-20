"""LMX2491 driver: register image for the radar ramp and the start-up sequence (TI SNAS711A, rev. January 2017).

SPI frame: 24 bits = R/W (1 = read) + 15-bit address + 8-bit data (§7.5, §7.3.13); readback data on MUXout after the
16th clock. Registers are written from the highest to the lowest (§7.6); writing PLL_N[7:0] (R16) starts the ramp at
RAMP0 when RAMP_EN = 1 (Table 11 / 16).

Ramp (LO_DESIGN_INPUT.md §3.2; fPD = 100 MHz -> one ramp tick = 10 ns, denominator fixed at 2^24 with RAMP_EN):
  RAMP0 up    16000 ticks (160 us), INC = round(100 MHz / 16000 / fPD * 2^24) = 1049  -> 100.04 MHz sweep (0.04 % slope
              error from the integer increment; the simulator assumes exactly 100 MHz), RAMP0_RST clears the accumulator
              at every chirp start, FLAG0 set (MOD pin = ramp flag), next RAMP1 after LEN
  RAMP1 down  2000 ticks (20 us), INC = -16784000 / 2000 = -8392 (exactly back), next RAMP2 after LEN
  RAMP2 dwell INC 0, waits for Trigger A = TRIG1 rising edge (the FPGA's chirp trigger, every 200 us), next RAMP0
Pins: TRIG1 input (Trigger A source), TRIG2 = digital lock detect output (Tx interlock, GPIO3), MOD = ramp FLAG0
(GPIO1), MUXout = readback (SPI_MISO). RAMP_LIMIT_LOW/HIGH = 5.735 / 5.865 GHz (hard frequency fence).
Values to confirm at LO bring-up (LO_DESIGN_INPUT.md §3.2/§3.3): CPG 25 = 2.5 mA, FRAC_ORDER 3, FRAC_DITHER weak,
PFD_DLY 1 (datasheet's general recommendation), CPPOL positive (V940ME03 tunes upward with Vtune).
"""
import time
from dataclasses import dataclass

TWO24 = 1 << 24


@dataclass
class RampConfig:
    f_ref: float = 100e6          # AD9508 OUT0 via the RMI REF pair
    f_start: float = 5.75e9
    bandwidth: float = 100e6
    t_up: float = 160e-6
    t_down: float = 20e-6
    f_limit_low: float = 5.735e9
    f_limit_high: float = 5.865e9
    cpg: int = 25                 # x 100 uA
    frac_order: int = 3
    frac_dither: int = 0          # 0 weak, 1 medium, 2 strong, 3 off
    pfd_dly: int = 1


def _twos(v, bits):
    return v & ((1 << bits) - 1)


def ramp_values(c=RampConfig()):
    fpd = c.f_ref                                   # R = 1, doubler off
    n_int = int(c.f_start // fpd)
    num = int(round((c.f_start / fpd - n_int) * TWO24))
    len0 = int(round(c.t_up * fpd))
    inc0 = int(round(c.bandwidth / len0 / fpd * TWO24))
    total = inc0 * len0
    len1 = int(round(c.t_down * fpd))
    inc1 = -int(round(total / len1))
    lim = lambda f: int(round((f / fpd - n_int) * TWO24))
    return dict(fpd=fpd, n=n_int, num=num, len0=len0, inc0=inc0, len1=len1, inc1=inc1,
                lim_low=lim(c.f_limit_low), lim_high=lim(c.f_limit_high),
                sweep_hz=total * fpd / TWO24, return_error=total + inc1 * len1)


def registers(c=RampConfig(), ramp_en=True):
    """{address: byte} for every register the driver sets."""
    v = ramp_values(c)
    r = {}
    r[2] = 2                                         # POWERDOWN = 2: follow CE (LO_DESIGN_INPUT.md §3.2, option A)
    n = v["n"]
    r[16], r[17] = n & 0xFF, (n >> 8) & 0xFF
    r[18] = (c.frac_order << 4) | (c.frac_dither << 2) | ((n >> 16) & 3)
    num, den = v["num"], TWO24 - 1                   # denominator only used while RAMP_EN = 0 (static lock)
    r[19], r[20], r[21] = num & 0xFF, (num >> 8) & 0xFF, (num >> 16) & 0xFF
    r[22], r[23], r[24] = den & 0xFF, (den >> 8) & 0xFF, (den >> 16) & 0xFF
    r[25], r[26] = 1, 0                              # PLL_R = 1
    r[27] = (c.pfd_dly << 3)                         # FL_CSR 0, PLL_R_DIFF 0, OSC_2X 0
    r[28] = c.cpg & 0x1F                             # CPPOL 0
    r[35] = 0x41                                     # fixed bits D6 = 1, D0 = 1; all MUX[5] bits 0
    r[36] = (1 << 3) | 7                             # TRIG1: MUX 1 'Input TRIG1', PIN 7 input
    r[37] = (11 << 3) | 2                            # TRIG2: MUX 11 'Output DLD', PIN 2 push-pull
    r[38] = (30 << 3) | 2                            # MOD: MUX 30 'Flag0 from RAMP', PIN 2 push-pull
    r[39] = (7 << 3) | 2                             # MUXout: MUX 7 'Read back', PIN 2 push-pull
    r[58] = (1 << 4) | int(ramp_en)                  # RAMP_TRIGA = 1 (TRIG1 rising), RAMP_CLK 0 (fPD), RAMP_EN
    r[59] = 0
    lo, hi = _twos(v["lim_low"], 33), _twos(v["lim_high"], 33)
    r[70] = ((hi >> 32) << 4) | ((lo >> 32) << 3)    # LIMH[32] bit 4, LIML[32] bit 3 (Table 16); FSK/CMP MSBs 0
    for k in range(4):
        r[75 + k] = (lo >> (8 * k)) & 0xFF
        r[79 + k] = (hi >> (8 * k)) & 0xFF
    r[83], r[84] = 0, 0                              # RAMP_COUNT 0 (repeat forever), RAMP_AUTO 0
    segs = [  # (inc, len, flag, rst, next_trig, next)
        (v["inc0"], v["len0"], 1, 1, 0, 1),
        (v["inc1"], v["len1"], 0, 0, 0, 2),
        (0, 1, 0, 0, 1, 0),                          # dwell: until Trigger A
    ]
    for i, (inc, length, flag, rst, ntrig, nxt) in enumerate(segs):
        base = 86 + 7 * i
        inc30 = _twos(inc, 30)
        r[base], r[base + 1], r[base + 2] = inc30 & 0xFF, (inc30 >> 8) & 0xFF, (inc30 >> 16) & 0xFF
        r[base + 3] = (inc30 >> 24) & 0x3F           # RAMPx_DLY 0, RAMPx_FL 0
        ln = length                                  # RAMPx_LEN = number of fPD clocks (1 = 1 cycle)
        r[base + 4], r[base + 5] = ln & 0xFF, (ln >> 8) & 0xFF
        r[base + 6] = (nxt << 5) | (ntrig << 3) | (rst << 2) | flag
    return r


def frame(addr, data=0, read=False):
    return (int(read) << 23) | ((addr & 0x7FFF) << 8) | (data & 0xFF)


class LMX2491:
    """On the LO card in slot J3 (SPI CS0, GPIO5 = CE, GPIO3 = lock, GPIO1 = ramp flag; MEZZ_INTERFACE.md §4)."""

    def __init__(self, slot, cs=0, ce_pin=5, lock_pin=3):
        self.slot, self.cs, self.ce_pin, self.lock_pin = slot, cs, ce_pin, lock_pin

    def write(self, addr, data):
        self.slot.spi(frame(addr, data), self.cs)

    def read(self, addr):
        return self.slot.spi(frame(addr, read=True), self.cs) & 0xFF

    def locked(self):
        return bool(self.slot.status()["gpio_in"] >> self.lock_pin & 1)

    def start(self, cfg=RampConfig(), lock_timeout=0.1):
        """Option A of LO_DESIGN_INPUT.md §3.2: POWERDOWN = 2 while CE is low, program (ramp off), raise CE, wait for lock,
        then enable the ramp and write R16 to start it. The FPGA's trigger (slot GPIO0) then starts every chirp."""
        self.slot.set_gpio(self.ce_pin, 0)
        self.write(2, 2)
        regs = registers(cfg, ramp_en=False)
        for a in sorted(regs, reverse=True):
            if a != 2:
                self.write(a, regs[a])
        self.slot.set_gpio(self.ce_pin, 1)
        time.sleep(5e-6)
        t0 = time.monotonic()
        while not self.locked():
            if time.monotonic() - t0 > lock_timeout:
                raise TimeoutError("LMX2491 did not lock (GPIO3 / TRIG2 digital lock detect)")
            time.sleep(1e-3)
        self.write(58, registers(cfg, ramp_en=True)[58])
        self.write(16, regs[16])
