"""Mezzanine slots (gw/radar_gw/slots.py): SPI, bit-banged I2C, GPIO profiles, ID EEPROM, TMP117.

GPIO profiles follow MEZZ_INTERFACE.md §4 (board type 0x01 LO, 0x02 RF 1-channel). Until a profile is loaded every pin is
an input and the mezzanine pulls hold the safe states (Tx muted, stages off).

EEPROM layout v1 (MEZZ_INTERFACE.md §3a; owner decision 2026-12-06): 24C02 at 0x50; bytes 0-3 'RMI1', 4 board type,
5 board revision, 6-7 spare (written 0), 8-11 serial (u32 LE), 12-15 CRC-32 of bytes 0-11 (u32 LE; IEEE 802.3 / zlib
polynomial, check value 0xCBF43926 for "123456789"), 16-255 calibration (format later).
"""
import struct
import time
import zlib

SRC = {"reg": 0, "trig": 1, "mute": 2, "tx": 3, "win": 4}
EEPROM_ADDR, TMP117_ADDR = 0x50, 0x48
EEPROM_MAGIC = b"RMI1"

# pin: (direction "in"/"out", source, initial register value) per board type (MEZZ_INTERFACE.md §4)
PROFILES = {
    0x01: {   # LO: GPIO0 TRIG -> LMX2491 TRIG1, GPIO1 MOD (ramp flag) in, GPIO2 TX_MUTE out (1 = muted), GPIO3 LOCK in,
              # GPIO4 gain-stage enable, GPIO5 LMX2491 CE (both off until the PLL is programmed)
        0: ("out", "trig", 0), 1: ("in", None, 0), 2: ("out", "mute", 1), 3: ("in", None, 0),
        4: ("out", "reg", 0), 5: ("out", "reg", 0)},
    0x02: {   # RF 1-channel: GPIO4 mode (1 = sensitive, LNA2 in), GPIO5 LNA bias enable; GPIO0-3 spare
        0: ("in", None, 0), 1: ("in", None, 0), 2: ("in", None, 0), 3: ("in", None, 0),
        4: ("out", "reg", 0), 5: ("out", "reg", 0)},
}


def crc32(data):
    return zlib.crc32(bytes(data)) & 0xFFFFFFFF


def id_image(board_type, rev, serial):
    """The 16-byte identity block (layout v1)."""
    body = EEPROM_MAGIC + bytes([board_type, rev, 0, 0]) + struct.pack("<I", serial)
    return body + struct.pack("<I", crc32(body))


def parse_id(raw):
    if len(raw) < 16 or raw[:4] != EEPROM_MAGIC or struct.unpack("<I", raw[12:16])[0] != crc32(raw[:12]):
        return None
    return {"type": raw[4], "rev": raw[5], "serial": struct.unpack("<I", raw[8:12])[0]}


class Slot:
    def __init__(self, regs, n, timeout=0.1):
        self.regs, self.n, self.p, self.timeout = regs, n, f"slot{n}_", timeout

    # --- status / GPIO -----------------------------------------------------------------------------------------------
    def status(self):
        s = self.regs.read(self.p + "status")
        return {"pgood": bool(s & 1), "present": bool(s & 2), "gpio_in": self.regs.read(self.p + "gpio_in")}

    def load_profile(self, board_type):
        """Directions, sources and initial values for a board type. Values first, then the sources, then the outputs on."""
        prof = PROFILES[board_type]
        out = sum(v << pin for pin, (_, _, v) in prof.items())
        src = sum(SRC[s or "reg"] << (3 * pin) for pin, (_, s, _) in prof.items())
        oe = sum(1 << pin for pin, (d, _, _) in prof.items() if d == "out")
        self.regs.write(self.p + "gpio_out", out)
        self.regs.write(self.p + "gpio_src", src)
        self.regs.write(self.p + "gpio_oe", oe)

    def release(self):
        self.regs.write(self.p + "gpio_oe", 0)

    def set_gpio(self, pin, value):
        v = self.regs.read(self.p + "gpio_out")
        self.regs.write(self.p + "gpio_out", (v & ~(1 << pin)) | (int(bool(value)) << pin))

    # --- SPI ---------------------------------------------------------------------------------------------------------
    def spi(self, word24, cs=0):
        self.regs.write(self.p + "spi_cs", 1 << cs)                 # automatic CS on the selected line
        self.regs.write(self.p + "spi_mosi", word24 & 0xFFFFFF)
        self.regs.write(self.p + "spi_control", 1 | (24 << 8))
        t0 = time.monotonic()
        while not self.regs.read(self.p + "spi_status") & 1:
            if time.monotonic() - t0 > self.timeout:
                raise TimeoutError(f"slot {self.n} SPI transfer did not finish")
        return self.regs.read(self.p + "spi_miso") & 0xFFFFFF

    # --- I2C (bit-banged over the LiteX I2CMaster registers: w = scl bit0, oe bit1, sda bit2; r = sda bit0) -----------
    def _w(self, scl, sda):
        self.regs.write(self.p + "i2c_w", (scl & 1) | ((0 if sda else 1) << 1) | (0 << 2))  # drive low = oe with sda 0

    def _sda(self):
        return self.regs.read(self.p + "i2c_r") & 1

    def _start(self):
        self._w(1, 1); self._w(1, 0); self._w(0, 0)

    def _stop(self):
        self._w(0, 0); self._w(1, 0); self._w(1, 1)

    def _byte_out(self, b):
        for i in range(7, -1, -1):
            bit = (b >> i) & 1
            self._w(0, bit); self._w(1, bit); self._w(0, bit)
        self._w(0, 1); self._w(1, 1)
        ack = self._sda() == 0
        self._w(0, 1)
        return ack

    def _byte_in(self, ack):
        v = 0
        for _ in range(8):
            self._w(0, 1); self._w(1, 1)
            v = (v << 1) | self._sda()
            self._w(0, 1)
        self._w(0, 0 if ack else 1); self._w(1, 0 if ack else 1); self._w(0, 1)
        return v

    def i2c_write(self, addr, data):
        self._start()
        try:
            if not self._byte_out(addr << 1):
                raise IOError(f"slot {self.n}: no ACK from I2C 0x{addr:02x}")
            for b in data:
                if not self._byte_out(b):
                    raise IOError(f"slot {self.n}: I2C 0x{addr:02x} NACK on data")
        finally:
            self._stop()

    def i2c_read(self, addr, reg, n):
        self._start()
        try:
            if not self._byte_out(addr << 1) or not self._byte_out(reg):
                raise IOError(f"slot {self.n}: no ACK from I2C 0x{addr:02x}")
            self._start()
            if not self._byte_out((addr << 1) | 1):
                raise IOError(f"slot {self.n}: no ACK from I2C 0x{addr:02x} (read)")
            return bytes(self._byte_in(i < n - 1) for i in range(n))
        finally:
            self._stop()

    # --- devices -----------------------------------------------------------------------------------------------------
    def read_id(self):
        """Board identity from the EEPROM (layout v1); None if blank or the CRC does not match."""
        return parse_id(self.i2c_read(EEPROM_ADDR, 0, 16))

    def write_id(self, board_type, rev, serial):
        img = id_image(board_type, rev, serial)
        for off in range(0, len(img), 8):                          # 24C02: 8-byte pages, ~5 ms write cycle
            self.i2c_write(EEPROM_ADDR, bytes([off]) + img[off:off + 8])
            time.sleep(0.01)

    def temperature(self):
        """TMP117 at 0x48 (LO card, rev 0.3.15): Temp_Result 00h (SNOSD82D Table 7-3), 7.8125 m°C per LSB (electrical characteristics)."""
        raw = struct.unpack(">h", self.i2c_read(TMP117_ADDR, 0x00, 2))[0]
        return raw * 7.8125e-3
