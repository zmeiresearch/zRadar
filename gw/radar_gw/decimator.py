"""G4: /8 FIR decimator, bit-exact with sim/radarsim/fixedpoint.fir_decimate_fixed (the golden reference).

Coefficients come from the simulator at build time (decimate.design_fir + fixedpoint.quantize_fir: 128 taps, Q1.17), so
gateware and simulator cannot drift apart. Output k = sum_i h[i] x[127 + 8k - i] over the samples since `start`
(D16 'inside': no sample before the window start), then (acc + 2^12) >> 13 (half_up), saturated to 16 bits.

Polyphase accumulate form, no sample history. Output k lives in accumulator j = k mod 16 for its 128 input samples
n = 8k ... 8k + 127. Input n (phase p = n mod 8, q = (n div 8) mod 16) adds h[i] x[n] to every accumulator j, with
    i = 127 - p - 8 * ((q - j) mod 16)
(i = 127: the output starts, the accumulator is loaded; i = 0: it is complete). In the 100 MHz 'ref' domain each
25 MS/s sample gets 4 cycles: multiplier m (0..3) updates accumulator j = m + 4c in cycle c (fixed wiring, no muxes on the
accumulators); the tap index rotates instead. All channels sample together, so the counters and the 4 coefficient ROMs are
shared; per channel: 4 multipliers (MULT18X18D) and 16 accumulators. 8 channels = 32 of the 72 multipliers.
"""
import sys
from pathlib import Path

from migen import Array, Cat, ClockSignal, If, Instance, Memory, Module, Replicate, Signal

RATIO = 8
SLOTS = 16                 # numtaps / ratio
MULS = 4
CYCLES = SLOTS // MULS     # 4 = ref cycles per input sample (100 MHz / 25 MS/s)
ACC_BITS = 34              # 31 needed for these taps (fixedpoint.fir_acc_bits_required), +3
IN_BITS, COEF_BITS, OUT_BITS = 12, 18, 16
SHIFT = COEF_BITS - 1 + IN_BITS - OUT_BITS      # 13
L = RATIO * SLOTS


def coefficients():
    """Quantised taps from the simulator configuration (sim/radarsim)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sim"))
    from radarsim import RadarConfig, fixedpoint
    from radarsim.decimate import design_fir
    cfg = RadarConfig.default()
    assert cfg.decimation.ratio == RATIO and cfg.decimation.numtaps == L
    assert (cfg.adc.bits, cfg.fixed.fir_coef_bits, cfg.fixed.fir_out_bits) == (IN_BITS, COEF_BITS, OUT_BITS)
    assert cfg.fixed.rounding == "half_up"
    h_q, _ = fixedpoint.quantize_fir(design_fir(cfg), COEF_BITS)
    assert fixedpoint.fir_acc_bits_required(h_q, IN_BITS, COEF_BITS) <= ACC_BITS
    return [int(v) for v in h_q]


class RegMult(Module):
    """p = a * b (signed), registered inputs and output: 2 cycles of latency.

    hw=True: one ECP5 MULT18X18D with its internal input (A, B) and output registers on CLK0 (yosys did not pack fabric
    registers into the multipliers, and the combinational multiplier between fabric registers missed 100 MHz, nextpnr
    2026-12-06). hw=False: the same behaviour in fabric logic, for migen simulation. Register mapping of the primitive:
    UNVERIFIED in simulation, checked on the bench (raw capture decimated on the host vs the gateware stream, step 7)."""

    def __init__(self, a, b, p, hw=False):
        if not hw:
            ar, br = Signal.like(a), Signal.like(b)
            self.sync += [ar.eq(a), br.eq(b), p.eq(ar * br)]
            return
        a18, b18, p36 = Signal(18), Signal(18), Signal(36)
        self.comb += [a18.eq(Cat(a, Replicate(a[-1], 18 - len(a)))), b18.eq(Cat(b, Replicate(b[-1], 18 - len(b)))),
                      p.eq(p36[:len(p)])]
        ports = {f"i_A{i}": a18[i] for i in range(18)}
        ports.update({f"i_B{i}": b18[i] for i in range(18)})
        # unused inputs (C, SRIA/SRIB, spare clocks/enables/resets) stay unconnected: tied to 0 they made ~1700 arcs of
        # the constant-0 net, which nextpnr failed to route (2026-12-06)
        ports.update({f"o_P{i}": p36[i] for i in range(36)})
        self.specials += Instance("MULT18X18D",
            p_REG_INPUTA_CLK="CLK0", p_REG_INPUTB_CLK="CLK0", p_REG_OUTPUT_CLK="CLK0", p_REG_PIPELINE_CLK="NONE",
            p_REG_INPUTC_CLK="NONE", p_GSR="DISABLED", p_RESETMODE="SYNC", p_MULT_BYPASS="DISABLED",
            # SOURCEA/SOURCEB = 0: operands from the A/B pins (1 = the SRIA/SRIB cascade). Left open they gave a product
            # of 0 on hardware (board 1, 2026-12-25: inputs valid, P = 0); yosys's own mapping ties them to 0 too
            i_SIGNEDA=1, i_SIGNEDB=1, i_SOURCEA=0, i_SOURCEB=0, i_CLK0=ClockSignal(), i_CE0=1, i_RST0=0, **ports)


class KeepReg(Module):
    """q <= d, one flip-flop that synthesis keeps separate from identical copies (per-channel fan-out copies).

    hw=True: an ECP5 TRELLIS_FF instance with the keep attribute (yosys merges identical inferred registers, also with keep
    on the reg; it left 4 of 4 TRELLIS_FF instances in place, 2026-12-25); CE and LSR are left unconnected (no constant
    nets). hw=False: a plain register, for migen simulation."""

    def __init__(self, d, q, hw=False):
        if not hw:
            self.sync += q.eq(d)
            return
        self.specials += Instance("TRELLIS_FF", p_GSR="DISABLED", p_CEMUX="1", p_CLKMUX="CLK", p_REGSET="RESET",
                                  i_CLK=ClockSignal(), i_DI=d, o_Q=q, attr={"keep"})


class Decimator(Module):
    """sink: `valid` + `ready` (one sample vector per 4 cycles sustained; put a small FIFO in front to absorb jitter) + signed `x[ch]` (12 bit); `start` restarts the
    output count (sample 0 = first sample after start). source: `out_valid` strobe + signed `out[ch]` (16 bit) and
    `sat[ch]` (that output saturated). `overrun` latches on valid & ~ready: a lost sample only when
    `valid` is a strobe; behind a FIFO it also fires on a normal wait (ADCPath flags FIFO overflow instead)."""

    def __init__(self, h, n_channels=8, hw_mult=False):
        assert len(h) == L
        self.valid = Signal()
        self.start = Signal()
        self.x = [Signal((IN_BITS, True), name=f"x{ch}") for ch in range(n_channels)]
        self.out_valid = Signal()
        self.out = [Signal((OUT_BITS, True), name=f"out{ch}") for ch in range(n_channels)]
        self.sat = [Signal(name=f"sat{ch}") for ch in range(n_channels)]
        self.overrun = Signal()

        # --- shared control -----------------------------------------------------------------------------------------
        c = Signal(max=CYCLES + 1, reset=CYCLES)     # cycle within the sample; CYCLES = idle
        p = Signal(3)
        q = Signal(4)
        started = Signal(SLOTS)                      # accumulator j holds an output that started after `start`
        # A new sample is accepted when idle or in the last cycle of the current one: one sample per 4 cycles sustained.
        # `start` is latched and applies to the next accepted sample (n = 0); samples already in flight finish normally.
        accept = Signal()
        self.ready = Signal()
        pending = Signal()
        restart = Signal()                           # the accepted sample begins a new run
        sflag = Signal()                             # held for the 4 cycles of a sample that begins a new run
        self.comb += [self.ready.eq((c == CYCLES) | (c == CYCLES - 1)), accept.eq(self.valid & self.ready),
                      restart.eq(pending | self.start)]
        self.sync += [
            If(self.start & ~accept, pending.eq(1)).Elif(accept, pending.eq(0)),
            If(self.valid & ~self.ready, self.overrun.eq(1)),
            If(accept, c.eq(0), sflag.eq(restart)).Elif(c != CYCLES, c.eq(c + 1)),
            If(accept & restart, p.eq(0), q.eq(0), self.overrun.eq(0)).Elif(c == CYCLES - 1,   # sample done: advance n
                p.eq(p + 1),
                If(p == RATIO - 1, q.eq(q + 1))),
        ]
        xs = [Signal((IN_BITS, True), name=f"xs{ch}") for ch in range(n_channels)]
        self.sync += If(accept, *[xs[ch].eq(self.x[ch]) for ch in range(n_channels)])

        # coefficient per multiplier for (p, q, c): i = 127 - p - 8 * ((q - m - 4c) mod 16); ROM over (p, q, c) = 512 entries
        coefs = []
        rom_addr = Signal(9)
        cc = Signal(2)
        self.comb += [cc.eq(c[:2]), rom_addr.eq((p << 6) | (q << 2) | cc)]
        for m in range(MULS):
            table = []
            for pp in range(RATIO):
                for qq in range(SLOTS):
                    for c_ in range(CYCLES):
                        j = m + MULS * c_
                        table.append(h[L - 1 - pp - RATIO * ((qq - j) % SLOTS)])
            # a real memory (one 512 x 18 block RAM, address registered inside the RAM): an Array of 512 constants became
            # a 12-level logic cloud of 12.6-13.2 ns (nextpnr, 2026-12-06)
            rom = Memory(COEF_BITS, len(table), init=[v & ((1 << COEF_BITS) - 1) for v in table], name=f"coefrom{m}")
            rp = rom.get_port()                      # synchronous read: data one cycle after the address (stage 1)
            self.specials += rom, rp
            coef = Signal((COEF_BITS, True), name=f"coef{m}")
            # RAM -> fabric register (stage 1b) -> the multiplier's input register (stage 1c). The RAM's 5.6 ns
            # clock-to-output plus ~5 ns of routing to the 8 channels' multipliers missed 100 MHz (nextpnr, 2026-12-06).
            self.comb += rp.adr.eq(rom_addr)
            self.sync += coef.eq(rp.dat_r)
            coefs.append(coef)

        # stage 1 control (aligned with the registered coefficients and the sample)
        v1, c1, p1, q1, s1 = Signal(), Signal(2), Signal(3), Signal(4), Signal()
        self.sync += [v1.eq(c != CYCLES), c1.eq(cc), p1.eq(p), q1.eq(q), s1.eq(sflag & (c == 0))]
        # the sample travels with its coefficients: xs may already hold the next sample when stage 2 multiplies
        x0 = [Signal((IN_BITS, True), name=f"x0_{ch}") for ch in range(n_channels)]
        x0b = [Signal((IN_BITS, True), name=f"x0b_{ch}") for ch in range(n_channels)]
        self.sync += [x0[ch].eq(xs[ch]) for ch in range(n_channels)]
        self.sync += [x0b[ch].eq(x0[ch]) for ch in range(n_channels)]
        # stage 1b: registered RAM output (coef) and x0b; stage 1c: the multiplier's input registers
        v1b, c1b, p1b, q1b, s1b = Signal(), Signal(2), Signal(3), Signal(4), Signal()
        self.sync += [v1b.eq(v1), c1b.eq(c1), p1b.eq(p1), q1b.eq(q1), s1b.eq(s1)]
        v1c, c1c, p1c, q1c, s1c = Signal(), Signal(2), Signal(3), Signal(4), Signal()
        self.sync += [v1c.eq(v1b), c1c.eq(c1b), p1c.eq(p1b), q1c.eq(q1b), s1c.eq(s1b)]
        # stage 2: products registered
        v2, c2, p2, q2, s2 = Signal(), Signal(2), Signal(3), Signal(4), Signal()
        self.sync += [v2.eq(v1c), c2.eq(c1c), p2.eq(p1c), q2.eq(q1c), s2.eq(s1c)]

        # which accumulator starts (i = 127: (q - j) mod 16 = 0 and p = 0 -> j = q) and which completes
        # (i = 0: p = 7 and (q - j) mod 16 = 15 -> j = q + 1)
        j_start = q2
        j_done = Signal(4)
        self.comb += j_done.eq(q2 + 1)
        # started: cleared when the first sample of a new run reaches stage 2 (cycle 0, after every earlier sample has been
        # accumulated), then set for the accumulator whose output begins (p = 0, j = q)
        base = Signal(SLOTS)
        sets = Signal(SLOTS)
        self.comb += [base.eq(started & ~(s2 * (2**SLOTS - 1)))]
        self.comb += [sets[m + MULS * c_].eq(v2 & (p2 == 0) & (j_start == m + MULS * c_) & (c2 == c_))
                      for m in range(MULS) for c_ in range(CYCLES)]
        self.sync += started.eq(base | sets)

        # Completion: register which accumulator finished, read it one cycle later through a balanced 16:1 mux. A finished
        # accumulator stays still for 3 cycles (its next load is 4 cycles later). A priority chain of 16 'If's capturing
        # each adder output directly made a 16.8 ns path through ten carry chains (nextpnr, 2026-12-06).
        fin_hit = Signal()                               # some started output completes this cycle
        fin_j = Signal(4)
        fins = []
        accs = [[None] * SLOTS for _ in range(n_channels)]
        # Accumulator enables, decoded one stage early (from stage 1c) into registers per channel: hit_r[ch][c] = v2 &
        # (c2 == c), load_r[ch][j] = (p2 == 0) & (q2 == j), valid in stage 2 like the decode they replace. v2/c2/p2/q2
        # decoded at every accumulator of all channels was the ref critical path (one register fanned out over the
        # decimator: 1.4 ns logic + ~9 ns routing, 92.3-95.5 MHz in 1 of 8 seeds, nextpnr 2026-12-25).
        hit_r = [[Signal(name=f"hit{ch}_{c_}") for c_ in range(CYCLES)] for ch in range(n_channels)]
        load_r = [[Signal(name=f"load{ch}_{j}") for j in range(SLOTS)] for ch in range(n_channels)]
        for ch in range(n_channels):
            for c_ in range(CYCLES):
                self.submodules += KeepReg(v1c & (c1c == c_), hit_r[ch][c_], hw=hw_mult)
            for j in range(SLOTS):
                self.submodules += KeepReg((p1c == 0) & (q1c == j), load_r[ch][j], hw=hw_mult)
        for ch in range(n_channels):
            prods = []
            for m in range(MULS):
                pr = Signal((IN_BITS + COEF_BITS, True), name=f"pr{ch}_{m}")
                # inputs registered inside the multiplier (stage 1c), product registered (stage 2)
                self.submodules += RegMult(x0b[ch], coefs[m], pr, hw=hw_mult)
                prods.append(pr)
                if ch == 0 and m == 0:
                    # diagnostic taps (adc_path `dbg_` snapshot): multiplier 0 of channel 0, its inputs one stage earlier
                    self.dbg = {"coef": coefs[0], "x": x0b[0], "pr": pr, "v2": v2, "c2": c2, "p2": p2, "q2": q2}
            for m in range(MULS):
                for c_ in range(CYCLES):
                    j = m + MULS * c_
                    acc = Signal((ACC_BITS, True), name=f"acc{ch}_{j}")
                    accs[ch][j] = acc
                    if ch == 0 and j == 0:
                        self.dbg_acc = acc
                    self.sync += If(hit_r[ch][c_], If(load_r[ch][j], acc.eq(prods[m])).Else(acc.eq(acc + prods[m])))
                    if ch == 0:
                        fins.append(v2 & (c2 == c_) & (p2 == RATIO - 1) & (j_done == j) & started[j])
        self.comb += fin_hit.eq(Cat(*fins) != 0)
        # The 16:1 read is two registered 4:1 stages (the accumulator is still for 3 cycles, it is read in the first), and
        # every channel has its own select register: one 4-bit select driving 8 x 34 x 16:1 muxes was the ref critical
        # path (fan-out over the die + mux levels, 93.6-98.9 MHz in 4 of 8 seeds, nextpnr 2026-12-24). The copies hold
        # j ^ ch and read an array permuted the same way, so they differ and yosys cannot merge them back into one.
        sel_v, sel_v2, done_v = Signal(), Signal(), Signal()
        self.sync += [sel_v.eq(fin_hit), sel_v2.eq(sel_v), done_v.eq(sel_v2)]
        done_ch = [Signal((ACC_BITS, True), name=f"done{ch}") for ch in range(n_channels)]
        for ch in range(n_channels):
            k = ch % SLOTS
            sel_k, sel_k2 = Signal(4, name=f"sel_k{ch}"), Signal(2, name=f"sel_kh{ch}")
            self.sync += [sel_k.eq(j_done ^ k), sel_k2.eq(sel_k[2:4])]   # accumulator updated at the end of this cycle
            perm = [accs[ch][i ^ k] for i in range(SLOTS)]               # perm[j ^ k] = accs[j]
            mid = [Signal((ACC_BITS, True), name=f"mid{ch}_{g}") for g in range(SLOTS // 4)]
            self.sync += [mid[g].eq(Array(perm[4 * g:4 * g + 4])[sel_k[0:2]]) for g in range(SLOTS // 4)]
            self.sync += done_ch[ch].eq(Array(mid)[sel_k2])

        # round half up and shift (one stage), saturate (next stage)
        lo, hi = -(1 << (OUT_BITS - 1)), (1 << (OUT_BITS - 1)) - 1
        rnd_v = Signal()
        self.sync += rnd_v.eq(done_v)
        for ch in range(n_channels):
            r = Signal((ACC_BITS, True), name=f"rnd{ch}")
            self.sync += r.eq((done_ch[ch] + (1 << (SHIFT - 1))) >> SHIFT)
            self.sync += If(r > hi, self.out[ch].eq(hi), self.sat[ch].eq(1)).Elif(
                r < lo, self.out[ch].eq(lo), self.sat[ch].eq(1)).Else(self.out[ch].eq(r), self.sat[ch].eq(0))
        self.sync += self.out_valid.eq(rnd_v)

        # run_start: the boundary between runs in the OUTPUT stream. The first sample of a new run reaches stage 2 in cycle t
        # (s2); accumulators finishing in t still belong to the old run, from t + 1 only new ones can finish (started is
        # cleared). A finish in t leaves as out_valid in t + 5 (sel_v, sel_v2, done_v, rnd_v, out_valid), so run_start =
        # s2 delayed by 5: an out_valid in the same cycle is the old run's last, every later one is the new run's. Gating on
        # the raw `start` counted that old output as the new run's first (board 1, 2026-12-25: a chirp shifted by one output).
        rs = [Signal(name=f"run_start_d{k}") for k in range(5)]
        self.sync += [rs[0].eq(s2)] + [rs[k].eq(rs[k - 1]) for k in range(1, 5)]
        self.run_start = rs[4]
