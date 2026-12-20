import dataclasses
import math

import numpy as np
import pytest

from conftest import make_cfg
from radarsim import analytic, angle
from radarsim.config import ConfigError, RadarConfig


def _snapshot(az_deg, el_deg, cfg):
    """Virtual snapshot (n_tx, n_rx) of a unit reflector at (az_rel, el)."""
    u = math.cos(math.radians(el_deg)) * math.sin(math.radians(az_deg))
    return angle.virtual_steering(u, el_deg, cfg).reshape(cfg.array.n_tx, cfg.array.n_rx)


def _cfg(**proc):
    base = RadarConfig.default()
    return dataclasses.replace(base, processing=dataclasses.replace(base.processing, **proc))


@pytest.mark.parametrize("beamformer", ["fft", "steering"])
@pytest.mark.parametrize("az", [-40.0, -20.0, 0.0, 20.0, 40.0])
def test_azimuth_estimate(beamformer, az):
    cfg = _cfg(beamformer=beamformer)
    u = angle.estimate_u(_snapshot(az, 0.0, cfg)[0], cfg)
    assert abs(angle.az_from_u(u, 0.0) - az) <= 0.5


def test_fft_and_steering_agree():
    for az in (-33.0, 7.0, 28.0):
        est = [angle.az_from_u(angle.estimate_u(_snapshot(az, 0.0, _cfg(beamformer=b))[0], _cfg(beamformer=b)), 0.0)
               for b in ("fft", "steering")]
        assert abs(est[0] - est[1]) <= 0.3


def test_fft_beam_orientation_not_mirrored():
    cfg = _cfg()
    u_grid, p = angle.beam_spectrum(_snapshot(30.0, 0.0, cfg)[0], cfg)
    assert u_grid[np.argmax(p)] > 0     # positive azimuth = right = positive u


@pytest.mark.parametrize("az", [0.0, 20.0])
def test_beamwidth_matches_analytic(az):
    cfg = _cfg(n_beams=2048)
    u_grid, p = angle.beam_spectrum(_snapshot(az, 0.0, cfg)[0], cfg, taper=False)
    k = int(np.argmax(p))
    half = p[k] / 2
    lo = k
    while p[lo] > half:
        lo -= 1
    hi = k
    while p[hi] > half:
        hi += 1
    width_u = np.interp(half, [p[hi], p[hi - 1]], [u_grid[hi], u_grid[hi - 1]]) - np.interp(
        half, [p[lo], p[lo + 1]], [u_grid[lo], u_grid[lo + 1]])
    width_deg = math.degrees(width_u / math.cos(math.radians(az)))
    assert width_deg == pytest.approx(analytic.beamwidth_deg(cfg, az), rel=0.05)


@pytest.mark.parametrize("el", [-4.0, 0.0, 15.0, 40.0, 54.0])
def test_elevation_estimate(el):
    cfg = _cfg()
    snap = _snapshot(25.0, el, cfg)
    u = angle.estimate_u(snap, cfg)
    beams = np.array([angle.beam_value(row, u, cfg) for row in snap])
    got = angle.estimate_elevation(beams, cfg)
    assert abs(got - el) <= 1.0
    az = angle.az_from_u(u, got)
    assert abs(az - 25.0) <= 0.7     # the cone-angle correction brings the azimuth back


def test_elevation_outside_interval_aliases():
    """-20 deg lies outside -5...+55 deg: sin wraps by lambda / d_tx = 1, so it reads as arcsin(1 - 0.342) = 41.1 deg."""
    cfg = _cfg()
    snap = _snapshot(0.0, -20.0, cfg)
    beams = np.array([angle.beam_value(row, 0.0, cfg) for row in snap])
    assert angle.estimate_elevation(beams, cfg) == pytest.approx(
        math.degrees(math.asin(1 - math.sin(math.radians(20.0)))), abs=0.5)


def test_tx_spacing_too_wide_for_interval_raises():
    cfg = RadarConfig.default()
    with pytest.raises(ConfigError, match="tx_spacing_m"):
        dataclasses.replace(cfg, array=dataclasses.replace(cfg.array, tx_spacing_m=1.2 * cfg.waveform.wavelength_m))


def test_elevation_nan_for_single_tx():
    cfg = RadarConfig.bench()
    assert math.isnan(angle.estimate_elevation(np.array([1 + 0j]), cfg))
    assert angle.az_from_u(0.5, float("nan")) == pytest.approx(30.0)


def test_phase_errors_bias_azimuth_and_calibration_fixes_it():
    cfg = _cfg()
    rx = np.arange(8)
    err_rx = np.radians(12.0 * rx + np.array([10, -10, 10, -10, 10, -10, 10, -10]))
    err = np.exp(1j * np.tile(err_rx, 2)).reshape(2, 8)          # same error on both Tx rows
    az = 25.0
    est = lambda s: angle.az_from_u(angle.estimate_u(s, cfg), 0.0)
    biased = est(_snapshot(az, 0.0, cfg) * err)
    assert abs(biased - az) > 2.0
    cal = angle.estimate_calibration((_snapshot(0.0, 0.0, cfg) * err).reshape(-1), 0.0, 0.0, cfg)
    assert cal[0] == pytest.approx(1.0)
    fixed = angle.apply_calibration((_snapshot(az, 0.0, cfg) * err)[:, :, None, None], cal)[:, :, 0, 0]
    assert abs(est(fixed) - az) <= 0.5


def test_coherent_snr_formula():
    cfg = _cfg()
    snap = _snapshot(10.0, 5.0, cfg).reshape(-1) * 3.0
    u = math.cos(math.radians(5.0)) * math.sin(math.radians(10.0))
    sigma2 = np.full(16, 0.5)
    got = angle.coherent_snr_db(snap, u, 5.0, sigma2, cfg)
    expect = 10 * math.log10((16 * 3.0) ** 2 / 8.0 - 1.0)
    assert got == pytest.approx(expect)


def test_bench_two_rx_azimuth():
    cfg = RadarConfig.bench()
    for az in (-20.0, 0.0, 15.0, 25.0):
        snap = _snapshot(az, 0.0, cfg)[0]
        assert abs(angle.az_from_u(angle.estimate_u(snap, cfg), 0.0) - az) <= 2.0   # TESTBENCH.md:22
