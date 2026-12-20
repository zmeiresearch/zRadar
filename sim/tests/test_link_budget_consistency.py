import math

import pytest

from conftest import make_cfg
from radarsim import analytic
from radarsim.config import RF_MODES, RadarConfig
from radarsim.scene import Target

LB = analytic.load_link_budget()


def test_constants_match_link_budget():
    cfg = RadarConfig.default()
    assert cfg.array.eirp_dbm == LB["EIRP_dbm"]
    assert cfg.array.rx_gain_dbi == LB["G_col_dbi"]
    assert cfg.array.tx_gain_dbi == LB["G_tx_dbi"]
    assert RF_MODES == LB["MODES"]
    assert cfg.receiver.preamp_gain_v == LB["G_pre_v"]
    assert cfg.receiver.preamp_en_v == LB["e_pre"]
    assert (cfg.receiver.hpf_rf_hz, cfg.receiver.hpf_carrier_hz) == LB["HPF_FC"]
    assert cfg.adc.vfs_peak_v / math.sqrt(2) == pytest.approx(LB["ADC_FS_v"])
    assert cfg.adc.snr_dbfs == LB["ADC_SNR_db"]
    assert cfg.adc.fs_hz == LB["fs_adc"]
    assert cfg.receiver.image_noise_db == LB["DSB_penalty"]
    assert LB["P_tx"] == cfg.array.eirp_dbm - cfg.array.tx_gain_dbi
    assert LB["iso"] == 50.0
    assert cfg.waveform.f_center_hz == LB["f0"]
    assert cfg.waveform.bandwidth_hz == LB["B"]
    assert cfg.waveform.slope_hz_per_s == LB["S"]
    assert cfg.waveform.t_chirp_s == LB["T_chirp"] and cfg.waveform.t_ramp_s == LB["T_active"]


@pytest.mark.parametrize("sigma", [0.01, 10.0])
@pytest.mark.parametrize("r", [20.0, 50.0, 205.0])
def test_received_power_matches_pr_dbm(sigma, r):
    cfg = RadarConfig.default()
    t = Target(range_m=r, az_deg=cfg.array.face_boresight_deg, rcs_m2=sigma)
    assert analytic.received_power_dbm(t, cfg) == pytest.approx(LB["Pr_dbm"](r, sigma), abs=1e-9)


@pytest.mark.parametrize("r", [50.0, 100.0, 205.0])
def test_expected_snr_decomposes_against_link_budget(r):
    # Only front-end thermal noise: filters and gains cancel between signal and noise, so the remaining
    # difference to link_budget.snr() is the list of items the simulator treats differently.
    cfg = make_cfg(256, receiver={"preamp_en_v": 0.0, "afe_en_v": 0.0}, adc={"bits": 24, "snr_dbfs": None})
    t = Target(range_m=r, az_deg=cfg.array.face_boresight_deg, rcs_m2=0.01)
    ours = analytic.expected_snr_db(t, cfg)
    l_rng = 10 * math.log10(analytic.window_loss_lin(analytic.window_coeffs("hann", cfg.n_dec)))
    l_dop = 10 * math.log10(analytic.window_loss_lin(analytic.window_coeffs("hann", cfg.n_dop)))
    offset = ((LB["NF_ssb"] - RF_MODES["sensitive"][2])
              + 10 * math.log10(analytic.t_win_eff_s(cfg) / LB["T_win"])
              + (l_rng + 1.8) + (l_dop + 1.8)
              + LB["losses"]["detector (16-ch sum + CFAR + straddle)"] + LB["losses"]["radome/misc"])
    assert ours - LB["snr"](r) == pytest.approx(offset, abs=0.05)
