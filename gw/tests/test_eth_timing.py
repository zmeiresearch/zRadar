"""The TX pipeline patch (radar_gw/eth_timing.py) changes nothing on the wire: same bytes, same spacing, only latency.

LiteEth MAC core (32-bit sys datapath, as in the SoC) with a stub PHY; sys 40 MHz (50 time units), eth_tx/eth_rx 125 MHz
(16 units). Frames are pushed back to back; the PHY side records (cycle, byte, last) with ready always high."""
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "gw"), str(Path(__file__).resolve().parent)]

from litex.soc.interconnect import stream  # noqa: E402
from liteeth.common import eth_phy_description  # noqa: E402
from liteeth.mac.core import LiteEthMACCore  # noqa: E402
from migen import ClockDomain, Module  # noqa: E402
from migen.sim import run_simulation  # noqa: E402

from radar_gw.eth_timing import pipeline_tx  # noqa: E402
from simutil import fragment_for_sim  # noqa: E402


class _Phy:
    dw = 8

    def __init__(self):
        self.sink = stream.Endpoint(eth_phy_description(8))
        self.source = stream.Endpoint(eth_phy_description(8))


class _Top(Module):
    def __init__(self, patched):
        for cd in ("sys", "eth_tx", "eth_rx"):
            setattr(self.clock_domains, f"cd_{cd}", ClockDomain(cd))
        self.phy = _Phy()
        self.submodules.core = LiteEthMACCore(self.phy, 32, with_sys_datapath=True, tx_cdc_buffered=True,
                                              rx_cdc_buffered=True)
        if patched:
            pipeline_tx(self.core)


FRAMES = [list(range(1, 61)), [0xA5] * 64 + [7, 8, 9], list(range(200, 256)) * 2]


def _run(patched):
    top = _Top(patched)
    out = []

    def sys_gen():
        s = top.core.sink
        for f in FRAMES:
            words = [f[i:i + 4] for i in range(0, len(f), 4)]
            for k, w in enumerate(words):
                yield s.valid.eq(1)
                yield s.data.eq(sum(b << (8 * j) for j, b in enumerate(w)))
                yield s.last.eq(k == len(words) - 1)
                yield s.last_be.eq(1 << (len(w) - 1) if k == len(words) - 1 else 0)
                yield
                while not (yield s.ready):
                    yield
        yield s.valid.eq(0)
        for _ in range(60):
            yield

    def eth_gen():
        p = top.phy.sink
        yield p.ready.eq(1)
        for cyc in range(450):              # the three frames are out by cycle ~315
            yield
            if (yield p.valid):
                out.append((cyc, (yield p.data), (yield p.last)))

    frag = fragment_for_sim(top)
    run_simulation(frag, {"sys": sys_gen(), "eth_tx": eth_gen()}, clocks={"sys": 50, "eth_tx": 16, "eth_rx": 16})
    return out


def test_patch_structure():
    top = _Top(True)
    kinds = [type(m).__name__ for m in top.core.tx_datapath.pipeline]
    assert kinds[kinds.index("ClockDomainCrossing"):][:6] == ["ClockDomainCrossing", "Buffer", "StrideConverter",
                                                              "LiteEthMACTXLastBE", "Buffer", "LiteEthMACGap"]


def test_same_bytes_same_spacing():
    a, b = _run(False), _run(True)
    assert sum(last for _, _, last in a) == len(FRAMES)
    assert [(d, l) for _, d, l in a] == [(d, l) for _, d, l in b]          # identical bytes and frame ends
    shift = {cb - ca for (ca, _, _), (cb, _, _) in zip(a, b)}
    assert len(shift) == 1 and 0 < shift.pop() <= 4                        # constant extra latency, no new gaps
    # full line rate: bytes back to back except the 12-byte inter-frame gaps
    assert b[-1][0] - b[0][0] + 1 == len(b) + 12 * (len(FRAMES) - 1)


def test_rejects_unknown_pipeline():
    top = _Top(False)
    top.core.tx_datapath.pipeline.reverse()
    with pytest.raises(RuntimeError):
        pipeline_tx(top.core)
