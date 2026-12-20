"""Integer (bit-exact) versions of the FIR decimator, window and radix-2 FFT, with configurable word widths.

Rules shared by every function here (the golden-reference contract, README "Golden-reference use"):

* two's complement, all arithmetic exact in int64: each word is at most 62 bits and every product is checked to fit
  (FFT data + twiddle bits <= 62, window input + window bits <= 62, FIR accumulator need <= 62), a wider request
  raises ``ConfigError`` rather than wrap;
* rounding: ``half_up`` = (x + 2^(s-1)) >> s, ``truncate`` = x >> s (arithmetic shift = floor);
* overflow saturates to the signed range and is counted, it never wraps silently.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .config import ConfigError


_MAX_BITS = 62  # int64 headroom: products and sums of words are exact while their total width stays within this


@dataclass(frozen=True)
class FixedOut:
    y: np.ndarray
    saturations: int


@dataclass(frozen=True)
class FftFixedOut:
    re: np.ndarray
    im: np.ndarray
    exponent: int
    saturations: int


def _bounds(bits):
    return -(1 << (bits - 1)), (1 << (bits - 1)) - 1


def saturate(x, bits):
    lo, hi = _bounds(bits)
    x = np.asarray(x, dtype=np.int64)
    n = int(((x < lo) | (x > hi)).sum())
    return np.clip(x, lo, hi), n


def round_shift(acc, s, rounding="half_up"):
    acc = np.asarray(acc, dtype=np.int64)
    if s <= 0:
        return acc
    if rounding == "half_up":
        return (acc + (1 << (s - 1))) >> s
    if rounding == "truncate":
        return acc >> s
    raise ValueError(f"rounding {rounding!r} must be 'half_up' or 'truncate'")


def quantize(x, frac_bits, total_bits, rounding="half_up", overflow="saturate"):
    """Float -> signed fixed point with ``frac_bits`` fraction bits, saturated to ``total_bits``."""
    if overflow != "saturate":
        raise ValueError("quantize: only overflow='saturate' is supported")
    scaled = np.asarray(x, dtype=float) * 2.0 ** frac_bits
    q = np.floor(scaled + 0.5) if rounding == "half_up" else np.floor(scaled)
    return saturate(q.astype(np.int64), total_bits)


def quantize_fir(h, coef_bits):
    """FIR coefficients in Q1.(coef_bits-1): returns (h_q, frac_bits)."""
    frac = coef_bits - 1
    q, _ = quantize(h, frac, coef_bits)
    return q, frac


def quantize_window(w, window_bits, rounding="half_up"):
    """Window in Q1.(window_bits-1); 1.0 does not fit and is clamped to 2^(b-1) - 1."""
    q, _ = quantize(w, window_bits - 1, window_bits, rounding)
    return q


def fir_acc_bits_required(h_q, in_bits, coef_bits):
    """Accumulator width that cannot overflow for any input: bits + coef_bits + ceil(log2(sum|h_q| / 2^(coef_bits-1)))."""
    growth = np.abs(np.asarray(h_q, dtype=np.int64)).sum() / 2.0 ** (coef_bits - 1)
    return int(in_bits + coef_bits + math.ceil(math.log2(growth)))


def fir_decimate_fixed(x_codes, h_q, ratio, *, in_bits, coef_bits, acc_bits, out_bits, rounding="half_up"):
    """Integer FIR + decimation; output k = sum_i h_q[i] x[(L-1) + ratio k - i], exact int64 accumulation.

    The output shift is coef_frac + in_bits - out_bits, so ADC full scale maps to output full scale.
    """
    need = fir_acc_bits_required(h_q, in_bits, coef_bits)
    if need > _MAX_BITS:
        raise ConfigError(f"fixed FIR needs a {need}-bit accumulator (adc bits {in_bits} + fir_coef_bits {coef_bits} + gain), "
                          f"int64 holds {_MAX_BITS}")
    if acc_bits < need:
        raise ConfigError(f"fixed.fir_acc_bits ({acc_bits}) < required ({need})")
    shift = coef_bits - 1 + in_bits - out_bits
    if shift < 0:
        raise ConfigError(f"fixed.fir_out_bits ({out_bits}) must be <= coef_bits - 1 + in_bits ({coef_bits - 1 + in_bits})")
    x = np.asarray(x_codes, dtype=np.int64)
    h = np.asarray(h_q, dtype=np.int64)
    L = len(h)
    n_out = (x.shape[-1] - L) // ratio + 1
    acc = np.zeros(x.shape[:-1] + (n_out,), dtype=np.int64)
    for i in range(L):
        start = L - 1 - i
        acc += int(h[i]) * x[..., start:start + ratio * n_out:ratio]
    y, n_sat = saturate(round_shift(acc, shift, rounding), out_bits)
    return FixedOut(y=y, saturations=n_sat)


def window_fixed(x, win_q, window_bits, out_bits, rounding="half_up"):
    """x (ints) times a Q1.(window_bits-1) window along the last axis, same scale as x, saturated to out_bits."""
    x = np.asarray(x, dtype=np.int64)
    peak = int(np.abs(x).max()) if x.size else 0
    if peak.bit_length() + window_bits > _MAX_BITS:
        raise ConfigError(f"window_fixed: {peak.bit_length()}-bit input x {window_bits}-bit window overflows int64 "
                          f"(limit {_MAX_BITS} bits in total)")
    prod = x * np.asarray(win_q, dtype=np.int64)
    y, n_sat = saturate(round_shift(prod, window_bits - 1, rounding), out_bits)
    return FixedOut(y=y, saturations=n_sat)


def bfp_threshold(data_bits):
    """T = largest integer with T (1 + sqrt 2) <= 2^(d-1) - 2.

    A radix-2 butterfly grows one component by at most 1 + sqrt 2 (a = M, b = M (1 + j), W = e^(-j pi/4)), so a
    stage input with max <= T needs no shift, <= 2T one bit, anything else two bits, and none of these saturates.
    A rule that shifts only once the peak exceeds full scale / 2 would saturate.
    """
    return int(math.floor(((1 << (data_bits - 1)) - 2) / (1 + math.sqrt(2))))


def bfp_shift(peak, data_bits):
    """Shift chosen by the block-floating-point rule for a stage whose input maximum is ``peak``."""
    t = bfp_threshold(data_bits)
    return 0 if peak <= t else (1 if peak <= 2 * t else 2)


def _bit_reverse(n):
    m = n.bit_length() - 1
    return np.array([int(format(i, f"0{m}b")[::-1], 2) if m else 0 for i in range(n)])


def twiddles(size, twiddle_bits):
    """W_q[j] = round(e^(-j 2 pi j / size) 2^(tw-1)) for j < size/2, clamped to +-(2^(tw-1) - 1)."""
    half = size // 2
    ang = -2 * math.pi * np.arange(half) / size
    scale = 2.0 ** (twiddle_bits - 1)
    lim = (1 << (twiddle_bits - 1)) - 1
    wr = np.clip(np.floor(np.cos(ang) * scale + 0.5), -lim, lim).astype(np.int64)
    wi = np.clip(np.floor(np.sin(ang) * scale + 0.5), -lim, lim).astype(np.int64)
    return wr, wi


def butterfly_fixed(a_r, a_i, b_r, b_i, wr, wi, *, data_bits, twiddle_bits, shift, rounding="half_up"):
    """One radix-2 butterfly: t = b W_q (exact, round-shifted once by tw-1), then (a + t, a - t) >> shift, saturated.

    Returns ((lo_r, lo_i), (hi_r, hi_i), n_saturated).
    """
    t_r = round_shift(b_r * wr - b_i * wi, twiddle_bits - 1, rounding)
    t_i = round_shift(b_r * wi + b_i * wr, twiddle_bits - 1, rounding)
    n_sat = 0
    outs = []
    for part_a, part_t in ((a_r, t_r), (a_i, t_i)):
        lo, c0 = saturate(round_shift(part_a + part_t, shift, rounding), data_bits)
        hi, c1 = saturate(round_shift(part_a - part_t, shift, rounding), data_bits)
        n_sat += c0 + c1
        outs.append((lo, hi))
    return (outs[0][0], outs[1][0]), (outs[0][1], outs[1][1]), n_sat


def fft_fixed(re, im, *, data_bits, twiddle_bits, scaling="bfp", rounding="half_up"):
    """Radix-2 DIT FFT over the last axis (N a power of two), natural-order output, vectorised over leading axes.

    ``scaling``: a tuple of per-stage shifts (applied unconditionally, overflow saturates and is counted) or
    ``"bfp"`` (block floating point: one shift per stage chosen from the maximum over the *whole call*, so one
    call = one block with one exponent; see ``bfp_threshold``). Result ~ float_fft * 2^(-exponent).
    """
    if data_bits + twiddle_bits > _MAX_BITS:
        raise ConfigError(f"fft_fixed: data_bits ({data_bits}) + twiddle_bits ({twiddle_bits}) must be <= {_MAX_BITS}, "
                          "the butterfly product would overflow int64")
    re = np.asarray(re, dtype=np.int64)
    im = np.asarray(im, dtype=np.int64)
    if re.shape != im.shape:
        raise ValueError(f"fft_fixed: re/im shapes differ: {re.shape} vs {im.shape}")
    n = re.shape[-1]
    if n < 1 or n & (n - 1):
        raise ValueError(f"fft_fixed: length {n} must be a power of two")
    m = n.bit_length() - 1
    if not isinstance(scaling, str) and len(scaling) != m:
        raise ValueError(f"fft_fixed: scaling needs {m} per-stage shifts for N = {n}, got {len(scaling)}")
    perm = _bit_reverse(n)
    re, s_re = saturate(re[..., perm], data_bits)
    im, s_im = saturate(im[..., perm], data_bits)
    n_sat = s_re + s_im
    exponent = 0
    for stage in range(1, m + 1):
        half = 1 << (stage - 1)
        size = half * 2
        if isinstance(scaling, str):
            peak = int(max(np.abs(re).max(), np.abs(im).max())) if re.size else 0
            shift = bfp_shift(peak, data_bits)
        else:
            shift = int(scaling[stage - 1])
        exponent += shift
        wr, wi = twiddles(size, twiddle_bits)
        shape = re.shape[:-1] + (n // size, 2, half)
        r, i = re.reshape(shape), im.reshape(shape)
        (lo_r, lo_i), (hi_r, hi_i), c = butterfly_fixed(
            r[..., 0, :], i[..., 0, :], r[..., 1, :], i[..., 1, :], wr, wi,
            data_bits=data_bits, twiddle_bits=twiddle_bits, shift=shift, rounding=rounding)
        n_sat += c
        re = np.stack([lo_r, hi_r], axis=-2).reshape(re.shape)
        im = np.stack([lo_i, hi_i], axis=-2).reshape(im.shape)
    return FftFixedOut(re=re, im=im, exponent=exponent, saturations=n_sat)


def to_float(out, scale=1.0):
    """Fixed result -> float: (re + j im) 2^exponent scale for an FFT result, y * scale for a FixedOut."""
    if isinstance(out, FftFixedOut):
        return (out.re + 1j * out.im) * (2.0 ** out.exponent * scale)
    return out.y * scale
