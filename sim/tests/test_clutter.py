import numpy as np
import pytest

from conftest import clean_cfg
from radarsim.clutter import BackgroundSubtractor, remove_static
from radarsim.range_fft import range_axis_m, range_fft
from radarsim.scene import Leakage, Scene, Target, wall_clutter
from radarsim.simulate import simulate_frame


def _bin_power(cube, k):
    """Mean power over chirps and channels in range bin k."""
    return np.mean(np.abs(cube[:, :, k]) ** 2)


def test_mean_subtraction_removes_static_keeps_moving():
    cfg = clean_cfg(64)
    wall = wall_clutter(30.0, 50.0, 8.0, 0.0, 1000.0, 12, seed=1)
    drone = Target(range_m=90.0, az_deg=48.0, velocity_mps=20.0, rcs_m2=1.0, phase_rad=0.7)
    fr = simulate_frame(Scene(targets=wall + (drone,), noise=False, seed=2), cfg)
    raw = range_fft(fr.decimated, cfg)
    clean = remove_static(raw, cfg, fr.tx_of_chirp)
    axis = range_axis_m(cfg)
    kw, kd = int(np.argmin(np.abs(axis - 30.0))), int(np.argmin(np.abs(axis - 90.0)))
    assert 10 * np.log10(_bin_power(raw, kw) / _bin_power(clean, kw)) >= 60.0
    assert 10 * np.log10(_bin_power(raw, kd) / _bin_power(clean, kd)) == pytest.approx(0.0, abs=0.1)
    assert raw.shape == clean.shape and not np.shares_memory(raw, clean)


def test_mean_subtraction_per_tx():
    cfg = clean_cfg(32)
    # different isolation and phase for Tx0 and Tx1: only a per-Tx mean can remove both
    leak = Leakage(isolation_db=np.array([[45.0] * 8, [55.0] * 8]), phase_deg=np.array([[0.0] * 8, [90.0] * 8]))
    fr = simulate_frame(Scene(leakage=leak, noise=False, seed=3), cfg)
    raw = range_fft(fr.decimated, cfg)
    clean = remove_static(raw, cfg, fr.tx_of_chirp)
    assert raw.var(axis=1).sum() > 0
    assert np.sum(np.abs(clean) ** 2) < 1e-12 * np.sum(np.abs(raw) ** 2)
    global_mean = raw - raw.mean(axis=1, keepdims=True)
    assert np.sum(np.abs(global_mean) ** 2) > 1e-3 * np.sum(np.abs(raw) ** 2)   # a naive mean leaves residue


def test_remove_static_integer_path():
    cfg = clean_cfg(8)
    tx = np.arange(8) % 2
    rng = np.random.default_rng(0)
    re = rng.integers(-1000, 1000, (8, 8, 5))
    im = rng.integers(-1000, 1000, (8, 8, 5))
    out_re, out_im = remove_static((re, im), cfg, tx)
    ref = remove_static(re + 1j * im, cfg, tx)
    assert np.max(np.abs(out_re - ref.real)) <= 0.5 and np.max(np.abs(out_im - ref.imag)) <= 0.5   # rounding only
    assert out_re.dtype == np.int64 and not np.shares_memory(out_re, re)


def test_background_ema_converges():
    cfg = clean_cfg(8)
    rng = np.random.default_rng(0)
    n_bins = 6

    def frame(level):
        static = level * (rng.normal(size=(8, 1, n_bins)) + 1j * rng.normal(size=(8, 1, n_bins)))
        return np.broadcast_to(static, (8, 8, n_bins)).copy()

    base = frame(1.0)
    bgs = BackgroundSubtractor(cfg)
    first = bgs.update(base)
    assert np.max(np.abs(first)) < 1e-12           # first call: frame minus its own mean
    for _ in range(5):
        assert np.max(np.abs(bgs.update(base))) < 1e-12
    shifted = base * 1.5                            # the static scene changes
    residuals = [np.max(np.abs(bgs.update(shifted))) for _ in range(30)]
    assert residuals[0] > 0.4 * np.max(np.abs(base))
    assert residuals[-1] < 0.05 * residuals[0]
    assert all(b < a for a, b in zip(residuals, residuals[1:]))
