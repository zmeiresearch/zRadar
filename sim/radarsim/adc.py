"""ADC model: optional white noise sized to the part's SNR, then round and clip to N-bit two's complement.

Only the ADC clips; VGA compression before it is not modelled (D11). With ``snr_dbfs=None`` the quantiser is ideal
and its own noise (LSB^2/12) is the only floor.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class AdcResult:
    codes: np.ndarray
    clip_count: int
    clip_fraction: float


def lsb_v(cfg):
    return 2 * cfg.adc.vfs_peak_v / 2 ** cfg.adc.bits


def fs_rms_v(cfg):
    """RMS of a full-scale sine (the reference of the dBFS figures, as in link_budget.py)."""
    return cfg.adc.vfs_peak_v / math.sqrt(2)


def total_noise_var_v2(cfg):
    """Total ADC noise power (quantisation included): max(LSB^2/12, FS_rms^2 10^(-SNR/10))."""
    quant = lsb_v(cfg) ** 2 / 12
    if cfg.adc.snr_dbfs is None:
        return quant
    return max(quant, fs_rms_v(cfg) ** 2 * 10 ** (-cfg.adc.snr_dbfs / 10))


def added_noise_sigma_v(cfg):
    """sigma of the noise added before rounding: sized so quantisation + added noise = the spec."""
    if cfg.adc.snr_dbfs is None:
        return 0.0
    return math.sqrt(max(0.0, fs_rms_v(cfg) ** 2 * 10 ** (-cfg.adc.snr_dbfs / 10) - lsb_v(cfg) ** 2 / 12))


def digitize(v, cfg, rng):
    """Volts at the ADC input -> two's complement codes (CARRIER_DESIGN_INPUT.md:276)."""
    v = np.asarray(v, dtype=float)
    sigma = added_noise_sigma_v(cfg)
    if sigma > 0:
        v = v + rng.normal(0.0, sigma, v.shape)
    lo, hi = -(2 ** (cfg.adc.bits - 1)), 2 ** (cfg.adc.bits - 1) - 1
    raw = np.round(v / lsb_v(cfg))
    clipped = (raw < lo) | (raw > hi)
    codes = np.clip(raw, lo, hi).astype(np.int32)
    n = int(clipped.sum())
    return AdcResult(codes=codes, clip_count=n, clip_fraction=n / max(raw.size, 1))


def codes_to_fs(codes, bits):
    """Codes -> full-scale units (+-1.0 = ADC full scale)."""
    return np.asarray(codes, dtype=float) / 2 ** (bits - 1)
