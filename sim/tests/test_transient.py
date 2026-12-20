import dataclasses
import math

import numpy as np
import pytest

from radarsim import frontend, transient as tr
from radarsim.config import ConfigError, RadarConfig
from conftest import make_cfg


def test_periodic_steady_state_matches_closed_form_gated_burst():
    fs, T, ton, tau, a = 100e6, 200e-6, 160e-6, 16.5e-6, 1.0
    n = int(T * fs)
    t = np.arange(n) / fs
    u = np.where(t < ton, a, 0.0)
    y = tr.periodic_steady_state(u, fs, lambda f: (lambda jf: jf / (1 + jf))(1j * f * 2 * math.pi * tau))
    e_on, e_off = math.exp(-ton / tau), math.exp(-(T - ton) / tau)
    y0 = a * (1 - e_off) / (1 - e_on * e_off)       # y(0+): y0 = a + (y0 e_on - a) e_off
    exact = y0 * np.exp(-t[: n * 4 // 5] / tau)
    assert np.max(np.abs(y[1: n * 4 // 5 - 1] - exact[1:-1])) < 2e-3


def test_chain_matches_frontend_steady_state():
    cfg = RadarConfig.default()
    tc = tr.TransientConfig(internal_ac_bit=1)
    cfg = dataclasses.replace(cfg, receiver=dataclasses.replace(
        cfg.receiver, hpf_rf_hz=tc.hpf_rf_hz, hpf_carrier_hz=tc.hpf_afe_hz))
    f = np.array([600.0, 2e3, 50e3, 1e6])
    ref = frontend.transfer_function(f, cfg) * frontend.voltage_gain(cfg, None)
    assert np.allclose(tr.chain_response(f, tc, cfg), ref, rtol=1e-9)
    assert abs(tr.chain_response(0.0, tc, cfg)) == 0.0


def test_drive_follows_the_ramp_program():
    cfg = RadarConfig.default()
    w = cfg.waveform
    tc = tr.TransientConfig(gated=False, phase_deg=30.0)
    t, u, fs = tr.mixer_drive(tc, cfg)
    a = tr.leak_amplitude_v(tc, cfg)
    up = t < w.t_ramp_s
    assert np.allclose(u[up], a * np.cos(2 * math.pi * tc.f_beat_hz * t[up] + math.radians(30.0)), atol=1e-12 * a)
    dwell = (t > w.t_ramp_s + tc.t_down_s) & (t < w.t_chirp_s)
    assert np.allclose(u[dwell], a * math.cos(math.radians(30.0)))
    # Tx always on with equal Tx: the drive is continuous (no step anywhere, also across the Tx handover)
    assert np.max(np.abs(np.diff(np.append(u, u[0])))) < 1e-3 * a
    # muted (built): a full step at each ramp start
    _, ug, _ = tr.mixer_drive(tr.TransientConfig(phase_deg=30.0), cfg)
    assert abs(ug[0] - ug[-1]) == pytest.approx(a * math.cos(math.radians(30.0)), rel=1e-6)


def test_tx_always_on_is_far_below_muted():
    cfg = RadarConfig.default()
    slow = 47e-9      # the slow 2.9 kHz corner (before RF rev 0.3.9) shows the step most clearly
    muted = tr.simulate_transient(tr.TransientConfig(c201_f=slow), cfg).adc_window()[1]
    on = tr.simulate_transient(tr.TransientConfig(c201_f=slow, gated=False), cfg).adc_window()[1]
    assert np.max(np.abs(on)) < 0.1 * np.max(np.abs(muted))


def test_c201_4n7_keeps_the_window_below_full_scale():
    # RF rev 0.3.9: worst leakage phase at 50 dB isolation stays below -6 dBFS over the window (47 nF clipped)
    cfg = RadarConfig.default()
    peaks = [np.max(np.abs(tr.simulate_transient(tr.TransientConfig(phase_deg=p, f_beat_hz=f), cfg).adc_window()[1]))
             for p in (0, 45, 90) for f in (600.0, 2000.0)]
    assert tr.dbfs(max(peaks), cfg) < -6
    old = tr.simulate_transient(tr.TransientConfig(c201_f=47e-9), cfg).adc_window()[1]
    assert tr.dbfs(np.max(np.abs(old)), cfg) > 0


def test_two_tx_period_carries_the_other_tx_tail():
    cfg = RadarConfig.default()
    assert cfg.array.n_tx == 2
    eq = tr.simulate_transient(tr.TransientConfig(), cfg)
    assert np.allclose(eq.adc_window(0)[1], eq.adc_window(1)[1], atol=1e-12)
    # only Tx 0 leaks: Tx 1's chirps still see the decaying tail of Tx 0's turn-off
    one = tr.simulate_transient(tr.TransientConfig(tx_gain=(1.0, 0.0)), cfg)
    v0, v1 = one.adc_window(0)[1], one.adc_window(1)[1]
    assert np.max(np.abs(v1)) > 0.05 * np.max(np.abs(v0))


def test_gated_transient_decays_and_is_large_at_default_window_start():
    cfg = RadarConfig.default()
    res = tr.simulate_transient(tr.TransientConfig(), cfg)
    t, v = res.adc_window()
    assert abs(v[0]) > abs(v[len(v) // 2]) > 0
    assert tr.dbfs(v[0], cfg) > -40


def test_dc_step_and_internal_coupling_change_transient():
    cfg = RadarConfig.default()
    base = tr.TransientConfig(isolation_db=200.0, dc_ramp_start_v=1e-3, dc_mute_v=0.0, c201_f=47e-9)
    a = tr.simulate_transient(base, cfg).adc_window()[1]
    b = tr.simulate_transient(dataclasses.replace(base, internal_ac_bit=0), cfg).adc_window()[1]
    assert abs(a[0]) > abs(a[-1]) and abs(b[0]) < abs(a[0])
    glitch = tr.simulate_transient(dataclasses.replace(base, dc_ramp_start_v=0.0, glitch_v=1e-3), cfg)
    assert np.max(np.abs(glitch.y)) > 0


def test_later_window_start_lowers_transient_and_costs_resolution():
    cfg = RadarConfig.default()
    tc = tr.TransientConfig(c201_f=47e-9)   # monotonic decay with the slow corner (4.7 nF undershoots)
    s8 = tr.evaluate(tc, tr.with_window_start(cfg, 8e-6), n_chirps=16)
    s12 = tr.evaluate(tc, cfg, n_chirps=16)
    s20 = tr.evaluate(tc, tr.with_window_start(cfg, 20e-6), n_chirps=16)
    assert s8.start_dbfs > s12.start_dbfs > s20.start_dbfs
    assert s8.resolution_m < s12.resolution_m < s20.resolution_m
    assert s12.resolution_m == pytest.approx(1.68, abs=0.03)
    assert s12.peak_bin_range_m < 5.0


def test_notch_removes_repeating_transient_even_with_unequal_tx():
    cfg = RadarConfig.default()
    res = tr.simulate_transient(tr.TransientConfig(tx_gain=(1.0, 0.7), tx_phase_deg=(0.0, 40.0)), cfg)
    raw, resid = tr.notch_residual(res, cfg, n_chirps=16)
    assert resid.max() < 1e-20 * raw.max()


def test_amplitude_jitter_residual_scaling_and_limit():
    cfg = RadarConfig.default()
    res = tr.simulate_transient(tr.TransientConfig(), cfg)
    noise = tr.noise_reference(cfg, n_chirps=32)
    raw, r1 = tr.notch_residual(res, cfg, sigma_amp=1e-3, n_chirps=64)
    _, r2 = tr.notch_residual(res, cfg, sigma_amp=2e-3, n_chirps=64)
    assert np.max(r2) / np.max(r1) == pytest.approx(4.0, rel=1e-6)
    lim = tr.jitter_limit(res, cfg, noise, "amplitude", n_chirps=64)
    _, at = tr.notch_residual(res, cfg, sigma_amp=lim, n_chirps=64)
    assert np.max(at / noise.bin_power) == pytest.approx(1.0, rel=1e-6)
    assert tr.jitter_limit(res, cfg, noise, "time", n_chirps=64) > 0


def test_timing_jitter_breaks_notch_more_with_larger_sigma():
    cfg = RadarConfig.default()
    res = tr.simulate_transient(tr.TransientConfig(), cfg)
    _, a = tr.notch_residual(res, cfg, sigma_t_s=1e-9, n_chirps=32)
    _, b = tr.notch_residual(res, cfg, sigma_t_s=1e-8, n_chirps=32)
    assert b.max() > 10 * a.max() > 0


def test_spline_agrees_with_grid_and_tiny_timing_jitter_matches_none():
    cfg = RadarConfig.default()
    res = tr.simulate_transient(tr.TransientConfig(), cfg)
    for k in (0, 1):
        t0, v0 = res.adc_window(k)
        assert np.max(np.abs(res.spline()(t0) - v0)) < 1e-6 * np.max(np.abs(v0))
    _, a = tr.notch_residual(res, cfg, sigma_amp=1e-3, n_chirps=32)
    _, b = tr.notch_residual(res, cfg, sigma_amp=1e-3, sigma_t_s=1e-15, n_chirps=32)
    assert b.max() == pytest.approx(a.max(), rel=1e-3)


def test_blanking_costs_resolution():
    cfg = RadarConfig.default()
    noise = tr.noise_reference(cfg, n_chirps=16)
    tc = tr.TransientConfig()
    plain = tr.evaluate(tc, cfg, noise=noise, n_chirps=16)
    blank = tr.evaluate(tc, cfg, noise=tr.noise_reference(cfg, 16, blank_s=10e-6), blank_s=10e-6, n_chirps=16)
    assert blank.resolution_m > plain.resolution_m


def test_noise_reference_level_and_determinism():
    cfg = RadarConfig.default()
    a, b = tr.noise_reference(cfg, 16, seed=3), tr.noise_reference(cfg, 16, seed=3)
    assert np.array_equal(a.bin_power, b.bin_power)
    assert -60 < a.adc_rms_dbfs < -45


def test_config_validation():
    with pytest.raises(ConfigError):
        tr.TransientConfig(internal_ac_bit=2)
    with pytest.raises(ConfigError):
        tr.TransientConfig(f_beat_hz=0)
    with pytest.raises(ConfigError):
        tr.TransientConfig(t_unmute_s=1e-6)
    with pytest.raises(ConfigError):
        tr.mixer_drive(tr.TransientConfig(tx_gain=(1.0,)), RadarConfig.default())


@pytest.mark.slow
def test_example_smoke(tmp_path):
    import importlib.util
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "examples" / "05_coupling_transient.py"
    spec = importlib.util.spec_from_file_location("ex05", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main(["--out", str(tmp_path), "--quick"])
    assert list(tmp_path.glob("*.png"))
