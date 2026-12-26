"""G3 + G4 glue: LVDS receiver -> (raw capture) -> decimator -> sys-domain 32-bit stream for the UDP streamer.

Domains: dclk (150 MHz, AFE DCLK) only inside Deser; ref (100 MHz, SYSCLK25 x 4, same AD9508 as the ADC clock) for the
words, the decimator and the capture write side; sys for registers, the capture read side and the stream.
A 4-deep FIFO in front of the decimator absorbs the +-1 ref-cycle jitter of the dclk -> ref crossing (sample spacing is 4
ref cycles on average, exactly, because both clocks come from the AD9508).

Registers (prefix ``adc_``): ``ctrl`` bit0 = start (pulse: the next sample is n = 0 of a new run; G5 drives it from the
chirp timing), ``status`` bit0 = overrun (a sample vector arrived while the jitter FIFO was full, i.e. a sample was
lost; latched), bit1 = an output saturated (latched), bit2 = stream drop (a vector arrived while the previous one was
still in the converter, latched); all three cleared by ``adc_clear``.
"""
from migen import Array, Cat, ClockDomainsRenamer, If, Module, Signal
from migen.genlib.cdc import MultiReg, PulseSynchronizer
from litex.gen import LiteXModule
from litex.soc.interconnect import stream
from litex.soc.interconnect.csr import AutoCSR, CSRField, CSRStatus, CSRStorage

from .afe import Deser, LVDSPhy
from .capture import RawCapture
from .decimator import Decimator, coefficients


class ADCPath(LiteXModule, AutoCSR):
    def __init__(self, lvds_pads, invert_mask, sim_bits=None, timing=None):
        if sim_bits is None:
            self.phy = LVDSPhy(lvds_pads)
            bits = self.phy.bits
        else:
            bits = sim_bits
        self.deser = Deser(bits, invert_default=invert_mask)
        d = self.deser

        # jitter FIFO (ref) -> decimator (ref)
        self.feed = jf = ClockDomainsRenamer("ref")(JitterFeed())
        self.comb += [jf.valid.eq(d.valid)] + [jf.x[ch].eq(d.data[ch]) for ch in range(8)]
        self.dec = dec = ClockDomainsRenamer("ref")(Decimator(coefficients(), hw_mult=sim_bits is None))
        self.comb += [dec.valid.eq(jf.source.valid), jf.source.ready.eq(dec.ready)] + \
                     [dec.x[ch].eq(getattr(jf.source, f"x{ch}")) for ch in range(8)]

        # control / status
        self.ctrl = CSRStorage(fields=[CSRField("start", size=1, pulse=True)])
        self.clear = CSRStorage(fields=[CSRField("clear", size=1, pulse=True)])
        self.status = CSRStatus(fields=[CSRField("overrun", size=1), CSRField("saturated", size=1),
                                        CSRField("drop", size=1)])
        self.n_out = CSRStorage(16, reset=446)       # outputs forwarded per start (D16: 446 per chirp); 0 = continuous
        self.ps_start = PulseSynchronizer("sys", "ref")
        self.ps_clear = PulseSynchronizer("sys", "ref")
        start = Signal()
        t_start = timing.win_start_pulse if timing is not None else 0
        self.comb += [self.ps_start.i.eq(self.ctrl.fields.start), self.ps_clear.i.eq(self.clear.fields.clear),
                      start.eq(self.ps_start.o | t_start), dec.start.eq(start), jf.clear.eq(self.ps_clear.o)]

        # raw capture of the receiver words (before the decimator); triggered by the chirp start when armed with ext
        self.cap = RawCapture(d.valid, d.data, trigger=timing.chirp_start if timing is not None else None)

        # per-run gating and metadata (ref): only the first n_out outputs after a start, the first one flagged, with the
        # frame / chirp / Tx number latched at the start
        n_out = Signal(16, reset=446)
        self.specials += MultiReg(self.n_out.storage, n_out, "ref", reset=446)
        m_frame, m_chirp, m_tx = Signal(32), Signal(16), Signal()
        self.sync.ref += If(start, *([m_frame.eq(timing.frame_no), m_chirp.eq(timing.chirp_no), m_tx.eq(timing.tx)]
                                     if timing is not None else [m_frame.eq(0), m_chirp.eq(0), m_tx.eq(0)]))
        self.gate = gate = ClockDomainsRenamer("ref")(RunGate(dec.out_valid, dec.run_start, n_out))
        fwd, first_pending = gate.fwd, gate.first_pending

        # decimated vector -> sys: one output per 32 ref cycles (320 ns), so a held register + toggle is enough; an async
        # FIFO here had a 10.8 ns write-pointer path at 100 MHz (nextpnr, 2026-12-06). ref holds the 128-bit vector and
        # toggles; sys synchronises the toggle (~75 ns) and copies the still-stable vector into the 128 -> 32 converter.
        held = Signal(128)
        held_meta = Signal(50)                        # first, tx, chirp[16], frame[32]
        htog = Signal()
        self.sync.ref += If(fwd, held.eq(Cat(*[dec.out[ch] for ch in range(8)])),
                            held_meta.eq(Cat(first_pending, m_tx, m_chirp, m_frame)), htog.eq(~htog))
        htog_s, htog_d = Signal(), Signal()
        self.specials += MultiReg(htog, htog_s)
        new_vec = Signal()
        self.comb += new_vec.eq(htog_s ^ htog_d)
        self.sync += htog_d.eq(htog_s)

        # sys: 4 words per vector (low half = even channel), `first` on word 0; chirp metadata on its own endpoint
        self.source = stream.Endpoint([("data", 32)])   # + the endpoint's own `first` bit on word 0 of a chirp
        self.meta = stream.Endpoint([("frame", 32), ("chirp", 16), ("tx", 1)])
        vec, meta = Signal(128), Signal(50)
        widx = Signal(3, reset=4)                     # 4 = idle
        busy = Signal()
        self.comb += [busy.eq(widx != 4),
                      self.source.valid.eq(busy),
                      self.source.data.eq(Array([vec[32 * k:32 * k + 32] for k in range(4)] + [0] * 4)[widx]),
                      self.source.first.eq((widx == 0) & meta[0])]
        meta_v = Signal()
        self.comb += [self.meta.valid.eq(meta_v), self.meta.tx.eq(meta[1]), self.meta.chirp.eq(meta[2:18]),
                      self.meta.frame.eq(meta[18:50])]
        drop = Signal()                               # sys: a new vector while the previous one is still being sent
        self.sync += [
            If(self.meta.ready, meta_v.eq(0)),        # first: a new vector in the same cycle sets it again (last wins)
            If(new_vec & ~busy, vec.eq(held), meta.eq(held_meta), widx.eq(0), meta_v.eq(held_meta[0]))
            .Elif(busy & self.source.ready, If(widx == 3, widx.eq(4)).Else(widx.eq(widx + 1))),
            If(self.clear.fields.clear, drop.eq(0)).Elif(new_vec & busy, drop.eq(1)),
        ]

        # diagnostic snapshot (bring-up step 7, decimator on hardware): a write to dbg_snap latches, at the next active
        # cycle 0 of a sample (v2, c2 = 0), channel 0's coefficient and sample at the multiplier inputs (one stage before
        # the product), multiplier 0's product, accumulator 0 and the stage-2 control; read the dbg_ registers afterwards
        self.dbg_snap = CSRStorage(fields=[CSRField("snap", size=1, pulse=True)])
        self.dbg_coef_x = CSRStatus(32, description="coef (17:0), sample (29:18), bit 31 = snapshot taken")
        self.dbg_pr = CSRStatus(32)
        self.dbg_acc = CSRStatus(32)
        self.dbg_ctrl = CSRStatus(16, description="p2 (2:0), q2 (6:3), c2 (8:7)")
        self.ps_dbg = PulseSynchronizer("sys", "ref")
        g = dec.dbg
        armed, taken = Signal(), Signal()
        s_cx, s_pr, s_acc, s_ctl = Signal(32), Signal(32), Signal(32), Signal(16)
        self.comb += self.ps_dbg.i.eq(self.dbg_snap.fields.snap)
        self.sync.ref += [
            If(self.ps_dbg.o, armed.eq(1), taken.eq(0)).Elif(armed & g["v2"] & (g["c2"] == 0),
                armed.eq(0), taken.eq(1),
                s_cx.eq(Cat(g["coef"], g["x"])), s_pr.eq(g["pr"]), s_acc.eq(dec.dbg_acc),
                s_ctl.eq(Cat(g["p2"], g["q2"], g["c2"]))),
        ]
        self.specials += [MultiReg(Cat(s_cx[:30], Signal(1), taken), self.dbg_coef_x.status), MultiReg(s_pr, self.dbg_pr.status),
                          MultiReg(s_acc, self.dbg_acc.status), MultiReg(s_ctl, self.dbg_ctrl.status)]

        sat_l = Signal()
        self.sync.ref += If(self.ps_clear.o, sat_l.eq(0)).Elif(dec.out_valid & (Cat(*dec.sat) != 0), sat_l.eq(1))
        ov, sat = Signal(), Signal()
        # overrun = a lost sample (the jitter FIFO full when the receiver delivers one). Until 2026-12-26 this was the
        # decimator's own `overrun` (valid & ~ready), which behind the FIFO also fires on the normal one-cycle wait of a
        # sample that arrives 3 ref cycles after the previous one, and cleared only at the next run start: it read True
        # on board 1 while every output was bit-exact and nothing was lost.
        self.specials += [MultiReg(jf.overflow, ov), MultiReg(sat_l, sat)]
        self.comb += [self.status.fields.overrun.eq(ov), self.status.fields.saturated.eq(sat),
                      self.status.fields.drop.eq(drop)]


class JitterFeed(Module):
    """The receiver's sample strobe (`valid` + `x[ch]`, one vector per 4 cycles on average, +-1 cycle of crossing
    jitter) into a 4-deep FIFO whose `source` feeds the decimator. `overflow` latches when a vector arrives while the
    FIFO is full (that vector is lost); `clear` resets it. A waiting vector (source valid while the decimator is not
    ready) is normal and not flagged."""

    def __init__(self, n_channels=8, depth=4):
        self.valid = Signal()
        self.x = [Signal((12, True), name=f"jx{ch}") for ch in range(n_channels)]
        self.clear = Signal()
        self.overflow = Signal()
        self.submodules.fifo = fifo = stream.SyncFIFO([(f"x{ch}", 12) for ch in range(n_channels)], depth)
        self.source = fifo.source
        self.comb += [fifo.sink.valid.eq(self.valid)] + [getattr(fifo.sink, f"x{ch}").eq(self.x[ch])
                                                          for ch in range(n_channels)]
        self.sync += If(self.clear, self.overflow.eq(0)).Elif(self.valid & ~fifo.sink.ready, self.overflow.eq(1))


class RunGate(Module):
    """Per-run output gating (sys = the decimator's domain): forward only the first `n_out` outputs after a `start` (0 =
    all), and flag the first one forwarded (`first_pending` is still set when `fwd` carries it). `start` is the
    decimator's `run_start` (the run boundary in the output stream); an output in the same cycle is the previous run's
    last and is dropped.

    `room` = (n_out == 0) | (outcnt < n_out) is registered from the value outcnt takes this cycle (0 after a start, +1
    after an output), so `fwd` equals the unregistered form in every cycle; a change of n_out acts one cycle later. The
    16-bit compare between out_valid and the 178 clock enables it drives was a ref critical path (nextpnr 2026-12-25)."""

    def __init__(self, out_valid, start, n_out):
        self.fwd = fwd = Signal()
        self.first_pending = first_pending = Signal()
        self.outcnt = outcnt = Signal(16, reset=0xFFFF)   # exhausted until the first start (else outputs before any run
                                                          # went out unflagged: udp_desync after the stream was enabled)
        room = Signal()
        outcnt_n = Signal(16)
        self.comb += [
            If(start, outcnt_n.eq(0)).Elif(out_valid & (outcnt != 0xFFFF), outcnt_n.eq(outcnt + 1)).Else(   # saturates
                outcnt_n.eq(outcnt)),
            fwd.eq(out_valid & room & ~start),
        ]
        self.sync += [
            room.eq((n_out == 0) | (outcnt_n < n_out)),
            outcnt.eq(outcnt_n),
            If(start, first_pending.eq(1)).Elif(fwd, first_pending.eq(0)),
        ]
