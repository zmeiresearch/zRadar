"""radard run manager (design/UI_PLAN.md U2): one live run or replay at a time in a background thread, on the shared
Runner (radarhost/runner.py, the code behind `radarhost run`). Board access shares the device lock with the poller.

Recordings: <rec_dir>/<name>.npz in the `run --record` format (all 8 stream channels, 1.83 MB per bench frame in memory
while recording, so recordings are capped by max_frames)."""
import math
import re
import socket
import threading
import time
from pathlib import Path

from pydantic import BaseModel, Field

from ..runner import Runner, RunSettings

PAYLOAD_WORDS = 320           # Board.decimated_stream default


class RunStart(BaseModel):
    dst: str | None = Field(None, description="this PC's address on the board's network (default: the local address "
                                              "that routes to the board)")
    udp_port: int = Field(5000, ge=1, le=65535)
    config: str = Field("bench", pattern="^(bench|default)$", description="radarsim preset")
    channels: list[int] | None = Field(None, description="AFE channels 1..8 in array order (default bench 7,5)")
    gain: int = Field(13, ge=0, le=31, description="COARSE_GAIN set before the run")
    keep_afe: bool = Field(False, description="leave the AFE as it is")
    process: bool = Field(True, description="run radarsim.process_frame on the newest frame")


class RecordStart(BaseModel):
    name: str | None = Field(None, description="file name without .npz (default rec_<date>_<time>)")
    max_frames: int = Field(100, ge=1, le=1000, description="stop after this many frames (1.83 MB each in memory)")


class ReplayStart(BaseModel):
    name: str = Field(..., description="recording name (record.list)")
    speed: float = Field(1.0, ge=0, le=20, description="x the recorded frame rate (0 = as fast as processing allows)")
    loop: bool = True


class NoArgs(BaseModel):
    pass


def rcvbuf_errors():
    """Linux UDP RcvbufErrors (socket-buffer overflows on this host), None elsewhere."""
    try:
        lines = [ln.split() for ln in Path("/proc/net/snmp").read_text().splitlines() if ln.startswith("Udp:")]
        return int(lines[1][lines[0].index("RcvbufErrors")])
    except (OSError, ValueError, IndexError):
        return None


class RunManager:
    def __init__(self, device, rec_dir="recordings"):
        self.dev, self.rec_dir = device, Path(rec_dir)
        self.runner, self.mode, self.thread, self.stop_ev = None, None, None, None
        self.since, self.error, self.rcv0, self.replay_name = None, None, None, None
        self._prev = None

    # --- helpers ----------------------------------------------------------------------------------------------------
    def _log(self, msg, ok=True):
        self.dev._event({"cmd": "run.log", "args": {}, "client": "radard", "ok": ok,
                         **({"result": msg} if ok else {"error": msg}), "ms": 0})

    def default_dst(self):
        if "simulated" in self.dev.transport_desc:
            return "127.0.0.1"
        board_ip = (self.dev.info or {}).get("ip") or "192.168.1.50"
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((board_ip, 9))                  # no packet is sent: only picks the local address on that route
            return s.getsockname()[0]
        finally:
            s.close()

    def _path(self, name):
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", name) or name.startswith("."):
            raise ValueError("recording name: letters, digits, _ . - only")
        return self.rec_dir / (name if name.endswith(".npz") else name + ".npz")

    def _busy(self):
        from .device import CommandError
        if self.mode is not None:
            raise CommandError(f"a {self.mode} run is active: stop it first (run.stop / replay.stop)")

    def _spawn(self, mode, target):
        self.mode, self.since, self.error = mode, time.time(), None
        self.stop_ev = stop = threading.Event()

        def body():
            try:
                target(stop)
            except Exception as e:                    # noqa: BLE001 - reported to every client
                self.error = f"{type(e).__name__}: {e}"
                self._log(f"{mode} run stopped: {self.error}", ok=False)
            finally:
                if self.stop_ev is stop:              # still the current run (not one started after a timeout)
                    self.mode = None
        self.thread = threading.Thread(target=body, daemon=True, name=f"radard-{mode}")
        self.thread.start()

    def _stop(self, mode):
        if self.mode != mode:
            return {"note": f"no {mode} run active"}
        self.stop_ev.set()
        self.thread.join(5.0)
        r = self.runner
        if self.thread.is_alive():
            raise TimeoutError(f"{mode} run did not stop within 5 s")
        return {"frames_processed": r.frames_processed, "saved": r.saved[-1] if r.saved else None,
                "saving": list(r.saving)}

    def _on_frame(self, f, lf):
        """Per processed frame (runner thread): the range-Doppler message, only when some page is due for one."""
        prod = getattr(lf, "products", None)
        if prod is not None and self.dev.on_plot and self.dev.plot_wanted("rd"):
            from .plots import rd_message
            self.dev.on_plot("rd", rd_message(prod, f.number, lf.detections, self.mode or "live"))

    # --- commands ---------------------------------------------------------------------------------------------------
    def run_start(self, a):
        self._busy()
        st = RunSettings(dst=a.dst or self.default_dst(), udp_port=a.udp_port, config=a.config,
                         channels=tuple(a.channels) if a.channels else None, gain=a.gain, keep_afe=a.keep_afe,
                         process=a.process)
        r = Runner(self.dev.board, st, lock=self.dev.lock, on_log=self._log, on_frame=self._on_frame)
        r.setup()                                     # errors here go straight back to the caller
        if not a.keep_afe:
            self.dev.afe_cfg = {"channels": list(r.chans), "gain": a.gain}
        self.runner, self.rcv0, self._prev = r, rcvbuf_errors(), None
        self._spawn("live", lambda stop: r.run(stop))
        return {"dst": st.dst, "udp_port": st.udp_port, "channels": list(r.chans), "config": st.config}

    def run_stop(self, a):
        return self._stop("live")

    def record_start(self, a):
        from .device import CommandError
        if self.mode != "live":
            raise CommandError("recording needs a live run (run.start)")
        name = a.name or time.strftime("rec_%Y%m%d_%H%M%S")
        p = self._path(name)
        self.runner.record_start(p, a.max_frames)
        return {"file": str(p), "max_frames": a.max_frames}

    def record_stop(self, a):
        if self.runner is None or self.runner.rec is None:
            return {"note": "not recording"}
        return self.runner.record_stop()

    def record_list(self, a):
        if not self.rec_dir.is_dir():
            return []
        return [{"name": p.stem, "mbyte": round(p.stat().st_size / 1e6, 2),
                 "saved": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(p.stat().st_mtime))}
                for p in sorted(self.rec_dir.glob("*.npz"), key=lambda p: p.stat().st_mtime, reverse=True)]

    def replay_start(self, a):
        self._busy()
        p = self._path(a.name)
        if not p.exists():
            raise FileNotFoundError(f"no recording {p}")
        r = Runner.for_replay(p, on_log=self._log, on_frame=self._on_frame)
        self.runner, self.replay_name, self._prev = r, p.stem, None
        self._spawn("replay", lambda stop: r.replay(stop, speed=a.speed, loop=a.loop))
        return {"name": p.stem, "frames": int(len(r.recording["numbers"])), "config": r.s.config,
                "channels": list(r.chans)}

    def replay_stop(self, a):
        return self._stop("replay")

    def commands(self, Command):
        C = lambda *a, **k: Command(*a, locked=False, **k)      # noqa: E731 - the Runner takes the board lock itself
        return [
            C("run.start", RunStart, self.run_start, "live run: AFE set-up, decimated stream + chirps, frames into "
                    "radarsim; recovers from ref losses by itself"),
            C("run.stop", NoArgs, self.run_stop, "stop the live run (saves a recording in progress)"),
            C("record.start", RecordStart, self.record_start, "record the live run's frames (run --record format)"),
            C("record.stop", NoArgs, self.record_stop, "stop recording and save"),
            C("record.list", NoArgs, self.record_list, "recordings on this host, newest first", quiet=True),
            C("replay.start", ReplayStart, self.replay_start, "replay a recording through the same processing"),
            C("replay.stop", NoArgs, self.replay_stop, "stop the replay"),
        ]

    # --- state ------------------------------------------------------------------------------------------------------
    def state(self):
        r = self.runner
        out = {"mode": self.mode, "since": self.since, "error": self.error, "rec_dir": str(self.rec_dir)}
        if r is None:
            return out
        now = time.monotonic()
        st = r.asm.stats
        cur = (now, st.packets, r.frames_processed + r.frames_skipped if self.mode == "replay" else st.frames)
        rates = {}
        if self._prev and cur[0] - self._prev[0] > 0.2 and self.mode:
            dt = cur[0] - self._prev[0]
            pps, fps = (cur[1] - self._prev[1]) / dt, (cur[2] - self._prev[2]) / dt
            n_dec = r.cfg.n_dec
            per_chirp = math.ceil(n_dec / (PAYLOAD_WORDS // 4))
            rates = {"packets_per_s": round(pps), "frames_per_s": round(fps, 2),
                     "mbyte_per_s": round(pps * (24 + 16 * n_dec / per_chirp) / 1e6, 2)}
        self._prev = cur
        proc = list(r.proc_s)
        lf = r.last
        rcv = rcvbuf_errors()
        out.update({
            "settings": {"dst": r.s.dst, "udp_port": r.s.udp_port, "config": r.s.config, "channels": list(r.chans),
                         "gain": r.s.gain, "process": r.s.process, "replay": self.replay_name if self.mode == "replay" else None},
            "frames_processed": r.frames_processed, "frames_skipped": r.frames_skipped, "recoveries": r.recoveries,
            "proc_ms_mean": round(1e3 * sum(proc) / len(proc), 1) if proc else None,
            "proc_ms_max": round(1e3 * max(proc), 1) if proc else None,
            "frame_period_ms": round(r.cfg.waveform.n_chirps * r.cfg.waveform.t_chirp_s * 1e3, 1),
            **rates,
            "assembler": {k: getattr(st, k) for k in ("packets", "lost", "frames", "incomplete", "late", "restarts",
                                                       "tx_mismatch", "foreign", "out_of_range")},
            "rcvbuf_errors": None if rcv is None or self.rcv0 is None else rcv - self.rcv0,
            "last": {"number": lf.number, "ok": lf.ok, "missing": lf.missing, "proc_ms": round(lf.proc_ms, 1),
                     "age_s": round(time.time() - lf.time, 1) if lf.time else None, "detections": lf.detections[:32]},
            "recording": None if r.rec is None else {"file": str(r.rec.path), "frames": len(r.rec.frames),
                                                     "max_frames": r.rec.max_frames},
            "saved": r.saved[-5:],
            "saving": list(r.saving),
        })
        return out
