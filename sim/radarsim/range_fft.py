"""Window + range FFT (float and fixed).

The window is not normalised: its coherent gain is kept (and accounted for in analytic.expected_snr_db), so the
float and fixed paths and the analytic SNR share one scale.
"""
from __future__ import annotations

import numpy as np

from . import fixedpoint as fx
from .analytic import window_coeffs
from .config import C, expect_shape


def _check(stage, x, cfg):
    expect_shape(stage, x, ("n_rx", "n_chirps", "n_dec"), (cfg.array.n_rx, cfg.waveform.n_chirps, cfg.n_dec))


def range_fft(dec, cfg):
    """(n_rx, n_chirps, n_dec) real -> complex (n_rx, n_chirps, N_fft/2): window, zero-pad, FFT, keep bins [0, N/2).

    The beat signal is real, so its spectrum is mirrored; only the positive half carries information.
    A target at range R sits at bin f_b N / fs_dec with f_b = 2 R S / c (+ the Doppler shift 2v/lambda: the
    range-Doppler coupling of an FMCW chirp, v f_c / S = 0.28 m at 30 m/s).
    """
    dec = np.asarray(dec, dtype=float)
    _check("range_fft", dec, cfg)
    n = cfg.processing.n_fft_range
    w = window_coeffs(cfg.processing.range_window, cfg.n_dec)
    return np.fft.rfft(dec * w, n=n, axis=-1)[..., : n // 2]


def range_fft_fixed(dec_codes, cfg):
    """Integer window + radix-2 FFT of ``fir_out_bits`` samples -> FftFixedOut with N_fft/2 bins (one exponent per call)."""
    f = cfg.fixed
    dec_codes = np.asarray(dec_codes, dtype=np.int64)
    _check("range_fft_fixed", dec_codes, cfg)
    n = cfg.processing.n_fft_range
    win_q = fx.quantize_window(window_coeffs(cfg.processing.range_window, cfg.n_dec), f.window_bits, f.rounding)
    win = fx.window_fixed(dec_codes, win_q, f.window_bits, f.fft_data_bits, f.rounding)
    pad = np.zeros(dec_codes.shape[:-1] + (n,), dtype=np.int64)
    pad[..., : cfg.n_dec] = win.y
    out = fx.fft_fixed(pad, np.zeros_like(pad), data_bits=f.fft_data_bits, twiddle_bits=f.fft_twiddle_bits,
                       scaling=f.fft_scaling, rounding=f.rounding)
    return fx.FftFixedOut(re=out.re[..., : n // 2], im=out.im[..., : n // 2], exponent=out.exponent,
                          saturations=out.saturations + win.saturations)


def range_axis_m(cfg):
    """Range of each kept bin: k fs_dec / N_fft * c / (2 S)."""
    n = cfg.processing.n_fft_range
    return np.arange(n // 2) * cfg.fs_dec_hz / n * C / (2 * cfg.waveform.slope_hz_per_s)
