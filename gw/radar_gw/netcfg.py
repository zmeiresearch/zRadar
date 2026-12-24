"""Board IP and MAC address at run time (owner, 2026-12-24): set over UARTbone or Etherbone, defaults from the build.

The LiteEth core (sys datapath: ARP, IP, ICMP, UDP all in 'sys') takes its own addresses as signals instead of constants;
this block drives them. Staging + apply: the host writes ``net_ip`` / ``net_mac`` (the 48-bit MAC is two 32-bit CSR words,
written one after the other), then ``net_apply``, which copies both into the active addresses in one cycle, so the core never
sees a half-written MAC or an IP of one setting with the MAC of another.

Registers (prefix ``net_``):
    ip, mac            staging (reset = build defaults, ``--eth-ip`` / ``--eth-mac``)
    apply              write 1: active <- staging
    active_ip, active_mac  the addresses in use
Volatile: a reload of the bitstream returns to the build defaults. Setting an unreachable address loses Etherbone but not
UARTbone (the FT2232H's channel B), which can always set it back.
"""
from migen import If, Signal
from litex.gen import LiteXModule
from litex.soc.interconnect.csr import AutoCSR, CSRField, CSRStatus, CSRStorage

from liteeth.common import convert_ip

DEFAULT_MAC = 0x10E2D5000000          # LiteX's add_etherbone default (Enjoy-Digital OUI); give each board its own


def parse_mac(s):
    """'10:e2:d5:00:00:01' (or '-' separated, or a number) -> int."""
    if isinstance(s, int):
        return s
    if ":" in s or "-" in s:
        b = s.replace("-", ":").split(":")
        if len(b) != 6:
            raise ValueError(f"MAC needs 6 bytes: {s}")
        return int("".join(f"{int(x, 16):02x}" for x in b), 16)
    return int(s, 0)


class NetConfig(LiteXModule, AutoCSR):
    def __init__(self, ip="192.168.1.50", mac=DEFAULT_MAC):
        ip, mac = convert_ip(ip), parse_mac(mac)
        self.ip = CSRStorage(32, reset=ip)
        self.mac = CSRStorage(48, reset=mac)
        self.apply = CSRStorage(fields=[CSRField("apply", size=1, pulse=True)])
        self.active_ip = CSRStatus(32)
        self.active_mac = CSRStatus(48)

        # outputs for the LiteEth core (sys domain)
        self.ip_address = Signal(32, reset=ip)
        self.mac_address = Signal(48, reset=mac)
        self.sync += If(self.apply.fields.apply, self.ip_address.eq(self.ip.storage), self.mac_address.eq(self.mac.storage))
        self.comb += [self.active_ip.status.eq(self.ip_address), self.active_mac.status.eq(self.mac_address)]
