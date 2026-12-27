import copy
import dataclasses
import importlib.util
from pathlib import Path

import numpy as np
import pytest

from conftest import make_cfg
from radarsim import Leakage, Scene, Target, process_frame, simulate_frame, wall_clutter
from radarsim import analytic
from radarsim.pipeline import detections_to_array

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _scene(cfg, drones=True, wall=True, leakage=True, seed=7):
    face = cfg.array.face_boresight_deg
    targets = ()
    if wall:
        targets += wall_clutter(30.0, face + 20.0, 6.0, 0.0, 1000.0, 20, seed=4)
    if drones:
        targets += (Target(range_m=60.0, az_deg=face - 10.0, el_deg=5.0, velocity_mps=8.0, rcs_m2=0.05, phase_rad=0.4),
                    Target(range_m=120.0, az_deg=face + 25.0, el_deg=-3.0, velocity_mps=-12.0, rcs_m2=0.2, phase_rad=2.0))
    return Scene(targets=targets, leakage=Leakage() if leakage else None, noise=True, seed=seed)


def _match(dets, rng_m, v, az, el, cfg):
    from radarsim.analytic import range_bin_m
    res_v = analytic.velocity_resolution_mps(cfg)
    return [d for d in dets if abs(d.range_m - rng_m) <= range_bin_m(cfg) + 0.1 and abs(d.velocity_mps - v) <= res_v * 1.01
            and abs(d.az_deg - az) <= 1.0 and abs(d.el_deg - el) <= 2.0]


def test_end_to_end_detection_list():
    cfg = make_cfg(64)
    fr = simulate_frame(_scene(cfg), cfg)
    prod = process_frame(fr, cfg)
    face = cfg.array.face_boresight_deg
    # range is measured with the range-Doppler offset v f_c / S (0.04 m at 8 m/s): well inside one bin
    assert len(_match(prod.detections, 60.0, 8.0, face - 10.0, 5.0, cfg)) == 1
    assert len(_match(prod.detections, 120.0, -12.0, face + 25.0, -3.0, cfg)) == 1
    assert len(prod.detections) <= 3                       # the two drones, at most one stray alarm (Pfa is approximate)
    assert all(abs(d.range_m - 30.0) > 5.0 for d in prod.detections)
    d = prod.detections[0]
    assert d.snr_db >= prod.detections[1].snr_db
    assert np.isfinite([d.snr_db, d.snr_nci_db, d.u, d.az_face_deg]).all()
    arr = detections_to_array(prod.detections)
    assert arr.shape == (2,) and arr["range_bin"][0] == d.range_bin
    # the wall and the leakage are far above the noise before the notch: it is the notch that removes them
    raw = process_frame(fr, dataclasses.replace(cfg, processing=dataclasses.replace(cfg.processing, clutter="none")))
    assert raw.rd_power[cfg.n_dop // 2].max() > 1e4 * np.median(prod.rd_power)


def test_hovering_drone_is_notched():
    cfg = make_cfg(64)
    still = Target(range_m=60.0, az_deg=cfg.array.face_boresight_deg + 5.0, velocity_mps=0.0, rcs_m2=0.2, phase_rad=1.0)
    scene = Scene(targets=(still,), noise=True, seed=3)
    fr = simulate_frame(scene, cfg)
    assert process_frame(fr, cfg).detections == []   # the documented learning point: v = 0 looks like clutter
    none_cfg = dataclasses.replace(cfg, processing=dataclasses.replace(cfg.processing, clutter="none"))
    assert any(abs(d.range_m - 60.0) < 2.0 for d in process_frame(fr, none_cfg).detections)


def test_fixed_pipeline_matches_float():
    cfg = make_cfg(64)
    fixed_cfg = dataclasses.replace(cfg, fixed=dataclasses.replace(cfg.fixed, fir=True, range_fft=True, doppler_fft=True))
    scene = _scene(cfg)
    fl = process_frame(simulate_frame(scene, cfg), cfg)          # same seed: same ADC codes
    fx = process_frame(simulate_frame(scene, fixed_cfg), fixed_cfg)
    assert fx.fixed["range_saturations"] == 0 and fx.fixed["doppler_saturations"] == 0
    assert {(d.range_bin, d.doppler_bin) for d in fl.detections} == {(d.range_bin, d.doppler_bin) for d in fx.detections}
    for a in fl.detections:
        b = next(d for d in fx.detections if (d.range_bin, d.doppler_bin) == (a.range_bin, a.doppler_bin))
        assert b.snr_db == pytest.approx(a.snr_db, abs=0.5)
        assert b.az_deg == pytest.approx(a.az_deg, abs=0.2)


def test_process_frame_does_not_mutate_input():
    cfg = make_cfg(16, fixed={"fir": True, "range_fft": True, "doppler_fft": True})
    fr = simulate_frame(_scene(cfg), cfg)
    before = copy.deepcopy(fr)
    fp = cfg.fingerprint()
    process_frame(fr, cfg)
    assert np.array_equal(fr.decimated, before.decimated) and np.array_equal(fr.decimated_codes, before.decimated_codes)
    assert np.array_equal(fr.adc_codes, before.adc_codes)
    arr = fr.decimated.copy()
    process_frame(arr, make_cfg(16))
    assert np.array_equal(arr, fr.decimated) and cfg.fingerprint() == fp


def test_shape_mismatch_raises_value_error():
    cfg = make_cfg(4)
    with pytest.raises(ValueError, match=r"process_frame: expected shape \(n_rx, n_chirps, n_dec\) = \(8, 4, 446\), got \(8, 4, 100\)"):
        process_frame(np.zeros((8, 4, 100)), cfg)


def test_target_outside_face_not_detected():
    cfg = make_cfg(64)
    face = cfg.array.face_boresight_deg
    mk = lambda az: Scene(targets=(Target(range_m=60.0, az_deg=az, velocity_mps=8.0, rcs_m2=0.5, phase_rad=0.3),),
                          noise=True, seed=5)
    assert process_frame(simulate_frame(mk(face + 20.0), cfg), cfg).detections
    assert process_frame(simulate_frame(mk(face + 130.0), cfg), cfg).detections == []


def test_background_clutter_mode_needs_subtractor():
    cfg = make_cfg(16, processing={"clutter": "background"})
    with pytest.raises(ValueError, match="BackgroundSubtractor"):
        process_frame(np.zeros((8, 16, 446)), cfg)


@pytest.mark.slow
@pytest.mark.parametrize("name", ["01_single_target", "02_drone_vs_wall", "03_adc_bits_sweep", "04_fixed_point"])
def test_examples_smoke(name, tmp_path):
    spec = importlib.util.spec_from_file_location(name, EXAMPLES / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main(["--out", str(tmp_path), "--quick"])
    assert list(tmp_path.glob("*.png")) or name == "04_fixed_point"
    if name == "04_fixed_point":
        assert (tmp_path / "vectors" / "manifest.json").exists() or list(tmp_path.rglob("manifest.json"))


@pytest.mark.slow
def test_example_06_smoke(tmp_path):
    spec = importlib.util.spec_from_file_location("ex06", EXAMPLES / "06_detection_loss.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main(["--out", str(tmp_path), "--quick", "--workers", "1", "--levels", "10:20:10"])
    assert (tmp_path / "pd_vs_snr.png").exists() and (tmp_path / "detection_loss.json").exists()


@pytest.mark.parametrize("value", [0.0, 37 / 2 ** 15])
def test_constant_input_does_not_crash(value):
    # bench host: powered-down AFE channels deliver a constant code (log10(-0.0) in process_frame before 2026-12-27).
    # What is left after clutter removal is floating-point residue, not noise, so CFAR hits on it carry no meaning;
    # the frame must still process and every reported SNR must be finite.
    from radarsim import RadarConfig
    cfg = RadarConfig.bench()
    fr = np.full((cfg.array.n_rx, cfg.waveform.n_chirps, cfg.n_dec), value)
    dets = process_frame(fr, cfg).detections
    assert all(np.isfinite(d.snr_nci_db) for d in dets)
