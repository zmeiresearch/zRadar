"""UDP stream receiver for packet format v1 (gw/radar_gw/streamer.py, gw/README.md): parse, check, measure.

Words are little-endian u32. Header: magic, version|source|header words|flags, sequence, frame, chirp|vector offset, timestamp.
"""
import socket
import struct
import time
from dataclasses import dataclass, field

import numpy as np

MAGIC = 0x31524452
HEADER_WORDS = 6
SOURCE_TEST = 0
_HDR = struct.Struct("<6I")


@dataclass
class Header:
    version: int
    source: int
    seq: int
    frame: int
    chirp: int
    offset: int
    timestamp: int
    flags: int = 0                # bit 0 = Tx index (decimated source, chirp mode)


def parse(datagram):
    """-> (Header, payload as np.uint32 array). Raises ValueError on a foreign or malformed packet."""
    n = len(datagram)
    if n < 4 * HEADER_WORDS or n % 4:
        raise ValueError(f"length {n}")
    magic, w1, seq, frame, w4, ts = _HDR.unpack_from(datagram)       # struct: ~1 us, numpy scalars cost ~3 us per packet
    if magic != MAGIC:
        swapped = magic.to_bytes(4, "little")[::-1]
        hint = " (byte-swapped words: check the gateware byte order)" if int.from_bytes(swapped, "little") == MAGIC else ""
        raise ValueError(f"magic 0x{magic:08x}{hint}")
    hw = w1 >> 16 & 0xFF
    h = Header(version=w1 & 0xFF, source=w1 >> 8 & 0xFF, seq=seq, frame=frame, chirp=w4 & 0xFFFF, offset=w4 >> 16,
               timestamp=ts, flags=w1 >> 24)
    return h, np.frombuffer(datagram, dtype="<u4", offset=min(4 * hw, n))


@dataclass
class StreamStats:
    packets: int = 0
    bytes: int = 0
    lost: int = 0                 # from sequence gaps
    bad_payload: int = 0          # test source: counter discontinuities inside or across packets
    foreign: int = 0              # datagrams that are not format v1
    seconds: float = 0.0
    errors: list = field(default_factory=list)

    @property
    def mbyte_per_s(self):
        return self.bytes / self.seconds / 1e6 if self.seconds else 0.0


class CounterChecker:
    """Feeds parsed packets of the test-counter source and counts losses and payload errors."""

    def __init__(self):
        self.stats = StreamStats()
        self.next_seq = None
        self.next_count = None

    def feed(self, datagram):
        s = self.stats
        try:
            h, p = parse(datagram)
        except ValueError as e:
            s.foreign += 1
            if len(s.errors) < 5:
                s.errors.append(str(e))
            return
        s.packets += 1
        s.bytes += len(datagram)
        if self.next_seq is not None and h.seq != self.next_seq:
            gap = (h.seq - self.next_seq) & 0xFFFFFFFF
            s.lost += gap
            self.next_count = None            # counter continuity cannot be checked across lost packets
        self.next_seq = (h.seq + 1) & 0xFFFFFFFF
        if h.source == SOURCE_TEST and len(p):
            first = int(p[0])
            expect = (np.arange(len(p), dtype=np.uint64) + first).astype(np.uint32)
            bad = int(np.count_nonzero(p != expect))
            if self.next_count is not None and first != self.next_count:
                bad += 1
            s.bad_payload += bad
            self.next_count = (int(p[-1]) + 1) & 0xFFFFFFFF


def receive(port=5000, seconds=5.0, bufsize=8 << 20, checker=None, sock=None):
    """Receive for `seconds` on UDP `port` (large socket buffer: PROCESSING.md §3) and return the checker's stats."""
    checker = checker or CounterChecker()
    own = sock is None
    if own:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, bufsize)
        sock.bind(("", port))
    sock.settimeout(0.2)
    t0 = time.monotonic()
    first = None
    try:
        while time.monotonic() - t0 < seconds:
            try:
                d = sock.recv(2048)
            except socket.timeout:
                continue
            if first is None:
                first = time.monotonic()
            checker.feed(d)
    finally:
        if own:
            sock.close()
    checker.stats.seconds = time.monotonic() - first if first else 0.0
    return checker.stats
