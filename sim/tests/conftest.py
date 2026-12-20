import dataclasses

import numpy as np
import pytest

from radarsim.config import RadarConfig


def make_cfg(n_chirps=16, base=None, **sections):
    """Default config reduced to ``n_chirps`` chirps, with section overrides: make_cfg(adc={"bits": 16})."""
    cfg = RadarConfig.default() if base is None else base
    waveform = dataclasses.replace(cfg.waveform, n_chirps=n_chirps)
    changes = {"waveform": waveform}
    for name, values in sections.items():
        changes[name] = dataclasses.replace(getattr(cfg if name != "waveform" else waveform, name), **values)
    return dataclasses.replace(cfg, **changes)


def fit_tone(x, ref_phase):
    """Least-squares fit x = A cos(ref_phase + delta); returns (A, delta)."""
    c, s = np.cos(ref_phase), np.sin(ref_phase)
    m = np.array([[c @ c, c @ s], [c @ s, s @ s]])
    a, b = np.linalg.solve(m, [x @ c, x @ s])
    return float(np.hypot(a, b)), float(np.arctan2(-b, a))


@pytest.fixture
def cfg16():
    return make_cfg(16)


def clean_cfg(n_chirps=4, **sections):
    """Near-ideal digitiser (24 bit, no ADC noise floor) so noise-free tests see only the algorithm."""
    sections.setdefault("adc", {"bits": 24, "snr_dbfs": None})
    return make_cfg(n_chirps, **sections)


def decimated(scene, cfg, **kw):
    from radarsim.simulate import simulate_frame
    return simulate_frame(scene, cfg, **kw)
