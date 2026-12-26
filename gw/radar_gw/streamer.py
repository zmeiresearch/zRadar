"""G2: UDP packet source on a LiteEth UDP user port (32-bit, sys domain).

Packet format v1 (gw/README.md "Packet format"): little-endian 32-bit words (LiteEth sends data[7:0] of each word first),
a 6-word header and N payload words.

    w0  magic 0x31524452 (bytes 'R' 'D' 'R' '1')
    w1  version (bits 7:0) = 1 | source (15:8) | header words (23:16) = 6 | flags (31:24)
    w2  sequence number of this source (u32, +1 per packet: gaps = lost packets)
    w3  frame number
    w4  chirp (15:0) | vector offset of the payload within the chirp (31:16) = word offset / 4
    w5  timestamp: sys clock cycles at packet start (u32, wraps)

Sources: 0 = test counter (payload = a u32 counter continuing across packets, so the host checks every word); 1 = raw
ADC capture (not used), 2 = decimated (G4; chirp structure G5).
"""
from migen import FSM, Cat, Constant, If, NextState, NextValue, ResetInserter, Signal
from litex.gen import LiteXModule
from litex.soc.interconnect import stream
from litex.soc.interconnect.csr import AutoCSR, CSRField, CSRStatus, CSRStorage

from liteeth.common import convert_ip

MAGIC = 0x31524452
VERSION = 1
HEADER_WORDS = 6
SOURCE_TEST = 0
SOURCE_DECIMATED = 2
MAX_PAYLOAD_WORDS = (1472 - 4 * HEADER_WORDS) // 4      # 362: UDP payload <= 1472 bytes (no IP fragmentation, MTU 1500)


class UDPStreamer(LiteXModule, AutoCSR):
    """Registers (prefix ``udp_``):

    ctrl           bit0 = enable, bit1 = source (0 = test counter, 1 = decimated samples from `data`, header source 2)
    dst_ip         destination IPv4 (default 192.168.1.100), dst_port / src_port (default 5000)
    payload_words  words per packet after the header (1..362, default 320 = 1280 B, owner 2026-12-18; a multiple of 4 keeps vectors whole)
    gap            idle sys cycles between packets (rate control; 0 = as fast as the core accepts)
    chirp_words    decimated words per chirp (default 4 x 446 = 1784); 0 = continuous (no chirp structure)
    packets        packets sent (u32); level: words waiting in the data FIFO; desync: chirp-structure errors (u16)

    Decimated source: `data` carries 32-bit words (two 16-bit channels each, 4 words per 8-channel vector) and `first` on
    the first word of a chirp; `meta` carries that chirp's frame / chirp / Tx number. Packets never cross a chirp: the
    last packet of a chirp is shorter. Header: w3 = frame, w4 = chirp (15:0) | vector offset within the chirp (31:16),
    w1 flags bit 0 = Tx index. A packet starts only when its whole payload is waiting, so it never stalls half-way.
    """

    def __init__(self, port, dst_ip="192.168.1.100", dst_port=5000, src_port=5000, data=None, meta=None, fifo_depth=2048):
        self.ctrl = CSRStorage(fields=[CSRField("enable", size=1), CSRField("source", size=1)])
        self.dst_ip = CSRStorage(32, reset=convert_ip(dst_ip))
        self.dst_port = CSRStorage(16, reset=dst_port)
        self.src_port = CSRStorage(16, reset=src_port)
        self.payload_words = CSRStorage(9, reset=320)
        self.gap = CSRStorage(32)
        self.chirp_words = CSRStorage(16, reset=4 * 446)
        self.packets = CSRStatus(32)
        self.level = CSRStatus(16)
        self.desync = CSRStatus(16)
        dsel = self.ctrl.fields.source
        chirp_mode = Signal()
        self.comb += chirp_mode.eq(dsel & (self.chirp_words.storage != 0))

        f_valid, f_data, f_first, f_ready = Signal(), Signal(32), Signal(), Signal()
        f_level = Signal(16)
        m_valid, m_ready = Signal(), Signal()
        m_frame, m_chirp, m_tx = Signal(32), Signal(16), Signal()
        if data is not None:
            # the endpoint's own `first` control bit marks the first word of a chirp (LiteX FIFOs carry it)
            self.fifo = fifo = ResetInserter()(stream.SyncFIFO([("data", 32)], fifo_depth, buffered=True))
            self.comb += [data.connect(fifo.sink), f_valid.eq(fifo.source.valid), f_data.eq(fifo.source.data),
                          f_first.eq(fifo.source.first), fifo.source.ready.eq(f_ready), f_level.eq(fifo.level)]
        if meta is not None:
            self.mfifo = mf = ResetInserter()(stream.SyncFIFO([("frame", 32), ("chirp", 16), ("tx", 1)], 8))
            self.comb += [meta.connect(mf.sink), m_valid.eq(mf.source.valid), mf.source.ready.eq(m_ready),
                          m_frame.eq(mf.source.frame), m_chirp.eq(mf.source.chirp), m_tx.eq(mf.source.tx)]
        self.comb += self.level.status.eq(f_level)

        vec_index = Signal(32)                         # continuous mode: payload words sent since enable
        src_code = Signal(8)                           # header source field: 0 test counter, 2 decimated
        self.comb += If(dsel, src_code.eq(SOURCE_DECIMATED)).Else(src_code.eq(SOURCE_TEST))
        remaining = Signal(16)                         # chirp mode: words left in the current chirp
        chirp_off = Signal(16)
        cur_frame, cur_chirp, cur_tx = Signal(32), Signal(16), Signal()
        # Chirp metadata and chirp words travel in separate FIFOs and are paired at the chirp's first word. A first word
        # swallowed inside a chirp (a chirp cut short, e.g. the AD9508 reset stopping the ADC clock) leaves its metadata
        # entry unpaired: `leak` counts them and the next chirp start drops that many entries first. Until 2026-12-26 they
        # stayed, and every later chirp carried the previous chirp's frame / chirp / Tx until the bitstream was reloaded
        # (board 1). Both FIFOs are also flushed while the streamer is disabled and idle, so every run starts clean.
        leak = Signal(3)

        src = port.sink               # into the UDP core
        n = Signal(9)                 # payload words of the current packet (latched)
        idx = Signal(10)              # word index within the packet
        seq = Signal(32)
        counter = Signal(32)
        tstamp = Signal(32)
        now = Signal(32)
        gap_cnt = Signal(32)
        self.sync += now.eq(now + 1)

        n_req = Signal(9)
        self.comb += If(self.payload_words.storage == 0, n_req.eq(1)).Elif(
            self.payload_words.storage > MAX_PAYLOAD_WORDS, n_req.eq(MAX_PAYLOAD_WORDS)).Else(n_req.eq(self.payload_words.storage))
        plen = Signal(9)
        self.comb += If(chirp_mode & (remaining < n_req), plen.eq(remaining)).Else(plen.eq(n_req))

        w3, w4, flags = Signal(32), Signal(32), Signal(8)
        self.comb += If(chirp_mode, w3.eq(cur_frame), w4.eq(Cat(cur_chirp, chirp_off[2:])), flags.eq(cur_tx)).Else(
            w3.eq(0), w4.eq(Cat(Constant(0, 16), vec_index[2:18])), flags.eq(0))
        header = [MAGIC, Cat(Constant(VERSION, 8), src_code, Constant(HEADER_WORDS, 8), flags), seq, w3, w4, tstamp]
        word = Signal(32)
        self.comb += [
            If(idx < HEADER_WORDS, *[If(idx == i, word.eq(h)) for i, h in enumerate(header)]).Elif(dsel, word.eq(f_data)).Else(
                word.eq(counter)),
            src.data.eq(word),
            src.dst_port.eq(self.dst_port.storage),
            src.src_port.eq(self.src_port.storage),
            src.ip_address.eq(self.dst_ip.storage),
            src.length.eq((n + HEADER_WORDS) << 2),
            src.last.eq(idx == n + HEADER_WORDS - 1),
            src.last_be.eq(0b1000),   # one-hot on the last valid byte: full word (only looked at with last)
        ]

        self.fsm = fsm = FSM(reset_state="IDLE")
        flush = Signal()
        self.comb += flush.eq(~self.ctrl.fields.enable & fsm.ongoing("IDLE"))
        if data is not None:
            self.comb += fifo.reset.eq(flush)
        if meta is not None:
            self.comb += mf.reset.eq(flush)
        fsm.act("IDLE",
            If(~self.ctrl.fields.enable, NextValue(vec_index, 0), NextValue(remaining, 0), NextValue(leak, 0)),
            If(gap_cnt != 0, NextValue(gap_cnt, gap_cnt - 1))
            .Elif(self.ctrl.fields.enable & chirp_mode & (remaining == 0) & (leak != 0),
                # drop the metadata of chirps whose first word was swallowed (none left: nothing to drop)
                If(m_valid, m_ready.eq(1), NextValue(leak, leak - 1)).Else(NextValue(leak, 0)))
            .Elif(self.ctrl.fields.enable & chirp_mode & (remaining == 0),
                # between chirps: the next word must open a chirp and its metadata must be there
                If(f_valid & f_first & m_valid,
                    m_ready.eq(1), NextValue(cur_frame, m_frame), NextValue(cur_chirp, m_chirp), NextValue(cur_tx, m_tx),
                    NextValue(remaining, self.chirp_words.storage), NextValue(chirp_off, 0))
                .Elif(f_valid & ~f_first,
                    f_ready.eq(1), NextValue(self.desync.status, self.desync.status + 1)))
            .Elif(self.ctrl.fields.enable & (~dsel | (f_level >= plen)),
                NextValue(n, plen), NextValue(idx, 0), NextValue(tstamp, now), NextState("SEND")))
        fsm.act("SEND",
            src.valid.eq(1),
            f_ready.eq(src.ready & dsel & (idx >= HEADER_WORDS)),
            If(src.ready,
                NextValue(idx, idx + 1),
                If(idx >= HEADER_WORDS,
                    NextValue(counter, counter + 1),
                    If(dsel, NextValue(vec_index, vec_index + 1)),
                    If(chirp_mode,
                        NextValue(remaining, remaining - 1), NextValue(chirp_off, chirp_off + 1),
                        If(f_first & (chirp_off != 0), NextValue(self.desync.status, self.desync.status + 1),
                            If(leak != 7, NextValue(leak, leak + 1))))),
                If(src.last,
                    NextValue(seq, seq + 1),
                    NextValue(self.packets.status, self.packets.status + 1),
                    NextValue(gap_cnt, self.gap.storage),
                    NextState("IDLE"))))
