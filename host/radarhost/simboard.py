"""Simulated carrier at register level: a transport (read(addr, n) / write(addr, words), like UartBone and Etherbone) that
answers from the csr.csv register map, so radard, the CLI and the bench page run without hardware (`--sim`).

Plausible, not exact: it models what the host code reads back (identity, clock status and the AD9508 reset with its
latched ref loss, LVDS alignment with LSB first and a word offset that changes at every clock restart as on board 1,
AFE5801 SPI with register read-out, slot status, ID EEPROM and TMP117 behind the bit-banged I2C, LMX2491 lock on CE).
With the decimated stream and the chirp grid on, a thread
sends simulated bench frames (radarsim, fixed FIR, AFE ch7/ch5 = J1/J2) as UDP packets in the streamer's format to the
programmed destination: a drone on a slow loop (25-160 m, +-45 deg) and a walker, about 2 frames/s (frame generation
takes ~0.4 s in Python; the real grid makes 19.5 frames/s). Everything else is plain memory. The register map comes from `data/sim_csr.csv`, a copy of the carrier build's csr.csv
(489af39, 2026-12-26); refresh it when the gateware register map changes.
"""
import math
import random
import socket
import threading
import time
from pathlib import Path

from .adc import DEPTH, RAWCAP_BASE, fclk_expected
from .board import API_VERSION, HK_MAGIC_ADDR, MAGIC
from .regs import load_csr
from .slot import EEPROM_ADDR, TMP117_ADDR, id_image

SIM_CSR = Path(__file__).resolve().parent / "data" / "sim_csr.csv"
MASK32 = 0xFFFFFFFF


class _Eeprom:
    """24C02: one address pointer, sequential read/write."""

    def __init__(self, image):
        self.mem = bytearray(256)
        self.mem[:len(image)] = image
        self.ptr = 0

    def set_pointer(self, b):
        self.ptr = b

    def write(self, b):
        self.mem[self.ptr] = b
        self.ptr = (self.ptr + 1) & 0xFF

    def read(self):
        b = self.mem[self.ptr]
        self.ptr = (self.ptr + 1) & 0xFF
        return b


class _Tmp117:
    """TMP117: pointer selects a 16-bit register, read MSB first; only Temp_Result (00h) is modelled."""

    def __init__(self, temp_c):
        self.temp_c, self.ptr, self.idx = temp_c, 0, 0

    def set_pointer(self, b):
        self.ptr, self.idx = b, 0

    def write(self, b):
        pass

    def read(self):
        raw = int(round(self.temp_c / 7.8125e-3)) & 0xFFFF if self.ptr == 0 else 0
        b = raw >> 8 if self.idx == 0 else raw & 0xFF
        self.idx ^= 1
        return b


class _I2CBus:
    """Slave side of the slot's bit-banged I2C (LiteX I2CMaster: w bit0 SCL, bit1 OE = drive SDA low; r bit0 SDA)."""

    def __init__(self, devices):
        self.dev = devices
        self.scl, self.msda, self.slave_low = 1, 1, False
        self.phase, self.bits, self.shift = "idle", 0, 0
        self.cur, self.rw, self.first, self.out = None, 0, True, 0

    def sda(self):
        return int(self.msda and not self.slave_low)

    def write(self, w):
        scl, msda = w & 1, 0 if w >> 1 & 1 else 1
        if self.scl and scl and msda != self.msda:           # SDA edge while SCL high: START or STOP
            self.msda = msda
            if msda == 0:
                self.phase, self.bits, self.shift, self.slave_low = "addr", 0, 0, False
            else:
                self.phase, self.slave_low = "idle", False
            return
        rising, falling = scl and not self.scl, self.scl and not scl
        self.scl, self.msda = scl, msda
        if rising:
            if self.phase in ("addr", "wdata"):
                self.shift, self.bits = (self.shift << 1 | msda) & 0xFF, self.bits + 1
            elif self.phase == "rdata":
                self.bits += 1
            elif self.phase == "ack_in":
                self.master_ack = msda == 0
        elif falling:
            self._on_falling()

    def _on_falling(self):
        p = self.phase
        if p in ("addr", "wdata") and self.bits == 8:
            if p == "addr":
                self.cur, self.rw, self.first = self.dev.get(self.shift >> 1), self.shift & 1, True
                ok = self.cur is not None
            else:
                (self.cur.set_pointer if self.first else self.cur.write)(self.shift)
                self.first, ok = False, True
            self.phase, self.slave_low = ("ack_out" if ok else "idle"), ok
        elif p == "ack_out":
            self.slave_low = False
            if self.rw:
                self._load()
            else:
                self.phase, self.bits, self.shift = "wdata", 0, 0
        elif p == "rdata":
            if self.bits < 8:
                self.slave_low = not (self.out >> (7 - self.bits) & 1)
            else:
                self.phase, self.slave_low = "ack_in", False
        elif p == "ack_in":
            if getattr(self, "master_ack", False):
                self._load()
            else:
                self.phase = "idle"

    def _load(self):
        self.phase, self.bits, self.out = "rdata", 0, self.cur.read()
        self.slave_low = not (self.out >> 7 & 1)


class SimSlot:
    def __init__(self, card=None, rev=3, serial=1, temp_c=30.0):
        self.card = card                                  # None (empty), 0x01 LO, 0x02 RF
        devs = {} if card is None else {EEPROM_ADDR: _Eeprom(id_image(card, rev, serial)), TMP117_ADDR: _Tmp117(temp_c)}
        self.i2c = _I2CBus(devs)


class SimTransport:
    """Default population (slot n = carrier connector Jn; bench plan J1 RF1, J2 RF2, J3 LO): J1 an RF card, J2 empty,
    J3 an LO card."""

    def __init__(self, csr=SIM_CSR, slots=None, seed=None):
        bases = {}
        self.map, self.const = load_csr(csr, bases)
        self.name_at = {r.addr: n for n, r in self.map.items()}
        self.mem = {}
        self.t0 = time.monotonic()
        self.rng = random.Random(seed)
        self.ident = self.const.get("config_identifier", "radar carrier gateware (sim)")
        self.ident_base = bases.get("identifier_mem")
        self.slots = slots or {1: SimSlot(0x02, temp_c=28.7), 2: SimSlot(), 3: SimSlot(0x01, temp_c=31.2)}
        self.afe, self.afe_miso = {}, 0
        self.reset_until, self.ref_lost, self.ref_losses = 0.0, False, 0
        self.true_offset = self.rng.randrange(12)
        self._stream = None
        self.rawcap = None                                   # (4, DEPTH) uint32 words after an arm
        self.sim_frame, self.sim_seq, self.grid_epoch = 0, 0, 0
        for name, v in (("hk_magic", MAGIC), ("hk_api", API_VERSION), ("hk_git_hash", 0x489AF39), ("hk_variant", 0),
                        ("hk_status", 0b10), ("clk_ctrl", 0b11), ("clk_duty_tps", 50), ("clk_duty_6v5", 50),
                        ("adc_deser_cfg", 0), ("net_active_ip", 0xC0A80132), ("net_active_mac", 0x10E2D5000001)):
            if name in self.map:
                self._set(name, v)

    # --- memory -------------------------------------------------------------------------------------------------
    def _set(self, name, v):
        r = self.map[name]
        for i in range(r.words):                          # multi-word registers: big-endian word order (LiteX)
            self.mem[r.addr + 4 * i] = v >> (32 * (r.words - 1 - i)) & MASK32

    def _get(self, name):
        return self.mem.get(self.map[name].addr, 0)

    def read(self, addr, length=1):
        return [self._read1(addr + 4 * i) for i in range(length)]

    def write(self, addr, words):
        for i, w in enumerate(words):
            a = addr + 4 * i
            self.mem[a] = w & MASK32
            name = self.name_at.get(a)
            if name:
                self._on_write(name, w & MASK32)

    def close(self):
        pass

    # --- behaviour ----------------------------------------------------------------------------------------------
    def _resetting(self):
        return time.monotonic() < self.reset_until

    def _read1(self, a):
        if a == HK_MAGIC_ADDR:
            return MAGIC
        if RAWCAP_BASE <= a < RAWCAP_BASE + 4 * 4 * DEPTH:
            if self.rawcap is None:
                return 0
            i = (a - RAWCAP_BASE) // 4
            return int(self.rawcap[i // DEPTH, i % DEPTH])
        if self.ident_base is not None and self.ident_base <= a < self.ident_base + 4 * 256:
            i = (a - self.ident_base) // 4
            return self.ident.encode()[i] if i < len(self.ident) else 0
        name = self.name_at.get(a)
        if name is None:
            return self.mem.get(a, 0)
        now = time.monotonic()
        if name == "hk_uptime":
            return int(now - self.t0)
        if name == "clk_status":
            ctrl, rst = self._get("clk_ctrl"), self._resetting()
            run = 0 if rst else 1
            return (run | run << 1 | (ctrl & 1 and run) << 2 | (ctrl >> 1 & 1 and run) << 3 | int(rst) << 4
                    | int(self.ref_lost) << 5)
        if name == "clk_ref_losses":
            return self.ref_losses
        if name == "clk_ref_freq":
            return 0 if self._resetting() else 100_000_000 - self.rng.randrange(0, 2000)
        if name == "adc_deser_fclk":
            cfg = self._get("adc_deser_cfg")
            ok = (cfg & 0xF) == self.true_offset and cfg >> 5 & 1 and not cfg >> 4 & 1
            return fclk_expected(cfg) if ok else 0x0F3
        if name == "adc_deser_words_count":
            return 0 if self._resetting() else int((now - self.t0) * 25e6) & MASK32
        if name.startswith("adc_deser_errors"):
            cfg = self._get("adc_deser_cfg")
            ok = (cfg & 0xF) == self.true_offset and cfg >> 5 & 1 and not cfg >> 4 & 1
            return 0 if ok else 1234
        if name in ("afe_spi_status",) or (name.startswith("slot") and name.endswith("_spi_status")):
            return 1
        if name == "afe_spi_miso":
            return self.afe_miso
        if name == "adc_cap_status":
            return 0b10 if self.rawcap is not None else 0
        if name == "tim_status":
            return self._get("tim_ctrl") & 1
        if name == "tim_frame":
            return self.sim_frame
        if name == "udp_packets":
            return self.sim_seq
        if name.startswith("slot"):
            n, reg = int(name[4]), name[6:]
            s = self.slots.get(n)
            if s is not None:
                if reg == "status":
                    return 0b11 if s.card else 0
                if reg == "i2c_r":
                    return s.i2c.sda()
                if reg == "gpio_in":
                    oe, out = self._get(f"slot{n}_gpio_oe"), self._get(f"slot{n}_gpio_out")
                    lock = s.card == 0x01 and oe >> 5 & 1 and out >> 5 & 1     # LO: lock once CE is high
                    return (out & oe) | int(bool(lock)) << 3
        return self.mem.get(a, 0)

    def _on_write(self, name, v):
        if name == "clk_ad9508_reset":
            self.reset_until = time.monotonic() + 0.034 + v * 1e-6        # outputs back after ~34 ms (board 1)
            self.ref_lost, self.ref_losses = True, self.ref_losses + 1
            self.true_offset = self.rng.randrange(12)                     # word offset changes with every restart
        elif name == "clk_clear" and v:
            self.ref_lost = False
        elif name == "afe_reset_us":
            self.afe = {}
        elif name == "afe_spi_control" and v & 1:
            word = self._get("afe_spi_mosi")
            addr, data = word >> 16 & 0xFF, word & 0xFFFF
            if addr != 0 and self.afe.get(0, 0) & 0b10:
                self.afe_miso = self.afe.get(addr, 0)
            else:
                self.afe[addr], self.afe_miso = data, 0
        elif name == "adc_cap_ctrl" and v & 1:
            self.rawcap = self._raw_capture()
        elif name == "tim_ctrl":
            if v & 1:
                self.sim_frame, self.grid_epoch = 0, self.grid_epoch + 1          # the grid restarts at frame 0
            self._ensure_stream()
        elif name == "udp_ctrl":
            self._ensure_stream()
        elif name.startswith("slot") and name.endswith("_i2c_w"):
            s = self.slots.get(int(name[4]))
            if s is not None:
                s.i2c.write(v)

    # --- simulated decimated stream ---------------------------------------------------------------------------------
    def _streaming(self):
        return self._get("udp_ctrl") == 0b11 and self._get("tim_ctrl") & 1 and not self._resetting()

    def _ensure_stream(self):
        if self._stream is None and self._streaming():
            self._stream = threading.Thread(target=self._stream_loop, daemon=True, name="sim-stream")
            self._stream.start()

    def _scene(self, t, rs):
        a = 2 * math.pi * t / 60.0                                     # one loop per minute
        rng_m, az = 92.5 + 67.5 * math.sin(a), 45.0 * math.sin(2 * a)
        v = 67.5 * math.cos(a) * 2 * math.pi / 60.0
        walker = 25.0 + 3.0 * math.sin(2 * math.pi * t / 30.0)
        return rs.Scene(targets=(rs.Target(range_m=rng_m, az_deg=az, velocity_mps=v, rcs_m2=0.05),
                                 rs.Target(range_m=walker, az_deg=-20.0, velocity_mps=0.6 * math.cos(2 * math.pi * t / 30.0),
                                           rcs_m2=0.5)),
                        noise=True, seed=self.rng.randrange(1 << 30))

    def _stream_loop(self):
        import dataclasses

        import numpy as np

        from .frames import packetize
        from .runner import radarsim
        rs = radarsim()
        base = rs.RadarConfig.bench()
        cfg = dataclasses.replace(base, fixed=dataclasses.replace(base.fixed, fir=True))
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        t0 = time.monotonic()
        while True:
            if not self._streaming():
                time.sleep(0.05)
                continue
            epoch = self.grid_epoch
            fr = rs.simulate_frame(self._scene(time.monotonic() - t0, rs), cfg)
            codes = np.zeros((8, cfg.waveform.n_chirps, cfg.n_dec), dtype=np.int16)
            c = np.clip(fr.decimated_codes, -32768, 32767).astype(np.int16)
            codes[6], codes[4] = c[0], c[1]                            # AFE ch7 = J1 IF1, ch5 = J2 IF1
            if not self._streaming() or epoch != self.grid_epoch:      # stopped or restarted meanwhile
                continue
            ip, port = self._get("udp_dst_ip"), self._get("udp_dst_port")
            dst = (".".join(str(ip >> s & 0xFF) for s in (24, 16, 8, 0)), port)
            pkts = packetize(codes, self.sim_frame, payload_words=self._get("udp_payload_words") or 320, seq0=self.sim_seq)
            for i, d in enumerate(pkts):
                try:
                    sock.sendto(d, dst)
                except OSError:
                    break
                if i % 64 == 63:
                    time.sleep(0.0005)                                 # pace a little: loopback buffers are finite
            self.sim_seq = (self.sim_seq + len(pkts)) & MASK32
            self.sim_frame += 1

    # --- simulated raw capture ------------------------------------------------------------------------------------
    def _raw_capture(self):
        """8 x DEPTH sign-extended 12-bit codes: ~0.75 LSB rms noise, a few LSB DC per channel, a weak fS/2 line (seen on
        board 1), and on the bench channels AFE 7 / 5 two beat tones (0.55 MHz at ~ -18 dBFS, 1.12 MHz at ~ -30 dBFS)."""
        import numpy as np
        rng = np.random.default_rng(self.rng.randrange(1 << 30))
        n = np.arange(DEPTH)
        x = rng.normal(0.0, 0.75, (8, DEPTH)) + rng.uniform(-4, 4, (8, 1)) + 0.4 * (-1.0) ** n
        for ch, ph in ((6, 0.0), (4, 1.1)):
            x[ch] += 250 * np.sin(2 * np.pi * 0.55e6 / 25e6 * n + ph) + 60 * np.sin(2 * np.pi * 1.12e6 / 25e6 * n + 2 * ph)
        codes = np.clip(np.round(x), -2048, 2047).astype(np.int16).view(np.uint16).astype(np.uint32)
        return codes[0::2] | (codes[1::2] << 16)                       # pair p: low half = even channel
