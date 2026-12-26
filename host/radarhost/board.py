"""Carrier board control on top of the register map (G0: identification, LEDs, button, PG_ALL)."""
from dataclasses import dataclass

MAGIC = 0x52414452      # gw/radar_gw/housekeeping.py
HK_MAGIC_ADDR = 0x800   # fixed CSR page of the hk block (gw/radar_gw/soc.py), independent of csr.csv
API_VERSION = 1
VARIANTS = {0: "carrier", 1: "extboard"}


@dataclass
class Info:
    variant: str
    api: int
    git_hash: str
    dirty: bool
    uptime_s: int
    ident: str


class Board:
    def __init__(self, regs):
        self.regs = regs

    def check(self):
        """Raise unless the bitstream is ours, speaks this host's register API and matches the csr.csv in use."""
        magic = self.regs.t.read(HK_MAGIC_ADDR)[0]
        if magic != MAGIC:
            raise RuntimeError(f"magic 0x{magic:08x}, expected 0x{MAGIC:08x}: not the radar gateware")
        api = self.regs.read("hk_api")
        if api != API_VERSION:
            raise RuntimeError(f"gateware API {api}, host expects {API_VERSION}: rebuild one of them")
        want = self.regs.const.get("config_identifier")
        if want is not None and "identifier_mem" in self.regs.base:
            got = self.regs.read_ident()
            if got != want:
                raise RuntimeError(f"csr.csv is from another build: FPGA '{got}', csr.csv '{want}'")

    def info(self):
        self.check()
        r = self.regs.read
        return Info(variant=VARIANTS.get(r("hk_variant"), "?"), api=r("hk_api"), git_hash=f"{r('hk_git_hash'):08x}",
                    dirty=bool(r("hk_dirty")), uptime_s=r("hk_uptime"), ident=self.regs.const.get("config_identifier", ""))

    def net_config(self, ip=None, mac=None):
        """Board IP / MAC (gateware net_ block). None keeps the active value; a change is staged and applied in one write.
        Returns the active (ip, mac) as strings. Over Etherbone the board answers on the new IP from then on; the PC
        learns the new MAC by ARP. Volatile: a bitstream reload returns to the build defaults."""
        r = self.regs
        if ip is not None or mac is not None:
            r.write("net_ip", ip_to_int(ip) if ip is not None else r.read("net_active_ip"))
            r.write("net_mac", mac_to_int(mac) if mac is not None else r.read("net_active_mac"))
            r.write("net_apply", 1)
            if hasattr(r.t, "comm"):                  # Etherbone: the old address no longer answers
                return None
        return int_to_ip(r.read("net_active_ip")), int_to_mac(r.read("net_active_mac"))

    def link_test(self, n=16):
        """Write and read back the scratch register n times; returns the number of mismatches."""
        bad = 0
        for i in range(n):
            v = (0xA5A50000 | i * 0x1111) & 0xFFFFFFFF
            self.regs.write("hk_scratch", v)
            bad += self.regs.read("hk_scratch") != v
        return bad

    def set_leds(self, usr0=None, usr1=None, module=None):
        """None leaves a LED unchanged; module=None returns the module LED to the heartbeat."""
        v = self.regs.read("hk_leds")
        if usr0 is not None:
            v = (v & ~1) | int(bool(usr0))
        if usr1 is not None:
            v = (v & ~2) | (int(bool(usr1)) << 1)
        v = (v & ~0b1100) | ((0b0100 | (int(bool(module)) << 3)) if module is not None else 0)
        self.regs.write("hk_leds", v)

    def status(self):
        s = self.regs.read("hk_status")
        return {"button": bool(s & 1), "pg_all": bool(s & 2), "button_presses": self.regs.read("hk_btn_presses")}

    # --- G1: buck sync and AD9508 reset (gw/radar_gw/clocking.py) ---------------------------------------------------
    def clocks(self):
        s = self.regs.read("clk_status")
        names = ("ref_locked", "ref_active", "tps_running", "v6v5_running", "ad9508_resetting", "ref_lost")
        d = {n: bool(s >> i & 1) for i, n in enumerate(names)}
        d["ref_losses"] = self.regs.read("clk_ref_losses")
        d["ref_freq_hz"] = self.regs.read("clk_ref_freq")
        d.update(duty_tps=self.regs.read("clk_duty_tps"), duty_6v5=self.regs.read("clk_duty_6v5"),
                 phase_6v5=self.regs.read("clk_phase_6v5"))
        return d

    def buck_sync(self, tps=None, v6v5=None, duty_tps=None, duty_6v5=None, phase_6v5=None):
        """Enable/disable the 2.000 MHz sync per buck group and set duty/phase in % (the gateware clamps the duty)."""
        for name, v in (("clk_duty_tps", duty_tps), ("clk_duty_6v5", duty_6v5), ("clk_phase_6v5", phase_6v5)):
            if v is not None:
                self.regs.write(name, int(v))
        c = self.regs.read("clk_ctrl")
        if tps is not None:
            c = (c & ~1) | int(bool(tps))
        if v6v5 is not None:
            c = (c & ~2) | (int(bool(v6v5)) << 1)
        self.regs.write("clk_ctrl", c)

    def ref_lost(self):
        """True if the ref clock (SYSCLK25, i.e. the AD9508) was lost since the last clear_ref_lost(): latched in the
        always-running sys domain, so a short outage between two polls is not missed."""
        return bool(self.regs.read("clk_status") >> 5 & 1)

    def clear_ref_lost(self):
        self.regs.write("clk_clear", 1)

    def wait_ref(self, timeout=1.0):
        """Wait until the ref PLL is locked and its clock active (the AD9508 outputs return ~34 ms after a reset)."""
        import time
        t0 = time.monotonic()
        while (self.regs.read("clk_status") & 0b11) != 0b11:
            if time.monotonic() - t0 > timeout:
                raise TimeoutError("ref clock not back (SYSCLK25 / AD9508)")
            time.sleep(0.002)
        return time.monotonic() - t0

    def ad9508_reset(self, us=10):
        """Pull AD9508 RESET low for `us` microseconds. Its outputs (SYSCLK25, AFE clock, 100 MHz) stop for ~20 ms after the
        release (datasheet p. 25); the buck sync falls back to the idle levels meanwhile and resumes by itself. The LVDS
        receiver loses its alignment and a running chirp grid restarts at frame 0: use adc.reset_clocks() (stream stopped,
        reset, recovery) unless you are testing exactly this."""
        if not 1 <= us <= 65535:
            raise ValueError("1..65535 us")
        self.regs.write("clk_ad9508_reset", int(us))

    # --- G2: UDP stream (gw/radar_gw/streamer.py) ----------------------------------------------------------------------
    def stream_start(self, dst_ip, dst_port=5000, payload_words=320, mbyte_per_s=None):
        """Start the test-counter stream to dst_ip:dst_port. mbyte_per_s sets the packet gap for that payload rate (None =
        as fast as the core accepts). The gap is computed from the sys clock in csr.csv; the receiver measures the real rate."""
        ip = [int(x) for x in dst_ip.split(".")]
        self.regs.write("udp_ctrl", 0)
        self.regs.write("udp_dst_ip", ip[0] << 24 | ip[1] << 16 | ip[2] << 8 | ip[3])
        self.regs.write("udp_dst_port", dst_port)
        self.regs.write("udp_payload_words", payload_words)
        gap = 0
        if mbyte_per_s:
            f_sys = float(self.regs.const["config_clock_frequency"])
            period = 4 * payload_words / (mbyte_per_s * 1e6) * f_sys        # sys cycles per packet
            gap = max(0, int(period) - (payload_words + 6))
        self.regs.write("udp_gap", gap)
        self.regs.write("udp_ctrl", 1)
        return gap

    def stream_stop(self):
        self.regs.write("udp_ctrl", 0)
        return self.regs.read("udp_packets")

    # --- G5: chirp timing (gw/radar_gw/timing.py) ---------------------------------------------------------------------
    def chirp_timing(self, run=True, frames=0, period_us=200.0, unmute_us=(0.0, 160.0), win_start_us=12.0,
                     trig_us=1.0, chirps=256, ref_hz=100e6):
        """Configure (only while stopped) and start/stop the chirp grid. frames = 0: continuous until stopped (at the
        end of a frame). The decimator starts at win_start, the capture (if armed with ext trigger) at the chirp start."""
        import time
        c = lambda us: int(round(us * 1e-6 * ref_hz))
        self.regs.write("tim_ctrl", 0)
        t0 = time.monotonic()                        # the generator stops at the end of the frame (up to ~51 ms)
        while self.regs.read("tim_status") & 1:
            if time.monotonic() - t0 > 1.0:
                raise TimeoutError("chirp timing did not stop (is SYSCLK25 running?)")
            time.sleep(0.005)
        if run:
            for name, val in (("tim_period", c(period_us)), ("tim_trig_len", c(trig_us)),
                              ("tim_unmute_start", c(unmute_us[0])), ("tim_unmute_end", c(unmute_us[1])),
                              ("tim_win_start", c(win_start_us)), ("tim_chirps", chirps), ("tim_frames", frames)):
                self.regs.write(name, val)
            self.regs.write("tim_ctrl", 1)

    def decimated_stream(self, dst_ip, dst_port=5000, n_dec=446, payload_words=320):
        """G6: the decimated, chirp-structured stream (source 2) to dst_ip:dst_port. n_dec outputs per chirp (decimator
        gating and the streamer's chirp record must agree); payload_words a multiple of 4 (whole vectors), <= 362.
        Start the chirp timing afterwards (chirp_timing); the stream is paced by the chirps, so the packet gap is 0."""
        if payload_words % 4 or not 4 <= payload_words <= 362:
            raise ValueError("payload_words: multiple of 4, 4..360")
        self.regs.write("udp_ctrl", 0)
        ip = [int(x) for x in dst_ip.split(".")]
        self.regs.write("udp_dst_ip", (ip[0] << 24) | (ip[1] << 16) | (ip[2] << 8) | ip[3])
        self.regs.write("udp_dst_port", dst_port)
        self.regs.write("udp_payload_words", payload_words)
        self.regs.write("udp_gap", 0)
        self.regs.write("udp_chirp_words", 4 * n_dec)
        self.regs.write("adc_n_out", n_dec)
        self.regs.write("adc_clear", 1)
        self.regs.write("udp_ctrl", 0b11)                    # enable, source = decimated

    def adc_status(self):
        s = self.regs.read("adc_status")
        return {"overrun": bool(s & 1), "saturated": bool(s & 2), "drop": bool(s & 4),
                "udp_desync": self.regs.read("udp_desync"), "udp_packets": self.regs.read("udp_packets")}

    def timing_status(self):
        return {"running": bool(self.regs.read("tim_status") & 1), "frame": self.regs.read("tim_frame"),
                "chirp": self.regs.read("tim_chirp")}


def ip_to_int(s):
    b = [int(x) for x in s.split(".")]
    if len(b) != 4 or not all(0 <= x <= 255 for x in b):
        raise ValueError(f"not an IPv4 address: {s}")
    return b[0] << 24 | b[1] << 16 | b[2] << 8 | b[3]


def int_to_ip(v):
    return ".".join(str(v >> s & 0xFF) for s in (24, 16, 8, 0))


def mac_to_int(s):
    b = s.replace("-", ":").split(":")
    if len(b) != 6:
        raise ValueError(f"MAC needs 6 bytes: {s}")
    v = int("".join(f"{int(x, 16):02x}" for x in b), 16)
    if v >> 40 & 1:
        raise ValueError(f"multicast bit set in {s}: not usable as a board MAC")
    return v


def int_to_mac(v):
    return ":".join(f"{v >> s & 0xFF:02x}" for s in range(40, -8, -8))
