import dataclasses

import numpy as np
import pytest

from conftest import make_cfg
from radarsim.cfar import ca_cfar_scale, cfar_2d, group_peaks, notched_rows

K = 16   # virtual channels at the default config


def _gamma_map(rng, shape, dof=K):
    return rng.gamma(dof, 1.0, shape)


def _cfg(n_chirps=256, pfa=1e-3, n_fft=None, **proc):
    base = make_cfg(n_chirps)
    p = dataclasses.replace(base.processing, cfar_pfa=pfa, **proc)
    if n_fft:
        p = dataclasses.replace(p, n_fft_range=n_fft)
    return dataclasses.replace(base, processing=p)


def test_cfar_scale_dof1_matches_classic_formula():
    for pfa, n in ((1e-3, 40), (1e-6, 248)):
        # classic CA-CFAR: threshold = N (Pfa^(-1/N) - 1) x the training MEAN, i.e. (Pfa^(-1/N) - 1) x the SUM
        assert ca_cfar_scale(pfa, n, 1) == pytest.approx(pfa ** (-1.0 / n) - 1, rel=1e-9)
    # more channels summed non-coherently need a lower relative threshold (the sum fluctuates less)
    assert ca_cfar_scale(1e-6, 248, 16) < ca_cfar_scale(1e-6, 248, 1)


def test_false_alarm_rate_on_synthetic_gamma_noise():
    cfg = _cfg(pfa=1e-3, n_fft=16384, clutter="none")
    rng = np.random.default_rng(7)
    power = _gamma_map(rng, (cfg.n_dop, 8192))
    mask, _ = cfar_2d(power, cfg)
    tested = cfg.n_dop * (8192 - 2 * 10)
    assert power.size >= 1_000_000
    rate = mask.sum() / tested
    assert 0.5 <= rate / 1e-3 <= 2.0


def test_notched_bins_excluded_from_training():
    cfg = _cfg(pfa=1e-2, n_fft=8192, clutter="mean")
    rng = np.random.default_rng(3)
    power = _gamma_map(rng, (cfg.n_dop, 4096))
    rows = notched_rows(cfg)
    assert rows == (63, 64, 65)
    power[list(rows), :] *= 1e-3          # what the mean subtraction does to Doppler bins 0, +-1
    near = [r for r in range(cfg.n_dop) if 1 < abs(r - 64) <= 6]    # training windows reach the notch
    far = [r for r in range(cfg.n_dop) if abs(r - 64) > 12]
    mask, _ = cfar_2d(power, cfg)
    assert not mask[list(rows)].any()                                # notched bins are not tested
    rate_near = mask[near, 10:-10].mean()
    rate_far = mask[far, 10:-10].mean()
    assert 0.5 <= rate_near / 1e-2 <= 2.0 and 0.5 <= rate_far / 1e-2 <= 2.0
    # without the exclusion the empty rows pull the noise estimate down and the neighbours false-alarm
    naive, _ = cfar_2d(power, cfg, exclude_doppler_bins=())
    assert naive[near, 10:-10].mean() > 3 * rate_near


def test_peak_grouping_one_detection_per_target():
    cfg = _cfg(pfa=1e-6, clutter="none")
    rng = np.random.default_rng(1)
    power = _gamma_map(rng, (cfg.n_dop, 256))
    blob = np.array([[0.2, 0.5, 0.2], [0.5, 1.0, 0.5], [0.2, 0.5, 0.2]]) * 4000
    for d, r in ((30, 60), (100, 180)):
        power[d - 1:d + 2, r - 1:r + 2] += blob
    mask, _ = cfar_2d(power, cfg)
    assert mask.sum() >= 18
    assert sorted(group_peaks(mask, power)) == [(30, 60), (100, 180)]


def test_edge_cells_not_tested():
    cfg = _cfg(pfa=1e-6, clutter="none")
    rng = np.random.default_rng(2)
    power = _gamma_map(rng, (cfg.n_dop, 256))
    for r in (0, 5, 9, 246, 255):
        power[40, r] += 1e5
    power[41, 128] += 1e5
    mask, _ = cfar_2d(power, cfg)
    assert not mask[40].any()                       # within guard + train (10) of either end
    assert mask[41, 128]
    # the Doppler axis wraps: a target in row 0 is tested against rows 126, 127 as well
    power[0, 100] += 1e5
    assert cfar_2d(power, cfg)[0][0, 100]


def test_untested_neighbours_do_not_discard_detections():
    # default clutter notch empties rows 63..65; a strong cell there, or in the untested range margin, must not
    # outvote the detected cell next to it
    cfg = _cfg(pfa=1e-6)
    rng = np.random.default_rng(3)
    power = _gamma_map(rng, (cfg.n_dop, 256))
    power[66, 128] += 4000.0
    power[65, 128] += 1e5                          # notched row, never tested
    power[40, 10] += 4000.0                         # first tested range bin ...
    power[40, 9] += 1e5                             # ... next to an untested one
    mask, noise = cfar_2d(power, cfg)
    assert mask[66, 128] and mask[40, 10] and not mask[65, 128] and not mask[40, 9]
    assert group_peaks(mask, power) == []            # the raw map's maximum wins and both targets vanish
    assert sorted(group_peaks(mask, power, tested=~np.isnan(noise))) == [(40, 10), (66, 128)]


def test_zero_training_power_not_tested():
    # the training sums are differences of running box sums: after a strong cell, an all-zero neighbourhood can come out
    # slightly negative, and a zero-power cell then "exceeded" its threshold (crashed log10 in process_frame)
    cfg = _cfg(pfa=1e-3, clutter="none")
    power = np.zeros((cfg.n_dop, 256))
    power[60, 50] = 1e12
    power[60, 51:53] = 1e-3
    mask, noise = cfar_2d(power, cfg)
    assert set(zip(*np.nonzero(mask))) <= {(60, 50), (60, 51), (60, 52)}
    assert np.all(np.isnan(noise) | (noise > 0))
