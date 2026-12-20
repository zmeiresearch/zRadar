"""G5 host: LMX2491 register image (SNAS711A field positions), slot profiles, EEPROM layout, CRC."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from radarhost import lmx2491 as L  # noqa: E402
from radarhost.slot import PROFILES, SRC, crc32, id_image, parse_id  # noqa: E402


def test_ramp_numbers():
    v = L.ramp_values()
    assert (v["n"], v["num"]) == (57, 1 << 23)                    # 5.75 GHz = 100 MHz x 57.5
    assert (v["len0"], v["inc0"], v["len1"], v["inc1"]) == (16000, 1049, 2000, -8392)
    assert v["return_error"] == 0 and abs(v["sweep_hz"] - 100.04e6) < 0.01e6
    assert v["lim_low"] == round(0.35 * (1 << 24)) and v["lim_high"] == round(1.65 * (1 << 24))


def test_register_fields():
    r = L.registers()
    assert r[2] == 2 and r[16] == 57 and r[17] == 0 and r[18] == 0x30          # N = 57, 3rd order, weak dither
    assert r[58] == 0x11 and L.registers(ramp_en=False)[58] == 0x10           # Trigger A = TRIG1 rising, RAMP_EN
    assert r[36] == (1 << 3 | 7) and r[37] == (11 << 3 | 2) and r[38] == (30 << 3 | 2) and r[39] == (7 << 3 | 2)
    # RAMP0: INC 1049, LEN 16000, NEXT 1, NEXT_TRIG 0, RST 1, FLAG 1
    assert [r[86], r[87], r[88], r[89]] == [1049 & 0xFF, 1049 >> 8, 0, 0]
    assert r[90] | r[91] << 8 == 16000 and r[92] == (1 << 5) | (1 << 2) | 1
    # RAMP1: INC -8392 as 30-bit two's complement
    inc1 = r[93] | r[94] << 8 | r[95] << 16 | (r[96] & 0x3F) << 24
    assert inc1 == (-8392) & ((1 << 30) - 1) and r[99] == (2 << 5)
    # RAMP2: waits for Trigger A, then RAMP0
    assert r[106] == (0 << 5) | (1 << 3)


def test_spi_frame():
    assert L.frame(16, 57) == (16 << 8) | 57 and L.frame(0x8D, read=True) == (1 << 23) | (0x8D << 8)


def test_profiles_and_eeprom_crc():
    lo = PROFILES[0x01]
    assert lo[0] == ("out", "trig", 0) and lo[2] == ("out", "mute", 1) and lo[1][0] == lo[3][0] == "in"
    assert SRC["mute"] == 2 and crc32(b"123456789") == 0xCBF43926                    # CRC-32 (IEEE) check value
    img = id_image(0x01, 3, 0x12345678)
    assert len(img) == 16 and img[:4] == b"RMI1" and img[6:8] == b"\0\0" and img[8:12] == bytes([0x78, 0x56, 0x34, 0x12])
    assert parse_id(img) == {"type": 1, "rev": 3, "serial": 0x12345678}
    assert parse_id(img[:12] + bytes(4)) is None and parse_id(b"\xff" * 16) is None
