import dataclasses

import numpy as np
import pytest

from conftest import make_cfg
from radarsim import analytic
from radarsim.decimate import decimate_float, design_fir
from radarsim.fixedpoint import quantize_fir
from radarsim.scene import Scene, Target
from radarsim.simulate import simulate_frame


def _resp_db(h, f, fs):
    n = np.arange(len(h))
    return 20 * np.log10(np.abs(np.exp(-2j * np.pi * np.outer(f / fs, n)) @ h))


def test_fir_stopband_ge_60db_above_1p9mhz():
    cfg = make_cfg(4)
    fs = cfg.adc.fs_hz
    h = design_fir(cfg)
    h_q, frac = quantize_fir(h, 18)
    f = np.linspace(1.9e6, fs / 2, 4000)
    assert _resp_db(h, f, fs).max() <= -60.0
    assert _resp_db(h_q / 2.0 ** frac, f, fs).max() <= -60.0


def test_fir_passband_ripple():
    cfg = make_cfg(4)
    h = design_fir(cfg)
    r = _resp_db(h, np.linspace(0, 1.25e6, 1000), cfg.adc.fs_hz)
    assert np.abs(r).max() <= 0.2


def test_decimated_sample_count_446():
    cfg = make_cfg(4)
    fr = simulate_frame(Scene(noise=True, seed=1), cfg)
    assert fr.adc_codes.shape == (8, 4, 3695)
    assert fr.decimated.shape == (8, 4, 446)
    assert fr.t_fast.shape == (446,)
    # first output: its 128-tap FIR span starts at t_adc0 = 12 us (D16 'inside'), the span centre is 63.5 samples later
    assert fr.t_fast[0] == pytest.approx(12e-6 + 63.5 / 25e6, abs=1e-12)
    preroll = dataclasses.replace(cfg, decimation=dataclasses.replace(cfg.decimation, alignment="preroll"))
    assert simulate_frame(Scene(noise=False, seed=1), preroll).decimated.shape[-1] == 462


def test_out_of_band_tone_rejected():
    cfg = make_cfg(4)
    fs = cfg.adc.fs_hz
    n = cfg.n_adc
    h = design_fir(cfg)
    t = np.arange(n) / fs
    in_band = decimate_float(np.cos(2 * np.pi * 0.625e6 * t), h, 8)
    # 2.5 MHz would alias onto 0.625 MHz at 3.125 MS/s
    alias = decimate_float(np.cos(2 * np.pi * 2.5e6 * t), h, 8)
    assert 20 * np.log10(np.std(alias) / np.std(in_band)) <= -60.0


def test_simulate_deterministic():
    cfg = make_cfg(4)
    scene = Scene(targets=(Target(range_m=50, az_deg=50, velocity_mps=3, rcs_model="swerling1"),),
                  noise=True, seed=11)
    a, b = simulate_frame(scene, cfg), simulate_frame(scene, cfg)
    assert np.array_equal(a.adc_codes, b.adc_codes)
    assert np.array_equal(a.decimated, b.decimated)
    c = simulate_frame(dataclasses.replace(scene, seed=12), cfg)
    assert not np.array_equal(a.adc_codes, c.adc_codes)


def test_simulate_does_not_mutate_scene_or_config():
    cfg = make_cfg(4)
    scene = Scene(targets=(Target(range_m=50, az_deg=50),), noise=True, seed=2)
    fp, before = cfg.fingerprint(), repr(scene)
    simulate_frame(scene, cfg)
    assert cfg.fingerprint() == fp and repr(scene) == before


def test_frame_index_moves_targets():
    cfg = make_cfg(4)
    scene = Scene(targets=(Target(range_m=50, az_deg=50, velocity_mps=20, phase_rad=0.0),), noise=False, seed=2)
    f0, f1 = simulate_frame(scene, cfg, frame_index=0), simulate_frame(scene, cfg, frame_index=1)
    assert not np.array_equal(f0.adc_codes, f1.adc_codes)
