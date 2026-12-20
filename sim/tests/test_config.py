import dataclasses

import pytest

from radarsim.config import ConfigError, RadarConfig


def test_default_derived_values():
    cfg = RadarConfig.default()
    assert cfg.n_dec == 446
    assert cfg.n_adc == 3695
    assert cfg.t_adc0_s == pytest.approx(12e-6)
    assert cfg.waveform.slope_hz_per_s == pytest.approx(6.25e11)
    assert cfg.waveform.wavelength_m == pytest.approx(3e8 / 5.8e9)
    assert 2 * cfg.waveform.slope_hz_per_s / 3e8 == pytest.approx(4166.7, abs=0.1)
    assert cfg.fs_dec_hz == pytest.approx(3.125e6)
    preroll = dataclasses.replace(
        cfg, decimation=dataclasses.replace(cfg.decimation, alignment="preroll"))
    assert preroll.n_dec == 462
    assert preroll.t_adc0_s == pytest.approx(6.92e-6)


def _bad(**sections):
    def build():
        base = RadarConfig.default()
        kwargs = {sec: dataclasses.replace(getattr(base, sec), **changes) for sec, changes in sections.items()}
        return dataclasses.replace(base, **kwargs)
    return build


@pytest.mark.parametrize("make, field", [
    (_bad(waveform={"n_chirps": 255}), "waveform.n_chirps"),
    (_bad(waveform={"t_win_len_s": 160e-6}), "waveform.t_win_len_s"),
    (_bad(processing={"n_fft_range": 256}), "processing.n_fft_range"),
    (_bad(adc={"bits": 2}), "adc.bits"),
    (_bad(receiver={"afe_gain_db": 40.0}), "receiver.afe_gain_db"),
    (_bad(receiver={"ch_phase_deg": (0.0, 1.0, 2.0)}), "receiver.ch_phase_deg"),
    (_bad(array={"face_index": 5}), "array.face_index"),
    (_bad(receiver={"rf_mode": "nope"}), "receiver.rf_mode"),
    (_bad(decimation={"alignment": "late"}), "decimation.alignment"),
])
def test_invalid_configs_raise_named_config_error(make, field):
    with pytest.raises(ConfigError) as exc:
        make()
    assert field in str(exc.value)


def test_fixed_fft_requires_power_of_two():
    base = RadarConfig.default()
    with pytest.raises(ConfigError, match="waveform.n_chirps"):
        dataclasses.replace(
            base,
            waveform=dataclasses.replace(base.waveform, n_chirps=96),
            fixed=dataclasses.replace(base.fixed, doppler_fft=True))


@pytest.mark.parametrize("fixed", [
    {"fft_data_bits": 40, "fft_twiddle_bits": 32},
    {"fft_data_bits": 40, "window_bits": 40},
    {"fir_out_bits": 40, "window_bits": 30},
])
def test_fixed_widths_that_overflow_int64_raise(fixed):
    base = RadarConfig.default()
    with pytest.raises(ConfigError, match="fixed."):
        dataclasses.replace(base, fixed=dataclasses.replace(base.fixed, **fixed))


def test_fixed_fir_product_must_fit_accumulator():
    base = RadarConfig.default()
    with pytest.raises(ConfigError, match="fixed.fir_acc_bits"):
        dataclasses.replace(
            base, adc=dataclasses.replace(base.adc, bits=24),
            fixed=dataclasses.replace(base.fixed, fir=True))


def _walk(obj, prefix=""):
    for f in dataclasses.fields(obj):
        yield prefix + f.name, f
        value = getattr(obj, f.name)
        if dataclasses.is_dataclass(value):
            yield from _walk(value, prefix + f.name + ".")


def test_every_field_has_src_metadata():
    fields = list(_walk(RadarConfig.default()))
    assert len(fields) > 60
    for path, f in fields:
        assert f.metadata.get("src"), path


def test_presets():
    bench = RadarConfig.bench()
    assert (bench.array.n_rx, bench.array.n_tx, bench.array.n_faces) == (2, 1, 1)
    assert bench.array.n_virtual == 2
    afe = RadarConfig.afe5809()
    assert (afe.adc.bits, afe.adc.snr_dbfs) == (14, 77.0)


def test_fingerprint_stable_and_sensitive():
    a, b = RadarConfig.default(), RadarConfig.default()
    assert a.fingerprint() == b.fingerprint()
    assert a == b and hash(a) == hash(b)
    c = dataclasses.replace(a, adc=dataclasses.replace(a.adc, bits=13))
    assert c.fingerprint() != a.fingerprint()
    assert RadarConfig.default().to_dict()["adc"]["bits"] == 12


def test_parameter_table_lists_every_leaf_with_source():
    rows = RadarConfig.default().parameter_table()
    paths = [r[0] for r in rows]
    assert "adc.bits" in paths and "waveform.f_start_hz" in paths
    assert all(r[2] for r in rows)
    assert any(r[2].startswith("ASSUMPTION") for r in rows)
