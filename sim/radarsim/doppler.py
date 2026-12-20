"""Doppler FFT per Tx with TDM-MIMO phase compensation."""
from __future__ import annotations

import numpy as np

from . import fixedpoint as fx
from .analytic import window_coeffs
from .config import expect_shape


def _check(stage, x, cfg):
    expect_shape(stage, x, ("n_rx", "n_chirps", "n_bins"), (cfg.array.n_rx, cfg.waveform.n_chirps, x.shape[-1]))


def _per_tx(cube, cfg, tx_of_chirp):
    """(n_tx, n_rx, n_dop, n_bins): each Tx's chirps (period n_tx T_c), in chirp order."""
    tx_of_chirp = np.asarray(tx_of_chirp)
    return np.stack([cube[:, tx_of_chirp == tx, :] for tx in range(cfg.array.n_tx)])


def doppler_fft(range_cube_clean, cfg, tx_of_chirp):
    """Window the chirps of each Tx, FFT over chirps, fftshift: complex (n_tx, n_rx, n_dop, n_rng).

    Each Tx sees the target every n_tx T_c, so v_unamb = lambda / (4 n_tx T_c) = +-32 m/s.
    """
    cube = np.asarray(range_cube_clean)
    _check("doppler_fft", cube, cfg)
    per_tx = _per_tx(cube, cfg, tx_of_chirp)
    w = window_coeffs(cfg.processing.doppler_window, cfg.n_dop)[None, None, :, None]
    return np.fft.fftshift(np.fft.fft(per_tx * w, axis=2), axes=2)


def tdm_compensate(rd, cfg):
    """Multiply Tx i by exp(-j 2 pi k i / (n_dop n_tx)) for the signed Doppler bin k.

    Tx i fires i T_c after Tx 0, so a mover has gained 2 pi f_d i T_c = 2 pi k i / (n_dop n_tx) extra phase on it
    by the time Tx i transmits; without removing it the Tx1/Tx0 phase would be read as an elevation. Valid only for
    |v| < v_unamb: beyond it the Doppler bin has wrapped and the compensation is off by 2 pi / n_tx.
    """
    n_dop, n_tx = cfg.n_dop, cfg.array.n_tx
    k = np.arange(n_dop) - n_dop // 2
    ph = np.exp(-2j * np.pi * k[None, :] * np.arange(n_tx)[:, None] / (n_dop * n_tx))   # (n_tx, n_dop)
    return rd * ph[:, None, :, None]


def doppler_fft_fixed(x, cfg, tx_of_chirp, scale=1.0):
    """Integer window + FFT over chirps (one call, one exponent for all Tx, channels and bins).

    ``x`` is an ``(re, im)`` pair of integer arrays with ``scale`` = the float value of one LSB, or a complex
    float cube, which is first normalised by its block maximum and quantised to ``fft_data_bits``.
    Returns (rd complex float in the float path's units, not TDM-compensated, FftFixedOut).
    """
    f = cfg.fixed
    if isinstance(x, tuple):
        re, im = (np.asarray(p, dtype=np.int64) for p in x)
    else:
        cube = np.asarray(x)
        peak = float(max(np.abs(cube.real).max(), np.abs(cube.imag).max()))
        lim = (1 << (f.fft_data_bits - 1)) - 1
        scale = peak / lim if peak > 0 else 1.0
        re = np.floor(cube.real / scale + 0.5).astype(np.int64)
        im = np.floor(cube.imag / scale + 0.5).astype(np.int64)
    _check("doppler_fft_fixed", re, cfg)
    win_q = fx.quantize_window(window_coeffs(cfg.processing.doppler_window, cfg.n_dop), f.window_bits, f.rounding)
    parts = []
    sat = 0
    for p in (re, im):
        per_tx = np.moveaxis(_per_tx(p, cfg, tx_of_chirp), 2, -1)          # (n_tx, n_rx, n_bins, n_dop)
        w = fx.window_fixed(per_tx, win_q, f.window_bits, f.fft_data_bits, f.rounding)
        sat += w.saturations
        parts.append(w.y)
    out = fx.fft_fixed(parts[0], parts[1], data_bits=f.fft_data_bits, twiddle_bits=f.fft_twiddle_bits,
                       scaling=f.fft_scaling, rounding=f.rounding)
    out = fx.FftFixedOut(re=np.moveaxis(out.re, -1, 2), im=np.moveaxis(out.im, -1, 2),
                         exponent=out.exponent, saturations=out.saturations + sat)
    rd = np.fft.fftshift(fx.to_float(out, scale), axes=2)
    return rd, out


def velocity_axis_mps(cfg):
    """Velocity of each (fft-shifted) Doppler bin: k lambda / (2 n_dop n_tx T_c), k signed."""
    k = np.arange(cfg.n_dop) - cfg.n_dop // 2
    return k * cfg.waveform.wavelength_m / (2 * cfg.n_dop * cfg.array.n_tx * cfg.waveform.t_chirp_s)
