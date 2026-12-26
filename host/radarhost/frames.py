"""G6: decimated stream (source 2, chirp mode) -> frames for radarsim.process_frame.

Each packet carries part of one chirp: header w3 = frame, w4 = chirp | vector offset, flags bit 0 = Tx index; payload =
4 words per 8-channel vector (gw/radar_gw/streamer.py). The assembler places the payload into a (8, n_chirps, n_dec)
int16 cube per frame and hands a frame out when all its chirps are complete, or when a later frame starts (then with a
mask of the missing chirps). Codes are the decimator's 16-bit outputs, so `to_radarsim` scales them by 2^-15 exactly like
the simulator's fixed FIR (sim/radarsim/simulate.py: decimated = codes / 2^(fir_out_bits - 1)).

AFE channel numbering: stream channel k = AFE channel k + 1. Bench (CARRIER_DESIGN_INPUT.md, rev 0.4.22): J1 IF1 -> AFE
ch7, J2 IF1 -> AFE ch5, so the bench Rx pair is AFE (7, 5) in J1, J2 order.
"""
from __future__ import annotations

import socket
import threading
import queue
import time
from dataclasses import dataclass, field

import numpy as np

from .adc import decimated_vectors
from .stream import parse

SOURCE_DECIMATED = 2
N_CH = 8
BENCH_AFE_CHANNELS = (7, 5)


@dataclass
class Frame:
    number: int
    codes: np.ndarray            # int16 (8, n_chirps, n_dec), stream channel order
    complete: np.ndarray         # bool (n_chirps,): every vector of the chirp arrived
    tx: np.ndarray               # int8 (n_chirps,): Tx index from the header (-1 = no packet seen)

    @property
    def ok(self):
        return bool(self.complete.all())


@dataclass
class AssemblerStats:
    packets: int = 0
    lost: int = 0                # sequence gaps
    foreign: int = 0             # not format v1 or not the decimated source
    out_of_range: int = 0        # chirp / offset outside the configured frame shape
    late: int = 0                # packets for a frame already handed out
    restarts: int = 0            # new runs seen (frame 0, chirp 0, offset 0 after other frames: grid restarted)
    frames: int = 0
    incomplete: int = 0
    tx_mismatch: int = 0         # header Tx index differs from the expected chirp parity


class FrameAssembler:
    """feed(datagram) -> list of finished Frames (usually empty). flush() hands out the frame in progress."""

    def __init__(self, n_chirps=256, n_dec=446, n_tx=2):
        self.n_chirps, self.n_dec, self.n_tx = n_chirps, n_dec, n_tx
        self.stats = AssemblerStats()
        self.next_seq = None
        self.cur = None              # frame number in progress
        self.done_before = None      # highest frame number handed out
        self._new()

    def _new(self):
        self.codes = np.zeros((N_CH, self.n_chirps, self.n_dec), dtype=np.int16)
        self.got = np.zeros((self.n_chirps, self.n_dec), dtype=bool)
        self.filled = 0              # vectors received so far (got.all() on every packet cost ~4 us)
        self.tx = np.full(self.n_chirps, -1, dtype=np.int8)

    def _emit(self):
        complete = self.got.all(axis=1)
        f = Frame(self.cur, self.codes, complete, self.tx)
        self.stats.frames += 1
        self.stats.incomplete += int(not f.ok)
        if self.n_tx > 1:
            seen = self.tx >= 0
            expect = np.arange(self.n_chirps) % self.n_tx
            self.stats.tx_mismatch += int(np.count_nonzero(self.tx[seen] != expect[seen]))
        self.done_before = self.cur
        self.cur = None
        self._new()
        return f

    def feed(self, datagram):
        s = self.stats
        try:
            h, p = parse(datagram)
        except ValueError:
            s.foreign += 1
            return []
        if h.source != SOURCE_DECIMATED:
            s.foreign += 1
            return []
        s.packets += 1
        if self.next_seq is not None and h.seq != self.next_seq:
            s.lost += (h.seq - self.next_seq) & 0xFFFFFFFF
        self.next_seq = (h.seq + 1) & 0xFFFFFFFF
        out = []
        if h.frame == 0 and h.chirp == 0 and h.offset == 0 and (self.done_before is not None or self.cur not in (None, 0)):
            # the chirp grid restarted (a new run on the same stream, e.g. after a ref loss): frame numbers start again
            if self.cur is not None:
                out.append(self._emit())
            self.done_before = None
            s.restarts += 1
        if self.done_before is not None and (h.frame == self.done_before
                                             or ((h.frame - self.done_before) & 0xFFFFFFFF) > 0x7FFFFFFF):
            s.late += 1
            return out
        if self.cur is not None and h.frame != self.cur:
            out.append(self._emit())
        self.cur = h.frame
        v = decimated_vectors(p)                              # (n, 8)
        n = len(v)
        if h.chirp >= self.n_chirps or h.offset + n > self.n_dec:
            s.out_of_range += 1
            return out
        self.codes[:, h.chirp, h.offset:h.offset + n] = v.T
        g = self.got[h.chirp, h.offset:h.offset + n]
        self.filled += n - int(np.count_nonzero(g))              # a repeated packet adds nothing
        g[:] = True
        self.tx[h.chirp] = h.flags & 1
        if self.filled == self.got.size:
            out.append(self._emit())
        return out

    def flush(self):
        return [self._emit()] if self.cur is not None else []


def to_radarsim(frame, cfg, afe_channels=None):
    """Frame -> (n_rx, n_chirps, n_dec) float array for radarsim.process_frame. afe_channels: AFE numbers (1..8) in array
    order; default: the bench pair when cfg has 2 Rx, else AFE 1..n_rx."""
    if afe_channels is None:
        afe_channels = BENCH_AFE_CHANNELS if cfg.array.n_rx == 2 else tuple(range(1, cfg.array.n_rx + 1))
    if len(afe_channels) != cfg.array.n_rx:
        raise ValueError(f"{len(afe_channels)} AFE channels for n_rx = {cfg.array.n_rx}")
    idx = [c - 1 for c in afe_channels]
    return frame.codes[idx].astype(float) / 2.0 ** (cfg.fixed.fir_out_bits - 1)


def packetize(codes, frame_no, payload_words=320, n_tx=2, seq0=0):
    """Reference packetiser mirroring gw/radar_gw/streamer.py in chirp mode (tests, replay). codes: int16 (8, n_chirps,
    n_dec). Packets never cross a chirp; the last one of a chirp is shorter."""
    from .stream import HEADER_WORDS, MAGIC
    vec_per_pkt = payload_words // 4
    seq = seq0
    out = []
    n_chirps, n_dec = codes.shape[1:]
    for c in range(n_chirps):
        u = codes[:, c, :].astype(np.int16).view(np.uint16).astype(np.uint32)      # (8, n_dec)
        words = (u[0::2] | (u[1::2] << 16)).T.reshape(-1)                            # 4 words per vector, pair order
        for off in range(0, n_dec, vec_per_pkt):
            pay = words[4 * off:4 * min(off + vec_per_pkt, n_dec)]
            flags = c % n_tx
            hdr = np.array([MAGIC, 1 | (SOURCE_DECIMATED << 8) | (HEADER_WORDS << 16) | (flags << 24), seq,
                            frame_no, c | (off << 16), 0], dtype=np.uint32)
            out.append(np.concatenate([hdr, pay]).astype("<u4").tobytes())
            seq = (seq + 1) & 0xFFFFFFFF
    return out


class Receiver:
    """Background UDP receiver, so the processing never blocks the socket (PROCESSING.md §3). With an `assembler` the
    thread also assembles and queues only finished Frames (~20/s): on the bench host a datagram queue between two threads
    lost 3 % of the packets at the bench rate (30k packets/s), receive + assemble in one thread none (board 1, 2026-12-26).
    Without one it queues the datagrams (tests, other consumers)."""

    def __init__(self, port=5000, bufsize=16 << 20, assembler=None):
        self.asm = assembler
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, bufsize)
        self.sock.bind(("", port))
        self.sock.settimeout(0.2)
        self.q = queue.SimpleQueue()
        self._stop = threading.Event()
        self.t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        recv, put, asm = self.sock.recv, self.q.put, self.asm
        while not self._stop.is_set():
            try:
                d = recv(2048)
            except socket.timeout:
                continue
            if asm is None:
                put(d)
            else:
                for f in asm.feed(d):
                    put(f)

    def __enter__(self):
        self.t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self.t.join(1.0)
        self.sock.close()


@dataclass
class RunStats:
    frames_processed: int = 0
    frames_skipped: int = 0      # dropped because processing fell behind (the newest frame wins)
    proc_s: list = field(default_factory=list)


def run(assembler, receiver, process, seconds=None, frames=None, keep_up=True):
    """Assemble frames from the receiver and call process(frame) on each. keep_up: when several frames are waiting,
    process only the newest and count the others as skipped. Stops after `seconds` or `frames` (processed)."""
    rs = RunStats()
    t0 = time.monotonic()
    in_thread = getattr(receiver, "asm", None) is assembler      # the receiver thread assembles and queues Frames
    take = (lambda x: [x]) if in_thread else assembler.feed
    while (seconds is None or time.monotonic() - t0 < seconds) and (frames is None or rs.frames_processed < frames):
        ready = []
        try:
            ready += take(receiver.q.get(timeout=0.2))
            for _ in range(100_000):                          # drain what is waiting (bounded)
                ready += take(receiver.q.get_nowait())
        except queue.Empty:
            pass
        if not ready:
            continue
        if keep_up and len(ready) > 1:
            rs.frames_skipped += len(ready) - 1
            ready = ready[-1:]
        for f in ready:
            t = time.monotonic()
            process(f)
            rs.proc_s.append(time.monotonic() - t)
            rs.frames_processed += 1
    return rs
