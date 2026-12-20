import numpy as np
import pytest

from conftest import make_cfg
from radarsim.adc import codes_to_fs, digitize, lsb_v


def _sine(cfg, n=1 << 16, amp=None):
    amp = cfg.adc.vfs_peak_v * (1 - 2.0 ** -cfg.adc.bits) if amp is None else amp
    k = 4001  # coprime with n: every code phase is visited
    return amp * np.sin(2 * np.pi * k * np.arange(n) / n)


def test_clipping_saturates_and_counts():
    cfg = make_cfg(adc={"bits": 8, "snr_dbfs": None})
    v = np.array([-3.0, -1.0, 0.0, 0.5, 0.999, 1.0, 3.0])
    res = digitize(v, cfg, np.random.default_rng(0))
    assert res.codes.tolist() == [-128, -128, 0, 64, 127, 127, 127]
    assert res.clip_count == 4  # -3 and 3, plus 0.999 and 1.0 which round to +128 (-1.0 is exactly -128, in range)
    assert res.clip_fraction == pytest.approx(4 / 7)


def test_twos_complement_range():
    for bits in (8, 12, 14):
        cfg = make_cfg(adc={"bits": bits, "snr_dbfs": None})
        res = digitize(np.linspace(-5, 5, 2001), cfg, np.random.default_rng(0))
        assert res.codes.min() == -(2 ** (bits - 1))
        assert res.codes.max() == 2 ** (bits - 1) - 1
        assert res.codes.dtype == np.int32
    assert codes_to_fs(np.array([-2048, 2047]), 12).tolist() == [-1.0, 2047 / 2048]


@pytest.mark.parametrize("bits", [10, 12, 14])
def test_ideal_quantizer_snr_6p02n_plus_1p76(bits):
    cfg = make_cfg(adc={"bits": bits, "snr_dbfs": None})
    v = _sine(cfg)
    q = digitize(v, cfg, np.random.default_rng(0)).codes * lsb_v(cfg)
    snr = 10 * np.log10(np.mean(v ** 2) / np.mean((q - v) ** 2))
    assert snr == pytest.approx(6.02 * bits + 1.76, abs=0.3)


def test_snr_spec_noise_floor():
    cfg = make_cfg()  # AFE5801: 12 bit, 66 dBFS
    v = _sine(cfg)
    q = digitize(v, cfg, np.random.default_rng(1)).codes * lsb_v(cfg)
    snr = 10 * np.log10(np.mean(v ** 2) / np.mean((q - v) ** 2))
    assert snr == pytest.approx(66.0, abs=0.3)
