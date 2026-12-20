import math

import numpy as np
import pytest

from radarsim import fixedpoint as fx
from radarsim.config import ConfigError
from radarsim.decimate import decimate_float, design_fir
from conftest import make_cfg


# ---- independent scalar reference (pure Python ints, written without reusing radarsim code) ----
def _rs(x, s, rounding):
    if s == 0:
        return x
    return (x + (1 << (s - 1))) >> s if rounding == "half_up" else x >> s


def _sat(x, bits):
    lo, hi = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
    return min(max(x, lo), hi)


def ref_fft(rows, data_bits, tw_bits, scaling, rounding):
    """rows: list of (re list, im list); returns (rows out, exponent). Iterative DIT, block-wide BFP."""
    n = len(rows[0][0])
    m = n.bit_length() - 1
    br = [int(format(i, f"0{m}b")[::-1], 2) for i in range(n)]
    xs = [([re[br[i]] for i in range(n)], [im[br[i]] for i in range(n)]) for re, im in rows]
    t_max = int(((1 << (data_bits - 1)) - 2) / (1 + math.sqrt(2)))
    exp = 0
    for stage in range(1, m + 1):
        half, size = 1 << (stage - 1), 1 << stage
        if scaling == "bfp":
            peak = max(max(abs(v) for v in re + im) for re, im in xs)
            shift = 0 if peak <= t_max else (1 if peak <= 2 * t_max else 2)
        else:
            shift = scaling[stage - 1]
        exp += shift
        new = []
        for re, im in xs:
            re, im = list(re), list(im)
            for base in range(0, n, size):
                for j in range(half):
                    ang = -2 * math.pi * j / size
                    lim = (1 << (tw_bits - 1)) - 1
                    wr = max(-lim, min(lim, math.floor(math.cos(ang) * (1 << (tw_bits - 1)) + 0.5)))
                    wi = max(-lim, min(lim, math.floor(math.sin(ang) * (1 << (tw_bits - 1)) + 0.5)))
                    p, q = base + j, base + j + half
                    tr = _rs(re[q] * wr - im[q] * wi, tw_bits - 1, rounding)
                    ti = _rs(re[q] * wi + im[q] * wr, tw_bits - 1, rounding)
                    ar, ai = re[p], im[p]
                    re[p], im[p] = _sat(_rs(ar + tr, shift, rounding), data_bits), _sat(_rs(ai + ti, shift, rounding), data_bits)
                    re[q], im[q] = _sat(_rs(ar - tr, shift, rounding), data_bits), _sat(_rs(ai - ti, shift, rounding), data_bits)
            new.append((re, im))
        xs = new
    return xs, exp


@pytest.mark.parametrize("n", [8, 16])
@pytest.mark.parametrize("rounding", ["half_up", "truncate"])
@pytest.mark.parametrize("scaling", [None, "bfp"])
def test_fft_fixed_matches_scalar_reference(n, rounding, scaling):
    rng = np.random.default_rng(n)
    m = n.bit_length() - 1
    d, tw = 14, 14
    sched = tuple(int(v) for v in rng.integers(0, 2, m)) if scaling is None else "bfp"
    # include out-of-range-prone values so the schedule case exercises saturation
    amp = 6000 if scaling is None else 8000
    re = rng.integers(-amp, amp, (3, n))
    im = rng.integers(-amp, amp, (3, n))
    out = fx.fft_fixed(re, im, data_bits=d, twiddle_bits=tw, scaling=sched, rounding=rounding)
    ref, exp = ref_fft([(list(map(int, re[k])), list(map(int, im[k]))) for k in range(3)], d, tw, sched, rounding)
    assert out.exponent == exp
    for k in range(3):
        assert out.re[k].tolist() == ref[k][0]
        assert out.im[k].tolist() == ref[k][1]


def test_fir_fixed_matches_integer_convolution():
    cfg = make_cfg(4)
    h_q, frac = fx.quantize_fir(design_fir(cfg), 18)
    rng = np.random.default_rng(3)
    x = rng.integers(-2048, 2048, (2, 300))
    out = fx.fir_decimate_fixed(x, h_q, 8, in_bits=12, coef_bits=18, acc_bits=40, out_bits=16)
    shift = frac + 12 - 16
    for row in range(2):
        full = np.convolve(x[row].astype(object), h_q.astype(object))
        ref = [_sat(_rs(int(full[127 + 8 * k]), shift, "half_up"), 16) for k in range(out.y.shape[-1])]
        assert out.y[row].tolist() == ref
    assert out.y.shape[-1] == (300 - 128) // 8 + 1


def test_fft_fixed_sqnr_vs_float():
    rng = np.random.default_rng(0)
    n, d = 512, 18
    lim = 2 ** (d - 1) - 1
    re, im = rng.integers(-lim, lim, (2, 4, n))
    out = fx.fft_fixed(re, im, data_bits=d, twiddle_bits=d, scaling="bfp")
    ref = np.fft.fft(re + 1j * im)
    err = fx.to_float(out) - ref
    sqnr = 10 * np.log10(np.sum(np.abs(ref) ** 2) / np.sum(np.abs(err) ** 2))
    # classic unconditional 1/2-per-stage bound: 6.02 (d-1) - 10 log10 N, less 6 dB for the rule's occasional 2-bit shift
    assert sqnr >= 6.02 * (d - 1) - 10 * np.log10(n) - 6
    assert out.saturations == 0


def test_bfp_never_saturates_worst_case():
    d = 18
    t = fx.bfp_threshold(d)
    assert t == 54290
    wr, wi = fx.twiddles(8, d)           # W_1 = e^(-j pi/4)
    lim = 2 ** (d - 1) - 1
    # the worst butterfly of the rule: a = M, b = M (1 + j), W = e^(-j pi/4), at every threshold peak
    for peak in (0, 1, t - 1, t, t + 1, 2 * t - 1, 2 * t, 2 * t + 1, lim - 1, lim):
        shift = fx.bfp_shift(peak, d)
        a = np.array([peak]), np.array([0])
        b = np.array([peak]), np.array([peak])
        (lo_r, lo_i), (hi_r, hi_i), sat = fx.butterfly_fixed(
            a[0], a[1], b[0], b[1], wr[1], wi[1], data_bits=d, twiddle_bits=d, shift=shift)
        assert sat == 0
    # a naive rule (no shift while the peak is <= FS/2) does saturate on the same butterfly
    big = lim // 2 + 1
    *_, sat = fx.butterfly_fixed(np.array([big]), np.array([0]), np.array([big]), np.array([big]), wr[1], wi[1],
                                 data_bits=d, twiddle_bits=d, shift=0)
    assert sat > 0
    # a full-scale complex tone and full-scale corners through the whole FFT
    n = 256
    k = np.arange(n)
    tone = np.exp(2j * np.pi * 5 * k / n)
    for scale in (lim, t, 2 * t):
        out = fx.fft_fixed(np.round(tone.real * scale), np.round(tone.imag * scale), data_bits=d, twiddle_bits=d)
        assert out.saturations == 0
    corners = np.random.default_rng(1).choice([-lim, lim], (64, n))
    out = fx.fft_fixed(corners, np.random.default_rng(2).choice([-lim, lim], (64, n)), data_bits=d, twiddle_bits=d)
    assert out.saturations == 0


def test_fir_fixed_sqnr_vs_float():
    cfg = make_cfg(4)
    h = design_fir(cfg)
    h_q, frac = fx.quantize_fir(h, 18)
    n = 3823
    x = np.round(0.9 * 2047 * np.cos(2 * np.pi * 0.5e6 * np.arange(n) / 25e6)).astype(np.int64)
    out = fx.fir_decimate_fixed(x, h_q, 8, in_bits=12, coef_bits=18, acc_bits=40, out_bits=16)
    ref = decimate_float(x / 2048.0, h, 8)
    err = out.y / 2.0 ** 15 - ref
    sqnr = 10 * np.log10(np.mean(ref ** 2) / np.mean(err ** 2))
    assert sqnr >= 85.0


def test_acc_bits_too_small_raises():
    h_q, _ = fx.quantize_fir(design_fir(make_cfg(4)), 18)
    need = fx.fir_acc_bits_required(h_q, 12, 18)
    assert need <= 40
    with pytest.raises(ConfigError, match=r"fixed.fir_acc_bits \(%d\) < required \(%d\)" % (need - 1, need)):
        fx.fir_decimate_fixed(np.zeros(200, dtype=np.int64), h_q, 8, in_bits=12, coef_bits=18,
                              acc_bits=need - 1, out_bits=16)
    # the rule really bounds the worst case: sign-matched full-scale input fills but does not overflow `need` bits
    x = np.where(h_q[::-1] >= 0, 2047, -2048).astype(np.int64)
    acc = int(np.dot(x, h_q[::-1]))
    assert abs(acc) < 2 ** (need - 1)


def test_saturation_counted_not_wrapped():
    q, n = fx.quantize(np.array([2.0, -2.0, 0.5]), 3, 4)
    assert q.tolist() == [7, -8, 4] and n == 2
    y, n = fx.saturate(np.array([200, -200, 5]), 8)
    assert y.tolist() == [127, -128, 5] and n == 2
    out = fx.window_fixed(np.array([2 ** 15 - 1, -2 ** 15]), np.array([2 ** 17 - 1] * 2), 18, 16)
    assert out.saturations == 0
    # a tiny schedule overflows: counted and clipped, never wrapped
    big = np.full((1, 4), 2 ** 11 - 1)
    res = fx.fft_fixed(big, np.zeros_like(big), data_bits=12, twiddle_bits=12, scaling=(0, 0))
    assert res.saturations > 0
    assert res.re.max() <= 2 ** 11 - 1 and res.re.min() >= -(2 ** 11)


def test_bfp_exponent_consistent():
    rng = np.random.default_rng(4)
    n, d = 64, 16
    for amp in (100, 20000, 2 ** 15 - 1):
        re, im = rng.integers(-amp, amp + 1, (2, 3, n))
        out = fx.fft_fixed(re, im, data_bits=d, twiddle_bits=d)
        ref = np.fft.fft(re + 1j * im)
        got = (out.re + 1j * out.im) * 2.0 ** out.exponent
        assert np.max(np.abs(got - ref)) <= 2.0 ** out.exponent * 3 * math.sqrt(n)
    # a small block needs no shift at all
    small = fx.fft_fixed(np.ones((1, 8), dtype=np.int64), np.zeros((1, 8), dtype=np.int64), data_bits=16, twiddle_bits=16)
    assert small.exponent == 0 and small.re[0, 0] == 8


def test_rounding_modes():
    acc = np.array([5, -5, 6, -6, 7, -7])
    assert fx.round_shift(acc, 1, "half_up").tolist() == [3, -2, 3, -3, 4, -3]
    assert fx.round_shift(acc, 1, "truncate").tolist() == [2, -3, 3, -3, 3, -4]
    assert fx.round_shift(acc, 0).tolist() == acc.tolist()
    q, _ = fx.quantize(np.array([0.5, -0.5, 0.25]), 0, 8, "half_up")
    assert q.tolist() == [1, 0, 0]
    q, _ = fx.quantize(np.array([0.9, -0.1]), 0, 8, "truncate")
    assert q.tolist() == [0, -1]


def test_int64_overflowing_products_raise_instead_of_wrapping():
    big = np.full((1, 8), 2 ** 38)
    with pytest.raises(ConfigError, match="fft_fixed"):
        fx.fft_fixed(big, big, data_bits=40, twiddle_bits=32)
    with pytest.raises(ConfigError, match="window_fixed"):
        fx.window_fixed(np.array([2 ** 39]), np.array([2 ** 39]), 40, 40)
