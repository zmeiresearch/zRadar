import dataclasses

import numpy as np
import pytest

from conftest import make_cfg
from radarsim import Scene, Target, process_frame, simulate_frame
from radarsim import analytic

pytestmark = pytest.mark.slow


def _measure(cfg, rcs, range_bin, dop_bin, beam_k, seed=1):
    t = analytic.on_grid_target(cfg, range_bin, dop_bin, beam_k, rcs_m2=rcs, phase_rad=0.9)
    prod = process_frame(simulate_frame(Scene(targets=(t,), noise=True, seed=seed), cfg), cfg)
    # the realised Pfa is ~10x the nominal 1e-6 (correlated windows, README), so a stray alarm elsewhere is possible
    hits = [d for d in prod.detections if d.range_bin == range_bin and d.doppler_bin == dop_bin + cfg.n_dop // 2]
    assert len(hits) == 1
    return t, hits[0]


@pytest.mark.parametrize("adc", [{"bits": 16, "snr_dbfs": None}, {}])   # ideal 16-bit and the AFE5801 default
def test_single_target_snr_matches_analytic(adc):
    cfg = make_cfg(256, adc=adc) if adc else make_cfg(256)
    t, det = _measure(cfg, rcs=0.1, range_bin=100, dop_bin=10, beam_k=6)
    assert det.snr_db == pytest.approx(analytic.expected_snr_db(t, cfg), abs=1.0)


def test_snr_tracks_r4():
    cfg = make_cfg(256)
    t1, d1 = _measure(cfg, rcs=0.5, range_bin=34, dop_bin=10, beam_k=6, seed=2)    # ~50 m
    t2, d2 = _measure(cfg, rcs=0.5, range_bin=68, dop_bin=10, beam_k=6, seed=3)    # ~100 m
    assert t2.range_m / t1.range_m == pytest.approx(2.0, rel=0.02)
    assert d1.snr_db - d2.snr_db == pytest.approx(12.04, abs=1.0)
    assert d1.snr_db - d2.snr_db == pytest.approx(
        analytic.expected_snr_db(t1, cfg) - analytic.expected_snr_db(t2, cfg), abs=1.0)
