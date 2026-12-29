"""Carrier adapter for radard: one owner of the register link, a state tree polled at ~1 Hz, named commands.

Every hardware access goes through `self.lock` (UARTbone and Etherbone transports are not thread-safe; the poller and
commands from several clients share them). The AFE5801 driver lives here once, so its shadow registers stay valid
across commands (the CLI's separate processes cannot share them).
"""
import contextlib
import dataclasses
import threading
import time
from collections import deque
from typing import Callable, Optional

from pydantic import BaseModel, Field

from .. import adc
from ..afe5801 import AFE5801
from ..board import Board
from ..lmx2491 import LMX2491
from ..slot import PROFILES, SRC, Slot

BOARD_TYPES = {0x01: "LO", 0x02: "RF 1-ch"}
TEMP_EVERY_S = 10.0
SRC_NAMES = {v: k for k, v in SRC.items()}       # GPIO output sources: reg, trig, mute, tx, win


def jsonable(x):
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return jsonable(dataclasses.asdict(x))
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if hasattr(x, "item") and callable(x.item):          # numpy scalars
        return x.item()
    if isinstance(x, float) and x != x:
        return None
    return x


# --- command arguments (typed: FastAPI checks them and lists them in /docs) ---------------------------------------------
class NoArgs(BaseModel):
    pass


class Leds(BaseModel):
    usr0: Optional[bool] = None
    usr1: Optional[bool] = None


class LinkTest(BaseModel):
    n: int = Field(64, ge=1, le=4096)


class Sync(BaseModel):
    tps: Optional[bool] = Field(None, description="2.000 MHz sync to the TPS62913 group")
    v6v5: Optional[bool] = Field(None, description="sync to the LM53603 6V5 buck")
    duty_tps: Optional[int] = Field(None, ge=0, le=100)
    duty_6v5: Optional[int] = Field(None, ge=0, le=100)
    phase_6v5: Optional[int] = Field(None, ge=0, le=100, description="LM53603 edge after the TPS edge, % of the period")


class Ad9508Reset(BaseModel):
    us: int = Field(10, ge=1, le=65535)
    recover: bool = Field(True, description="stop chirps/stream, wait for the clock, re-align the LVDS receiver and set "
                                            "the AFE up again (adc.reset_clocks); needs a previous afe.setup/bringup")


class AfeConfig(BaseModel):
    channels: list[int] = Field([1, 8], description="AFE channels 1..8 left powered")
    gain: int = Field(13, ge=0, le=31, description="COARSE_GAIN (13 = +8 dB sensitive, 31 = +26 dB robust)")


class AfePdn(BaseModel):
    on: bool


class AfeRead(BaseModel):
    reg: int = Field(..., ge=0, le=255)


class AfeWrite(BaseModel):
    reg: int = Field(..., ge=0, le=255)
    value: int = Field(..., ge=0, le=0xFFFF)


class SlotArg(BaseModel):
    slot: int = Field(..., ge=1, le=3)


class SlotProfile(SlotArg):
    board_type: Optional[int] = Field(None, description="0x01 LO, 0x02 RF; None = from the card's ID EEPROM")


class SlotReset(SlotArg):
    reprogram: bool = Field(False, description="LO card: run lo.start (LMX2491 program + lock) after the profile reload")


class SlotGpio(SlotArg):
    pin: int = Field(..., ge=0, le=5)
    value: bool


class Capture(BaseModel):
    ext_trigger: bool = Field(False, description="start with the next chirp (chirp grid running) instead of at once")
    timeout_s: float = Field(1.0, gt=0, le=10)


class RegRead(BaseModel):
    name: str


class RegWrite(BaseModel):
    name: str
    value: int = Field(..., ge=0)


@dataclasses.dataclass
class Command:
    name: str
    model: type
    fn: Callable
    doc: str
    confirm: bool = False          # the page asks before sending (disruptive)
    locked: bool = True            # run under the link lock (False: the command takes it itself, e.g. run control)
    quiet: bool = False            # read-only listing: not written to the event log


class CommandError(Exception):
    """Refused for a reason the user can act on (HTTP 409)."""


class CarrierDevice:
    kind = "carrier"

    def __init__(self, regs, transport_desc="", on_event=None, rec_dir="recordings"):
        self.regs, self.transport_desc = regs, transport_desc
        self.lock = threading.RLock()
        self.board, self.afe = Board(regs), AFE5801(regs)
        self.slots = {n: Slot(regs, n) for n in range(1, 10) if f"slot{n}_status" in regs.map}
        self.afe_cfg = None                                     # {"channels": [1-based], "gain": int} once set
        self.slot_info = {n: {"present": None, "id": None, "profile": None, "temp_c": None, "t_temp": 0.0}
                          for n in self.slots}
        self.events = deque(maxlen=200)
        self.seq = 0
        self.on_event = on_event
        self.on_plot, self.plot_wanted = None, (lambda kind: False)     # set by the app (binary plot messages)
        self.info = None
        from .run import RunManager
        self.runs = RunManager(self, rec_dir)
        self.commands = {c.name: c for c in self._commands() + self.runs.commands(Command)}

    # --- identity -------------------------------------------------------------------------------------------------
    def connect(self):
        with self.lock:
            self.board.check()
            self.info = jsonable(self.board.info())
            try:
                ip, mac = self.board.net_config()
                self.info.update(ip=ip, mac=mac)
            except KeyError:
                pass
        return self.info

    def describe(self):
        return {"kind": self.kind, "transport": self.transport_desc, "board": self.info, "slots": list(self.slots),
                "commands": [{"name": c.name, "doc": c.doc, "confirm": c.confirm, "args": c.model.model_json_schema()}
                             for c in self.commands.values()]}

    # --- state ----------------------------------------------------------------------------------------------------
    def poll(self):
        """One snapshot of everything cheap to read; card IDs when a card appears, temperatures every 10 s."""
        st = {"time": time.time(), "link": {"ok": True, "error": None}}
        with self.lock:
            try:
                leds = self.regs.read("hk_leds")
                st["board"] = {"uptime_s": self.regs.read("hk_uptime"), "usr0": bool(leds & 1), "usr1": bool(leds & 2),
                               **self.board.status()}
                st["clocks"] = self.board.clocks()
                st["timing"] = self.board.timing_status()
                st["adc"] = self.board.adc_status()
                lanes = adc.lanes_status(self.regs)
                lanes["aligned"] = lanes["fclk"] == adc.fclk_expected(lanes["cfg"])
                st["afe"] = {"config": self.afe_cfg, "lanes": lanes}
                st["slots"] = {n: self._poll_slot(n) for n in self.slots}
            except (OSError, TimeoutError, RuntimeError) as e:
                st["link"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        st["run"] = self.runs.state()
        return jsonable(st)

    def _poll_slot(self, n):
        s, info = self.slots[n], self.slot_info[n]
        d = s.status()
        src = self.regs.read(f"slot{n}_gpio_src")
        d.update(gpio_oe=self.regs.read(f"slot{n}_gpio_oe"), gpio_out=self.regs.read(f"slot{n}_gpio_out"),
                 gpio_src=[SRC_NAMES.get(src >> (3 * i) & 7, "?") for i in range(6)])
        if d["present"] and not info["present"]:
            self._identify(n)
        elif not d["present"]:
            info.update(id=None, temp_c=None)
        info["present"] = d["present"]
        if d["present"] and time.monotonic() - info["t_temp"] > TEMP_EVERY_S:
            self._read_temp(n)
        d.update(id=info["id"], profile=info["profile"], temp_c=info["temp_c"])
        return d

    def _identify(self, n):
        info, s = self.slot_info[n], self.slots[n]
        try:
            ident = s.read_id()
            info["id"] = None if ident is None else {**ident, "name": BOARD_TYPES.get(ident["type"], "?")}
            if ident is None:
                info["id"] = {"error": "blank EEPROM or CRC mismatch"}
        except OSError as e:
            info["id"] = {"error": str(e)}
        self._read_temp(n)
        return info["id"]

    def _read_temp(self, n):
        info = self.slot_info[n]
        info["t_temp"] = time.monotonic()
        try:
            info["temp_c"] = round(self.slots[n].temperature(), 2)
        except OSError:
            info["temp_c"] = None

    # --- commands -------------------------------------------------------------------------------------------------
    def execute(self, name, args=None, client="?"):
        """Run a command under the link lock, log it as an event, return its result (raises on failure)."""
        cmd = self.commands.get(name)
        if cmd is None:
            raise CommandError(f"unknown command {name}")
        a = cmd.model(**(args or {}))
        t0 = time.monotonic()
        ev = {"cmd": name, "args": a.model_dump(exclude_none=True), "client": client}
        try:
            with self.lock if cmd.locked else contextlib.nullcontext():
                res = jsonable(cmd.fn(a))
            ev.update(ok=True, result=res)
            return res
        except Exception as e:
            ev.update(ok=False, error=f"{type(e).__name__}: {e}")
            raise
        finally:
            ev["ms"] = round(1e3 * (time.monotonic() - t0), 1)
            if not cmd.quiet or not ev["ok"]:
                self._event(ev)

    def _event(self, ev):
        self.seq += 1
        ev = {"seq": self.seq, "time": time.time(), **ev}
        self.events.append(ev)
        if self.on_event:
            self.on_event(ev)

    def _slot(self, n):
        if n not in self.slots:
            raise CommandError(f"no slot {n} in this gateware (slots {list(self.slots)})")
        return self.slots[n]

    def _commands(self):
        b = self.board
        C = Command

        def leds(a):
            b.set_leds(a.usr0, a.usr1)

        def link_test(a):
            return {"errors": b.link_test(a.n), "n": a.n}

        def sync(a):
            b.buck_sync(tps=a.tps, v6v5=a.v6v5, duty_tps=a.duty_tps, duty_6v5=a.duty_6v5, phase_6v5=a.phase_6v5)
            return b.clocks()

        def ad9508_reset(a):
            if a.recover:
                if self.afe_cfg is None:
                    raise CommandError("recovery needs the AFE set up first (afe.bringup or afe.setup), or recover=false")
                ch = tuple(c - 1 for c in self.afe_cfg["channels"])
                return adc.reset_clocks(b, self.afe, ch, self.afe_cfg["gain"], a.us)
            b.ad9508_reset(a.us)
            return {"ref_back_s": b.wait_ref(), "note": "LVDS receiver not re-aligned; ref-loss flag still latched"}

        def clear_ref_lost(a):
            b.clear_ref_lost()

        def afe_bringup(a):
            rep = adc.bringup(self.regs, self.afe, channels=tuple(c - 1 for c in a.channels), coarse_gain=a.gain)
            self.afe_cfg = {"channels": list(a.channels), "gain": a.gain}
            r, w, g = rep["spi_readback"]
            rep["spi_readback"] = {"reg": r, "wrote": w, "read": g}
            return rep

        def afe_setup(a):
            self.afe.setup(coarse_gain=a.gain, channels=tuple(c - 1 for c in a.channels))
            self.afe_cfg = {"channels": list(a.channels), "gain": a.gain}

        def afe_align(a):
            return adc.align(self.regs, self.afe)

        def afe_reset(a):
            self.afe.reset()
            self.afe_cfg = None

        def afe_pdn(a):
            self.afe.power_down(a.on)

        def afe_read(a):
            return {"reg": a.reg, "value": self.afe.read(a.reg)}

        def afe_write(a):
            self.afe.write(a.reg, a.value)

        def slot_identify(a):
            self._slot(a.slot)
            return {"id": self._identify(a.slot), "temp_c": self.slot_info[a.slot]["temp_c"]}

        def slot_profile(a):
            s = self._slot(a.slot)
            t = a.board_type
            if t is None:
                if not s.status()["present"]:
                    raise CommandError(f"slot {a.slot}: no card present")
                ident = self._identify(a.slot) or {}
                t = ident.get("type")
                if t is None:
                    raise CommandError(f"slot {a.slot}: no valid ID EEPROM; give board_type")
            if t not in PROFILES:
                raise CommandError(f"no GPIO profile for board type 0x{t:02x} (known: {sorted(PROFILES)})")
            s.load_profile(t)
            self.slot_info[a.slot]["profile"] = t
            return {"board_type": t}

        def slot_release(a):
            self._slot(a.slot).release()
            self.slot_info[a.slot]["profile"] = None

        def slot_reset(a):
            s = self._slot(a.slot)
            s.release()                       # all pins high-Z: the card's pulls take enables off, Tx muted
            time.sleep(0.01)
            res = slot_profile(SlotProfile(slot=a.slot))
            if a.reprogram and res["board_type"] == 0x01:
                LMX2491(s).start()
                res["lmx_locked"] = LMX2491(s).locked()
            return res

        def slot_gpio(a):
            self._slot(a.slot).set_gpio(a.pin, a.value)

        def lo_start(a):
            s = self._slot(a.slot)
            if self.slot_info[a.slot]["profile"] != 0x01:
                raise CommandError(f"slot {a.slot}: load the LO profile first (slot.profile)")
            LMX2491(s).start()
            return {"locked": LMX2491(s).locked()}

        def capture_raw(a):
            from .plots import raw_message, raw_summary
            samples = adc.capture(self.regs, timeout=a.timeout_s, ext_trigger=a.ext_trigger)
            if self.on_plot:
                self.on_plot("raw", raw_message(samples, {"ext_trigger": a.ext_trigger, "time": time.time(),
                                                          "afe": self.afe_cfg}))
            return raw_summary(samples)

        def reg_read(a):
            if a.name not in self.regs.map:
                raise CommandError(f"no register {a.name}")
            return {"name": a.name, "value": self.regs.read(a.name)}

        def reg_write(a):
            if a.name not in self.regs.map:
                raise CommandError(f"no register {a.name}")
            self.regs.write(a.name, a.value)

        return [
            C("board.leds", Leds, leds, "user LEDs USR0/USR1 (omitted = unchanged)"),
            C("board.link_test", LinkTest, link_test, "scratch register write/read-back"),
            C("clock.sync", Sync, sync, "2.000 MHz buck sync enables, duty and phase"),
            C("clock.ad9508_reset", Ad9508Reset, ad9508_reset, "AD9508 RESET pulse; with recover: stream and chirps "
              "stopped, receiver re-aligned, AFE set up again", confirm=True),
            C("clock.clear_ref_lost", NoArgs, clear_ref_lost, "clear the latched ref-loss flag"),
            C("afe.bringup", AfeConfig, afe_bringup, "bring-up step 6 in one go: reset, SPI read-back, align, setup",
              confirm=True),
            C("afe.setup", AfeConfig, afe_setup, "channels powered and COARSE_GAIN (CARRIER_DESIGN_INPUT.md §5)"),
            C("afe.align", NoArgs, afe_align, "LVDS alignment with the ramp pattern (all lanes must be on)"),
            C("afe.reset", NoArgs, afe_reset, "AFE5801 RESET pulse (registers back to defaults)", confirm=True),
            C("afe.power_down", AfePdn, afe_pdn, "AFE5801 PDN pin"),
            C("afe.read", AfeRead, afe_read, "read an AFE5801 register"),
            C("afe.write", AfeWrite, afe_write, "write an AFE5801 register"),
            C("slot.identify", SlotArg, slot_identify, "read the card's ID EEPROM and temperature"),
            C("slot.profile", SlotProfile, slot_profile, "load the GPIO profile (board type from the EEPROM by default)"),
            C("slot.release", SlotArg, slot_release, "all slot pins high-Z (card pulls: safe state)"),
            C("slot.reset", SlotReset, slot_reset, "soft card reset: release, reload the profile (the carrier cannot "
              "switch slot supplies)", confirm=True),
            C("slot.gpio", SlotGpio, slot_gpio, "set one slot GPIO output (profile must make it an output)"),
            C("lo.start", SlotArg, lo_start, "LO card: program the LMX2491 ramp, raise CE, wait for lock"),
            C("capture.raw", Capture, capture_raw, "raw ADC capture, 8 x 4096 samples at 25 MS/s (164 us): per-channel "
              "summary here, traces and spectra to the page"),
            C("reg.read", RegRead, reg_read, "read a CSR by name (csr.csv)"),
            C("reg.write", RegWrite, reg_write, "write a CSR by name (bench use)", confirm=True),
        ]
