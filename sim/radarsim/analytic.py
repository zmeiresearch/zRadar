"""Closed-form expectations: the single source the tests and examples compare the simulation against."""
from __future__ import annotations

import contextlib
import io
import math
import runpy
from pathlib import Path

import numpy as np
from scipy.signal import get_window

from . import adc as adc_mod
from .config import C
from .scene import Target, element_gain_lin, face_direction

K_B, T0 = 1.380649e-23, 290.0
REPO_ROOT = Path(__file__).resolve().parents[2]


def window_coeffs(name, n):
    """Periodic window used for the FFT stages ('hann', 'hamming', 'rect')."""
    return get_window({"rect": "boxcar"}.get(name, name), n)


def window_loss_lin(w):
    """Coherent processing loss L_w = (sum w)^2 / (N sum w^2) of a window (Hann: 0.667 = -1.76 dB)."""
    w = np.asarray(w, dtype=float)
    return float(w.sum() ** 2 / (len(w) * (w ** 2).sum()))


def beat_frequency_hz(range_m, v, cfg):
    """f_b = 2 R S / c + 2 v / lambda (positive v = receding raises the beat)."""
    return 2 * range_m * cfg.waveform.slope_hz_per_s / C + 2 * v / cfg.waveform.wavelength_m


def t_win_eff_s(cfg):
    return cfg.n_dec / cfg.fs_dec_hz


def range_resolution_m(cfg):
    """Rayleigh resolution c / (2 S T_win_eff)."""
    return C / (2 * cfg.waveform.slope_hz_per_s * t_win_eff_s(cfg))


def range_bin_m(cfg):
    return cfg.fs_dec_hz / cfg.processing.n_fft_range * C / (2 * cfg.waveform.slope_hz_per_s)


def velocity_resolution_mps(cfg):
    return cfg.waveform.wavelength_m / (2 * cfg.waveform.n_chirps * cfg.waveform.t_chirp_s)


def v_unambiguous_mps(cfg):
    return cfg.waveform.wavelength_m / (4 * cfg.array.n_tx * cfg.waveform.t_chirp_s)


def beamwidth_deg(cfg, az_rel_deg=0.0):
    """Uniform-illumination -3 dB width 0.886 lambda / (N d cos(az)), in degrees."""
    n, d = cfg.array.n_rx, cfg.rx_spacing
    return math.degrees(0.886 * cfg.waveform.wavelength_m / (n * d * math.cos(math.radians(az_rel_deg))))


def received_power_dbm(target, cfg, rcs_m2=None):
    """Per-channel received power: link_budget.Pr_dbm plus the Rx element pattern (-inf behind the face)."""
    d = face_direction(target, cfg)
    if d is None:
        return -math.inf
    sigma = target.rcs_m2 if rcs_m2 is None else rcs_m2
    if sigma <= 0:
        return -math.inf
    lam = cfg.waveform.wavelength_m
    ae = 10 ** (cfg.array.rx_gain_dbi / 10) * lam ** 2 / (4 * math.pi)
    pr = cfg.array.eirp_dbm + 10 * math.log10(sigma * ae / ((4 * math.pi) ** 2 * target.range_m ** 4))
    return pr + 10 * math.log10(element_gain_lin(d[0], cfg))


def transfer(f_hz, cfg, ch=None):
    from . import frontend
    return frontend.transfer_function(f_hz, cfg, ch)


def _e_if2(cfg):
    """Noise density at the mixer IF port: k T0 (NF_ssb + image penalty) G_if, into 50 ohm (V^2/Hz)."""
    r = cfg.receiver
    f_eff = 10 ** ((r.nf_ssb_db + r.image_noise_db) / 10)
    return K_B * T0 * f_eff * 10 ** (r.g_if_db / 10) * 50.0


def e_conn2(cfg):
    """Front-end noise density at the RMI connector (V^2/Hz): preamp gain squared times IF + preamp noise."""
    r = cfg.receiver
    return r.preamp_gain_v ** 2 * (_e_if2(cfg) + r.preamp_en_v ** 2)


def adc_noise_density(cfg):
    return adc_mod.total_noise_var_v2(cfg) / (cfg.adc.fs_hz / 2)


def noise_density_at_adc(f_hz, cfg, ch=None):
    """One-sided noise PSD (V^2/Hz) at the ADC input: front-end + AFE + ADC."""
    from . import frontend
    return frontend.frontend_noise_psd(f_hz, cfg, ch) + frontend.afe_noise_psd(f_hz, cfg) + adc_noise_density(cfg)


def expected_snr_db(target, cfg, rcs_m2=None):
    """Coherent SNR after range FFT, Doppler FFT and DBF over all virtual channels (the link_budget.py formula,
    extended with the actual filters, preamp, AFE and ADC noise and the actual windows)."""
    from . import frontend
    pr = received_power_dbm(target, cfg, rcs_m2)
    if not math.isfinite(pr):
        return -math.inf
    v_rms2 = 10 ** ((pr + cfg.receiver.g_if_db) / 10) / 1000 * 50
    f_b = beat_frequency_hz(target.range_m, target.velocity_mps, cfg)
    g = frontend.voltage_gain(cfg, None)
    h = abs(frontend.transfer_function(f_b, cfg, None))
    p_sig = v_rms2 * (g * h) ** 2
    n0 = float(noise_density_at_adc(f_b, cfg))
    l_rng = window_loss_lin(window_coeffs(cfg.processing.range_window, cfg.n_dec))
    l_dop = window_loss_lin(window_coeffs(cfg.processing.doppler_window, cfg.n_dop))
    return (10 * math.log10(p_sig * t_win_eff_s(cfg) / n0)
            + 10 * math.log10(cfg.waveform.n_chirps * cfg.array.n_rx)
            + 10 * math.log10(l_rng * l_dop))


def gain_for_thermal_margin_db(cfg, margin_db=12.0, f_ref_hz=500e3):
    """AFE gain that puts the front-end thermal noise ``margin_db`` above the ADC floor in band (AFE_SELECTION.md:82)."""
    from . import frontend
    from .config import AFE_GAIN_RANGE_DB
    h = abs(frontend.transfer_function(f_ref_hz, cfg, None))
    target = 10 ** (margin_db / 10) * adc_noise_density(cfg)
    g_db = 10 * math.log10(target / (e_conn2(cfg) * h ** 2))
    lo, hi = AFE_GAIN_RANGE_DB
    return float(min(hi, max(lo, g_db)))


def on_grid_target(cfg, range_bin, dop_bin, beam_k, el_deg=0.0, rcs_m2=0.01, phase_rad=0.0, **kw):
    """A target on the centre of a range bin, a (signed) Doppler bin and an FFT beam, for exact SNR/angle checks.

    ``dop_bin`` is the signed Doppler index k in [-n_dop/2, n_dop/2); ``beam_k`` the signed beam index of the
    zero-padded DFT beamformer. The range includes the range-Doppler coupling.
    """
    w = cfg.waveform
    v = dop_bin * w.wavelength_m / (2 * cfg.n_dop * cfg.array.n_tx * w.t_chirp_s)
    f_bin = range_bin * cfg.fs_dec_hz / cfg.processing.n_fft_range
    r = (f_bin - 2 * v / w.wavelength_m) * C / (2 * w.slope_hz_per_s)
    u = beam_k * w.wavelength_m / (cfg.processing.n_beams * cfg.rx_spacing)
    az_rel = math.degrees(math.asin(u / math.cos(math.radians(el_deg))))
    return Target(range_m=r, az_deg=az_rel + cfg.array.face_boresight_deg, el_deg=el_deg, velocity_mps=v,
                  rcs_m2=rcs_m2, phase_rad=phase_rad, **kw)


def load_link_budget(path=None):
    """Run link_budget.py read-only (it prints at module level) and return its globals."""
    path = Path(path) if path else REPO_ROOT / "link_budget.py"
    with contextlib.redirect_stdout(io.StringIO()):
        return runpy.run_path(str(path))


# ---- detection probability (theory reference for example 06) ----
def pd_swerling1_coherent(snr_lin, pfa):
    """Ideal coherent detector, known noise, Swerling-1: Pd = Pfa^(1 / (1 + SNR)) (link_budget.py's 12.8 dB at Pd 0.5)."""
    return pfa ** (1.0 / (1.0 + np.asarray(snr_lin, dtype=float)))


def _pd_sw1_nci_fixed(s, t, dof):
    """Swerling-I closed form (one draw for all channels), threshold t on the sum in units of the per-channel noise."""
    from scipy.special import gammainc
    if dof == 1:
        return np.exp(-t / (1.0 + s))
    a = 1.0 + 1.0 / s
    return 1.0 - gammainc(dof - 1, t) + a ** (dof - 1) * gammainc(dof - 1, t / a) * np.exp(-t / (1.0 + s))


def pd_swerling1_nci(snr_lin, pfa, dof, n_train=None, n_z=200):
    """Square-law sum of ``dof`` channels that see the same Swerling-1 draw (one RCS per frame, every channel).

    ``snr_lin`` is the coherent SNR (the sum of the per-channel SNRs, what DBF over all channels would give).
    ``n_train=None``: threshold from the exact noise level; otherwise CA-CFAR on the sum of ``n_train`` independent
    training cells (the factor of ``cfar.ca_cfar_scale``), averaged over the training sum's Gamma distribution.
    """
    from scipy.stats import gamma
    from .cfar import ca_cfar_scale

    if n_train is None:
        t = np.array([gamma.isf(pfa, dof)])
    else:
        q = (np.arange(n_z) + 0.5) / n_z
        t = ca_cfar_scale(pfa, n_train, dof) * gamma.ppf(q, n_train * dof)
    s = np.atleast_1d(np.asarray(snr_lin, dtype=float))
    out = _pd_sw1_nci_fixed(s[:, None], t[None, :], dof).mean(axis=-1)
    return out if np.ndim(snr_lin) else float(out[0])


def snr_db_for_pd(pd_fn, pd=0.5, lo_db=-10.0, hi_db=50.0):
    """Coherent SNR in dB at which the monotonic ``pd_fn(snr_lin)`` reaches ``pd`` (bisection)."""
    for _ in range(60):
        mid = 0.5 * (lo_db + hi_db)
        lo_db, hi_db = (mid, hi_db) if pd_fn(10 ** (mid / 10)) < pd else (lo_db, mid)
    return 0.5 * (lo_db + hi_db)
