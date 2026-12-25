"""The TX pipeline patch (radar_gw/eth_timing.py: TxFrontEnd, `--eth-tx fe`) changes nothing on the wire: same bytes, same first/last, same spacing, only latency. TxFrontEnd also against a reference model with random valid
and ready on both sides.

LiteEth MAC core (32-bit sys datapath, as in the SoC) with a stub PHY; sys 40 MHz (50 time units), eth_tx/eth_rx 125 MHz
(16 units). Frames are pushed back to back; the PHY side records (cycle, byte, last) with ready always high."""
import random
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "gw"), str(Path(__file__).resolve().parent)]

from litex.soc.interconnect import stream  # noqa: E402
from liteeth.common import eth_phy_description  # noqa: E402
from liteeth.mac.core import LiteEthMACCore  # noqa: E402
from migen import ClockDomain, Module  # noqa: E402
from migen.sim import run_simulation  # noqa: E402

from radar_gw.eth_timing import TxFrontEnd, frontend_tx  # noqa: E402
from simutil import fragment_for_sim  # noqa: E402


class _Phy:
    dw = 8

    def __init__(self):
        self.sink = stream.Endpoint(eth_phy_description(8))
        self.source = stream.Endpoint(eth_phy_description(8))


class _Top(Module):
    def __init__(self, mode):
        for cd in ("sys", "eth_tx", "eth_rx"):
            setattr(self.clock_domains, f"cd_{cd}", ClockDomain(cd))
        self.phy = _Phy()
        self.submodules.core = LiteEthMACCore(self.phy, 32, with_sys_datapath=True, tx_cdc_buffered=True,
                                              rx_cdc_buffered=True)
        if mode == "fe":
            frontend_tx(self.core)


# lengths 61..64 (+4 CRC: last word 1..4 bytes) as well as the earlier frames
FRAMES = [list(range(1, 61)), [0xA5] * 64 + [7, 8, 9], list(range(200, 256)) * 2] + \
         [[(13 * n + k) & 0xFF for k in range(n)] for n in (61, 62, 63, 64)]


def _run(mode, gaps=None):
    top = _Top(mode)
    out = []
    rng = random.Random(gaps)

    def sys_gen():
        s = top.core.sink
        for f in FRAMES:
            words = [f[i:i + 4] for i in range(0, len(f), 4)]
            for k, w in enumerate(words):
                while gaps is not None and rng.random() < 0.3:      # irregular sys-side supply
                    yield s.valid.eq(0)
                    yield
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
        for cyc in range(1400):             # the seven frames are out by cycle ~700 (more with sys gaps)
            yield
            if (yield p.valid):
                out.append((cyc, (yield p.data), (yield p.last), (yield p.first)))

    frag = fragment_for_sim(top)
    run_simulation(frag, {"sys": sys_gen(), "eth_tx": eth_gen()}, clocks={"sys": 50, "eth_tx": 16, "eth_rx": 16})
    return out


def test_patch_structure():
    kinds = [type(m).__name__ for m in _Top("fe").core.tx_datapath.pipeline]
    i = kinds.index("TxFrontEnd")
    assert "ClockDomainCrossing" not in kinds and "StrideConverter" not in kinds
    assert kinds[i:i + 3] == ["TxFrontEnd", "LiteEthMACTXLastBE", "LiteEthMACGap"]


_STOCK = {}


def _stock(gaps=None):
    if gaps not in _STOCK:
        _STOCK[gaps] = _run("stock", gaps)
    return _STOCK[gaps]


@pytest.mark.parametrize("mode", ["fe"])
def test_same_bytes_same_spacing(mode):
    a, b = _stock(), _run(mode)
    assert sum(r[2] for r in a) == len(FRAMES)
    assert [r[1:] for r in a] == [r[1:] for r in b]                       # identical bytes, frame ends and starts
    shift = {rb[0] - ra[0] for ra, rb in zip(a, b)}
    assert len(shift) == 1 and 0 < shift.pop() <= 6                        # constant extra latency, no new gaps
    # full line rate: bytes back to back except the 12-byte inter-frame gaps
    assert b[-1][0] - b[0][0] + 1 == len(b) + 12 * (len(FRAMES) - 1)


@pytest.mark.parametrize("mode", ["fe"])
def test_same_bytes_with_sys_gaps(mode):
    assert [r[1:] for r in _stock(gaps=3)] == [r[1:] for r in _run(mode, gaps=3)]


def test_rejects_unknown_pipeline():
    top = _Top("stock")
    top.core.tx_datapath.pipeline.reverse()
    with pytest.raises(RuntimeError):
        frontend_tx(top.core)


class _FE(Module):
    def __init__(self, depth):
        for cd in ("sys", "eth_tx"):
            setattr(self.clock_domains, f"cd_{cd}", ClockDomain(cd))
        self.submodules.fe = TxFrontEnd(depth=depth)


@pytest.mark.parametrize("seed", [1, 2])
def test_frontend_reference_model_random_valid_ready(seed):
    """Depth 8, so the FIFO fills, wraps and drains many times; every byte and flag as the StrideConverter would give it."""
    rng = random.Random(seed)
    words = [dict(data=rng.getrandbits(32), last_be=rng.getrandbits(4), error=rng.getrandbits(4),
                  first=rng.getrandbits(1), last=rng.getrandbits(1)) for _ in range(300)]
    exp = [(w["data"] >> (8 * i) & 0xFF, w["last_be"] >> i & 1, w["error"] >> i & 1,
            w["first"] & (i == 0), w["last"] & (i == 3)) for w in words for i in range(4)]
    top = _FE(8)
    fe, got = top.fe, []

    def sys_gen():
        for w in words:
            while rng.random() < 0.3:
                yield fe.sink.valid.eq(0)
                yield
            yield fe.sink.valid.eq(1)
            for k, v in w.items():
                yield getattr(fe.sink, k).eq(v)
            yield
            while not (yield fe.sink.ready):
                yield
        yield fe.sink.valid.eq(0)

    def eth_gen():
        r = random.Random(seed + 100)
        for _ in range(8000):
            rdy = int(r.random() < (0.2 if (len(got) // 200) % 2 else 0.95))   # alternate slow and fast drain phases
            yield fe.source.ready.eq(rdy)
            yield
            if rdy and (yield fe.source.valid):
                got.append(tuple([(yield fe.source.data), (yield fe.source.last_be), (yield fe.source.error),
                                  (yield fe.source.first), (yield fe.source.last)]))

    frag = fragment_for_sim(top)
    run_simulation(frag, {"sys": sys_gen(), "eth_tx": eth_gen()}, clocks={"sys": 50, "eth_tx": 16})
    assert got == exp
