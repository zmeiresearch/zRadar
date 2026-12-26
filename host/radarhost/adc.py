"""ADC path on the host: LVDS alignment (bring-up step 6), raw capture readout (steps 7/9), decimated sample unpacking.

Gateware: gw/radar_gw/afe.py (Deser registers adc_deser_*), capture.py (memory region rawcap), streamer.py (source 2).
"""
import time

import numpy as np

FCLK_WORD = 0xFC0       # FCLK lane word when aligned, MSB-first view (high for the first 6 bit times)


def fclk_expected(cfg):
    """FCLK word of an aligned receiver at deserializer config `cfg`: the gateware applies lsb_first (bit 5) to the FCLK
    lane too, so LSB-first reads 0xFC0 bit-reversed = 0x03F (board 1, 2026-12-25: the AFE5801 sends LSB first)."""
    return 0x03F if cfg & (1 << 5) else FCLK_WORD
RAWCAP_BASE = 0x40000000
DEPTH = 4096


def _cfg(offset, swap, lsb_first, inv):
    return (offset & 0xF) | (int(swap) << 4) | (int(lsb_first) << 5) | (inv << 9)


def align(regs, afe, settle_s=0.002, lanes=range(8)):
    """Find offset / Q0-Q1 swap / bit order with the AFE ramp pattern: FCLK must read `fclk_expected` and the given lanes (0-based AFE
    channels; default all 8) count up without errors. Run it before powering down channels (`AFE5801.setup`): a lane whose
    LVDS output is off never passes. Returns the chosen settings and the error counts; raises if no setting works. The
    inversion mask (lanes routed with _P on the complement ball) is kept from the gateware default."""
    inv = regs.read("adc_deser_cfg") >> 9
    afe.pattern("ramp")
    regs.write("adc_deser_pattern", 1)
    for swap in (0, 1):
        for lsb_first in (0, 1):
            for off in range(12):
                cfg = _cfg(off, swap, lsb_first, inv)
                regs.write("adc_deser_cfg", cfg)
                time.sleep(settle_s)
                if regs.read("adc_deser_fclk") != fclk_expected(cfg):
                    continue
                regs.write("adc_deser_clear", 1)
                regs.write("adc_deser_clear", 0)
                time.sleep(settle_s)
                errs = [regs.read(f"adc_deser_errors{i}") for i in range(8)]
                if not any(errs[i] for i in lanes):
                    regs.write("adc_deser_pattern", 0)      # checker off first, else it counts the switch to real data
                    afe.pattern("none")
                    return {"offset": off, "swap": swap, "lsb_first": lsb_first, "errors": errs}
    raise RuntimeError("LVDS alignment failed: no offset/swap/bit order gives the aligned FCLK word and error-free ramps "
                       "(check DCLK, per-lane delays adc_phy_delay, and the lane inversion mask)")


def lanes_status(regs):
    """Receiver state: FCLK word (`fclk_expected(cfg)` when aligned), sample vectors received, per-lane last word and error count."""
    return {"fclk": regs.read("adc_deser_fclk"), "words": regs.read("adc_deser_words_count"),
            "cfg": regs.read("adc_deser_cfg"), "pattern": regs.read("adc_deser_pattern"),
            "word": [regs.read(f"adc_deser_word{i}") for i in range(8)],
            "errors": [regs.read(f"adc_deser_errors{i}") for i in range(8)]}


def bringup(regs, afe, channels=(0, 7), coarse_gain=13, check_reg=5, check_value=0x1A5C):
    """CARRIER_BRINGUP step 6 in one go (one process, so the driver's shadow registers stay valid): RESET pulse, SPI write
    and read-back of `check_reg` (5 = custom pattern value, harmless), receiver running (words counting), alignment with
    the ramp on all 8 lanes, then `setup()` (unused channels powered down) and the final lane state. Returns a report dict;
    raises at the first step that fails, with the step in the message."""
    rep = {}
    afe.reset()
    afe.write(check_reg, check_value)
    got = afe.read(check_reg)
    rep["spi_readback"] = (check_reg, check_value, got)
    if got != check_value:
        raise RuntimeError(f"step 6 SPI: wrote 0x{check_value:04X} to register {check_reg}, read back 0x{got:04X} "
                           "(SDOUT path through the translator, SEN/SCLK, AFE powered?)")
    afe.write(check_reg, 0)
    t0, w0 = time.monotonic(), regs.read("adc_deser_words_count")
    time.sleep(0.05)
    t1, w1 = time.monotonic(), regs.read("adc_deser_words_count")
    rep["words_per_s"] = ((w1 - w0) & 0xFFFFFFFF) / (t1 - t0)      # ~25e6 expected; coarse (read latency, UART ms)
    if w1 == w0:
        raise RuntimeError("step 6 receiver: no sample vectors (DCLK/FCLK missing: AFE clock from AD9508 OUT1, PDN, LVDS pins)")
    rep["align"] = align(regs, afe)
    afe.setup(coarse_gain=coarse_gain, channels=channels)
    rep["lanes"] = lanes_status(regs)
    return rep


def recover_clocks(board, afe, channels, coarse_gain=13, timeout=1.0):
    """Recovery after a ref loss (`board.ref_lost()`: an AD9508 reset, a +3V3_CLK dip, the XO stopping; CARRIER_BRINGUP
    step 5, measured on board 1 2026-12-26): the ADC clock stops with it, so the LVDS receiver loses its alignment and the
    chirp grid restarts at frame 0. Stops the chirp grid and the stream, waits for the clock, re-aligns with all lanes on,
    sets the AFE up again with `channels` (0-based) powered, clears the latched flag. The AFE keeps its registers. The
    caller restarts stream and chirps; frame numbers start again at 0 (FrameAssembler takes that as a new run). With
    the LO card fitted the LMX2491 reference stopped too: re-check its lock before trusting the data."""
    regs = board.regs
    regs.write("tim_ctrl", 0)
    regs.write("udp_ctrl", 0)
    t_ref = board.wait_ref(timeout)
    board.chirp_timing(run=False)                     # the grid stops at the end of its frame once the clock runs
    afe.setup(coarse_gain=coarse_gain, channels=tuple(range(8)))
    al = align(regs, afe)
    afe.setup(coarse_gain=coarse_gain, channels=channels)
    board.clear_ref_lost()
    return {"ref_back_s": t_ref, "align": al}


def reset_clocks(board, afe, channels, coarse_gain=13, us=10):
    """A deliberate AD9508 reset done safely: stream and chirps stopped, RESET pulse, then recover_clocks()."""
    board.chirp_timing(run=False)
    board.regs.write("udp_ctrl", 0)
    board.ad9508_reset(us)
    time.sleep(0.005)
    return recover_clocks(board, afe, channels, coarse_gain)


def capture(regs, timeout=1.0, ext_trigger=False, chunk=16):
    """Arm the raw capture, wait for it, read 8 x 4096 samples (int16). Over UARTbone this takes minutes; use Etherbone.
    `chunk` <= 16: LiteX add_etherbone builds the core with buffer_depth = 16; a longer read record stalls LiteEth's receive
    path (Etherbone, ARP and ping) until the bitstream is reloaded (board 1, 2026-12-25)."""
    regs.write("adc_cap_ctrl", 1 | (int(ext_trigger) << 1))
    t0 = time.monotonic()
    while not regs.read("adc_cap_status") & 2:
        if time.monotonic() - t0 > timeout:
            raise TimeoutError("raw capture did not complete (no samples from the receiver, or no trigger)")
    words = []
    for a in range(0, 4 * DEPTH, chunk):
        words += regs.t.read(RAWCAP_BASE + 4 * a, chunk)
    return unpack_pairs(np.asarray(words, dtype=np.uint32).reshape(4, DEPTH))


def unpack_pairs(w):
    """(pairs, n) uint32 words (low half = even channel) -> (2 * pairs, n) int16."""
    lo = (w & 0xFFFF).astype(np.uint16).view(np.int16)
    hi = (w >> 16).astype(np.uint16).view(np.int16)
    out = np.empty((2 * w.shape[0], w.shape[1]), dtype=np.int16)
    out[0::2], out[1::2] = lo, hi
    return out


def decimated_vectors(payload):
    """Source-2 payload (uint32, 4 words per sample vector) -> (n, 8) int16, channels 0..7. Each word holds the even channel
    in the low half, and the words are little-endian, so an int16 view is already in channel order: no copy (a read-only
    view when the payload is the received datagram; the frame assembler copies it into its frame)."""
    p = np.asarray(payload, dtype="<u4")
    return p[: len(p) // 4 * 4].view("<i2").reshape(-1, 8)
