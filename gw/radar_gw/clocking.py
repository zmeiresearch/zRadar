"""G1: 2.000 MHz buck synchronisation and the AD9508 reset (design/CARRIER_DESIGN_INPUT.md §3/§4, CARRIER_BRINGUP.md §5).

The 2.000 MHz comes from the 'ref' domain: an ECP5 PLL on SYSCLK25 (AD9508 OUT2), so it is coherent with the 100 MHz reference
and the ADC clock (exactly 1/50 of 100 MHz; 400 periods per 200 us chirp, the residue sits at zero Doppler). The generator runs at
F_GEN = 100 MHz: one period = 50 counts, so duty and phase move in 2 % steps; the registers are in percent and an odd value rounds
down to the even step. (200 MHz with 1 % steps reached only ~130 MHz in nextpnr, 2026-12-06.)

Safety. SYSCLK25 stops for >= 20 ms during an AD9508 reset (and is absent if the AD9508 is not running), and the ref-domain
registers then freeze in whatever state they had. So the output pins are gated in the always-running 'sys' domain (module
oscillator): when the generator is disabled, the ref PLL is unlocked, or the sys-domain clock monitor sees no ref activity for
MONITOR_TIMEOUT_S, the pins take their idle level combinationally after the ref register:
  SYNC_TPS idle HIGH  (TPS62913 EN/SYNC: static high = run on the internal 2.2 MHz; LOW for >= 10 us = SHUTDOWN of the bucks
                       that power the i9 itself),
  SYNC_6V5 idle LOW   (LM53603: unused SYNC grounded, datasheet §8.3.4).
Worst case after SYSCLK25 stops: the TPS pin can sit low for MONITOR_TIMEOUT_S + synchroniser delay (~1.1 us), < 10 us.

Duty limits: TPS62913 needs 45-55 % at its pin (datasheet, via the open-drain 74LVC1G07 + 1 kOhm pull-up whose slow rising edge
shortens the high time: trimmed on the bench, step 5); the register is clamped to 30-70 %. LM53603 accepts 10-90 % (§8.3.4);
clamped to 20-80 %. The clamp is applied in the ref domain after the clock-domain crossing, so a value torn by the crossing can
never leave the range.
"""
from migen import If, Module, Signal
from migen.genlib.cdc import MultiReg
from litex.soc.interconnect.csr import AutoCSR, CSRField, CSRStatus, CSRStorage

F_SYNC = 2.000e6
F_GEN = 100e6
PERIOD = int(F_GEN / F_SYNC)            # 50 counts, 2 % each
TPS_LIMITS = (30, 70)                   # %
V6V5_LIMITS = (20, 80)
MONITOR_TIMEOUT_S = 1e-6
MEASURE_WINDOW_S = 0.1


class BuckSync(Module, AutoCSR):
    """Registers (prefix ``clk_``):

    ctrl          bit0 = TPS62913 sync on, bit1 = LM53603 sync on (0 = idle level, the bucks run on their own oscillators)
    duty_tps      high time in % of the 500 ns period (default 50, clamped 30-70)
    duty_6v5      high time in % (default 50, clamped 20-80)
    phase_6v5     LM53603 rising edge after the TPS rising edge, in % of the period (default 50 = 180 degrees)
    status        bit0 = ref PLL locked, bit1 = ref clock active (monitor), bit2 = TPS sync running, bit3 = 6V5 sync running,
                  bit4 = AD9508 reset pulse in progress, bit5 = ref lost since the last clear (latched: locked & active fell,
                  e.g. an AD9508 reset, a +3V3_CLK dip or the XO stopping; a 34 ms outage is easily missed between polls)
    ref_losses    number of ref losses since configuration (u16, saturating)
    clear         write 1: clear status bit5
    ref_freq      generator clock measured against the module oscillator over 0.1 s, in Hz (100 MHz when SYSCLK25 is right;
                  resolution 320 Hz, accuracy that of the module oscillator)
    ad9508_reset  write N (1-65535) = pull AD9508 RESET low for N us (timed in 'sys', which keeps running)
    """

    def __init__(self, sys_clk_freq, ref_locked, pads_tps=None, pads_6v5=None, pads_ad9508_reset_n=None,
                 measure_window_s=MEASURE_WINDOW_S):
        self.ctrl = CSRStorage(fields=[CSRField("tps", size=1), CSRField("v6v5", size=1)])
        self.duty_tps = CSRStorage(7, reset=50)
        self.duty_6v5 = CSRStorage(7, reset=50)
        self.phase_6v5 = CSRStorage(7, reset=50)
        self.status = CSRStatus(fields=[CSRField(n, size=1) for n in
                                        ("ref_locked", "ref_active", "tps_running", "v6v5_running", "ad9508_resetting",
                                         "ref_lost")])
        self.ref_losses = CSRStatus(16)
        self.clear = CSRStorage(fields=[CSRField("ref_lost", size=1, pulse=True)])
        self.ref_freq = CSRStatus(32)
        self.ad9508_reset = CSRStorage(16)

        # outputs of the ref-domain generator and of the sys-domain gate (exposed for simulation)
        self.gen_tps = Signal()
        self.gen_6v5 = Signal()
        self.out_tps = Signal(reset=1)
        self.out_6v5 = Signal()
        self.out_ad9508_reset_n = Signal(reset=1)

        # --- ref domain: counter, duty and phase after the crossing, clamped there -----------------------------------
        d_tps, d_6v5, ph = Signal(7), Signal(7), Signal(7)
        self.specials += [MultiReg(self.duty_tps.storage, d_tps, "ref"), MultiReg(self.duty_6v5.storage, d_6v5, "ref"),
                          MultiReg(self.phase_6v5.storage, ph, "ref")]
        c_tps, c_6v5, c_ph = Signal(7), Signal(7), Signal(7)
        self.sync.ref += [
            If(d_tps < TPS_LIMITS[0], c_tps.eq(TPS_LIMITS[0])).Elif(d_tps > TPS_LIMITS[1], c_tps.eq(TPS_LIMITS[1])).Else(c_tps.eq(d_tps)),
            If(d_6v5 < V6V5_LIMITS[0], c_6v5.eq(V6V5_LIMITS[0])).Elif(d_6v5 > V6V5_LIMITS[1], c_6v5.eq(V6V5_LIMITS[1]))
            .Else(c_6v5.eq(d_6v5)),
            If(ph >= 100, c_ph.eq(0)).Else(c_ph.eq(ph)),
        ]
        # percent -> counts (2 % per count)
        t_tps, t_6v5, t_ph = c_tps[1:], c_6v5[1:], c_ph[1:]
        cnt = Signal(max=PERIOD)
        cnt6 = Signal(max=PERIOD)
        # 6V5 counter = cnt - phase (mod PERIOD): its rising edge comes 'phase' counts after the TPS edge
        self.comb += If(cnt >= t_ph, cnt6.eq(cnt - t_ph)).Else(cnt6.eq(cnt + PERIOD - t_ph))
        self.sync.ref += [
            If(cnt == PERIOD - 1, cnt.eq(0)).Else(cnt.eq(cnt + 1)),
            self.gen_tps.eq(cnt < t_tps),
            self.gen_6v5.eq(cnt6 < t_6v5),
        ]

        # --- clock monitor: a ref-domain toggle (period 32 ref cycles), watched in sys --------------------------------
        tog = Signal()
        div = Signal(4)
        self.sync.ref += [div.eq(div + 1), If(div == 15, tog.eq(~tog))]
        tog_s, tog_d = Signal(), Signal()
        self.specials += MultiReg(tog, tog_s)
        edge = Signal()
        self.comb += edge.eq(tog_s ^ tog_d)
        timeout = max(2, int(MONITOR_TIMEOUT_S * sys_clk_freq))
        idle = Signal(max=timeout + 1, reset=timeout)
        active = Signal()
        self.sync += [tog_d.eq(tog_s), If(edge, idle.eq(0)).Elif(idle != timeout, idle.eq(idle + 1))]
        self.comb += active.eq(idle != timeout)
        locked = Signal()
        self.specials += MultiReg(ref_locked, locked)

        # frequency: toggle edges in MEASURE_WINDOW_S, x 16 ref cycles per edge / window
        win = int(measure_window_s * sys_clk_freq)
        wcnt = Signal(max=win)
        ecnt = Signal(32)
        scale = int(round(16 / measure_window_s))
        self.sync += If(wcnt == win - 1, wcnt.eq(0), self.ref_freq.status.eq(ecnt * scale), ecnt.eq(0)).Else(
            wcnt.eq(wcnt + 1), If(edge, ecnt.eq(ecnt + 1)))

        # --- gate in sys (combinational after the ref registers) -----------------------------------------------------
        ok = Signal()
        self.ref_ok = ok                              # sys: ref PLL locked and its clock active (used by the slot GPIOs)
        run_tps, run_6v5 = Signal(), Signal()
        self.sync += ok.eq(locked & active)
        # ref loss: latched on the falling edge of ok (not at start-up, before the PLL first locks), counted
        ok_d, lost = Signal(), Signal()
        self.sync += [ok_d.eq(ok),
                      If(ok_d & ~ok, lost.eq(1),
                         If(self.ref_losses.status != 0xFFFF, self.ref_losses.status.eq(self.ref_losses.status + 1)))
                      .Elif(self.clear.fields.ref_lost, lost.eq(0))]
        self.comb += [
            run_tps.eq(ok & self.ctrl.fields.tps),
            run_6v5.eq(ok & self.ctrl.fields.v6v5),
            self.out_tps.eq(~run_tps | self.gen_tps),         # idle high
            self.out_6v5.eq(run_6v5 & self.gen_6v5),          # idle low
        ]

        # --- AD9508 reset pulse, timed in sys ------------------------------------------------------------------------
        us = int(sys_clk_freq / 1e6)
        pre = Signal(max=us)
        left = Signal(16)
        self.sync += [
            If(self.ad9508_reset.re & (self.ad9508_reset.storage != 0), left.eq(self.ad9508_reset.storage), pre.eq(0))
            .Elif(left != 0, If(pre == us - 1, pre.eq(0), left.eq(left - 1)).Else(pre.eq(pre + 1))),
        ]
        self.comb += self.out_ad9508_reset_n.eq(left == 0)

        self.comb += [self.status.fields.ref_locked.eq(locked), self.status.fields.ref_active.eq(active),
                      self.status.fields.tps_running.eq(run_tps), self.status.fields.v6v5_running.eq(run_6v5),
                      self.status.fields.ad9508_resetting.eq(left != 0), self.status.fields.ref_lost.eq(lost)]
        if pads_tps is not None:
            self.comb += pads_tps.eq(self.out_tps)
        if pads_6v5 is not None:
            self.comb += pads_6v5.eq(self.out_6v5)
        if pads_ad9508_reset_n is not None:
            self.comb += pads_ad9508_reset_n.eq(self.out_ad9508_reset_n)
