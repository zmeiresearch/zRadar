"""process_frame(): decimated samples -> range FFT -> clutter removal -> Doppler FFT -> TDM compensation ->
NCI -> CA-CFAR -> DBF on the detected cells -> detection list.

Every stage can run in float or in integers (``cfg.fixed`` flags), independently, so each fixed stage can be
studied alone: a float stage following a fixed one receives the integers converted back with ``to_float``; a fixed
stage following a float one quantises its input (``fir_out_bits`` for the range FFT, ``fft_data_bits`` after
normalising by the block maximum for the Doppler FFT).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import angle, cfar, clutter, doppler, range_fft as rfft
from . import fixedpoint as fx
from .config import expect_shape
from .simulate import SimFrame


@dataclass(frozen=True)
class Detection:
    range_m: float
    velocity_mps: float
    az_deg: float            # global frame
    az_face_deg: float
    el_deg: float            # NaN with a single Tx (azimuth then assumes el = 0)
    u: float                 # direction cosine along the face x' axis
    snr_db: float            # coherent, after DBF with uniform steering over all virtual channels
    snr_nci_db: float        # cell under test / CFAR noise estimate
    range_bin: int
    doppler_bin: int


_DET_DTYPE = [("range_m", "f8"), ("velocity_mps", "f8"), ("az_deg", "f8"), ("az_face_deg", "f8"), ("el_deg", "f8"),
              ("u", "f8"), ("snr_db", "f8"), ("snr_nci_db", "f8"), ("range_bin", "i8"), ("doppler_bin", "i8")]


def detections_to_array(dets):
    """Structured array (one row per detection) for plotting and saving."""
    return np.array([tuple(getattr(d, name) for name, _ in _DET_DTYPE) for d in dets], dtype=_DET_DTYPE)


@dataclass
class FrameProducts:
    range_cube: np.ndarray        # complex (n_rx, n_chirps, n_rng) straight after the range FFT
    rd_cube: np.ndarray           # complex (n_tx, n_rx, n_dop, n_rng), fft-shifted, TDM-compensated
    rd_power: np.ndarray          # (n_dop, n_rng) non-coherent sum
    noise_map: np.ndarray         # CFAR mean training power per cell (NaN where not tested)
    cfar_mask: np.ndarray
    range_axis_m: np.ndarray
    velocity_axis_mps: np.ndarray
    detections: list = field(default_factory=list)
    fixed: dict = field(default_factory=dict)   # exponents and saturation counts of the fixed stages that ran


def _training_noise(rd, d, r, cfg):
    """Mean |X_v|^2 per virtual channel over the CFAR training cells of cell (d, r), notched rows excluded."""
    p = cfg.processing
    (g_r, g_d), (t_r, t_d) = p.cfar_guard, p.cfar_train
    off_d = np.arange(-(g_d + t_d), g_d + t_d + 1)
    off_r = np.arange(-(g_r + t_r), g_r + t_r + 1)
    rows, cols = (d + off_d) % cfg.n_dop, r + off_r
    train = ~((np.abs(off_d)[:, None] <= g_d) & (np.abs(off_r)[None, :] <= g_r))
    train &= ~np.isin(rows, cfar.notched_rows(cfg))[:, None]
    sub = rd[:, :, rows][:, :, :, cols]
    return (np.abs(sub[:, :, train]) ** 2).mean(axis=-1).reshape(-1)


def process_frame(frame_or_decimated, cfg, *, background=None):
    """Run the receive processing on a SimFrame or a (n_rx, n_chirps, n_dec) array; inputs are never mutated."""
    if isinstance(frame_or_decimated, SimFrame):
        dec, codes = frame_or_decimated.decimated, frame_or_decimated.decimated_codes
    else:
        dec, codes = np.asarray(frame_or_decimated, dtype=float), None
    expect_shape("process_frame", dec, ("n_rx", "n_chirps", "n_dec"),
                 (cfg.array.n_rx, cfg.waveform.n_chirps, cfg.n_dec))
    f, p = cfg.fixed, cfg.processing
    tx = np.arange(cfg.waveform.n_chirps) % cfg.array.n_tx
    fixed = {}

    # 1. range FFT
    ints, int_scale = None, 1.0
    if f.range_fft:
        if codes is None:
            codes, _ = fx.quantize(dec, f.fir_out_bits - 1, f.fir_out_bits, f.rounding)
        out = rfft.range_fft_fixed(codes, cfg)
        scale = 2.0 ** -(f.fir_out_bits - 1)
        range_cube = fx.to_float(out, scale)
        ints, int_scale = (out.re, out.im), 2.0 ** out.exponent * scale
        fixed.update(range_exponent=out.exponent, range_saturations=out.saturations)
    else:
        range_cube = rfft.range_fft(dec, cfg)

    # 2. static clutter / leakage removal
    if p.clutter == "mean":
        clean = clutter.remove_static(ints if (f.doppler_fft and ints is not None) else range_cube, cfg, tx)
    elif p.clutter == "background":
        if background is None:
            raise ValueError("process_frame: clutter='background' needs a BackgroundSubtractor (background=...)")
        clean, ints = background.update(range_cube, tx), None
    else:
        clean = ints if (f.doppler_fft and ints is not None) else range_cube
    if isinstance(clean, tuple) and not f.doppler_fft:
        clean = (clean[0] + 1j * clean[1]) * int_scale

    # 3. Doppler FFT and 4. TDM compensation
    if f.doppler_fft:
        rd, out = doppler.doppler_fft_fixed(clean, cfg, tx, scale=int_scale)
        fixed.update(doppler_exponent=out.exponent, doppler_saturations=out.saturations)
    else:
        rd = doppler.doppler_fft(clean, cfg, tx)
    if p.tdm_compensation and cfg.array.n_tx > 1:
        rd = doppler.tdm_compensate(rd, cfg)
    cal = p.cal_array
    if cal is not None:
        rd = angle.apply_calibration(rd, cal)

    # 5. non-coherent sum, CFAR, peak grouping
    power = cfar.nci(rd)
    mask, noise = cfar.cfar_2d(power, cfg)
    peaks = cfar.group_peaks(mask, power, tested=~np.isnan(noise))

    # 6. angles and SNR on the detected cells only
    r_axis, v_axis = rfft.range_axis_m(cfg), doppler.velocity_axis_mps(cfg)
    dets = []
    for d, r in peaks:
        snap = rd[:, :, d, r]
        u = angle.estimate_u(snap, cfg)
        beams = np.array([angle.beam_value(row, u, cfg) for row in snap])
        el = angle.estimate_elevation(beams, cfg)
        az_face = angle.az_from_u(u, el)
        snr = angle.coherent_snr_db(snap.reshape(-1), u, el, _training_noise(rd, d, r, cfg), cfg)
        dets.append(Detection(
            range_m=float(r_axis[r]), velocity_mps=float(v_axis[d]), az_deg=az_face + cfg.array.face_boresight_deg,
            az_face_deg=az_face, el_deg=el, u=u, snr_db=snr, snr_nci_db=10 * math.log10(power[d, r] / noise[d, r]),
            range_bin=int(r), doppler_bin=int(d)))
    dets.sort(key=lambda x: x.snr_db, reverse=True)
    return FrameProducts(range_cube=range_cube, rd_cube=rd, rd_power=power, noise_map=noise, cfar_mask=mask,
                         range_axis_m=r_axis, velocity_axis_mps=v_axis, detections=dets, fixed=fixed)
