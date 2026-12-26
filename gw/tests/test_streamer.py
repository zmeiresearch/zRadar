"""G2 streamer in migen simulation, checked by the host's own parser (host/radarhost/stream.py): format v1 on both sides."""
import random
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "gw"), str(ROOT / "host"), str(Path(__file__).resolve().parent)]

from litex.soc.interconnect import stream  # noqa: E402
from liteeth.common import eth_udp_user_description  # noqa: E402
from migen.sim import run_simulation  # noqa: E402

from radar_gw.streamer import HEADER_WORDS, UDPStreamer  # noqa: E402
from radarhost.stream import CounterChecker, parse  # noqa: E402
from simutil import fragment_for_sim  # noqa: E402


class _Port:
    def __init__(self):
        self.sink = stream.Endpoint(eth_udp_user_description(32))


def _capture(payload_words, gap, n_packets, ready_prob=0.7, seed=3):
    port = _Port()
    dut = UDPStreamer(port)
    rng = random.Random(seed)
    packets, cur, meta = [], [], []

    def tb():
        yield dut.payload_words.storage.eq(payload_words)
        yield dut.gap.storage.eq(gap)
        yield dut.ctrl.fields.enable.eq(1)
        s = port.sink
        for _ in range(200_000):
            r = int(rng.random() < ready_prob)
            yield s.ready.eq(r)
            yield
            if (yield s.valid) and r:
                cur.append((yield s.data))
                if (yield s.last):
                    meta.append(((yield s.length), (yield s.dst_port), (yield s.ip_address), (yield s.last_be)))
                    packets.append(cur[:])
                    cur.clear()
                    if len(packets) == n_packets:
                        return
    run_simulation(dut, tb())
    return packets, meta


def test_packets_parse_and_count():
    packets, meta = _capture(payload_words=40, gap=7, n_packets=6)
    chk = CounterChecker()
    for words, (length, dport, ip, last_be) in zip(packets, meta):
        dgram = struct.pack(f"<{len(words)}I", *words)        # LiteEth sends data[7:0] first: little-endian words
        assert length == len(dgram) == 4 * (HEADER_WORDS + 40)
        assert dport == 5000 and ip == 0xC0A80164 and last_be == 0b1000
        chk.feed(dgram)
    s = chk.stats
    assert (s.packets, s.lost, s.bad_payload, s.foreign) == (6, 0, 0, 0)
    h, p = parse(struct.pack(f"<{len(packets[2])}I", *packets[2]))
    assert (h.version, h.source, h.seq) == (1, 0, 2) and p[0] == 2 * 40


def test_payload_clamped_to_mtu():
    packets, meta = _capture(payload_words=500, gap=0, n_packets=1, ready_prob=1.0)
    assert len(packets[0]) == HEADER_WORDS + 362 and meta[0][0] == 1472


def test_decimated_source_packets():
    """Source 2: payload = the FIFO words in order; packets start only with a whole payload waiting."""
    port = _Port()
    data = stream.Endpoint([("data", 32)])
    dut = UDPStreamer(port, data=data, fifo_depth=64)
    got, cur = [], []

    def producer():
        yield dut.chirp_words.storage.eq(0)            # continuous mode (no chirp structure)
        yield dut.payload_words.storage.eq(16)
        yield dut.ctrl.fields.source.eq(1)
        yield dut.ctrl.fields.enable.eq(1)
        w = 0
        while w < 200:                                # one word every 3 cycles: slower than the packet engine
            yield data.valid.eq(1)
            yield data.data.eq(0xA0000000 | w)
            yield
            while not (yield data.ready):
                yield
            w += 1
            yield data.valid.eq(0)
            yield
            yield

    def consumer():
        s = port.sink
        yield s.ready.eq(1)
        for _ in range(1200):
            yield
            if (yield s.valid):
                cur.append((yield s.data))
                if (yield s.last):
                    got.append(cur[:])
                    cur.clear()

    run_simulation(fragment_for_sim(dut), [producer(), consumer()])
    assert len(got) >= 10
    payload = []
    for k, words in enumerate(got):
        h, p = parse(struct.pack(f"<{len(words)}I", *words))
        assert h.source == 2 and h.seq == k and h.offset == 4 * k     # 16 words = 4 vectors per packet
        payload += [int(v) for v in p]
    assert payload == [0xA0000000 | i for i in range(len(payload))]


def test_chirp_packets_split_at_chirp_boundaries():
    """Chirp mode: 3 chirps of 10 words with payload 4: packets of 4, 4, 2 words per chirp; header frame/chirp/offset/tx."""
    port = _Port()
    data = stream.Endpoint([("data", 32)])
    meta = stream.Endpoint([("frame", 32), ("chirp", 16), ("tx", 1)])
    dut = UDPStreamer(port, data=data, meta=meta, fifo_depth=64)
    got, cur = [], []
    end = {}

    def producer():
        yield dut.chirp_words.storage.eq(10)
        yield dut.payload_words.storage.eq(4)
        yield dut.ctrl.fields.source.eq(1)
        yield dut.ctrl.fields.enable.eq(1)
        for c in range(3):
            yield meta.valid.eq(1)
            yield meta.frame.eq(7)
            yield meta.chirp.eq(c)
            yield meta.tx.eq(c & 1)
            yield
            while not (yield meta.ready):
                yield
            yield meta.valid.eq(0)
            for w in range(10):
                yield data.valid.eq(1)
                yield data.data.eq((c << 8) | w)
                yield data.first.eq(w == 0)
                yield
                while not (yield data.ready):
                    yield
            yield data.valid.eq(0)

    def consumer():
        s = port.sink
        yield s.ready.eq(1)
        for _ in range(800):
            yield
            if (yield s.valid):
                cur.append((yield s.data))
                if (yield s.last):
                    got.append(cur[:])
                    cur.clear()
        end["desync"] = yield dut.desync.status

    run_simulation(fragment_for_sim(dut), [producer(), consumer()])
    hdrs = [parse(struct.pack(f"<{len(w)}I", *w)) for w in got]
    assert [len(p) for _, p in hdrs] == [4, 4, 2] * 3
    assert [(h.frame, h.chirp, h.offset) for h, _ in hdrs] == [(7, c, o) for c in range(3) for o in (0, 1, 2)]
    assert [int(p[0]) for _, p in hdrs] == [(c << 8) | w for c in range(3) for w in (0, 4, 8)]
    assert end["desync"] == 0


def test_chirp_packets_match_host_packetizer():
    """G6: the gateware's chirp-mode packets equal host/radarhost/frames.packetize (except sequence and timestamp) and
    the host's FrameAssembler rebuilds the code cube: 8 channels, 3 chirps of 5 vectors, 2 vectors per packet."""
    import numpy as np
    from radarhost.frames import FrameAssembler, packetize
    codes = np.random.default_rng(1).integers(-32768, 32768, size=(8, 3, 5), dtype=np.int16)
    ref = packetize(codes, 9, payload_words=8)
    words = [np.frombuffer(d, "<u4")[HEADER_WORDS:] for d in ref]
    per_chirp = [np.concatenate(words[3 * c:3 * c + 3]) for c in range(3)]
    port = _Port()
    data = stream.Endpoint([("data", 32)])
    meta = stream.Endpoint([("frame", 32), ("chirp", 16), ("tx", 1)])
    dut = UDPStreamer(port, data=data, meta=meta, fifo_depth=64)
    got, cur = [], []

    def producer():
        yield dut.chirp_words.storage.eq(20)
        yield dut.payload_words.storage.eq(8)
        yield dut.ctrl.fields.source.eq(1)
        yield dut.ctrl.fields.enable.eq(1)
        for c in range(3):
            yield meta.valid.eq(1)
            yield meta.frame.eq(9)
            yield meta.chirp.eq(c)
            yield meta.tx.eq(c & 1)
            yield
            while not (yield meta.ready):
                yield
            yield meta.valid.eq(0)
            for i, w in enumerate(per_chirp[c]):
                yield data.valid.eq(1)
                yield data.data.eq(int(w))
                yield data.first.eq(i == 0)
                yield
                while not (yield data.ready):
                    yield
            yield data.valid.eq(0)

    def consumer():
        s = port.sink
        yield s.ready.eq(1)
        for _ in range(1000):
            yield
            if (yield s.valid):
                cur.append((yield s.data))
                if (yield s.last):
                    got.append(cur[:])
                    cur.clear()

    run_simulation(fragment_for_sim(dut), [producer(), consumer()])
    assert len(got) == len(ref) == 9
    for g, r in zip(got, ref):
        r = np.frombuffer(r, "<u4")
        g = np.array(g, dtype=np.uint32)
        keep = [0, 1, 3, 4] + list(range(HEADER_WORDS, len(r)))          # skip sequence (2) and timestamp (5)
        assert len(g) == len(r) and np.array_equal(g[keep], r[keep])
    asm = FrameAssembler(n_chirps=3, n_dec=5)
    frames = [f for d in got for f in asm.feed(struct.pack(f"<{len(d)}I", *d))]
    assert len(frames) == 1 and frames[0].ok and np.array_equal(frames[0].codes, codes)


def _chirp_run(script, chirp_words=10, payload_words=4, cycles=1500):
    """Drive the chirp-mode streamer from `script`: ("chirp", c, n_words) pushes chirp c's metadata and its first n_words
    words (data = c << 8 | w); ("enable", 0/1) sets ctrl.enable; ("idle", n) waits n cycles. Returns (header, payload)
    per packet and the desync count."""
    port = _Port()
    data = stream.Endpoint([("data", 32)])
    meta = stream.Endpoint([("frame", 32), ("chirp", 16), ("tx", 1)])
    dut = UDPStreamer(port, data=data, meta=meta, fifo_depth=64)
    got, cur, end = [], [], {}

    def producer():
        yield dut.chirp_words.storage.eq(chirp_words)
        yield dut.payload_words.storage.eq(payload_words)
        yield dut.ctrl.fields.source.eq(1)
        yield dut.ctrl.fields.enable.eq(1)
        for ev in script:
            if ev[0] == "enable":
                yield dut.ctrl.fields.enable.eq(ev[1])
                yield
            elif ev[0] == "idle":
                for _ in range(ev[1]):
                    yield
            else:
                _, c, nw = ev
                yield meta.valid.eq(1)
                yield meta.frame.eq(3)
                yield meta.chirp.eq(c)
                yield meta.tx.eq(c & 1)
                yield
                while not (yield meta.ready):
                    yield
                yield meta.valid.eq(0)
                for w in range(nw):
                    yield data.valid.eq(1)
                    yield data.data.eq((c << 8) | w)
                    yield data.first.eq(w == 0)
                    yield
                    while not (yield data.ready):
                        yield
                yield data.valid.eq(0)

    def consumer():
        s = port.sink
        yield s.ready.eq(1)
        for _ in range(cycles):
            yield
            if (yield s.valid):
                cur.append((yield s.data))
                if (yield s.last):
                    got.append(cur[:])
                    cur.clear()
        end["desync"] = yield dut.desync.status

    run_simulation(fragment_for_sim(dut), [producer(), consumer()])
    return [parse(struct.pack(f"<{len(w)}I", *w)) for w in got], end["desync"]


def _labels_match(pkts):
    """Every packet's header chirp / Tx equals the chirp its data came from, and the offset matches the word index."""
    return all(h.chirp == int(p[0]) >> 8 and (h.flags & 1) == (h.chirp & 1) and 4 * h.offset == (int(p[0]) & 0xFF)
               for h, p in pkts)


def test_cut_chirp_does_not_shift_later_labels():
    """A chirp cut after 3 of 10 words (the ADC clock stopping mid-chirp): the next chirp's words fill it up (desync), its
    rest is dropped, and from the chirp after that every packet carries its own chirp's metadata again (2026-12-26: the
    unpaired metadata entry used to stay, shifting every later label by one chirp)."""
    pkts, desync = _chirp_run([("chirp", 0, 10), ("chirp", 1, 3), ("chirp", 2, 10), ("chirp", 3, 10), ("chirp", 4, 10)])
    assert desync > 0
    tail = [(h, p) for h, p in pkts if int(p[0]) >> 8 >= 3]
    assert [(h.chirp, h.offset) for h, _ in tail] == [(c, o) for c in (3, 4) for o in (0, 1, 2)]
    assert _labels_match(tail) and _labels_match(pkts[:3])


def test_disable_mid_chirp_flushes_and_restarts_clean():
    """Disabled in the middle of a chirp, the rest of that chirp pushed while disabled: after enabling again the next
    chirps are complete and correctly labelled, with no leftover words or metadata."""
    pkts, desync = _chirp_run([("chirp", 0, 10), ("chirp", 1, 5), ("idle", 40), ("enable", 0), ("idle", 20),
                               ("chirp", 9, 10), ("idle", 20), ("enable", 1), ("chirp", 2, 10), ("chirp", 3, 10)])
    after = [(h, p) for h, p in pkts if int(p[0]) >> 8 in (2, 3)]
    assert [(h.chirp, h.offset) for h, _ in after] == [(c, o) for c in (2, 3) for o in (0, 1, 2)]
    assert _labels_match(pkts)
    assert not any(int(p[0]) >> 8 == 9 for _, p in pkts)                # pushed while disabled: dropped
