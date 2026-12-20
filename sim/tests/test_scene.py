import dataclasses

import numpy as np
import pytest

from radarsim.config import RadarConfig
from radarsim.scene import (ScenarioError, Scene, Target, draw_rcs, element_gain_lin, face_direction, rx_positions,
                            tx_positions, wall_clutter)


def test_target_behind_face_dropped():
    cfg = RadarConfig.default()  # +45 deg face
    assert face_direction(Target(range_m=50, az_deg=45 + 100), cfg) is None
    assert face_direction(Target(range_m=50, az_deg=45 - 90), cfg) is None
    assert face_direction(Target(range_m=50, az_deg=45 + 89), cfg) is not None


def test_element_pattern_45deg_is_minus_2p5_db():
    cfg = RadarConfig.default()
    assert 10 * np.log10(element_gain_lin(45.0, cfg)) == pytest.approx(-2.5, abs=1e-9)
    assert element_gain_lin(0.0, cfg) == pytest.approx(1.0)
    assert element_gain_lin(95.0, cfg) == 0.0


def test_face_rotation():
    cfg = RadarConfig.default()
    az_rel, el, u = face_direction(Target(range_m=50, az_deg=45.0, el_deg=10.0), cfg)
    assert az_rel == pytest.approx(0.0)
    assert el == pytest.approx(10.0)
    assert np.linalg.norm(u) == pytest.approx(1.0)
    az_rel, _, u = face_direction(Target(range_m=50, az_deg=60.0), cfg)
    assert az_rel == pytest.approx(15.0)
    assert u[0] == pytest.approx(np.sin(np.radians(15.0)))
    # the other face sees the same target at +105 deg: behind it
    other = dataclasses.replace(cfg, array=dataclasses.replace(cfg.array, face_index=0))
    assert face_direction(Target(range_m=50, az_deg=60.0), other) is None


def test_array_positions():
    cfg = RadarConfig.default()
    x = rx_positions(cfg)
    assert x.shape == (8, 3)
    assert x[:, 0] == pytest.approx((np.arange(8) - 3.5) * cfg.waveform.wavelength_m / 2)
    z = tx_positions(cfg)
    assert z[1, 2] - z[0, 2] == pytest.approx(cfg.waveform.wavelength_m)


def test_wall_rcs_sums_to_total():
    pts = wall_clutter(120.0, 20.0, 5.0, 0.0, 1000.0, 40, seed=3)
    assert len(pts) == 40
    assert sum(t.rcs_m2 for t in pts) == pytest.approx(1000.0)
    assert all(t.velocity_mps == 0.0 for t in pts)
    assert all(15.0 <= t.az_deg <= 25.0 for t in pts)
    assert len({t.phase_rad for t in pts}) == 40
    assert pts == wall_clutter(120.0, 20.0, 5.0, 0.0, 1000.0, 40, seed=3)


@pytest.mark.parametrize("kwargs", [
    {"range_m": 0.0, "az_deg": 0.0},
    {"range_m": -5.0, "az_deg": 0.0},
    {"range_m": 10.0, "az_deg": 0.0, "el_deg": 95.0},
    {"range_m": 10.0, "az_deg": 0.0, "rcs_m2": -1.0},
    {"range_m": 10.0, "az_deg": 0.0, "rcs_model": "swerling9"},
    {"range_m": float("nan"), "az_deg": 0.0},
])
def test_invalid_target_raises_scenario_error(kwargs):
    with pytest.raises(ScenarioError):
        Target(**kwargs)


def test_swerling1_mean_is_sigma():
    rng = np.random.default_rng(1)
    t = Target(range_m=50, az_deg=0, rcs_m2=0.5, rcs_model="swerling1")
    draws = np.array([draw_rcs(t, rng) for _ in range(20000)])
    assert draws.mean() == pytest.approx(0.5, rel=0.03)
    assert draw_rcs(Target(range_m=50, az_deg=0, rcs_m2=0.5), rng) == 0.5


def test_scene_converts_targets_to_tuple():
    s = Scene(targets=[Target(range_m=10, az_deg=0)])
    assert isinstance(s.targets, tuple)
