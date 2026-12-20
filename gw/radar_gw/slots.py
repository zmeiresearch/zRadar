"""G5: one mezzanine slot (RMI v1, MEZZ_INTERFACE.md §3-4): SPI (2 chip selects), I2C (bit-banged), GPIO0-5, PGOOD, PRSNT_N.

GPIO (MEZZ_INTERFACE.md §4d): every pin has a direction bit and an output-source mux, and is readable as an input. All
pins are inputs (high-Z) after configuration until the host loads the board profile from the EEPROM; the mezzanine pulls
keep the safe states (Tx muted, stages off). In addition the outputs are released whenever the ref clock is missing
(`ref_ok` low): the timing sources stop with SYSCLK25 and the LO card's pull-up must take over the Tx mute.

Sources (``slotN_gpio_src``, 3 bits per pin): 0 register value (``slotN_gpio_out``), 1 chirp trigger, 2 Tx mute
(1 = muted), 3 Tx index, 4 ADC window start pulse. Timing sources are registered in 'ref' next to the pad.

SPI: LiteX SPIMaster, 24-bit frames (LMX2491: R/W + 15-bit address + 8-bit data, SNAS711A §7.5), 5 MHz; ``slotN_spi_cs``
selects CS0/CS1. I2C: LiteX bit-bang master (EEPROM 0x50, TMP117 0x48), the host drives the protocol.
"""
from migen import Array, If, Record, Signal, TSTriple
from migen.genlib.cdc import MultiReg
from litex.gen import LiteXModule
from litex.soc.cores.bitbang import I2CMaster
from litex.soc.cores.spi import SPIMaster
from litex.soc.interconnect.csr import AutoCSR, CSRField, CSRStatus, CSRStorage

N_GPIO = 6
SRC_REG, SRC_TRIG, SRC_MUTE, SRC_TX, SRC_WIN = range(5)


class Slot(LiteXModule, AutoCSR):
    def __init__(self, pads, sys_clk_freq, timing, ref_ok, sim=False):
        self.gpio_oe = CSRStorage(N_GPIO)
        self.gpio_out = CSRStorage(N_GPIO)
        self.gpio_src = CSRStorage(3 * N_GPIO)
        self.gpio_in = CSRStatus(N_GPIO)
        self.status = CSRStatus(fields=[CSRField("pgood", size=1), CSRField("present", size=1)])

        spi_pads = Record([("clk", 1), ("cs_n", 2), ("mosi", 1), ("miso", 1)])
        self.spi = SPIMaster(spi_pads, data_width=24, sys_clk_freq=sys_clk_freq, spi_clk_freq=5e6)
        if pads is not None:
            self.comb += [pads.sclk.eq(spi_pads.clk), pads.mosi.eq(spi_pads.mosi), spi_pads.miso.eq(pads.miso),
                          pads.cs0_n.eq(spi_pads.cs_n[0]), pads.cs1_n.eq(spi_pads.cs_n[1])]
            if not sim:
                self.i2c = I2CMaster(_i2c_pads(pads))

        # GPIO: outputs registered in ref (timing sources), oe from sys, gated by ref_ok
        out_ref = Signal(N_GPIO)
        reg_ref = Signal(N_GPIO)
        src_ref = Signal(3 * N_GPIO)
        self.specials += [MultiReg(self.gpio_out.storage, reg_ref, "ref"), MultiReg(self.gpio_src.storage, src_ref, "ref")]
        for i in range(N_GPIO):
            sel = src_ref[3 * i:3 * i + 3]
            choices = Array([reg_ref[i], timing.trig, timing.mute, timing.tx, timing.win_start_pulse,
                             reg_ref[i], reg_ref[i], reg_ref[i]])
            self.sync.ref += out_ref[i].eq(choices[sel])
        self.oe = Signal(N_GPIO)
        self.comb += self.oe.eq(self.gpio_oe.storage & (ref_ok * (2 ** N_GPIO - 1)))
        self.out = out_ref
        gin = Signal(N_GPIO)
        if pads is not None and not sim:
            for i in range(N_GPIO):
                t = TSTriple()
                self.specials += t.get_tristate(pads.gpio[i])
                self.comb += [t.o.eq(out_ref[i]), t.oe.eq(self.oe[i]), gin[i].eq(t.i)]
        self.gpio_pins_in = gin                      # simulation drives this directly
        gin_s = Signal(N_GPIO)
        self.specials += MultiReg(gin, gin_s)
        self.comb += self.gpio_in.status.eq(gin_s)
        if pads is not None:
            pg, pr = Signal(), Signal()
            self.specials += [MultiReg(pads.pgood, pg), MultiReg(pads.prsnt_n, pr, reset=1)]
            self.comb += [self.status.fields.pgood.eq(pg), self.status.fields.present.eq(~pr)]


def _i2c_pads(pads):
    r = Record([("scl", 1), ("sda", 1)])
    r.scl, r.sda = pads.scl, pads.sda
    return r
