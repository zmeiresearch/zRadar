import math

import numpy as np
import pytest

from conftest import clean_cfg
from radarsim.cfar import nci
from radarsim.clutter import remove_static
from radarsim.doppler import doppler_fft, doppler_fft_fixed, tdm_compensate, velocity_axis_mps
from radarsim.config import RadarConfig
from radarsim.range_fft import range_fft
from radarsim.scene import Scene, Target
from radarsim.simulate import simulate_frame


def _rd(v, cfg, el=0.0, compensate=True, r=60.0):
    t = Target(range_m=r, az_deg=cfg.array.face_boresight_deg, el_deg=el, velocity_mps=v, rcs_m2=10.0, phase_rad=0.3)
    fr = simulate_frame(Scene(targets=(t,), noise=False, seed=1), cfg)
    clean = remove_static(range_fft(fr.decimated, cfg), cfg, fr.tx_of_chirp)
    rd = doppler_fft(clean, cfg, fr.tx_of_chirp)
    return tdm_compensate(rd, cfg) if compensate else rd


def _peak(rd):
    p = nci(rd)
    return np.unravel_index(np.argmax(p), p.shape)


@pytest.mark.parametrize("v", [-20.0, -5.0, 3.0, 15.0])
def test_velocity_peak_matches_analytic(v):
    cfg = clean_cfg(64)
    dop, _ = _peak(_rd(v, cfg))
    res = velocity_axis_mps(cfg)[1] - velocity_axis_mps(cfg)[0]
    assert abs(velocity_axis_mps(cfg)[dop] - v) <= res / 2 + 1e-9


def test_velocity_resolution_bin_is_0p505():
    cfg = RadarConfig.default()
    ax = velocity_axis_mps(cfg)
    assert len(ax) == 128
    assert ax[1] - ax[0] == pytest.approx(0.505, abs=0.001)
    assert ax[64] == 0.0 and ax[0] == pytest.approx(-32.3, abs=0.05)


def test_receding_target_positive_velocity():
    cfg = clean_cfg(64)
    dop, _ = _peak(_rd(10.0, cfg))
    assert velocity_axis_mps(cfg)[dop] > 0
    dop, _ = _peak(_rd(-10.0, cfg))
    assert velocity_axis_mps(cfg)[dop] < 0


def test_velocity_aliases_beyond_unambiguous():
    cfg = clean_cfg(64)
    ax = velocity_axis_mps(cfg)
    res = ax[1] - ax[0]
    v_period = 2 * (cfg.waveform.wavelength_m / (4 * cfg.array.n_tx * cfg.waveform.t_chirp_s))   # 64.6 m/s
    dop, _ = _peak(_rd(40.0, cfg))
    assert abs(ax[dop] - (40.0 - v_period)) <= res / 2 + 1e-9


def test_tdm_compensation_aligns_tx_phase():
    cfg = clean_cfg(64)
    v = 20.0
    with_c, without = _rd(v, cfg, compensate=True), _rd(v, cfg, compensate=False)
    dop, rng = _peak(with_c)
    k = dop - cfg.n_dop // 2

    def tx_phase(rd):
        return np.angle(rd[1, 0, dop, rng] * np.conj(rd[0, 0, dop, rng]))

    assert abs(tx_phase(with_c)) < 0.15
    assert tx_phase(without) == pytest.approx(2 * math.pi * k / (cfg.n_dop * cfg.array.n_tx), abs=0.15)
    assert abs(tx_phase(without)) > 0.5


def test_fixed_doppler_matches_float():
    cfg = clean_cfg(64, fixed={"doppler_fft": True})
    t = Target(range_m=60.0, az_deg=cfg.array.face_boresight_deg, velocity_mps=7.0, rcs_m2=10.0, phase_rad=0.3)
    fr = simulate_frame(Scene(targets=(t,), noise=True, seed=1), cfg)
    clean = remove_static(range_fft(fr.decimated, cfg), cfg, fr.tx_of_chirp)
    ref = doppler_fft(clean, cfg, fr.tx_of_chirp)
    got, out = doppler_fft_fixed(clean, cfg, fr.tx_of_chirp)
    assert out.saturations == 0
    err = got - ref
    assert 10 * np.log10(np.sum(np.abs(ref) ** 2) / np.sum(np.abs(err) ** 2)) >= 60.0
