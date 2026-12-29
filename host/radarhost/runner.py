"""G6 live run and replay, shared by `radarhost run` and radard (design/UI_PLAN.md U2).

Live: AFE set-up, decimated stream + chirp timing, a receiver thread assembling frames, `radarsim.process_frame` on the
newest frame (keep-up), the latched ref-loss flag checked every second with recovery (adc.recover_clocks) and restart,
optional recording. Replay: frames from a recording through the same processing. Moved out of __main__._run (2026-12-27)
unchanged in behaviour; `lock` serialises board access with radard's poller (the CLI passes none).
"""
import contextlib
import pathlib
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from . import adc
from .afe5801 import AFE5801
from .frames import BENCH_AFE_CHANNELS, Frame, FrameAssembler, Receiver, run as run_frames

_SIM = pathlib.Path(__file__).resolve().parents[2] / "sim"


def radarsim():
    if str(_SIM) not in sys.path:
        sys.path.insert(0, str(_SIM))
    import radarsim as rs
    return rs


def make_config(name):
    rs = radarsim()
    return rs.RadarConfig.bench() if name == "bench" else rs.RadarConfig.default()


def default_channels(cfg):
    return BENCH_AFE_CHANNELS if cfg.array.n_rx == 2 else tuple(range(1, cfg.array.n_rx + 1))


def det_dict(d):
    el = None if d.el_deg != d.el_deg else round(float(d.el_deg), 2)
    return {"range_m": round(float(d.range_m), 2), "velocity_mps": round(float(d.velocity_mps), 2),
            "az_deg": round(float(d.az_deg), 2), "el_deg": el, "snr_db": round(float(d.snr_db), 1),
            "snr_nci_db": round(float(d.snr_nci_db), 1), "range_bin": int(d.range_bin), "doppler_bin": int(d.doppler_bin)}


@dataclass
class RunSettings:
    dst: str = ""                         # this PC's address on the board's network (live)
    udp_port: int = 5000
    config: str = "bench"                 # radarsim preset
    channels: tuple = None                # AFE channels 1..8 in array order (None: bench 7,5 / 1..n_rx)
    gain: int = 13
    keep_afe: bool = False
    process: bool = True


@dataclass
class LastFrame:
    number: int = -1
    ok: bool = False
    missing: int = 0
    detections: list = field(default_factory=list)
    proc_ms: float = 0.0
    time: float = 0.0


class Recorder:
    """Frames in memory, saved as the .npz `radarhost run --record` writes (same keys, replayable)."""

    def __init__(self, path, max_frames=None):
        self.path, self.max_frames, self.frames = pathlib.Path(path), max_frames, []

    @property
    def full(self):
        return self.max_frames is not None and len(self.frames) >= self.max_frames

    def add(self, f):
        if not self.full:
            self.frames.append((f.number, f.codes.copy(), f.complete.copy()))

    def save(self, meta):
        if not self.frames:
            return None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_name(self.path.name + ".part")   # record.list and replay see only finished files
        with open(part, "wb") as fh:
            np.savez_compressed(fh, numbers=np.array([r[0] for r in self.frames]),
                                codes=np.stack([r[1] for r in self.frames]), complete=np.stack([r[2] for r in self.frames]),
                                **{k: np.array(v) for k, v in meta.items()})
        part.replace(self.path)
        return self.path


class Runner:
    def __init__(self, board, settings, lock=None, on_frame=None, on_log=print):
        self.board, self.s = board, settings
        self.lock = lock or contextlib.nullcontext()
        self.on_frame, self.log = on_frame, on_log
        self.cfg = make_config(settings.config)
        self.chans = tuple(settings.channels) if settings.channels else default_channels(self.cfg)
        if len(self.chans) != self.cfg.array.n_rx:
            raise ValueError(f"{len(self.chans)} AFE channels for the '{settings.config}' preset with {self.cfg.array.n_rx} Rx")
        self.asm = FrameAssembler(self.cfg.waveform.n_chirps, self.cfg.n_dec, n_tx=2)   # Tx alternates every chirp
        self.frames_processed = self.frames_skipped = self.recoveries = 0
        self.proc_s = deque(maxlen=200)
        self.last = LastFrame()
        self.rec = None
        self.saved = []
        self.saving = {}      # path -> save thread (compression takes seconds; it must not stall the receive loop)
        self.started = time.time()
        self.build = {}
        self._rs = radarsim()

    # --- processing (also used by replay) -------------------------------------------------------------------------
    def handle(self, f):
        if self.rec is not None:
            self.rec.add(f)
        lf = LastFrame(number=f.number, ok=f.ok, missing=int((~f.complete).sum()), time=time.time())
        if self.s.process:
            from .frames import to_radarsim
            t = time.monotonic()
            prod = self._rs.process_frame(to_radarsim(f, self.cfg, self.chans), self.cfg)
            lf.proc_ms = 1e3 * (time.monotonic() - t)
            lf.detections = [det_dict(d) for d in prod.detections]
            lf.products = prod
        self.last = lf
        if self.on_frame:
            self.on_frame(f, lf)

    # --- recording ------------------------------------------------------------------------------------------------
    def record_start(self, path, max_frames=None):
        if self.rec is not None:
            raise RuntimeError(f"already recording to {self.rec.path}")
        self.rec = Recorder(path, max_frames)

    def record_stop(self):
        """Detach the recording and save it in a background thread: compressing 100 bench frames takes about 5 s,
        during which the run loop would not read the socket (36 MB/s from the board). wait_saves() joins."""
        rec, self.rec = self.rec, None
        if rec is None:
            return None
        if not rec.frames:
            return {"file": None, "frames": 0}
        meta = self.metadata()

        def save():
            try:
                self.saved.append(str(rec.save(meta)))
            except Exception as e:      # noqa: BLE001 - reported, the run goes on
                self.log(f"saving {rec.path} failed: {e}")
            finally:
                self.saving.pop(str(rec.path), None)
                self.log(f"recording saved: {rec.path} ({len(rec.frames)} frames)")

        t = threading.Thread(target=save, name=f"save-{rec.path.name}")
        self.saving[str(rec.path)] = t
        t.start()
        return {"file": str(rec.path), "frames": len(rec.frames), "saving": True}

    def wait_saves(self, timeout=None):
        for t in list(self.saving.values()):
            t.join(timeout)

    def metadata(self):
        # recordings describe themselves (2026-12-26): processed AFE channels (1..8, array order), the gain the run set
        # (-1 = keep_afe, unknown), radarsim preset, chirp period, the bitstream's git hash / dirty flag
        return dict(afe_channels=self.chans, coarse_gain=-1 if self.s.keep_afe else self.s.gain, config=self.s.config,
                    period_us=self.cfg.waveform.t_chirp_s * 1e6, git_hash=self.build.get("git_hash", 0),
                    git_dirty=self.build.get("git_dirty", 0), saved=time.strftime("%Y-%m-%dT%H:%M:%S"))

    # --- live -----------------------------------------------------------------------------------------------------
    def setup(self):
        with self.lock:
            self.board.check()
            self.build = {"git_hash": self.board.regs.read("hk_git_hash"), "git_dirty": self.board.regs.read("hk_dirty")}
            if not self.s.keep_afe:
                # the processed channels must be on: until 2026-12-26 run used whatever the last script had set up, and
                # on board 1 it once processed channels left in an unknown state (open-input "detections" at 14.6 m)
                AFE5801(self.board.regs).setup(coarse_gain=self.s.gain, channels=tuple(c - 1 for c in self.chans))
                self.log(f"AFE: channels {','.join(map(str, self.chans))} on, COARSE_GAIN {self.s.gain}")
            self.board.clear_ref_lost()

    def _start_hw(self):
        w = self.cfg.waveform
        with self.lock:
            self.board.decimated_stream(self.s.dst, self.s.udp_port, n_dec=self.cfg.n_dec)
            self.board.chirp_timing(run=True, chirps=w.n_chirps, period_us=w.t_chirp_s * 1e6, win_start_us=w.t_win_start_s * 1e6)

    def _stop_hw(self):
        with self.lock:
            self.board.chirp_timing(run=False)
            self.board.regs.write("udp_ctrl", 0)

    def run(self, stop=None, seconds=None, frames=None):
        """Blocking live run until `stop` is set, `seconds` passed or `frames` processed. Call setup() first."""
        stop = stop or threading.Event()
        with Receiver(self.s.udp_port, assembler=self.asm) as rx:
            self._start_hw()
            t0 = time.monotonic()
            try:
                # in 1 s slices, checking the latched ref-loss flag in between: after an AD9508 reset / clock dropout
                # the receiver is misaligned and the grid restarts at frame 0, so recover (re-align, AFE setup), restart
                while not stop.is_set():
                    left = None if seconds is None else seconds - (time.monotonic() - t0)
                    nf = None if frames is None else frames - self.frames_processed
                    if (left is not None and left <= 0) or (nf is not None and nf <= 0):
                        break
                    r1 = run_frames(self.asm, rx, self._handle_timed, seconds=1.0 if left is None else min(1.0, left), frames=nf)
                    self.frames_processed += r1.frames_processed
                    self.frames_skipped += r1.frames_skipped
                    if self.rec is not None and self.rec.full:
                        self.log(f"recording reached {self.rec.max_frames} frames: {self.record_stop()}")
                    with self.lock:
                        lost = self.board.ref_lost()
                        if lost:
                            rep = adc.recover_clocks(self.board, AFE5801(self.board.regs), tuple(c - 1 for c in self.chans),
                                                     self.s.gain)
                            losses = self.board.clocks()["ref_losses"]
                    if lost:
                        self.recoveries += 1
                        self.log(f"ref clock lost (AD9508 outputs stopped; losses so far {losses}): back after "
                                 f"{1e3 * rep['ref_back_s']:.0f} ms, re-aligned {rep['align']}, AFE channels "
                                 f"{','.join(map(str, self.chans))} at COARSE_GAIN {self.s.gain}; restarting")
                        self._start_hw()
            finally:
                self._stop_hw()
        if self.rec is not None:
            self.log(f"recording stopped: {self.record_stop()}")

    def _handle_timed(self, f):
        t = time.monotonic()
        self.handle(f)
        self.proc_s.append(time.monotonic() - t)

    # --- replay ---------------------------------------------------------------------------------------------------
    @classmethod
    def for_replay(cls, path, process=True, on_frame=None, on_log=print):
        """A Runner without a board, set up from a recording's metadata."""
        z = np.load(path, allow_pickle=False)
        config = str(z["config"]) if "config" in z else "bench"
        chans = tuple(int(c) for c in z["afe_channels"]) if "afe_channels" in z else None
        gain = int(z["coarse_gain"]) if "coarse_gain" in z else 13
        r = cls(None, RunSettings(config=config, channels=chans, gain=gain, process=process), on_frame=on_frame, on_log=on_log)
        r.recording = z
        return r

    def replay(self, stop=None, speed=1.0, loop=False):
        """Feed the recording's frames through handle() at `speed` × the recorded frame rate (0 = as fast as possible)."""
        stop = stop or threading.Event()
        z = self.recording
        numbers, codes, complete = z["numbers"], z["codes"], z["complete"]
        period = self.cfg.waveform.n_chirps * self.cfg.waveform.t_chirp_s
        tx = (np.arange(self.cfg.waveform.n_chirps) % 2).astype(np.int8)
        while not stop.is_set():
            for i in range(len(numbers)):
                if stop.is_set():
                    break
                t = time.monotonic()
                self._handle_timed(Frame(int(numbers[i]), codes[i], complete[i], tx))
                self.frames_processed += 1
                if speed > 0:
                    stop.wait(max(0.0, period / speed - (time.monotonic() - t)))
            if not loop:
                break
