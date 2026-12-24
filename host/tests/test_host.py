"""Host package without hardware: UARTbone framing, register map from csr.csv, Board logic against a fake device."""
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from radarhost import uartbone  # noqa: E402
from radarhost.board import API_VERSION, MAGIC, Board  # noqa: E402
from radarhost.regs import Regs  # noqa: E402

CSR = """#--
csr_base,hk,0x00000800,,
csr_register,hk_magic,0x00000800,1,ro
csr_register,hk_api,0x00000804,1,ro
csr_register,hk_git_hash,0x00000808,1,ro
csr_register,hk_dirty,0x0000080c,1,ro
csr_register,hk_variant,0x00000810,1,ro
csr_register,hk_scratch,0x00000814,1,rw
csr_register,hk_leds,0x00000818,1,rw
csr_register,hk_status,0x0000081c,1,ro
csr_register,hk_btn_presses,0x00000820,1,ro
csr_register,hk_uptime,0x00000824,1,ro
csr_base,identifier_mem,0x00001800,,
constant,config_identifier,radar carrier gateware (carrier) 2026-12-05 22:00:00,,
"""
IDENT = "radar carrier gateware (carrier) 2026-12-05 22:00:00"


class FakeSerial:
    """Answers UARTbone frames from a word-addressed memory, like the gateware."""

    def __init__(self, mem):
        self.mem, self.out = mem, b""

    def reset_input_buffer(self):
        self.out = b""

    @property
    def in_waiting(self):
        return len(self.out)

    def write(self, data):
        cmd, n = data[0], data[1]
        addr = struct.unpack(">I", data[2:6])[0]
        if cmd == uartbone.CMD_READ_INCR:
            self.out += b"".join(struct.pack(">I", self.mem.get(addr + i, 0)) for i in range(n))
        elif cmd == uartbone.CMD_WRITE_INCR:
            for i in range(n):
                self.mem[addr + i] = struct.unpack(">I", data[6 + 4 * i:10 + 4 * i])[0]
        return len(data)

    def read(self, n):
        r, self.out = self.out[:n], self.out[n:]
        return r

    def flush(self):
        pass


class FakeSerialModule:
    def __init__(self, dev):
        self.dev = dev

    def serial_for_url(self, port, baud, timeout):
        return self.dev


@pytest.fixture
def board(tmp_path):
    (tmp_path / "csr.csv").write_text(CSR)
    mem = {0x800 // 4: MAGIC, 0x804 // 4: API_VERSION, 0x808 // 4: 0x8B8F6821, 0x80C // 4: 1, 0x81C // 4: 0b10}
    mem.update({0x1800 // 4 + i: c for i, c in enumerate(IDENT.encode())})
    dev = FakeSerial(mem)
    t = uartbone.UartBone("fake", serial_module=FakeSerialModule(dev))
    return Board(Regs(t, tmp_path / "csr.csv")), mem


def test_frames():
    assert uartbone.encode_read(0x804) == bytes([0x02, 1, 0, 0, 0x02, 0x01])
    assert uartbone.encode_write(0x814, [0xCAFEF00D]) == bytes([0x01, 1, 0, 0, 0x02, 0x05, 0xCA, 0xFE, 0xF0, 0x0D])


def test_info_link_leds(board):
    b, mem = board
    i = b.info()
    assert (i.variant, i.git_hash, i.dirty, i.api) == ("carrier", "8b8f6821", True, API_VERSION)
    assert b.link_test(8) == 0
    b.set_leds(usr0=1, usr1=0)
    assert mem[0x818 // 4] == 0b01
    b.set_leds(module=True)
    assert mem[0x818 // 4] == 0b1101
    b.set_leds(module=None)
    assert mem[0x818 // 4] == 0b0001
    assert b.status() == {"button": False, "pg_all": True, "button_presses": 0}


def test_wrong_bitstream_and_readonly(board):
    b, mem = board
    mem[0x800 // 4] = 0
    with pytest.raises(RuntimeError, match="not the radar gateware"):
        b.check()
    with pytest.raises(PermissionError):
        b.regs.write("hk_magic", 1)


def test_timeout_raises(tmp_path):
    (tmp_path / "csr.csv").write_text(CSR)

    class Dead(FakeSerial):
        def write(self, data):
            return len(data)
    t = uartbone.UartBone("fake", serial_module=FakeSerialModule(Dead({})))
    with pytest.raises(TimeoutError):
        Regs(t, tmp_path / "csr.csv").read("hk_magic")


def test_csr_from_another_build(board):
    b, mem = board
    mem[0x1800 // 4 + len(IDENT) - 1] = ord("9")       # FPGA built a second later than the csr.csv
    with pytest.raises(RuntimeError, match="another build"):
        b.check()


def test_stream_checker_counts_loss_and_corruption():
    from radarhost.stream import MAGIC, CounterChecker

    def pkt(seq, first, n=8):
        hdr = [MAGIC, 1 | (0 << 8) | (6 << 16), seq, 0, 0, 0]
        return struct.pack(f"<{6 + n}I", *hdr, *range(first, first + n))
    c = CounterChecker()
    c.feed(pkt(0, 0))
    c.feed(pkt(1, 8))
    c.feed(pkt(3, 24))                                   # packet 2 lost
    bad = bytearray(pkt(4, 32))
    bad[-1] ^= 1                                         # corrupt one payload word
    c.feed(bytes(bad))
    c.feed(b"\x00" * 30)                                 # foreign datagram
    s = c.stats
    assert (s.packets, s.lost, s.bad_payload, s.foreign) == (4, 1, 1, 1)


def test_byte_swapped_magic_is_explained():
    from radarhost.stream import MAGIC, parse
    d = struct.pack(">6I", MAGIC, 0, 0, 0, 0, 0)
    with pytest.raises(ValueError, match="byte-swapped"):
        parse(d)


def test_etherbone_wrapper():
    from radarhost.etherbone import Etherbone

    class FakeComm:
        def __init__(self, server, port, timeout):
            self.mem = {}

        def open(self):
            pass

        def read(self, addr, length=None):
            v = [self.mem.get(addr + 4 * i, 0) for i in range(length or 1)]
            return v if length else v[0]

        def write(self, addr, data):
            for i, d in enumerate(data):
                self.mem[addr + 4 * i] = d
    e = Etherbone(comm_cls=FakeComm)
    e.write(0x800, [7, 8])
    assert e.read(0x800, 2) == [7, 8] and e.read(0x804) == [8]


def test_net_config_stage_and_apply():
    from radarhost.board import Board, int_to_ip, int_to_mac, ip_to_int, mac_to_int
    import pytest

    class FakeNet:
        """net_ block: staging registers, apply copies into the active ones."""
        def __init__(self):
            self.v = {"net_ip": 0, "net_mac": 0, "net_active_ip": ip_to_int("192.168.1.50"),
                      "net_active_mac": 0x10E2D5000000}
            self.t = object()                       # not an Etherbone transport: read back after apply

        def read(self, n):
            return self.v[n]

        def write(self, n, val):
            if n == "net_apply":
                self.v["net_active_ip"], self.v["net_active_mac"] = self.v["net_ip"], self.v["net_mac"]
            else:
                self.v[n] = val

    b = Board.__new__(Board)
    b.regs = FakeNet()
    assert b.net_config() == ("192.168.1.50", "10:e2:d5:00:00:00")
    assert b.net_config(ip="10.0.0.50") == ("10.0.0.50", "10:e2:d5:00:00:00")      # MAC kept
    assert b.net_config(mac="10:e2:d5:00:00:02") == ("10.0.0.50", "10:e2:d5:00:00:02")
    assert int_to_mac(mac_to_int("10-E2-D5-00-00-0A")) == "10:e2:d5:00:00:0a" and int_to_ip(ip_to_int("1.2.3.4")) == "1.2.3.4"
    with pytest.raises(ValueError):
        mac_to_int("11:00:00:00:00:01")            # multicast bit
    with pytest.raises(ValueError):
        ip_to_int("10.0.0.256")
