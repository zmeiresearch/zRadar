"""Ethernet transmit timing fix (option 4 of the 2026-12-06 study, gw/timing_sweep.py).

Our LiteEth configuration (32-bit sys datapath) builds the 125 MHz transmit side as
    CDC FIFO (read side) -> StrideConverter 32->8 -> LiteEthMACTXLastBE -> LiteEthMACGap -> PHY.
The converter's `ready` reaches combinationally back into the FIFO's read pointer (Gray counter + adder) and its memory
read address: ~8.4 ns against 8 ns, the path that limited the design to +1..+13 % margin.

`pipeline_tx()` edits LiteEth's TX pipeline list before it is finalised: the 32-deep LUT-RAM CDC FIFO becomes one of
512 entries (block RAM), followed by a stream.Buffer with registered valid AND ready (a skid buffer: full throughput, one cycle of
latency); a second such buffer goes before the gap inserter. No fork of
LiteEth; the structure check makes a LiteEth upgrade that changes the pipeline fail loudly instead of silently.
"""
from litex.gen import ClockDomainsRenamer
from litex.soc.interconnect import stream

from liteeth.common import eth_phy_description


def pipeline_tx(mac_core, core_dw=32, phy_dw=8):
    """Insert eth_tx-domain register stages into mac_core.tx_datapath.pipeline (LiteEthMACCore, before finalize)."""
    pl = mac_core.tx_datapath.pipeline
    kinds = [type(m).__name__ for m in pl]
    try:
        i_cdc = kinds.index("ClockDomainCrossing")
    except ValueError:
        raise RuntimeError(f"LiteEth TX pipeline has no ClockDomainCrossing: {kinds}") from None
    tail = kinds[i_cdc + 1:]
    # ClockDomainsRenamer keeps the class of the wrapped module, so the names are those of the LiteEth stages
    if tail[:3] != ["StrideConverter", "LiteEthMACTXLastBE", "LiteEthMACGap"]:
        raise RuntimeError(f"unexpected LiteEth TX pipeline after the CDC: {tail} (LiteEth changed: re-check eth_timing.py)")

    # Replace LiteEth's 32-deep CDC FIFO (LUT RAM: next read pointer -> adder -> LUT-RAM read -> data register, ~7-8 ns) by
    # a 512-deep one, which yosys maps to block RAM (2 DP16KD for 41-bit words): the RAM's own address register takes the
    # LUT-RAM read and its routing out of the path. (An unbuffered 32-deep FIFO was tried first, 2026-12-06: worse, 3/5 seeds
    # failed, because migen's AsyncFIFO also addresses its memory with the next pointer.)
    old = pl[i_cdc]
    new = stream.ClockDomainCrossing(eth_phy_description(core_dw), cd_from="sys", cd_to="eth_tx", depth=512, buffered=True)
    td = mac_core.tx_datapath
    td._submodules = [(n, m) for n, m in td._submodules if m is not old]
    td.submodules += new
    pl[i_cdc] = new

    def buf(dw):
        b = ClockDomainsRenamer("eth_tx")(stream.Buffer(eth_phy_description(dw), pipe_valid=True, pipe_ready=True))
        mac_core.tx_datapath.submodules += b
        return b

    b_cdc = buf(core_dw)                 # FIFO read side  | converter
    b_gap = buf(phy_dw)                  # last_be         | gap inserter
    pl.insert(i_cdc + 1, b_cdc)
    pl.insert(pl.index(pl[i_cdc + 3]) + 1, b_gap)    # after LiteEthMACTXLastBE (now at i_cdc + 3)
    return [type(m).__name__ for m in pl]
