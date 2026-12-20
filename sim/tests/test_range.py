import dataclasses
import math

import numpy as np
import pytest

from conftest import clean_cfg, decimated, make_cfg
from radarsim import analytic
from radarsim.beat import beat_tones
from radarsim.config import C
from radarsim.range_fft import range_axis_m, range_fft, range_fft_fixed
from radarsim.fixedpoint import to_float
from radarsim.scene import Scene, Target, resolve_targets
from radarsim.simulate import simulate_frame


def _spectrum(targets, cfg, chirp=0, rx=0):
    scene = Scene(targets=tuple(targets), noise=False, seed=0)
    fr = simulate_frame(scene, cfg)
    return np.abs(range_fft(fr.decimated, cfg)[rx, chirp])


@pytest.mark.parametrize("r", [30.0, 100.0, 250.0])
@pytest.mark.parametrize("v", [0.0, 12.0])
def test_range_peak_matches_analytic(r, v):
    cfg = clean_cfg(4)
    t = Target(range_m=r, az_deg=cfg.array.face_boresight_deg, velocity_mps=v, rcs_m2=10.0, phase_rad=0.4)
    spec = _spectrum([t], cfg)
    axis = range_axis_m(cfg)
    apparent = r + v * cfg.waveform.f_center_hz / cfg.waveform.slope_hz_per_s   # range-Doppler coupling
    assert abs(axis[np.argmax(spec)] - apparent) <= analytic.range_bin_m(cfg) / 2 + 1e-6


def _width_m(power, axis, level):
    k = int(np.argmax(power))
    lo = k
    while power[lo] > level:
        lo -= 1
    hi = k
    while power[hi] > level:
        hi += 1
    x_lo = np.interp(level, [power[lo], power[lo + 1]], [axis[lo], axis[lo + 1]])
    x_hi = np.interp(level, [power[hi], power[hi - 1]], [axis[hi], axis[hi - 1]])
    return x_hi - x_lo


def test_range_mainlobe_width():
    base = clean_cfg(4)
    cfg = dataclasses.replace(base, processing=dataclasses.replace(base.processing, n_fft_range=8192))
    t = Target(range_m=100.0, az_deg=cfg.array.face_boresight_deg, rcs_m2=10.0, phase_rad=0.1)
    p = _spectrum([t], cfg) ** 2
    width = _width_m(p, range_axis_m(cfg), p.max() / 2)
    assert width == pytest.approx(1.44 * analytic.range_resolution_m(cfg), rel=0.10)


def _two_targets(cfg, sep_m, r0=100.0):
    """Two equal-power targets sep_m apart, phase-aligned at the window centre (so they add in phase)."""
    az = cfg.array.face_boresight_deg
    rcs0 = 10.0
    ra, rb = r0 - sep_m / 2, r0 + sep_m / 2
    a = Target(range_m=ra, az_deg=az, rcs_m2=rcs0 * (ra / r0) ** 4, phase_rad=0.0)
    b = Target(range_m=rb, az_deg=az, rcs_m2=rcs0 * (rb / r0) ** 4, phase_rad=0.0)
    t_fast = cfg.t_adc0_s + np.arange(cfg.n_adc) / cfg.adc.fs_hz
    mid = cfg.n_adc // 2
    ph = [next(iter(beat_tones(resolve_targets(Scene(targets=(t,)), cfg, np.random.default_rng(0)), None, cfg, t_fast))).phase[0, mid]
          for t in (a, b)]
    b = dataclasses.replace(b, phase_rad=float(ph[0] - ph[1]))
    return a, b


def test_two_targets_resolved_with_hann():
    base = clean_cfg(4)
    cfg = dataclasses.replace(base, processing=dataclasses.replace(base.processing, n_fft_range=4096))
    res = analytic.range_resolution_m(cfg)
    axis = range_axis_m(cfg)

    def peaks_and_dip(sep):
        p = _spectrum(_two_targets(cfg, sep), cfg) ** 2
        lo, hi = np.searchsorted(axis, [100 - sep / 2 - 3, 100 + sep / 2 + 3])
        seg = p[lo:hi]
        maxima = [i for i in range(1, len(seg) - 1) if seg[i] > seg[i - 1] and seg[i] >= seg[i + 1]]
        mid = seg[np.argmin(np.abs(axis[lo:hi] - 100.0))]
        return len(maxima), 10 * np.log10(seg.max() / mid)

    n2, dip2 = peaks_and_dip(2.5 * res)
    assert n2 == 2 and dip2 >= 3.0
    n1, _ = peaks_and_dip(0.5 * res)
    assert n1 == 1
    # Hann cost: at 2x the Rayleigh limit two in-phase tones are each -6 dB at the midpoint and add to a flat top
    _, dip_flat = peaks_and_dip(2.0 * res)
    assert dip_flat < dip2


def test_fft_length_parameter():
    t = Target(range_m=100.0, az_deg=45.0, rcs_m2=10.0, phase_rad=0.2)
    c512 = clean_cfg(4)
    c1024 = clean_cfg(4, processing={"n_fft_range": 1024})
    a512, a1024 = range_axis_m(c512), range_axis_m(c1024)
    assert a1024[1] == pytest.approx(a512[1] / 2)
    assert len(a1024) == 512
    p512, p1024 = _spectrum([t], c512), _spectrum([t], c1024)
    assert abs(a512[np.argmax(p512)] - a1024[np.argmax(p1024)]) <= analytic.range_bin_m(c512) / 2 + 1e-6


def test_fixed_range_fft_close_to_float():
    cfg = make_cfg(4, fixed={"fir": True, "range_fft": True})
    wall = Target(range_m=30.0, az_deg=45.0, rcs_m2=1000.0, phase_rad=0.3)
    drone = Target(range_m=120.0, az_deg=50.0, rcs_m2=0.5, phase_rad=1.0)
    fr = simulate_frame(Scene(targets=(wall, drone), noise=True, seed=1), cfg)
    ref = range_fft(fr.decimated, cfg)
    out = range_fft_fixed(fr.decimated_codes, cfg)
    assert out.saturations == 0
    got = to_float(out, 2.0 ** -(cfg.fixed.fir_out_bits - 1))
    err = got - ref
    sqnr = 10 * np.log10(np.sum(np.abs(ref) ** 2) / np.sum(np.abs(err) ** 2))
    assert sqnr >= 60.0
