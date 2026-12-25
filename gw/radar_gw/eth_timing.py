"""Ethernet transmit timing fix: `frontend_tx` (option 2, owner's choice 2026-12-25; the default build, `--eth-tx stock` keeps
LiteEth's own CDC as a fallback).

Our LiteEth configuration (32-bit sys datapath) builds the 125 MHz transmit side as
    CDC FIFO (read side) -> StrideConverter 32->8 -> LiteEthMACTXLastBE -> LiteEthMACGap -> PHY.
The converter's `ready` reaches combinationally back into the FIFO's read pointer (Gray counter + adder) and its memory
read address: ~8.4 ns against 8 ns, the path that limited the design to +1..+13 % margin.

`frontend_tx()` replaces the CDC FIFO and the StrideConverter by `TxFrontEnd`, built so that no eth_tx path depends on the
converter's `ready` through a pointer adder into a RAM address:
    write side (sys)   binary + Gray write pointer, RAM write port; full from the synchronised Gray read pointer.
    read side (eth_tx) the RAM is read at the CURRENT read pointer (a register), one word in flight, then a `next` word register;
                       a read is started only when `next` is empty and nothing is in flight (registers + a Gray compare).
                       One word per 2 cycles at most; the serializer needs one per 4.
    serializer         4-byte shift register; outputs straight from registers; downstream `ready` only steers the shift/load.
Bytes, first/last/last_be/error per byte and the line-rate spacing are those of LiteEth's StrideConverter 32->8 (byte 0 =
data[7:0] first); gw/tests/test_eth_timing.py checks it against the stock pipeline.
Seed sweep 2026-12-25 (seeds 1-8, same tree): Ethernet stock -6.8 ... +0.3 % (7/8 fail), fe +10.8 ... +16.4 % (0/8 fail);
option 4 (block-RAM FIFO + skid buffers, removed) gave Ethernet +10.4 ... +16.3 % but made the 100 MHz ref domain fail 5/7.
"""
from migen import Cat, If, Memory, Signal
from migen.genlib.cdc import MultiReg
from litex.gen import LiteXModule
from litex.soc.interconnect import stream

from liteeth.common import eth_phy_description


def _find_cdc(pl):
    """Index of the TX CDC in a LiteEth TX pipeline list; raises unless it is followed by the stages this file expects."""
    kinds = [type(m).__name__ for m in pl]
    try:
        i_cdc = kinds.index("ClockDomainCrossing")
    except ValueError:
        raise RuntimeError(f"LiteEth TX pipeline has no ClockDomainCrossing: {kinds}") from None
    tail = kinds[i_cdc + 1:]
    # ClockDomainsRenamer keeps the class of the wrapped module, so the names are those of the LiteEth stages
    if tail[:3] != ["StrideConverter", "LiteEthMACTXLastBE", "LiteEthMACGap"]:
        raise RuntimeError(f"unexpected LiteEth TX pipeline after the CDC: {tail} (LiteEth changed: re-check eth_timing.py)")
    return i_cdc


def _drop_submodules(td, *mods):
    td._submodules = [(n, m) for n, m in td._submodules if all(m is not x for x in mods)]


class TxFrontEnd(LiteXModule):
    """sys (32-bit eth_phy_description) -> eth_tx (8-bit): async FIFO + serializer, StrideConverter-compatible (module doc)."""

    def __init__(self, depth=512, dw_in=32, cd_from="sys", cd_to="eth_tx"):
        assert depth & (depth - 1) == 0 and dw_in % 8 == 0
        n = dw_in // 8
        self.sink = sink = stream.Endpoint(eth_phy_description(dw_in))
        self.source = source = stream.Endpoint(eth_phy_description(8))
        aw = (depth - 1).bit_length()
        pw = aw + 1                                     # one wrap bit: full and empty differ

        # word layout in the RAM: data | last_be | error | first | last
        word = Cat(sink.data, sink.last_be, sink.error, sink.first, sink.last)
        width = len(word)
        mem = Memory(width, depth)
        wp = mem.get_port(write_capable=True, clock_domain=cd_from)
        rp = mem.get_port(clock_domain=cd_to)          # synchronous read: dat_r = mem[adr at the previous edge]
        self.specials += mem, wp, rp

        def gray(x):
            return x ^ (x >> 1)

        # pointers: binary (address) and Gray (crosses the domains through MultiReg), each in its own domain
        w_bin, w_gray = Signal(pw, name="txfe_w_bin"), Signal(pw, name="txfe_w_gray")
        r_bin, r_gray = Signal(pw, name="txfe_r_bin"), Signal(pw, name="txfe_r_gray")
        r_gray_w = Signal(pw, name="txfe_r_gray_w")    # read pointer, synchronised into cd_from
        w_gray_r = Signal(pw, name="txfe_w_gray_r")    # write pointer, synchronised into cd_to
        self.specials += MultiReg(r_gray, r_gray_w, cd_from), MultiReg(w_gray, w_gray_r, cd_to)

        # --- write side (cd_from) ---
        full = Signal()
        we = Signal()
        sync_w = getattr(self.sync, cd_from)
        self.comb += [
            full.eq(w_gray == Cat(r_gray_w[:pw - 2], ~r_gray_w[pw - 2:])),
            sink.ready.eq(~full),
            we.eq(sink.valid & ~full),
            wp.adr.eq(w_bin[:aw]), wp.dat_w.eq(word), wp.we.eq(we),
        ]
        w_next = Signal(pw)
        self.comb += w_next.eq(w_bin + 1)
        sync_w += If(we, w_bin.eq(w_next), w_gray.eq(gray(w_next)))

        # --- read side (cd_to) ---
        inflight, nxt_valid = Signal(name="txfe_inflight"), Signal(name="txfe_nxt_valid")
        nxt = Signal(width, name="txfe_nxt")
        re = Signal()
        sync_r = getattr(self.sync, cd_to)
        self.comb += [re.eq((r_gray != w_gray_r) & ~nxt_valid & ~inflight), rp.adr.eq(r_bin[:aw])]
        r_next = Signal(pw)
        self.comb += r_next.eq(r_bin + 1)
        sync_r += [If(re, r_bin.eq(r_next), r_gray.eq(gray(r_next))), inflight.eq(re)]

        # --- serializer (cd_to) ---
        d_w, f_w = dw_in, n                              # field widths in a RAM word
        sh_data = Signal(dw_in, name="txfe_sh_data")
        sh_lbe, sh_err = Signal(n, name="txfe_sh_lbe"), Signal(n, name="txfe_sh_err")
        sh_first, sh_last = Signal(name="txfe_sh_first"), Signal(name="txfe_sh_last")
        sh_valid = Signal(name="txfe_sh_valid")
        cnt = Signal(max=n, name="txfe_cnt")
        self.comb += [
            source.valid.eq(sh_valid),
            source.data.eq(sh_data[:8]), source.last_be.eq(sh_lbe[0]), source.error.eq(sh_err[0]),
            source.first.eq(sh_first & (cnt == 0)), source.last.eq(sh_last & (cnt == n - 1)),
        ]

        def load(src):
            return [sh_data.eq(src[:d_w]), sh_lbe.eq(src[d_w:d_w + f_w]), sh_err.eq(src[d_w + f_w:d_w + 2 * f_w]),
                    sh_first.eq(src[d_w + 2 * f_w]), sh_last.eq(src[d_w + 2 * f_w + 1]), cnt.eq(0), sh_valid.eq(1)]

        take = Signal()                                   # the shift register needs a new word this cycle
        self.comb += take.eq(~sh_valid | (source.ready & (cnt == n - 1)))
        sync_r += [
            If(inflight, nxt.eq(rp.dat_r), nxt_valid.eq(1)),
            If(take,
                If(nxt_valid, *load(nxt), nxt_valid.eq(0)).Else(sh_valid.eq(0)))
            .Elif(source.ready,
                sh_data.eq(sh_data[8:]), sh_lbe.eq(sh_lbe[1:]), sh_err.eq(sh_err[1:]), cnt.eq(cnt + 1)),
        ]


def frontend_tx(mac_core, depth=512):
    """Replace the TX CDC FIFO + StrideConverter of mac_core (LiteEthMACCore, 32-bit sys datapath) by TxFrontEnd."""
    td = mac_core.tx_datapath
    pl = td.pipeline
    i_cdc = _find_cdc(pl)
    fe = TxFrontEnd(depth=depth)
    _drop_submodules(td, pl[i_cdc], pl[i_cdc + 1])
    td.submodules += fe
    pl[i_cdc:i_cdc + 2] = [fe]
    return [type(m).__name__ for m in pl]
