"""G0 housekeeping: identification, LEDs, button, PG_ALL and the fixed safe levels of the power/clock control pins."""
from migen import If, Module, Signal
from migen.genlib.cdc import MultiReg
from litex.soc.interconnect.csr import AutoCSR, CSRField, CSRStatus, CSRStorage

MAGIC = 0x52414452  # "RADR"
API_VERSION = 1     # bump when the register map of this block changes incompatibly


class Housekeeping(Module, AutoCSR):
    """Registers (prefix ``hk_``):

    magic, api       read-only identification (MAGIC, API_VERSION)
    git_hash, dirty  build source (short git hash, 1 = built from a modified tree)
    variant          0 = carrier, 1 = Colorlight extension board
    scratch          read/write test register (link check)
    leds             bit0/1 = LED_USR0/1 (carrier), bit2 = module LED override (else heartbeat)
    status           bit0 = button pressed (debounced in hardware: 10 k / 100 nF), bit1 = PG_ALL
    btn_presses      count of button presses since configuration (16 bit, wraps)
    uptime           seconds since configuration (32 bit)
    """

    def __init__(self, sys_clk_freq, git_hash=0, dirty=0, variant=0, leds=(), module_led_n=None, btn_n=None, pg_all=None):
        self.magic = CSRStatus(32, reset=MAGIC)
        self.api = CSRStatus(16, reset=API_VERSION)
        self.git_hash = CSRStatus(32, reset=git_hash & 0xFFFFFFFF)
        self.dirty = CSRStatus(1, reset=dirty)
        self.variant = CSRStatus(8, reset=variant)
        self.scratch = CSRStorage(32, reset=0x12345678)
        self.leds = CSRStorage(fields=[
            CSRField("usr0", size=1), CSRField("usr1", size=1),
            CSRField("module_override", size=1), CSRField("module", size=1)])
        self.status = CSRStatus(fields=[CSRField("btn", size=1), CSRField("pg_all", size=1)])
        self.btn_presses = CSRStatus(16)
        self.uptime = CSRStatus(32)

        # one-second tick, heartbeat at 1 Hz on the module LED (visible proof the bitstream runs)
        tick = Signal()
        div = Signal(max=int(sys_clk_freq))
        self.sync += If(div == int(sys_clk_freq) - 1, div.eq(0), tick.eq(1)).Else(div.eq(div + 1), tick.eq(0))
        self.sync += If(tick, self.uptime.status.eq(self.uptime.status + 1))
        heartbeat = Signal()
        self.comb += heartbeat.eq(div < int(sys_clk_freq) // 8)

        for i, led in enumerate(leds):
            self.comb += led.eq(self.leds.storage[i])
        if module_led_n is not None:
            self.comb += module_led_n.eq(~self._module_led(heartbeat))

        btn = Signal()
        if btn_n is not None:
            btn_s = Signal(reset=1)                       # reset = released: no phantom press after configuration
            self.specials += MultiReg(btn_n, btn_s, reset=1)
            self.comb += btn.eq(~btn_s)
        btn_d = Signal()
        self.sync += [btn_d.eq(btn), If(btn & ~btn_d, self.btn_presses.status.eq(self.btn_presses.status + 1))]
        pg = Signal()
        if pg_all is not None:
            self.specials += MultiReg(pg_all, pg)
        self.comb += [self.status.fields.btn.eq(btn), self.status.fields.pg_all.eq(pg)]

    def _module_led(self, heartbeat):
        f = self.leds.fields
        return (f.module_override & f.module) | (~f.module_override & heartbeat)
