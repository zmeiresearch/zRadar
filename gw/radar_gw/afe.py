"""G3: AFE5801 control (SPI, RESET, PDN) and the serial-LVDS receiver (design/CARRIER_DESIGN_INPUT.md §5, SLOS591D).

LVDS format: 8 data lanes + FCLK, 12 bits per sample, DCLK = 6 x 25 MHz = 150 MHz DDR (2 bits per DCLK cycle), centred
(GDDRX1: IDDRX1F clocked by DCLK; the lanes sit in banks 2, 6 and 7, both sides of the device, so x2 gearing is not possible).

Structure, chosen to keep the 150 MHz DCLK domain to a few flip-flops per lane:
  LVDSPhy  (hardware only)  per lane DELAYF (dynamic, stepped from sys) -> IDDRX1F -> 2 bits per DCLK cycle.
  Deser    (simulatable)    dclk: shift 2 bits per cycle into a 24-bit history; every 6 cycles (one sample time) copy it into
                            one of two buffers and toggle a flag. Each buffer then stays still for 12 cycles = 80 ns.
                            ref (100 MHz, same AD9508 source): synchronise the flag, take the other buffer, and only there do
                            the slow work: Q0/Q1 swap, lane inversion, 12-bit window at a CSR offset (0..11), bit order,
                            and the test-pattern checker.
The alignment (offset, swap, bit order, per-lane delay) is found by the host with the AFE test patterns (CARRIER_BRINGUP
step 6); the gateware only provides the knobs and the error counters.
AFE output format: 2's complement by default (register 4[3] DFS = 0, SLOS591D p. 23).
"""
from migen import Array, Cat, ClockDomain, ClockSignal, If, Instance, Module, Record, Replicate, Signal
from migen.genlib.cdc import MultiReg
from litex.gen import LiteXModule
from litex.soc.cores.spi import SPIMaster
from litex.soc.interconnect.csr import AutoCSR, CSRField, CSRStatus, CSRStorage

N_LANES = 9            # 8 data + FCLK (index 8)
BITS = 12
FCLK_WORD = 0xFC0      # frame clock sampled as data: high for the first 6 bit times (MSB-first view)


class AFEControl(LiteXModule, AutoCSR):
    """SPI (24-bit frames, <= 5 MHz, user decision 2026-10-15), RESET pulse (active high) and PDN level.

    Registers: ``afe_spi_*`` (LiteX SPIMaster: control start/length, status done, mosi, miso), ``afe_ctrl`` bit0 = PDN
    (1 = power down; default 0 = powered, as the 10 k pull-down), ``afe_reset_us`` write N = RESET high for N us.
    """

    def __init__(self, pads, sys_clk_freq):
        spi_pads = Record([("clk", 1), ("cs_n", 1), ("mosi", 1), ("miso", 1)])
        self.spi = SPIMaster(spi_pads, data_width=24, sys_clk_freq=sys_clk_freq, spi_clk_freq=5e6)
        self.ctrl = CSRStorage(fields=[CSRField("pdn", size=1)])
        self.reset_us = CSRStorage(16)
        us = int(round(sys_clk_freq / 1e6))
        pre = Signal(max=us)
        left = Signal(16)
        self.sync += If(self.reset_us.re & (self.reset_us.storage != 0), left.eq(self.reset_us.storage), pre.eq(0)).Elif(
            left != 0, If(pre == us - 1, pre.eq(0), left.eq(left - 1)).Else(pre.eq(pre + 1)))
        if pads is not None:
            self.comb += [pads.sclk.eq(spi_pads.clk), pads.sen.eq(spi_pads.cs_n), pads.sdata.eq(spi_pads.mosi),
                          spi_pads.miso.eq(pads.sdout), pads.reset.eq(left != 0), pads.pdn.eq(self.ctrl.fields.pdn)]


class LVDSPhy(LiteXModule, AutoCSR):
    """DELAYF + IDDRX1F per lane, DCLK as the 'dclk' clock domain. Hardware only (vendor primitives).

    ``lvds_delay``: write (lane mask bits 8:0, bit 16 = direction 1 = more delay, bit 17 = load default, bit 18 = move):
    one sys-cycle pulse on MOVE/LOADN of the selected lanes (~25 ps per step, 128 steps, FPGA-TN-02035).
    """

    def __init__(self, pads):
        self.cd_dclk = ClockDomain("dclk", reset_less=True)
        self.comb += self.cd_dclk.clk.eq(pads.dclk)
        self.bits = [Signal(2, name=f"lane{i}_bits") for i in range(N_LANES)]
        self.delay = CSRStorage(19)
        lanes = [pads.d[i] for i in range(8)] + [pads.fclk]
        mask = self.delay.storage[:N_LANES]
        move, loadn = Signal(), Signal(reset=1)
        self.sync += [move.eq(self.delay.re & self.delay.storage[18]), loadn.eq(~(self.delay.re & self.delay.storage[17]))]
        for i, pin in enumerate(lanes):
            z = Signal()
            self.specials += Instance("DELAYF", p_DEL_MODE="USER_DEFINED", p_DEL_VALUE=0,
                                      i_A=pin, i_LOADN=loadn | ~mask[i], i_MOVE=move & mask[i],
                                      i_DIRECTION=~self.delay.storage[16], o_Z=z)
            self.specials += Instance("IDDRX1F", i_D=z, i_SCLK=ClockSignal("dclk"), i_RST=0,
                                      o_Q0=self.bits[i][0], o_Q1=self.bits[i][1])


class Deser(LiteXModule, AutoCSR):
    """2-bit-per-DCLK lane streams -> 12-bit words in 'ref', plus the pattern checker (prefix ``lvds_``).

    cfg       offset (3:0, bit offset 0..11 of the word in the 24-bit window), swap (bit 4, swap Q0/Q1), lsb_first
              (bit 5), invert mask (17:9, default = lanes routed with _P on the complement ball)
    pattern   0 off, 1 ramp (+1 per sample), 2 constant = ``lvds_pattern_value`` (sync 0xFC0, deskew 0x555, custom...)
    fclk      FCLK lane word at the current settings (0xFC0 when aligned MSB first; lsb_first reverses it: 0x03F)
    errors_N  per data lane, saturating 16-bit mismatch counter (cleared by writing lvds_clear)
    words     sample vectors received (u32)
    """

    def __init__(self, bits, invert_default=0):
        self.cfg = CSRStorage(18, reset=invert_default << 9)
        self.pattern = CSRStorage(2)
        self.pattern_value = CSRStorage(BITS, reset=FCLK_WORD)
        self.clear = CSRStorage(1)
        self.fclk = CSRStatus(BITS)
        self.words_count = CSRStatus(32)
        self._lane_word, self._errors = [], []
        for i in range(8):
            w, e = CSRStatus(BITS, name=f"word{i}"), CSRStatus(16, name=f"errors{i}")
            setattr(self, f"word{i}", w)
            setattr(self, f"errors{i}", e)
            self._lane_word.append(w)
            self._errors.append(e)

        # outputs (ref domain)
        self.valid = Signal()                        # one-cycle strobe per sample vector
        self.data = [Signal((BITS, True), name=f"adc{i}") for i in range(8)]

        # --- dclk: history, frame counter, double buffer, toggle ------------------------------------------------
        # One phase counter and one buffer select, each lane taking a registered copy of that state next to its pins:
        # every lane captures in the same cycle into the same buffer by construction, whatever the start-up state (the
        # dclk domain has no reset). Owner's option 1, 2026-12-25: the 2026-12-06 version had a counter and a select per
        # lane, aligned only by their bitstream initial values; on board 1 they started out of step, randomly per load.
        # A direct fan-out of one capture enable to 432 flip-flops on both sides of the die needed 7.3 ns of routing
        # (nextpnr, 2026-12-06) against the 6.7 ns cycle; here the long routes drive only the copy flip-flops.
        # Lane i copies (ph + i) mod 6 and sel ^ (i & 1), and undoes the offset (compare with (5 + i) mod 6, xor again), so
        # that yosys keeps several copies instead of one: it still merges equal bits (2026-12-25 build: counter copies of
        # lanes 0/6, 1/7, 2/8 shared, select copies one even and one odd). Correct either way (every copy is one cycle
        # behind the same central registers); dclk met 197.9 MHz against 150 MHz with this structure.
        hist = [Signal(24, name=f"hist{i}") for i in range(N_LANES)]
        bufs = [[Signal(24, name=f"buf{b}_{i}") for i in range(N_LANES)] for b in (0, 1)]
        ph_c = Signal(max=6, name="ph_c")
        sel_c = Signal(name="sel_c")
        self.sync.dclk += [If(ph_c == 5, ph_c.eq(0), sel_c.eq(~sel_c)).Else(ph_c.eq(ph_c + 1))]
        sels = []
        self._dclk_state = (ph_c, sel_c, [])          # for the start-up test (gw/tests/test_afe_deser.py)
        for i in range(N_LANES):
            ph_l = Signal(max=6, name=f"ph{i}")
            sel_x = Signal(name=f"selx{i}")
            cap = Signal(name=f"cap{i}")
            sel_i = Signal(name=f"sel{i}")
            phi = Signal(max=6, name=f"phi{i}")
            self.comb += [
                If(ph_c >= 6 - i % 6, phi.eq(ph_c - (6 - i % 6))).Else(phi.eq(ph_c + i % 6)),   # (ph_c + i) mod 6
                cap.eq(ph_l == (5 + i) % 6),                             # ph_c was 5 one cycle ago
                sel_i.eq(sel_x ^ (i & 1)),                               # sel_c one cycle ago: still the old value at cap
            ]
            self.sync.dclk += [
                ph_l.eq(phi), sel_x.eq(sel_c ^ (i & 1)),
                hist[i].eq(Cat(bits[i], hist[i][:22])),                  # newest pair in bits 1:0
                # at cap, sel_i is the select before the toggle: write the buffer it does not name; one cycle later
                # sel_i names the buffer just written (the meaning the ref side expects)
                If(cap, If(sel_i, bufs[0][i].eq(hist[i])).Else(bufs[1][i].eq(hist[i]))),
            ]
            sels.append(sel_i)
            self._dclk_state[2].append((ph_l, sel_x))
        tog = sels[8]                                     # the FCLK lane's select doubles as the hand-over flag

        # --- ref: take the stable buffer -------------------------------------------------------------------------
        # all lanes' selects toggle together, so the synchronised flag also says which buffer was written last (a second
        # synchroniser could disagree with it for a cycle and pick the buffer being written).
        tog_s, tog_d = Signal(), Signal()
        self.specials += MultiReg(tog, tog_s, "ref")
        sel_s = tog_s
        new = Signal()
        win = [Signal(24, name=f"win{i}") for i in range(N_LANES)]
        self.sync.ref += [tog_d.eq(tog_s), new.eq(tog_s ^ tog_d)]
        # sel_s is the buffer written last: it is stable (the next write goes to the other one, 40 ns later)
        self.sync.ref += If(tog_s ^ tog_d, *[win[i].eq(Array([bufs[0][i], bufs[1][i]])[sel_s]) for i in range(N_LANES)])

        cfg = self.cfg.storage
        offset, swap, lsb_first, inv = cfg[0:4], cfg[4], cfg[5], cfg[9:18]
        words = [Signal(BITS, name=f"w{i}") for i in range(N_LANES)]
        stage = Signal()
        for i in range(N_LANES):
            # history: bit 23 oldest ... bit 0 newest; per DCLK pair Q0 was sampled first (rising edge) unless swapped
            t = Signal(24, name=f"t{i}")
            pairs = [Cat(win[i][2 * k + 1], win[i][2 * k]) for k in range(12)]
            pairs_sw = [Cat(win[i][2 * k], win[i][2 * k + 1]) for k in range(12)]
            self.comb += If(swap, t.eq(Cat(*pairs_sw))).Else(t.eq(Cat(*pairs)))
            tinv = Signal(24, name=f"ti{i}")
            self.comb += tinv.eq(t ^ Replicate(inv[i], 24))
            # t: bit 0 = newest in time. Word at offset o = 12 consecutive bit times ending o bits before the newest.
            choices = Array([tinv[o:o + BITS] for o in range(12)])
            msb_view = Signal(BITS, name=f"mv{i}")    # bit 11 = first in time
            self.comb += msb_view.eq(choices[offset])
            rev = Cat(*[msb_view[BITS - 1 - k] for k in range(BITS)])
            self.sync.ref += If(new, If(lsb_first, words[i].eq(rev)).Else(words[i].eq(msb_view)))
        self.sync.ref += stage.eq(new)
        self.comb += [self.valid.eq(stage)] + [self.data[i].eq(words[i]) for i in range(8)]

        # --- status and pattern checker ------------------------------------------------------------------------
        # Pipelined away from the words: the words sit next to the decimator FIFO, the checker and status registers next
        # to the CSR bank, and the direct path needed 5.2 ns of routing into a carry chain (9.8 ns of the 10 ns cycle,
        # nextpnr 2026-12-24). Stage c: local copy of the words; stage m: per-lane mismatch; then the counters.
        c_stage, m_stage = Signal(), Signal()
        c_w = [Signal(BITS, name=f"cw{i}") for i in range(N_LANES)]
        self.sync.ref += [c_stage.eq(stage), m_stage.eq(c_stage)] + [c_w[i].eq(words[i]) for i in range(N_LANES)]
        prev = [Signal(BITS, name=f"prev{i}") for i in range(8)]
        armed = Signal()
        self.sync.ref += [If(c_stage, self.fclk.status.eq(c_w[8]), self.words_count.status.eq(self.words_count.status + 1)),
                          If(m_stage, armed.eq(1))]
        clear = Signal()
        self.specials += MultiReg(self.clear.storage, clear, "ref")
        checking = Signal()
        self.sync.ref += checking.eq(self.pattern.storage != 0)
        for i in range(8):
            exp = Signal(BITS, name=f"exp{i}")
            mism = Signal(name=f"mism{i}")
            self.comb += If(self.pattern.storage == 1, exp.eq(prev[i] + 1)).Else(exp.eq(self.pattern_value.storage))
            err = self._errors[i].status
            self.sync.ref += [
                If(c_stage, prev[i].eq(c_w[i]), self._lane_word[i].status.eq(c_w[i]), mism.eq(c_w[i] != exp)),
                If(clear, err.eq(0)).Elif(m_stage & armed & checking & mism & (err != 0xFFFF), err.eq(err + 1)),
            ]
