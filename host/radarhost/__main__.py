"""Command line: python -m radarhost (--port /dev/tty.usbserial-XXXX1 | --ip 192.168.1.50 | --sim | --via URL) <command>

info | status | link | leds U0 U1 | clocks | stream-test --dst PC_IP [--rate MB/s] | run --dst PC_IP [--frames N] | sync [--tps 0/1] [--v6v5 0/1] [--duty-tps %] [--duty-6v5 %] [--phase %] | ad9508-reset [us]
net [--set-ip A.B.C.D] [--set-mac xx:xx:xx:xx:xx:xx] | afe bringup [--channels 1,8] [--gain 13] | afe lanes | afe read REG | afe write REG VALUE | afe reset | afe pdn 0/1   (G3, step 6)
serve [--listen 0.0.0.0] [--http-port 8180]: radard, the bench service and page (design/UI_PLAN.md); --via http://HOST:8180 sends
the other commands through a running radard instead of opening the board.
"""
import argparse
import time
import sys

from .board import Board
from .regs import DEFAULT_CSR, Regs
from .uartbone import UartBone


def main(argv=None):
    ap = argparse.ArgumentParser(prog="radarhost", description=__doc__)
    link = ap.add_mutually_exclusive_group(required=True)
    link.add_argument("--port", help="serial port of the FT2232H channel B (macOS: the ...1 of the pair): UARTbone")
    link.add_argument("--ip", help="board IP address (default build 192.168.1.50): Etherbone over UDP 1234")
    link.add_argument("--sim", action="store_true", help="simulated carrier (radarhost/simboard.py), no hardware")
    link.add_argument("--via", metavar="URL", help="through a running radard, e.g. http://balha:8180")
    ap.add_argument("--baud", type=int, default=115_200)
    ap.add_argument("--csr", default=None, help=f"csr.csv of the loaded bitstream (default {DEFAULT_CSR}; with --sim the "
                                                 "simulator's own map)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    sub.add_parser("status")
    sub.add_parser("link")
    p = sub.add_parser("leds")
    p.add_argument("usr0", type=int)
    p.add_argument("usr1", type=int)
    sub.add_parser("clocks")
    p = sub.add_parser("sync", help="2.000 MHz buck sync (G1)")
    p.add_argument("--tps", type=int, choices=(0, 1))
    p.add_argument("--v6v5", type=int, choices=(0, 1))
    p.add_argument("--duty-tps", type=int)
    p.add_argument("--duty-6v5", type=int)
    p.add_argument("--phase", type=int, help="LM53603 edge after the TPS edge, %% of the period")
    p = sub.add_parser("ad9508-reset")
    p.add_argument("us", type=int, nargs="?", default=10)
    p = sub.add_parser("net", help="board IP / MAC: show, or set at run time (volatile; build defaults after a reload)")
    p.add_argument("--set-ip", dest="new_ip", help="new board IP")
    p.add_argument("--set-mac", dest="new_mac", help="new board MAC (e.g. 10:e2:d5:00:00:02)")
    p = sub.add_parser("afe", help="G3: AFE5801 SPI and the LVDS receiver (bring-up step 6)")
    p.add_argument("action", choices=("bringup", "lanes", "read", "write", "reset", "pdn"),
                   help="bringup = reset, SPI read-back, align, setup in one process (separate calls do not share the "
                        "driver's shadow registers)")
    p.add_argument("args", nargs="*", help="read: REG; write: REG VALUE; pdn: 0/1 (numbers in C notation, e.g. 0x99)")
    p.add_argument("--channels", default="1,8", help="active AFE channels 1..8 after setup (default 1,8 = TEST1/TEST8 inputs)")
    p.add_argument("--gain", type=int, default=13, help="COARSE_GAIN (13 = +8 dB sensitive, 31 = +26 dB robust)")
    p = sub.add_parser("stream-test", help="G2: test-counter stream, received and checked here")
    p.add_argument("--dst", required=True, help="this PC's IP address on the board's network")
    p.add_argument("--udp-port", type=int, default=5000)
    p.add_argument("--words", type=int, default=320, help="payload words per packet (default %(default)s, max 362)")
    p.add_argument("--rate", type=float, default=40.0, help="payload MB/s (default 40 = one face, PROCESSING.md §2); 0 = max")
    p.add_argument("--seconds", type=float, default=5.0)
    p = sub.add_parser("run", help="G6: chirps + decimated stream -> frames -> radarsim.process_frame (AFE aligned, LO running)")
    p.add_argument("--dst", required=True, help="this PC's IP address on the board's network")
    p.add_argument("--udp-port", type=int, default=5000)
    p.add_argument("--config", choices=("bench", "default"), default="bench", help="radarsim preset (default %(default)s)")
    p.add_argument("--channels", default=None, help="AFE channels 1..8 in array order (bench default 7,5 = J1, J2 IF1)")
    p.add_argument("--frames", type=int, default=None, help="stop after N processed frames")
    p.add_argument("--seconds", type=float, default=None, help="stop after this time (default: until Ctrl-C)")
    p.add_argument("--no-process", action="store_true", help="assemble and count frames only")
    p.add_argument("--record", help="save every assembled frame's codes to this .npz (raw, before processing)")
    p.add_argument("--gain", type=int, default=13, help="COARSE_GAIN set on the AFE before the run (default %(default)s)")
    p.add_argument("--keep-afe", action="store_true",
                   help="leave the AFE as it is (default: setup() with the run's channels on, the rest powered down)")
    p = sub.add_parser("serve", help="radard: bench service + page (design/UI_PLAN.md); open on the LAN, no authentication")
    p.add_argument("--listen", default="0.0.0.0", help="address to bind (default %(default)s: the whole LAN)")
    p.add_argument("--http-port", type=int, default=None, help="HTTP port (default 8180)")
    p.add_argument("--poll", type=float, default=1.0, help="state poll period in s (default %(default)s)")
    a = ap.parse_args(argv)

    if a.via:
        if a.cmd == "serve":
            ap.error("serve needs a board connection (--port, --ip or --sim), not --via")
        from .remote import run_cli
        return run_cli(a)
    if not a.sim and a.cmd != "serve":
        from .server.lock import holder
        h = holder()
        if h is not None:
            print(f"warning: radard (pid {h['pid']}, {h['target']}) owns the board; use --via {h['url']} or stop it",
                  file=sys.stderr)
    if a.sim:
        from .simboard import SIM_CSR, SimTransport
        csr = a.csr or SIM_CSR
        transport, desc = SimTransport(csr), "simulated carrier"
    else:
        csr = a.csr or DEFAULT_CSR
        if a.ip:
            from .etherbone import Etherbone
            transport, desc = Etherbone(a.ip), f"Etherbone {a.ip}"
        else:
            transport, desc = UartBone(a.port, a.baud), f"UARTbone {a.port}"
    regs = Regs(transport, csr)
    if a.cmd == "serve":
        from .server import DEFAULT_PORT, serve
        from .server.device import CarrierDevice
        return serve(CarrierDevice(regs, desc), host=a.listen, port=a.http_port or DEFAULT_PORT, poll_s=a.poll, target=desc,
                     use_lock=not a.sim)
    board = Board(regs)
    if a.cmd == "info":
        print(board.info())
    elif a.cmd == "status":
        print(board.status())
    elif a.cmd == "link":
        bad = board.link_test(256)
        print(f"scratch write/read: {bad} errors in 256")
        return 1 if bad else 0
    elif a.cmd == "leds":
        board.set_leds(a.usr0, a.usr1)
    elif a.cmd == "clocks":
        print(board.clocks())
    elif a.cmd == "sync":
        board.buck_sync(tps=a.tps, v6v5=a.v6v5, duty_tps=a.duty_tps, duty_6v5=a.duty_6v5, phase_6v5=a.phase)
        print(board.clocks())
    elif a.cmd == "ad9508-reset":
        board.ad9508_reset(a.us)
    elif a.cmd == "net":
        res = board.net_config(ip=a.new_ip, mac=a.new_mac)
        if res is None:
            print(f"applied; the board now answers on {a.new_ip or a.ip}")
        else:
            print(f"ip {res[0]}  mac {res[1]}")
    elif a.cmd == "afe":
        return _afe(board.regs, a)
    elif a.cmd == "stream-test":
        import socket
        from .stream import receive
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)       # bind before starting, so nothing is missed
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
        sock.bind(("", a.udp_port))
        board.check()
        gap = board.stream_start(a.dst, a.udp_port, a.words, a.rate or None)
        try:
            st = receive(seconds=a.seconds, sock=sock)
        finally:
            sent = board.stream_stop()
            sock.close()
        print(f"gap {gap} cycles; sent {sent} packets (counter since start of the bitstream)")
        print(f"received {st.packets} packets, {st.mbyte_per_s:.1f} MB/s (incl. headers), lost {st.lost}, "
              f"payload errors {st.bad_payload}, foreign {st.foreign} {st.errors}")
        return 1 if (st.lost or st.bad_payload or not st.packets) else 0
    elif a.cmd == "run":
        return _run(board, a)
    return 0


def _run(board, a):
    import pathlib
    sim = pathlib.Path(__file__).resolve().parents[2] / "sim"
    if str(sim) not in sys.path:
        sys.path.insert(0, str(sim))
    import numpy as np
    from radarsim import RadarConfig, process_frame
    from .afe5801 import AFE5801
    from .frames import BENCH_AFE_CHANNELS, FrameAssembler, Receiver, run, to_radarsim

    cfg = RadarConfig.bench() if a.config == "bench" else RadarConfig.default()
    chans = tuple(int(c) for c in a.channels.split(",")) if a.channels else None
    asm = FrameAssembler(cfg.waveform.n_chirps, cfg.n_dec, n_tx=2)       # the gateware alternates Tx every chirp
    recorded = []

    def handle(f):
        if a.record:
            recorded.append((f.number, f.codes.copy(), f.complete.copy()))
        line = f"frame {f.number:6d} {'ok ' if f.ok else f'missing {int((~f.complete).sum())} chirps'}"
        if not a.no_process:
            prod = process_frame(to_radarsim(f, cfg, chans), cfg)
            dets = prod.detections
            line += f"  {len(dets)} det" + "".join(
                f" | {d.range_m:6.1f} m {d.velocity_mps:+5.1f} m/s az {d.az_deg:+5.1f} {d.snr_db:4.1f} dB" for d in dets[:3])
        print(line, flush=True)

    board.check()
    if not a.keep_afe:
        # the processed channels must be on: until 2026-12-26 run used whatever the last script had set up, and on board
        # 1 it once processed channels left in an unknown state (open-input "detections" at 14.6 m)
        on = chans or (BENCH_AFE_CHANNELS if cfg.array.n_rx == 2 else tuple(range(1, cfg.array.n_rx + 1)))
        AFE5801(board.regs).setup(coarse_gain=a.gain, channels=tuple(c - 1 for c in on))
        print(f"AFE: channels {','.join(map(str, on))} on, COARSE_GAIN {a.gain}")
    from . import adc
    from .frames import RunStats

    def start():
        board.decimated_stream(a.dst, a.udp_port, n_dec=cfg.n_dec)
        board.chirp_timing(run=True, chirps=cfg.waveform.n_chirps, period_us=cfg.waveform.t_chirp_s * 1e6,
                           win_start_us=cfg.waveform.t_win_start_s * 1e6)

    on_rec = chans or (BENCH_AFE_CHANNELS if cfg.array.n_rx == 2 else tuple(range(1, cfg.array.n_rx + 1)))
    board.clear_ref_lost()
    with Receiver(a.udp_port, assembler=asm) as rx:
        start()
        rs, recoveries, t0 = RunStats(), 0, time.monotonic()
        try:
            # in 1 s slices, checking the latched ref-loss flag in between: after an AD9508 reset / clock dropout the
            # receiver is misaligned and the grid restarts at frame 0, so recover (re-align, AFE setup) and restart
            while True:
                left = None if a.seconds is None else a.seconds - (time.monotonic() - t0)
                nf = None if a.frames is None else a.frames - rs.frames_processed
                if (left is not None and left <= 0) or (nf is not None and nf <= 0):
                    break
                r1 = run(asm, rx, handle, seconds=1.0 if left is None else min(1.0, left), frames=nf)
                rs.frames_processed += r1.frames_processed
                rs.frames_skipped += r1.frames_skipped
                rs.proc_s += r1.proc_s
                if board.ref_lost():
                    rep = adc.recover_clocks(board, AFE5801(board.regs), tuple(c - 1 for c in on_rec), a.gain)
                    recoveries += 1
                    print(f"ref clock lost (AD9508 outputs stopped; losses so far {board.clocks()['ref_losses']}): "
                          f"back after {1e3 * rep['ref_back_s']:.0f} ms, re-aligned {rep['align']}, AFE channels "
                          f"{','.join(map(str, on_rec))} at COARSE_GAIN {a.gain}; restarting", flush=True)
                    start()
        except KeyboardInterrupt:
            pass
        finally:
            board.chirp_timing(run=False)
            board.regs.write("udp_ctrl", 0)
    st = asm.stats
    print(f"assembler: {st}; ref-loss recoveries {recoveries}")
    if rs.proc_s or rs.frames_processed:
        t = np.array(rs.proc_s) if rs.proc_s else np.zeros(1)
        print(f"processed {rs.frames_processed}, skipped {rs.frames_skipped} (processing behind), "
              f"per frame {1e3 * t.mean():.0f} ms mean / {1e3 * t.max():.0f} ms max (frame period "
              f"{cfg.waveform.n_chirps * cfg.waveform.t_chirp_s * 1e3:.1f} ms)")
    print(f"board: {board.adc_status()}")
    if a.record and recorded:
        # metadata so a recording describes itself (2026-12-26): processed AFE channels (1..8, array order), the gain
        # run set (-1 = --keep-afe, unknown), radarsim preset, chirp period, and the bitstream's git hash / dirty flag
        on = chans or (BENCH_AFE_CHANNELS if cfg.array.n_rx == 2 else tuple(range(1, cfg.array.n_rx + 1)))
        np.savez_compressed(a.record, numbers=np.array([r[0] for r in recorded]),
                            codes=np.stack([r[1] for r in recorded]), complete=np.stack([r[2] for r in recorded]),
                            afe_channels=np.array(on), coarse_gain=np.array(-1 if a.keep_afe else a.gain),
                            config=np.array(a.config), period_us=np.array(cfg.waveform.t_chirp_s * 1e6),
                            git_hash=np.array(board.regs.read("hk_git_hash")),
                            git_dirty=np.array(board.regs.read("hk_dirty")), saved=np.array(time.strftime("%Y-%m-%dT%H:%M:%S")))
    return 1 if (st.lost or st.incomplete or st.tx_mismatch) else 0


def _afe(regs, a):
    from . import adc
    from .afe5801 import AFE5801
    afe = AFE5801(regs)
    num = [int(x, 0) for x in a.args]
    if a.action == "bringup":
        ch = tuple(int(c) - 1 for c in a.channels.split(","))
        rep = adc.bringup(regs, afe, channels=ch, coarse_gain=a.gain)
        r, w, g = rep["spi_readback"]
        print(f"SPI read-back: register {r} wrote 0x{w:04X} read 0x{g:04X}  OK")
        print(f"receiver: {rep['words_per_s'] / 1e6:.1f} M vectors/s (25 expected, coarse)")
        al = rep["align"]
        print(f"aligned: offset {al['offset']} swap {al['swap']} lsb_first {al['lsb_first']} (record in CARRIER_BRINGUP.md)")
        _print_lanes(rep["lanes"])
        print(f"setup done: channels {a.channels} active, COARSE_GAIN {a.gain}; measure the 2V4/3V8 currents now")
    elif a.action == "lanes":
        _print_lanes(adc.lanes_status(regs))
    elif a.action == "read":
        print(f"0x{afe.read(num[0]):04X}")
    elif a.action == "write":
        afe.write(num[0], num[1])
    elif a.action == "reset":
        afe.reset()
    elif a.action == "pdn":
        afe.power_down(num[0])
    return 0


def _print_lanes(st):
    from .adc import fclk_expected
    print(f"FCLK 0x{st['fclk']:03X}{' (aligned)' if st['fclk'] == fclk_expected(st['cfg']) else ''}, vectors {st['words']}, "
          f"cfg 0x{st['cfg']:05X}, pattern check {st['pattern']}")
    for i in range(8):
        print(f"  ch{i + 1}: word 0x{st['word'][i]:03X}  errors {st['errors'][i]}")


if __name__ == "__main__":
    sys.exit(main())
