"""G6 host: frame assembly from the decimated chirp stream and the hand-over to radarsim.process_frame."""
import dataclasses
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host"), str(ROOT / "sim")]

from radarhost.frames import FrameAssembler, packetize, to_radarsim  # noqa: E402
from radarsim import RadarConfig, Scene, Target, process_frame, simulate_frame  # noqa: E402


def _codes(n_chirps=4, n_dec=446, seed=0):
    return np.random.default_rng(seed).integers(-32768, 32768, size=(8, n_chirps, n_dec), dtype=np.int16)


def test_assembles_whole_frames_in_order():
    codes = _codes()
    asm = FrameAssembler(n_chirps=4, n_dec=446)
    out = []
    for d in packetize(codes, 41) + packetize(codes[:, ::-1], 42, seq0=24):
        out += asm.feed(d)
    assert [f.number for f in out] == [41, 42] and all(f.ok for f in out)
    assert np.array_equal(out[0].codes, codes) and np.array_equal(out[1].codes, codes[:, ::-1])
    assert list(out[0].tx) == [0, 1, 0, 1]
    s = asm.stats
    assert (s.frames, s.incomplete, s.lost, s.tx_mismatch, s.foreign) == (2, 0, 0, 0, 0)
    assert s.packets == 2 * 4 * 6                       # 446 vectors at 80 per packet (320 words): 6 per chirp


def test_missing_packet_late_packet_and_tx_mismatch():
    codes = _codes()
    p1, p2 = packetize(codes, 1), packetize(codes, 2, seq0=100)
    asm = FrameAssembler(n_chirps=4, n_dec=446)
    out = []
    for d in p1[:10] + p1[11:]:                         # packet 3 of chirp 1 lost (7 packets per chirp)
        out += asm.feed(d)
    assert out == []                                    # frame 1 still waiting
    out += asm.feed(p2[0])                              # frame 2 starts -> frame 1 out, incomplete
    assert len(out) == 1 and not out[0].ok and list(out[0].complete) == [True, False, True, True]
    out += asm.feed(p1[10])                             # the lost one arrives late
    assert asm.stats.late == 1 and asm.stats.lost >= 1
    bad = bytearray(p2[-1])
    bad[7] ^= 1                                          # flip the Tx flag of the last chirp
    for d in p2[1:-1] + [bytes(bad)]:
        out += asm.feed(d)
    assert len(out) == 2 and out[1].ok and asm.stats.tx_mismatch == 1 and asm.stats.incomplete == 1


def test_repeated_packet_does_not_complete_a_frame_early():
    codes = _codes()
    pk = packetize(codes, 5)
    asm = FrameAssembler(n_chirps=4, n_dec=446)
    out = []
    for d in pk[:-1] + pk[:3]:                          # all but the last packet, then three repeats
        out += asm.feed(d)
    assert out == []                                    # a count of received vectors would be complete already
    out += asm.feed(pk[-1])
    assert len(out) == 1 and out[0].ok and np.array_equal(out[0].codes, codes)


def test_restarted_run_is_accepted_not_late():
    """The chirp grid restarts at frame 0 (after a ref loss or a stop/start on one stream): a new run, not late packets.
    The interrupted frame of the old run is handed out incomplete."""
    a, b = _codes(seed=1), _codes(seed=2)
    old = packetize(a, 6) + packetize(a, 7)[:5]          # frame 7 interrupted
    new = packetize(b, 0) + packetize(b, 1)
    asm = FrameAssembler(n_chirps=4, n_dec=446)
    out = [f for d in old + new for f in asm.feed(d)]
    assert [(f.number, f.ok) for f in out] == [(6, True), (7, False), (0, True), (1, True)]
    assert np.array_equal(out[2].codes, b) and asm.stats.late == 0 and asm.stats.restarts == 1


def test_decimated_vectors_view_matches_pairwise_unpack():
    from radarhost.adc import decimated_vectors, unpack_pairs
    from radarhost.stream import parse
    w = np.random.default_rng(3).integers(0, 2 ** 32, size=4 * 80, dtype=np.uint64).astype(np.uint32)
    ref = unpack_pairs(w.reshape(-1, 4).T).T            # the former implementation
    assert np.array_equal(decimated_vectors(w), ref)
    _, payload = parse(packetize(_codes(1), 0)[0])      # straight from a datagram (read-only buffer)
    assert decimated_vectors(payload).shape == (80, 8)


def test_stream_into_radarsim_matches_direct_processing():
    """Simulated bench frame with the fixed FIR (16-bit codes as the gateware sends them) -> AFE ch7/ch5 of the stream ->
    packets -> assembler -> to_radarsim -> process_frame: same detections as processing the SimFrame directly."""
    base = RadarConfig.bench()
    cfg = dataclasses.replace(base, waveform=dataclasses.replace(base.waveform, n_chirps=32),
                              fixed=dataclasses.replace(base.fixed, fir=True))
    scene = Scene(targets=(Target(range_m=80.0, az_deg=10.0, velocity_mps=6.0, rcs_m2=1.0),), noise=True, seed=5)
    fr = simulate_frame(scene, cfg)
    codes = np.zeros((8, cfg.waveform.n_chirps, cfg.n_dec), dtype=np.int16)
    codes[6], codes[4] = fr.decimated_codes[0], fr.decimated_codes[1]          # AFE ch7 = J1, ch5 = J2
    asm = FrameAssembler(cfg.waveform.n_chirps, cfg.n_dec, n_tx=2)
    out = []
    for d in packetize(codes, 0, payload_words=360):
        out += asm.feed(d)
    assert len(out) == 1 and out[0].ok
    x = to_radarsim(out[0], cfg)
    assert np.array_equal(x, fr.decimated)
    direct, live = process_frame(fr, cfg), process_frame(x, cfg)
    assert direct.detections and [(d.range_bin, d.doppler_bin) for d in live.detections] == \
        [(d.range_bin, d.doppler_bin) for d in direct.detections]
    assert any(abs(d.range_m - 80.0) < 2.0 for d in live.detections)


def test_run_loop_processes_newest_when_behind():
    import queue
    from radarhost.frames import run

    class FakeRx:
        q = queue.SimpleQueue()

    codes = _codes(n_chirps=2, n_dec=8)
    seq = 0
    for n in range(4):                                   # 4 frames already waiting: the loop takes the newest
        for d in packetize(codes, n, payload_words=16, seq0=seq):
            FakeRx.q.put(d)
            seq += 1
    seen = []
    rs = run(FrameAssembler(n_chirps=2, n_dec=8), FakeRx(), lambda f: seen.append(f.number), seconds=0.5)
    assert seen == [3] and rs.frames_processed == 1 and rs.frames_skipped == 3


def test_receiver_thread_assembles_frames_over_loopback():
    import socket
    from radarhost.frames import Receiver, run
    codes = _codes(n_chirps=4)
    asm = FrameAssembler(n_chirps=4, n_dec=446)
    with Receiver(0, assembler=asm) as rx:
        port = rx.sock.getsockname()[1]
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        seq = 0
        for n in range(3):
            for d in packetize(codes, n, seq0=seq):
                tx.sendto(d, ("127.0.0.1", port))
                seq += 1
        seen = []
        rs = run(asm, rx, lambda f: seen.append((f.number, f.ok, np.array_equal(f.codes, codes))), seconds=1.0, frames=3,
                 keep_up=False)
    assert seen == [(0, True, True), (1, True, True), (2, True, True)] and rs.frames_processed == 3
    assert asm.stats.lost == 0 and asm.stats.packets == 3 * 4 * 6
