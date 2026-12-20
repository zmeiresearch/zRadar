"""simulate_frame(): scene -> ADC codes -> decimated samples (one TDM frame of one face)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import adc as adc_mod
from . import analytic, decimate, fixedpoint, frontend
from .scene import resolve_targets


@dataclass
class SimFrame:
    adc_codes: np.ndarray                 # int32 (n_rx, n_chirps, n_adc), n_adc = n_dec R + L - 1
    decimated: np.ndarray                 # float64 (n_rx, n_chirps, n_dec), +-1.0 = ADC full scale
    decimated_codes: np.ndarray | None    # int32, set when the fixed FIR is enabled
    tx_of_chirp: np.ndarray               # int (n_chirps,)
    stats: dict
    t_fast: np.ndarray                    # (n_dec,) centre time of each output's FIR span, from the ramp start


def fir_taps(cfg):
    """(float taps, integer taps or None) of the configured decimator."""
    h = decimate.design_fir(cfg)
    if cfg.fixed.fir:
        h_q, _ = fixedpoint.quantize_fir(h, cfg.fixed.fir_coef_bits)
        return h, h_q
    return h, None


def simulate_frame(scene, cfg, rng=None, frame_index=0):
    """Run the front end, the ADC and the decimator.

    The FIR's (L-1)/2-sample delay gives every tone a phase 2 pi f_b (L-1)/(2 fs) that is the same on every
    channel and chirp, so it moves neither the beat frequency nor the angle and Doppler estimates.
    """
    if rng is None:
        rng = np.random.default_rng(scene.seed)
    w = cfg.waveform
    t_offset = frame_index * w.n_chirps * w.t_chirp_s
    resolved = resolve_targets(scene, cfg, rng)
    volts = frontend.synthesize_if(scene, cfg, rng, resolved=resolved, t_offset_s=t_offset)
    res = adc_mod.digitize(volts, cfg, rng)

    h, h_q = fir_taps(cfg)
    fir_sat, dec_codes = 0, None
    if cfg.fixed.fir:
        f = cfg.fixed
        out = fixedpoint.fir_decimate_fixed(
            res.codes, h_q, cfg.decimation.ratio, in_bits=cfg.adc.bits, coef_bits=f.fir_coef_bits,
            acc_bits=f.fir_acc_bits, out_bits=f.fir_out_bits, rounding=f.rounding)
        dec_codes = out.y.astype(np.int32)
        decimated = out.y / 2.0 ** (f.fir_out_bits - 1)
        fir_sat = out.saturations
    else:
        decimated = decimate.decimate_float(adc_mod.codes_to_fs(res.codes, cfg.adc.bits), h, cfg.decimation.ratio)

    L, R, fs = cfg.decimation.numtaps, cfg.decimation.ratio, cfg.adc.fs_hz
    t_fast = cfg.t_adc0_s + (L - 1 + R * np.arange(cfg.n_dec)) / fs - (L - 1) / (2 * fs)
    f_grid = np.fft.rfftfreq(cfg.n_adc, 1 / fs)
    noise_rms = math.sqrt(float(np.sum(analytic.noise_density_at_adc(f_grid, cfg))) * f_grid[1])
    peak = int(np.abs(res.codes).max())
    stats = {
        "clip_count": res.clip_count,
        "clip_fraction": res.clip_fraction,
        "peak_dbfs": 20 * math.log10(max(peak, 1) / 2 ** (cfg.adc.bits - 1)),
        "noise_rms_dbfs": 20 * math.log10(noise_rms / adc_mod.fs_rms_v(cfg)),
        "fir_saturations": fir_sat,
    }
    return SimFrame(adc_codes=res.codes, decimated=decimated, decimated_codes=dec_codes,
                    tx_of_chirp=np.arange(w.n_chirps) % cfg.array.n_tx, stats=stats, t_fast=t_fast)
