import dataclasses
import math

import numpy as np
import pytest

from conftest import make_cfg
from radarsim import analytic
from radarsim.beat import beat_tones
from radarsim.scene import Leakage, Target, resolve_targets, Scene


def _blocks(cfg, targets, leakage=None):
    rng = np.random.default_rng(0)
    resolved = resolve_targets(Scene(targets=tuple(targets)), cfg, rng)
    t_fast = cfg.t_adc0_s + np.arange(cfg.n_adc) / cfg.adc.fs_hz
    return list(beat_tones(resolved, leakage, cfg, t_fast)), t_fast


def _face_az(cfg, rel):
    return cfg.array.face_boresight_deg + rel


def test_beat_frequency_matches_analytic():
    cfg = make_cfg(4)
    t = Target(range_m=100.0, az_deg=_face_az(cfg, 0.0), phase_rad=0.3)
    blocks, _ = _blocks(cfg, [t])
    x = np.cos(blocks[0].phase[0]) * np.hanning(cfg.n_adc)
    n = 1 << 17
    spec = np.abs(np.fft.rfft(x, n))
    f_peak = np.argmax(spec) * cfg.adc.fs_hz / n
    half_bin = 0.5 * cfg.adc.fs_hz / cfg.n_adc
    assert abs(f_peak - analytic.beat_frequency_hz(100.0, 0.0, cfg)) < half_bin
    assert blocks[0].f_beat[0] == pytest.approx(analytic.beat_frequency_hz(100.0, 0.0, cfg), rel=1e-4)


def _lam_at(cfg, t_fast, i):
    """Wavelength of the instantaneous RF frequency at sample i (the sweep is f_start + S t)."""
    return 3e8 / (cfg.waveform.f_start_hz + cfg.waveform.slope_hz_per_s * t_fast[i])


def test_element_phase_progression():
    cfg = make_cfg(4)
    t = Target(range_m=80.0, az_deg=_face_az(cfg, 20.0), phase_rad=0.0)
    blocks, t_fast = _blocks(cfg, [t])
    i = cfg.n_adc // 2   # window centre: 5.804 GHz, within 0.1 % of the centre wavelength the DBF assumes
    d, lam = cfg.rx_spacing, _lam_at(cfg, t_fast, i)
    ux = math.sin(math.radians(20.0))
    expect = -2 * math.pi * d * ux / lam
    for n in range(cfg.array.n_rx - 1):
        dphi = blocks[n + 1].phase[0, i] - blocks[n].phase[0, i]
        assert dphi == pytest.approx(expect, abs=5e-3)


def test_tx_phase_progression_is_elevation():
    cfg = make_cfg(4)
    el = 15.0
    t = Target(range_m=80.0, az_deg=_face_az(cfg, 0.0), el_deg=el, phase_rad=0.0)
    blocks, t_fast = _blocks(cfg, [t])
    i = cfg.n_adc // 2
    dphi = blocks[0].phase[1, i] - blocks[0].phase[0, i]   # chirp 1 = Tx1, static target: no motion
    expect = -2 * math.pi * cfg.tx_spacing * math.sin(math.radians(el)) / _lam_at(cfg, t_fast, i)
    assert dphi == pytest.approx(expect, abs=5e-3)


def test_doppler_phase_per_chirp():
    cfg = dataclasses.replace(make_cfg(4), array=dataclasses.replace(make_cfg(4).array, n_tx=1))
    v = 10.0
    t = Target(range_m=80.0, az_deg=_face_az(cfg, 0.0), velocity_mps=v, phase_rad=0.0)
    blocks, _ = _blocks(cfg, [t])
    step = blocks[0].phase[1, 0] - blocks[0].phase[0, 0]
    assert step > 0   # receding
    assert step == pytest.approx(4 * math.pi * v * cfg.waveform.t_chirp_s / cfg.waveform.wavelength_m, rel=0.02)


def test_leakage_static_across_chirps():
    cfg = make_cfg(8)
    blocks, _ = _blocks(cfg, [], Leakage(delay_s=2e-9, phase_deg=30.0))
    assert len(blocks) == cfg.array.n_tx * cfg.array.n_rx
    b = blocks[0]   # Tx0, Rx0
    assert b.weight.tolist() == [1, 0, 1, 0, 1, 0, 1, 0]
    assert np.array_equal(b.phase[0], b.phase[2]) and np.array_equal(b.phase[0], b.phase[6])
    assert b.f_beat[0] == pytest.approx(cfg.waveform.slope_hz_per_s * 2e-9)
    assert b.v_rms == pytest.approx(math.sqrt(10 ** ((9 - 50 + 32.9) / 10) / 1000 * 50))
