import dataclasses
import math

import numpy as np
import pytest
from scipy.signal import welch

from conftest import fit_tone, make_cfg
from radarsim import analytic, frontend
from radarsim.beat import beat_tones
from radarsim.config import RF_MODES
from radarsim.scene import Leakage, Scene, Target, resolve_targets

LB = analytic.load_link_budget()


def _db(x):
    return 20 * np.log10(np.abs(x))


def test_hpf_corners_minus_3db():
    base = make_cfg(4)
    for alone, other, fc in (("hpf_rf_hz", "hpf_carrier_hz", 29.4e3), ("hpf_carrier_hz", "hpf_rf_hz", 9.6e3)):
        cfg = dataclasses.replace(base, receiver=dataclasses.replace(base.receiver, **{other: 1e-3}))
        assert _db(frontend.transfer_function(fc, cfg)) == pytest.approx(-3.0103, abs=0.01)
        assert _db(frontend.transfer_function(fc / 10, cfg)) == pytest.approx(-20.04, abs=0.05)  # 20 dB/decade


def test_aaf_minus_3db_at_7p5mhz_and_third_order_rolloff():
    cfg = make_cfg(4)
    assert _db(frontend.aaf_only(7.5e6, cfg)) == pytest.approx(-3.0103, abs=0.01)
    assert _db(frontend.aaf_only(75e6, cfg)) == pytest.approx(-60.0, abs=0.1)   # 60 dB/decade = 3rd order
    assert _db(frontend.aaf_only(1e3, cfg)) == pytest.approx(0.0, abs=1e-6)


def _tone_levels(cfg, scene):
    """Noise-free scene -> {block index: (rms volts at the ADC input)} by fitting the known tone phase."""
    rng = np.random.default_rng(0)
    resolved = resolve_targets(scene, cfg, rng)
    t_fast = cfg.t_adc0_s + np.arange(cfg.n_adc) / cfg.adc.fs_hz
    out = frontend.synthesize_if(scene, cfg, np.random.default_rng(0), resolved=resolved)
    return out, list(beat_tones(resolved, scene.leakage, cfg, t_fast))


def test_leakage_level_matches_link_budget():
    for mode in ("sensitive", "robust"):
        base = make_cfg(4)
        cfg = dataclasses.replace(base, receiver=dataclasses.replace(base.receiver, rf_mode=mode))
        g_afe = RF_MODES[mode][3]
        for f_leak in (600.0, 2000.0):
            tau = f_leak / cfg.waveform.slope_hz_per_s
            scene = Scene(leakage=Leakage(isolation_db=50.0, delay_s=tau), noise=False, seed=0)
            out, blocks = _tone_levels(cfg, scene)
            b = blocks[0]   # Tx0, Rx0, chirp 0
            h = frontend.transfer_function(b.f_beat[0], cfg, 0)
            amp, _ = fit_tone(out[0, 0], b.phase[0] + np.angle(h))
            rms_dbfs = 20 * math.log10(amp / math.sqrt(2) / LB["ADC_FS_v"])
            expect = LB["dbfs"](LB["v50"](LB["P_tx"] - 50 + RF_MODES[mode][1] - 7.1) * LB["G_pre_v"]
                                * 10 ** (g_afe / 20) * 10 ** (LB["filt_db"](f_leak) / 20))
            assert rms_dbfs == pytest.approx(expect, abs=0.3)


@pytest.mark.parametrize("sigma, r", [(1000.0, 30.0), (0.01, 50.0)])
def test_wall_and_drone_levels_match_link_budget(sigma, r):
    base = make_cfg(4)
    cfg = base
    t = Target(range_m=r, az_deg=cfg.array.face_boresight_deg, rcs_m2=sigma, phase_rad=1.0)
    out, blocks = _tone_levels(cfg, Scene(targets=(t,), noise=False, seed=0))
    b = blocks[0]
    h = frontend.transfer_function(b.f_beat[0], cfg, 0)
    amp, _ = fit_tone(out[0, 0], b.phase[0] + np.angle(h))
    got = 20 * math.log10(amp / math.sqrt(2) / LB["ADC_FS_v"])
    p = LB["Pr_dbm"](r, sigma)
    g_if, _, _, g_afe = RF_MODES["sensitive"]
    expect = LB["dbfs"](LB["v50"](p + g_if) * LB["G_pre_v"] * 10 ** (g_afe / 20) * 10 ** (LB["filt_db"](LB["fb"](r)) / 20))
    assert got == pytest.approx(expect, abs=0.3)


def test_noise_psd_matches_analytic():
    cfg = make_cfg(64)
    scene = Scene(noise=True, seed=5)
    out = frontend.synthesize_if(scene, cfg, np.random.default_rng(5))
    fs = cfg.adc.fs_hz
    f, pxx = welch(out[:2].reshape(-1, cfg.n_adc), fs=fs, nperseg=512, noverlap=0, axis=-1)
    pxx = pxx.mean(axis=0)
    band = (f >= 50e3) & (f <= 1e6)
    # the ADC floor is added in digitize(), so compare to the analog terms only
    expect = frontend.frontend_noise_psd(f[band], cfg) + frontend.afe_noise_psd(f[band], cfg)
    ratio_db = 10 * np.log10(pxx[band].mean() / expect.mean())
    assert ratio_db == pytest.approx(0.0, abs=0.3)
    assert np.all(np.abs(10 * np.log10(pxx[band] / expect)) < 1.0)
    # all three terms: the ADC floor is the analytic total's extra term
    assert analytic.noise_density_at_adc(f[band], cfg).mean() > expect.mean()


def test_channel_gain_phase_errors_applied():
    base = make_cfg(4)
    err = dataclasses.replace(base, receiver=dataclasses.replace(
        base.receiver, ch_gain_db=(0, 1, -2, 0, 0, 0, 0, 0), ch_phase_deg=(0, 10, -20, 0, 0, 0, 0, 0)))
    t = Target(range_m=60.0, az_deg=base.array.face_boresight_deg + 10.0, phase_rad=0.5)
    scene = Scene(targets=(t,), noise=False, seed=0)
    ref, blocks = _tone_levels(base, scene)
    got, _ = _tone_levels(err, scene)
    for rx, (g_db, ph_deg) in enumerate([(0, 0), (1, 10), (-2, -20)]):
        h = frontend.transfer_function(blocks[rx].f_beat[0], base, rx)
        a0, d0 = fit_tone(ref[rx, 0], blocks[rx].phase[0] + np.angle(h))
        a1, d1 = fit_tone(got[rx, 0], blocks[rx].phase[0] + np.angle(h))
        assert 20 * math.log10(a1 / a0) == pytest.approx(g_db, abs=1e-6)
        assert d1 - d0 == pytest.approx(math.radians(ph_deg), abs=1e-6)
    # HPF corner tolerance changes the response only near the corner
    tol = dataclasses.replace(base, receiver=dataclasses.replace(base.receiver, ch_hpf_tol=(0.05,) + (0.0,) * 7))
    h0, h1 = frontend.transfer_function(3e3, tol, 0), frontend.transfer_function(3e3, tol, 1)
    assert abs(h0) < abs(h1)
    assert abs(frontend.transfer_function(1e6, tol, 0)) == pytest.approx(abs(frontend.transfer_function(1e6, tol, 1)), rel=1e-4)


def test_linearity_superposition():
    cfg = make_cfg(8)
    a = Target(range_m=40.0, az_deg=cfg.array.face_boresight_deg + 5, velocity_mps=3.0, rcs_m2=1.0, phase_rad=0.1)
    b = Target(range_m=90.0, az_deg=cfg.array.face_boresight_deg - 25, el_deg=8.0, rcs_m2=0.05, phase_rad=2.0)
    leak = Leakage()

    def run(targets, leakage):
        return frontend.synthesize_if(Scene(targets=targets, leakage=leakage, noise=False, seed=1), cfg,
                                      np.random.default_rng(1))

    both = run((a, b), leak)
    parts = run((a,), None) + run((b,), None) + run((), leak)
    assert np.max(np.abs(both - parts)) < 1e-12 * np.max(np.abs(both)) + 1e-15
