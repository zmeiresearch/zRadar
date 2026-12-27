"""Host receive-path load test over loopback, no board needed.

A sender process paces bench-format packets (`frames.packetize`, 6 packets per chirp, 256 chirps of 446 samples, 200 us
chirp period divided by the speed factor); the receiver is the real `Receiver(assembler)` + `run()`, optionally with
radarsim processing of every frame. Reports packet rate, loss, frames, the processing time per frame and the receiver
process's CPU share. Used on 2026-12-26 to size the host side (mbp14 and balha); see gw/README.md.

    python3 host/tools/load_test.py                     # speeds 1, 2, 4, each without and with processing, 20 s each
    python3 host/tools/load_test.py --speeds 1 --seconds 60 --process-only
"""
import argparse, multiprocessing as mp, os, resource, socket, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [os.path.join(ROOT, "host"), os.path.join(ROOT, "sim")]
import numpy as np

CHIRPS, SAMPLES, PER_CHIRP, CHIRP_S = 256, 446, 6, 200e-6


def sender(port, speed, seconds, ready):
    from radarhost.frames import packetize
    rng = np.random.default_rng(0)
    codes = rng.normal(0, 16, (8, CHIRPS, SAMPLES)).astype(np.int16)       # noise like the open inputs (~1 LSB raw x16)
    frames = [packetize(codes, n, seq0=0) for n in range(2)]
    chirp_s = CHIRP_S / speed
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 << 20)
    ready.wait()
    t0 = time.perf_counter(); seq = 0; n = 0
    while time.perf_counter() - t0 < seconds:
        base = frames[n % 2]
        for c in range(CHIRPS):
            target = t0 + (n * CHIRPS + c) * chirp_s
            while time.perf_counter() < target:
                pass
            for d in base[c * PER_CHIRP:(c + 1) * PER_CHIRP]:
                b = bytearray(d); b[8:12] = seq.to_bytes(4, "little"); b[12:16] = n.to_bytes(4, "little")
                s.sendto(b, ("127.0.0.1", port)); seq += 1
        n += 1


def one(speed, process, seconds):
    from radarhost.frames import FrameAssembler, Receiver, run, to_radarsim
    from radarsim import RadarConfig, process_frame
    cfg = RadarConfig.bench()
    asm = FrameAssembler(CHIRPS, SAMPLES)
    ready = mp.Event()
    with Receiver(0, assembler=asm) as rx:
        port = rx.sock.getsockname()[1]
        rcv = rx.sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
        p = mp.Process(target=sender, args=(port, speed, seconds, ready)); p.start()
        handle = (lambda f: process_frame(to_radarsim(f, cfg, (7, 5)), cfg)) if process else (lambda f: None)
        r0 = resource.getrusage(resource.RUSAGE_SELF); ready.set(); t0 = time.monotonic()
        rs = run(asm, rx, handle, seconds=seconds + 0.5, keep_up=True)
        r1 = resource.getrusage(resource.RUSAGE_SELF); wall = time.monotonic() - t0
        p.join()
    st = asm.stats
    cpu = (r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime)
    t = np.array(rs.proc_s) if rs.proc_s else np.zeros(1)
    print(f"{speed:3g}x {'process' if process else 'no-proc':8s} {st.packets / seconds / 1e3:5.1f}k pkt/s  "
          f"lost {st.lost / max(1, st.packets + st.lost) * 100:5.2f} %  frames {st.frames} incomplete {st.incomplete}  "
          f"skipped {rs.frames_skipped}  proc {1e3 * t.mean():4.0f}/{1e3 * t.max():4.0f} ms  "
          f"receiver CPU {cpu / wall * 100:4.0f} % of a core  (SO_RCVBUF {rcv >> 20} MB)", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--speeds", type=float, nargs="+", default=[1, 2, 4], help="multiples of the bench chirp rate")
    ap.add_argument("--seconds", type=float, default=20)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--process-only", action="store_true", help="only runs with radarsim processing")
    g.add_argument("--no-process", action="store_true", help="only runs without processing")
    a = ap.parse_args()
    modes = [True] if a.process_only else [False] if a.no_process else [False, True]
    mp.set_start_method("spawn")
    for speed in a.speeds:
        for proc in modes:
            one(speed, proc, a.seconds)


if __name__ == "__main__":
    main()
