"""Analog chain: transfer function, gain, channel errors and noise synthesis.

Design decision D3: the filters act on *tones analytically* (each beat tone is multiplied by H(f_beat), exact in
steady state) and on *noise by frequency-domain shaping* of an independent white record per chirp
(rfft x sqrt(PSD) -> irfft). Start-of-record transients (the coupling network after flyback, AFE_SELECTION.md:46)
are not modelled, and the shaping is circular per record, which is poor below ~7 kHz where the high-passes
already remove everything.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.signal import butter

from . import analytic, beat
from .scene import resolve_targets

_POLES_CACHE = {}


def _aaf_poles(order, f_c):
    key = (order, f_c)
    if key not in _POLES_CACHE:
        z, p, k = butter(order, 2 * math.pi * f_c, analog=True, output="zpk")
        _POLES_CACHE[key] = (p, k)
    return _POLES_CACHE[key]


def aaf_only(f_hz, cfg):
    """Analog Butterworth AAF of the AFE (scipy ``butter(..., analog=True)`` poles, evaluated at s = j 2 pi f)."""
    r = cfg.receiver
    p, k = _aaf_poles(r.aaf_order, r.aaf_hz)
    s = 2j * math.pi * np.asarray(f_hz, dtype=float)
    return k / np.prod(s[..., None] - p, axis=-1)


def _hpf(f, fc):
    jf = 1j * np.asarray(f, dtype=float) / fc
    return jf / (1 + jf)


def transfer_function(f_hz, cfg, ch=None):
    """Two 1st-order high-passes (corners x (1 + ch_hpf_tol[ch])), the RC low-pass and the AAF."""
    r = cfg.receiver
    tol = 1.0 + (r.ch_hpf_tol[ch] if (ch is not None and r.ch_hpf_tol is not None) else 0.0)
    f = np.asarray(f_hz, dtype=float)
    h = _hpf(f, r.hpf_rf_hz * tol) * _hpf(f, r.hpf_carrier_hz * tol)
    h = h / (1 + 1j * f / r.lpf_rc_hz)
    return h * aaf_only(f, cfg)


def _ch_value(values, idx):
    return 0.0 if (values is None or idx is None) else values[idx]


def voltage_gain(cfg, ch):
    """G_pre * AFE gain * channel gain error (volts per volt)."""
    r = cfg.receiver
    return r.preamp_gain_v * 10 ** (r.afe_gain / 20) * 10 ** (_ch_value(r.ch_gain_db, ch) / 20)


def frontend_noise_psd(f_hz, cfg, ch=None):
    """Thermal + preamp noise at the ADC input (V^2/Hz): |G_afe H_all|^2 times the noise at the RMI connector."""
    r = cfg.receiver
    g = 10 ** (r.afe_gain / 20) * 10 ** (_ch_value(r.ch_gain_db, ch) / 20)
    return abs(g * transfer_function(f_hz, cfg, ch)) ** 2 * analytic.e_conn2(cfg)


def afe_noise_psd(f_hz, cfg):
    """AFE input noise (V^2/Hz) shaped by the AFE gain and AAF only (it sits after the carrier high-pass)."""
    r = cfg.receiver
    return abs(10 ** (r.afe_gain / 20) * aaf_only(f_hz, cfg)) ** 2 * r.afe_en_v ** 2


def _per_chirp(values, tx_of_chirp, default):
    if values is None:
        return np.full(len(tx_of_chirp), default)
    return np.asarray(values, dtype=float)[tx_of_chirp]


def synthesize_if(scene, cfg, rng, resolved=None, t_offset_s=0.0):
    """Volts at the ADC input, shape (n_rx, n_chirps, n_adc): tones plus (optionally) noise."""
    w, r = cfg.waveform, cfg.receiver
    n_rx, n_chirps, n_adc = cfg.array.n_rx, w.n_chirps, cfg.n_adc
    fs = cfg.adc.fs_hz
    if resolved is None:
        resolved = resolve_targets(scene, cfg, rng)
    leak = scene.leakage if (scene.leakage is not None and scene.leakage.enabled) else None
    tx_of_chirp = np.arange(n_chirps) % cfg.array.n_tx
    tx_gain = 10 ** (_per_chirp(r.tx_gain_db, tx_of_chirp, 0.0) / 20)
    tx_phase = np.radians(_per_chirp(r.tx_phase_deg, tx_of_chirp, 0.0))
    t_fast = cfg.t_adc0_s + np.arange(n_adc) / fs

    out = np.zeros((n_rx, n_chirps, n_adc))
    for block in beat.beat_tones(resolved, leak, cfg, t_fast, t_offset_s):
        h = transfer_function(block.f_beat, cfg, block.rx)
        amp = math.sqrt(2) * block.v_rms * voltage_gain(cfg, block.rx) * np.abs(h) * tx_gain
        if block.weight is not None:
            amp = amp * block.weight
        ph = np.angle(h) + math.radians(_ch_value(r.ch_phase_deg, block.rx)) + tx_phase
        out[block.rx] += amp[:, None] * np.cos(block.phase + ph[:, None])

    if scene.noise:
        f = np.fft.rfftfreq(n_adc, 1 / fs)
        for rx in range(n_rx):
            psd = frontend_noise_psd(f, cfg, rx) + afe_noise_psd(f, cfg)
            white = rng.standard_normal((n_chirps, n_adc))
            out[rx] += np.fft.irfft(np.fft.rfft(white, axis=-1) * np.sqrt(psd * fs / 2), n=n_adc, axis=-1)
    return out
