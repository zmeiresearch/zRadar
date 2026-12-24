"""G4: raw ADC capture (25 MS/s, before decimation) for bring-up steps 7 and 9 (whole chirps, window start, leakage).

8 channels x DEPTH samples (16-bit, sign-extended 12-bit codes), stored as channel pairs in 4 memories of DEPTH x 32 bit
(low half = even channel): DEPTH 4096 = 164 us = one whole chirp; 4 x 4096 x 32 bit = 32 of the 108 block RAMs.
Written in 'ref'; read over the bus (Etherbone/UARTbone) as a memory region ``rawcap`` (word address = pair * DEPTH + n).

Registers (prefix ``cap_``): ``ctrl`` write bit0 = arm (capture starts with the next sample, or with the trigger input
when bit1 = 1: chirp start in G5); ``status`` bit0 = armed/capturing, bit1 = done; ``count`` samples written.
"""
from migen import If, Memory, Signal
from migen.genlib.cdc import MultiReg, PulseSynchronizer
from litex.gen import LiteXModule
from litex.soc.interconnect import wishbone
from litex.soc.interconnect.csr import AutoCSR, CSRField, CSRStatus, CSRStorage

DEPTH = 4096


class RawCapture(LiteXModule, AutoCSR):
    def __init__(self, valid, data, trigger=None, depth=DEPTH):
        assert len(data) % 2 == 0
        n_pairs = len(data) // 2
        self.ctrl = CSRStorage(fields=[CSRField("arm", size=1, pulse=True), CSRField("ext_trigger", size=1)])
        self.status = CSRStatus(fields=[CSRField("busy", size=1), CSRField("done", size=1)])
        self.count = CSRStatus(16)

        # arm: sys -> ref pulse
        self.ps = ps = PulseSynchronizer("sys", "ref")
        self.comb += ps.i.eq(self.ctrl.fields.arm)
        ext = Signal()
        self.specials += MultiReg(self.ctrl.fields.ext_trigger, ext, "ref")
        # one pipeline register on the words, the strobe and the trigger (delayed together, so the first captured sample
        # is unchanged): the block RAMs sit far from the receiver words and share them with the decimator and the checker
        valid_in, data_in = valid, data
        valid = Signal()
        data = [Signal(len(x), name=f"capd{k}") for k, x in enumerate(data_in)]
        trig = Signal()
        self.sync.ref += [valid.eq(valid_in), trig.eq(trigger if trigger is not None else 0)] + \
                         [d.eq(x) for d, x in zip(data, data_in)]

        armed, running, done = Signal(), Signal(), Signal()
        addr = Signal(max=depth + 1)
        we = Signal()
        self.sync.ref += [
            If(ps.o, armed.eq(1), running.eq(0), done.eq(0), addr.eq(0))
            .Elif(armed & (~ext | trig), armed.eq(0), running.eq(1)),
            If(running & valid,
                If(addr == depth - 1, running.eq(0), done.eq(1)),
                addr.eq(addr + 1)),
        ]
        self.comb += we.eq(running & valid)

        # memories + bus readout
        self.mems = []
        self.bus = wishbone.Interface(data_width=32, address_width=32, addressing="word")
        srams = []
        for k in range(n_pairs):
            mem = Memory(32, depth, name=f"rawcap{k}")
            wp = mem.get_port(write_capable=True, clock_domain="ref")
            self.specials += mem, wp
            self.comb += [wp.adr.eq(addr), wp.we.eq(we), wp.dat_w.eq(_pack(data[2 * k], data[2 * k + 1]))]
            sram = wishbone.SRAM(mem, read_only=True)
            setattr(self, f"sram{k}", sram)
            srams.append(sram)
            self.mems.append(mem)
        # decode: word address bits [log2(depth)+..] select the pair
        abits = (depth - 1).bit_length()
        self.decoder = wishbone.Decoder(self.bus,
            [(lambda a, k=k: a[abits:abits + 2] == k, s.bus) for k, s in enumerate(srams)], register=True)

        busy_s, done_s = Signal(), Signal()
        self.specials += [MultiReg(armed | running, busy_s), MultiReg(done, done_s)]
        cnt_s = Signal(16)
        self.specials += MultiReg(addr, cnt_s)        # a count for display only (multi-bit, may be torn while running)
        self.comb += [self.status.fields.busy.eq(busy_s), self.status.fields.done.eq(done_s), self.count.status.eq(cnt_s)]


def _pack(lo, hi):
    from migen import Cat, Replicate
    # sign-extend the 12-bit codes to 16 bits
    return Cat(lo, Replicate(lo[-1], 16 - len(lo)), hi, Replicate(hi[-1], 16 - len(hi)))
