import pytest

from conftest import make_cfg
from radarsim import analytic
from radarsim.config import RadarConfig


def test_resolution_numbers():
    cfg = RadarConfig.default()
    assert analytic.range_resolution_m(cfg) == pytest.approx(1.68, abs=0.005)  # D16 inside: 142.7 us effective
    assert analytic.velocity_resolution_mps(cfg) == pytest.approx(0.505, abs=0.001)
    assert analytic.v_unambiguous_mps(cfg) == pytest.approx(32.3, abs=0.05)
    assert analytic.range_bin_m(cfg) == pytest.approx(1.465, abs=0.001)
    assert analytic.beat_frequency_hz(100.0, 0.0, cfg) == pytest.approx(416.67e3, rel=1e-4)
    assert analytic.beat_frequency_hz(100.0, 10.0, cfg) > analytic.beat_frequency_hz(100.0, 0.0, cfg)


def test_gain_for_margin_clamps():
    cfg = RadarConfig.default()
    assert analytic.gain_for_thermal_margin_db(cfg, margin_db=200.0) == 31.0
    assert analytic.gain_for_thermal_margin_db(cfg, margin_db=-200.0) == -5.0
    g12 = analytic.gain_for_thermal_margin_db(cfg, margin_db=12.0)
    assert -5.0 < g12 < 31.0
    # a coarser ADC (higher floor) needs less gain
    coarse = make_cfg(adc={"bits": 10, "snr_dbfs": None})
    assert analytic.gain_for_thermal_margin_db(coarse) > analytic.gain_for_thermal_margin_db(
        make_cfg(adc={"bits": 16, "snr_dbfs": None}))


def test_window_loss_hann():
    w = analytic.window_coeffs("hann", 462)
    assert analytic.window_loss_lin(w) == pytest.approx(2 / 3, rel=0.01)


def test_pd_coherent_threshold_matches_link_budget():
    assert analytic.snr_db_for_pd(lambda s: analytic.pd_swerling1_coherent(s, 1e-6)) == pytest.approx(12.77, abs=0.01)


def test_pd_nci_one_channel_is_the_coherent_detector():
    for s in (1.0, 20.0, 200.0):
        assert analytic.pd_swerling1_nci(s, 1e-6, 1) == pytest.approx(analytic.pd_swerling1_coherent(s, 1e-6), rel=1e-6)


def test_pd_ca_cfar_one_channel_closed_form():
    # classic Swerling-1 CA-CFAR: Pd = (1 + alpha / (1 + S))^-N, alpha = Pfa^(-1/N) - 1
    n, pfa = 16, 1e-4
    alpha = pfa ** (-1 / n) - 1
    for s in (10.0, 100.0):
        assert analytic.pd_swerling1_nci(s, pfa, 1, n_train=n) == pytest.approx((1 + alpha / (1 + s)) ** -n, rel=2e-3)


def test_pd_nci_sixteen_channel_loss():
    pfa = 1e-6
    coh = analytic.snr_db_for_pd(lambda s: analytic.pd_swerling1_coherent(s, pfa))
    nci = analytic.snr_db_for_pd(lambda s: analytic.pd_swerling1_nci(s, pfa, 16))
    cfar = analytic.snr_db_for_pd(lambda s: analytic.pd_swerling1_nci(s, pfa, 16, n_train=248))
    assert nci - coh == pytest.approx(3.09, abs=0.03)
    assert 0.0 < cfar - nci < 0.1
