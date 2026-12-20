"""Register access by name from the csr.csv the gateware build writes (gw/build/<variant>/csr.csv): one source for the map."""
import csv
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CSR = Path(__file__).resolve().parents[2] / "gw" / "build" / "carrier" / "csr.csv"


@dataclass(frozen=True)
class Reg:
    name: str
    addr: int
    words: int      # number of 32-bit words (CSR data width 32)
    mode: str       # 'ro' or 'rw'


def load_csr(path=DEFAULT_CSR, bases=None):
    regs, consts = {}, {}
    with open(path, newline="") as f:
        for row in csv.reader(f):
            if not row or row[0].startswith("#"):
                continue
            if row[0] == "csr_base" and bases is not None:
                bases[row[1]] = int(row[2], 0)
            if row[0] == "csr_register":
                regs[row[1]] = Reg(row[1], int(row[2], 0), int(row[3]), row[4])
            elif row[0] == "constant":
                consts[row[1]] = row[2]
    return regs, consts


class Regs:
    """``regs.read('hk_magic')``, ``regs.write('hk_leds', 3)``; multi-word registers are big-endian word order (LiteX)."""

    def __init__(self, transport, csr=DEFAULT_CSR):
        self.t = transport
        self.base = {}
        self.map, self.const = load_csr(csr, self.base)

    def read_ident(self, max_len=256, chunk=16):
        """The identifier string stored in the FPGA (one byte per 32-bit word, NUL-terminated)."""
        out = bytearray()
        addr = self.base["identifier_mem"]
        while len(out) < max_len:
            for w in self.t.read(addr + 4 * len(out), chunk):
                if w & 0xFF == 0:
                    return out.decode(errors="replace")
                out.append(w & 0xFF)
        return out.decode(errors="replace")

    def read(self, name):
        r = self.map[name]
        value = 0
        for w in self.t.read(r.addr, r.words):
            value = (value << 32) | w
        return value

    def write(self, name, value):
        r = self.map[name]
        if r.mode != "rw":
            raise PermissionError(f"{name} is read-only")
        self.t.write(r.addr, [(value >> (32 * (r.words - 1 - i))) & 0xFFFFFFFF for i in range(r.words)])
