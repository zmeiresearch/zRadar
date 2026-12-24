"""G5: chirp and frame timing in the 'ref' domain (100 MHz from SYSCLK25: coherent with the ADC clock and the LMX2491's
100 MHz reference, so the chirp grid, the samples and the ramp never drift against each other).

One chirp = `period` ref cycles (default 20000 = 200 us); at cycle 0 TRIG1 rises (the LMX2491 starts RAMP0 on that edge,
LO_DESIGN_INPUT.md §3.2). Within a chirp (defaults from sim/radarsim/config.py and design/LO_DESIGN_INPUT.md §3.2):
    trig          high for cycles [0, trig_len)                      (1 us)
    unmuted       cycles [unmute_start, unmute_end) -> Tx mute low   (0 .. 160 us: the up-ramp; muted over retrace + dwell)
    window        decimator start at cycle win_start                 (12 us, D16 'inside')
    capture       raw-capture trigger at cycle 0 (whole chirps for bring-up step 9)
Chirps run in frames of `chirps` (default 256 = 2 Tx x 128); the Tx index alternates every chirp (CONCEPT.md, owner
2026-12-03). `frames` = 0 runs until `run` is cleared (at the end of the frame); otherwise it stops after that many
frames (Tx stays muted) and starts again only after `run` has been cleared and set.

Registers (prefix ``tim_``, written in sys, used in ref; change them only while stopped): ctrl (bit0 run), period,
trig_len, unmute_start, unmute_end, win_start, chirps, frames; status: running, frame, chirp (synchronised copies).
"""
from migen import If, Signal
from migen.genlib.cdc import MultiReg
from litex.gen import LiteXModule
from litex.soc.interconnect.csr import AutoCSR, CSRField, CSRStatus, CSRStorage


class ChirpTiming(LiteXModule, AutoCSR):
    def __init__(self, ref_hz=100e6):
        cyc = lambda s: int(round(s * ref_hz))
        self.ctrl = CSRStorage(fields=[CSRField("run", size=1)])
        self.period = CSRStorage(20, reset=cyc(200e-6))
        self.trig_len = CSRStorage(16, reset=cyc(1e-6))
        self.unmute_start = CSRStorage(20, reset=0)
        self.unmute_end = CSRStorage(20, reset=cyc(160e-6))
        self.win_start = CSRStorage(20, reset=cyc(12e-6))
        self.chirps = CSRStorage(16, reset=256)
        self.frames = CSRStorage(16, reset=0)
        self.status = CSRStatus(fields=[CSRField("running", size=1)])
        self.frame = CSRStatus(32)
        self.chirp = CSRStatus(16)

        # ref-domain outputs
        self.trig = Signal()
        self.mute = Signal(reset=1)
        self.tx = Signal()
        self.win_start_pulse = Signal()
        self.chirp_start = Signal()
        self.running = Signal()
        self.frame_no = Signal(32)
        self.chirp_no = Signal(16)

        # settings into ref (static while running)
        def to_ref(csr):
            s = Signal(len(csr.storage), reset=csr.storage.reset.value)
            self.specials += MultiReg(csr.storage, s, "ref", reset=csr.storage.reset.value)
            return s
        run = Signal()
        self.specials += MultiReg(self.ctrl.fields.run, run, "ref")
        period, trig_len = to_ref(self.period), to_ref(self.trig_len)
        u0, u1, ws = to_ref(self.unmute_start), to_ref(self.unmute_end), to_ref(self.win_start)
        chirps, frames = to_ref(self.chirps), to_ref(self.frames)

        t = Signal(20)
        frames_done = Signal(16)
        done = Signal()                               # stopped by the frame count: wait for run to be cleared first
        # The settings are static while running, so their "minus one" forms are registers, and the end of the chirp is
        # flagged one cycle ahead (t == period - 2) as a register: the inline subtract + compare + chirp/frame compares
        # were the ref critical path (2.3 ns logic + 7.6 ns routing of 10 ns, nextpnr 2026-12-24). Needs period >= 3.
        p_m2, c_m1, f_m1 = Signal(20), Signal(16), Signal(16)
        last_cycle, last_chirp, last_frame, frames_lim = Signal(), Signal(), Signal(), Signal()
        self.sync.ref += [p_m2.eq(period - 2), c_m1.eq(chirps - 1), f_m1.eq(frames - 1), frames_lim.eq(frames != 0),
                          last_cycle.eq(self.running & (t == p_m2) & ~last_cycle),
                          last_chirp.eq(self.chirp_no == c_m1), last_frame.eq(frames_done == f_m1)]
        self.sync.ref += [
            If(~run, done.eq(0)),
            If(~self.running,
                t.eq(0), self.chirp_no.eq(0), self.frame_no.eq(0), frames_done.eq(0),
                If(run & ~done, self.running.eq(1)))
            .Else(
                If(last_cycle,
                    t.eq(0),
                    If(last_chirp,
                        self.chirp_no.eq(0), self.frame_no.eq(self.frame_no + 1), frames_done.eq(frames_done + 1),
                        If(~run, self.running.eq(0)).Elif(frames_lim & last_frame,
                                                           self.running.eq(0), done.eq(1)))
                    .Else(self.chirp_no.eq(self.chirp_no + 1)))
                .Else(t.eq(t + 1))),
            # registered outputs (one cycle after t; all of them, so their relative timing is exact)
            self.trig.eq(self.running & (t < trig_len)),
            self.mute.eq(~(self.running & (t >= u0) & (t < u1))),
            self.tx.eq(self.chirp_no[0]),
            self.chirp_start.eq(self.running & (t == 0)),
            self.win_start_pulse.eq(self.running & (t == ws)),
        ]

        # status into sys
        run_s = Signal()
        self.specials += [MultiReg(self.running, run_s), MultiReg(self.frame_no, self.frame.status),
                          MultiReg(self.chirp_no, self.chirp.status)]      # display only: may be torn while running
        self.comb += self.status.fields.running.eq(run_s)
