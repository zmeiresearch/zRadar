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
