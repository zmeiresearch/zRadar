"""Configuration of the whole simulator: nested frozen dataclasses.

Every field carries ``metadata={"src": ...}``: either a reference into the repository documents (the value is
copied from there) or ``"ASSUMPTION: ..."`` (nothing in the repository fixes it, override it when the owner
decides). ``RadarConfig.parameter_table()`` turns that into the README table, and a test refuses a field
without a source.

Conventions (the whole package follows them):

* SI units internally, angles in degrees at the public API, dB only at interfaces.
* Global frame: x right, y = system boresight, z up. Azimuth is measured from +y toward +x (positive = right),
  elevation is positive up.
* The face frame is the global frame rotated about z by ``face_boresight_deg``. Rx elements lie on the face
  x' axis at x'_n = (n - (N-1)/2) d. Tx i sits at z_i = i d_tx with x' = 0.
* Radial velocity v = dR/dt, positive = receding. A positive v maps to a positive Doppler bin.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from dataclasses import dataclass, field, replace

C = 3e8  # speed of light as used by link_budget.py (keeps the numbers comparable)


class ConfigError(ValueError):
    """An invalid configuration; the message names the dotted field and the rule."""


def expect_shape(stage, arr, names, dims):
    """Raise the stage's shape-mismatch ValueError: '<stage>: expected shape (names) = (dims), got (shape)'."""
    if tuple(arr.shape) != tuple(dims):
        raise ValueError(f"{stage}: expected shape ({', '.join(names)}) = {tuple(dims)}, got {tuple(arr.shape)}")


def _f(default, src):
    return field(default=default, metadata={"src": src})


# (G_if, G_rf, NF_ssb, AFE gain), copied from link_budget.py MODES:
# G_if = antenna -> mixer IF incl. conversion loss, G_rf = antenna -> mixer RF input.
RF_MODES = {
    "sensitive": (32.9, 40.0, 1.88, 8.0),
    "robust": (11.9, 19.0, 2.02, 26.0),
}
AFE_GAIN_RANGE_DB = (-5.0, 31.0)
AFE_GAIN_STEP_DB = 0.125


def _tuple_or_none(value):
    return None if value is None else tuple(float(v) for v in value)


def _is_pow2(n):
    return n >= 1 and (n & (n - 1)) == 0


@dataclass(frozen=True)
class WaveformConfig:
    f_start_hz: float = _f(5.75e9, "CONCEPT.md:50 (sweep 5.75-5.85 GHz)")
    bandwidth_hz: float = _f(100e6, "CONCEPT.md:50")
    t_ramp_s: float = _f(160e-6, "LO_DESIGN_INPUT.md:68 (160 us up-ramp)")
    t_chirp_s: float = _f(200e-6, "LO_DESIGN_INPUT.md:134 (200 us period, Tx muted in the down-ramp)")
    t_win_start_s: float = _f(12e-6, "LO_DESIGN_INPUT.md:135 (ADC window starts 12 us into the ramp)")
    t_win_len_s: float = _f(148e-6, "LO_DESIGN_INPUT.md:135 (148 us window, 92.5 MHz used)")
    n_chirps: int = _f(256, "CONCEPT.md:52 (256 chirps = 2 Tx x 128)")

    @property
    def slope_hz_per_s(self):
        return self.bandwidth_hz / self.t_ramp_s

    @property
    def f_center_hz(self):
        return self.f_start_hz + self.bandwidth_hz / 2

    @property
    def wavelength_m(self):
        return C / self.f_center_hz

    @property
    def bandwidth_used_hz(self):
        return self.slope_hz_per_s * self.t_win_len_s

    def __post_init__(self):
        for name in ("f_start_hz", "bandwidth_hz", "t_ramp_s", "t_chirp_s", "t_win_len_s"):
            if not getattr(self, name) > 0:
                raise ConfigError(f"waveform.{name} ({getattr(self, name)}) must be > 0")
        if self.t_chirp_s < self.t_ramp_s:
            raise ConfigError(f"waveform.t_chirp_s ({self.t_chirp_s}) must be >= waveform.t_ramp_s ({self.t_ramp_s})")
        if self.t_win_start_s < 0:
            raise ConfigError(f"waveform.t_win_start_s ({self.t_win_start_s}) must be >= 0")
        if self.n_chirps < 1:
            raise ConfigError(f"waveform.n_chirps ({self.n_chirps}) must be >= 1")


@dataclass(frozen=True)
class ArrayConfig:
    n_rx: int = _f(8, "CONCEPT.md:37 (8 Rx columns per face)")
    rx_spacing_m: float | None = _f(None, "CONCEPT.md:37 (None = lambda/2 = 2.59 cm); bench(): lambda, owner 2026-12-03 (panels, likely wider)")
    n_tx: int = _f(2, "CONCEPT.md:40 (2 Tx stacked vertically, TDM)")
    tx_spacing_m: float | None = _f(
        None, "CONCEPT.md:40 (<= lambda); None = lambda, fits the elevation interval below")
    el_min_deg: float = _f(-5.0, "CONCEPT.md section 3, owner 2026-12-03 (elevation interval -5...+55 deg)")
    el_max_deg: float = _f(55.0, "CONCEPT.md section 3, owner 2026-12-03 (elevation interval -5...+55 deg)")
    face_boresights_deg: tuple = _f((-45.0, 45.0), "CONCEPT.md:37 (faces at +-45 deg)")
    face_index: int = _f(1, "ASSUMPTION: the +45 deg face is simulated; one face at a time (clarify answer)")
    scan_loss_45_db: float = _f(2.5, "link_budget.py:83 (-2.5 dB at 45 deg)")
    rx_gain_dbi: float = _f(11.0, "link_budget.py:16 (one Rx column)")
    eirp_dbm: float = _f(14.0, "link_budget.py:16 (ETSI 25 mW)")
    tx_gain_dbi: float = _f(5.0, "link_budget.py:17 (flood Tx)")

    def __post_init__(self):
        object.__setattr__(self, "face_boresights_deg", tuple(float(v) for v in self.face_boresights_deg))
        if self.n_rx < 1:
            raise ConfigError(f"array.n_rx ({self.n_rx}) must be >= 1")
        if self.n_tx < 1:
            raise ConfigError(f"array.n_tx ({self.n_tx}) must be >= 1")
        if not self.face_boresights_deg:
            raise ConfigError("array.face_boresights_deg must name at least one face")
        if not 0 <= self.face_index < len(self.face_boresights_deg):
            raise ConfigError(
                f"array.face_index ({self.face_index}) must be < n_faces ({len(self.face_boresights_deg)})")
        for name in ("rx_spacing_m", "tx_spacing_m"):
            v = getattr(self, name)
            if v is not None and not v > 0:
                raise ConfigError(f"array.{name} ({v}) must be > 0")
        if not -90.0 <= self.el_min_deg < self.el_max_deg <= 90.0:
            raise ConfigError(
                f"array.el_min_deg ({self.el_min_deg}) must be < array.el_max_deg ({self.el_max_deg}), both in [-90, 90]")

    @property
    def n_faces(self):
        return len(self.face_boresights_deg)

    @property
    def face_boresight_deg(self):
        return self.face_boresights_deg[self.face_index]

    @property
    def n_virtual(self):
        return self.n_rx * self.n_tx


@dataclass(frozen=True)
class ReceiverConfig:
    rf_mode: str = _f("sensitive", "link_budget.py:94 (sensitive / robust)")
    afe_gain_db: float | None = _f(None, "AFE5801 VGA -5..+31 dB in 0.125 dB steps (CARRIER_DESIGN_INPUT.md:277); None = mode default")
    image_noise_db: float = _f(3.0, "link_budget.py:43 (real mixer, image-band noise folds in)")
    preamp_gain_v: float = _f(10.0, "link_budget.py:97 (OPA1611 x10)")
    preamp_en_v: float = _f(1.3e-9, "link_budget.py:98, rf_cascade.py:15 (V/rtHz at the preamp input)")
    afe_en_v: float = _f(5.5e-9, "AFE_SELECTION.md:62 (5.5 nV/rtHz at 31 dB); ASSUMPTION: used at every gain (D13)")
    hpf_rf_hz: float = _f(29.4e3, "RF_DESIGN_INPUT.md rev 0.3.9 (1.1 kOhm + ~50 Ohm source / 4.7 nF)")
    hpf_carrier_hz: float = _f(9.6e3, "CARRIER_DESIGN_INPUT.md:279 (3.3 nF / 5 kOhm)")
    lpf_rc_hz: float = _f(4.8e6, "RF_DESIGN_INPUT.md:12 (100 Ohm / 330 pF); link_budget.py uses 5 MHz")
    aaf_hz: float = _f(7.5e6, "CARRIER_DESIGN_INPUT.md:267 (AFE5801 AAF)")
    aaf_order: int = _f(3, "CARRIER_DESIGN_INPUT.md:267 (3rd order)")
    aaf_type: str = _f("butter", "ASSUMPTION: Butterworth; the datasheet gives corner and order only")
    ch_gain_db: tuple | None = _f(None, "ASSUMPTION: per-channel gain error, None = ideal (AFE_SELECTION.md:34 raw <= 1 dB)")
    ch_phase_deg: tuple | None = _f(None, "ASSUMPTION: per-channel phase error, None = ideal (AFE_SELECTION.md:34 raw <= 10 deg)")
    ch_hpf_tol: tuple | None = _f(None, "ASSUMPTION: per-channel HPF corner tolerance, None = 0 (C0G +-5 %, AFE_SELECTION.md:34)")
    tx_gain_db: tuple | None = _f(None, "ASSUMPTION: per-Tx gain error, None = ideal")
    tx_phase_deg: tuple | None = _f(None, "ASSUMPTION: per-Tx phase error, None = ideal")

    def __post_init__(self):
        for name in ("ch_gain_db", "ch_phase_deg", "ch_hpf_tol", "tx_gain_db", "tx_phase_deg"):
            object.__setattr__(self, name, _tuple_or_none(getattr(self, name)))
        if self.rf_mode not in RF_MODES:
            raise ConfigError(f"receiver.rf_mode ({self.rf_mode!r}) must be one of {sorted(RF_MODES)}")
        if self.afe_gain_db is not None:
            lo, hi = AFE_GAIN_RANGE_DB
            if not lo <= self.afe_gain_db <= hi:
                raise ConfigError(f"receiver.afe_gain_db ({self.afe_gain_db}) must be in [{lo}, {hi}]")
        for name in ("hpf_rf_hz", "hpf_carrier_hz", "lpf_rc_hz", "aaf_hz"):
            if not getattr(self, name) > 0:
                raise ConfigError(f"receiver.{name} ({getattr(self, name)}) must be > 0")
        if self.aaf_order < 1:
            raise ConfigError(f"receiver.aaf_order ({self.aaf_order}) must be >= 1")
        if self.aaf_type != "butter":
            raise ConfigError(f"receiver.aaf_type ({self.aaf_type!r}) must be 'butter'")

    @property
    def afe_gain(self):
        """AFE gain in dB, snapped to the 0.125 dB VGA step."""
        g = RF_MODES[self.rf_mode][3] if self.afe_gain_db is None else self.afe_gain_db
        return round(g / AFE_GAIN_STEP_DB) * AFE_GAIN_STEP_DB

    @property
    def g_if_db(self):
        return RF_MODES[self.rf_mode][0]

    @property
    def nf_ssb_db(self):
        return RF_MODES[self.rf_mode][2]


@dataclass(frozen=True)
class AdcConfig:
    fs_hz: float = _f(25e6, "CARRIER_DESIGN_INPUT.md:267 (AFE5801 25 MS/s)")
    bits: int = _f(12, "CARRIER_DESIGN_INPUT.md:276 (12 bit, two's complement)")
    vfs_peak_v: float = _f(1.0, "CARRIER_DESIGN_INPUT.md:267 (2 Vpp differential full scale)")
    snr_dbfs: float | None = _f(66.0, "link_budget.py:100 (AFE5801 66 dBc); None = ideal quantiser")

    def __post_init__(self):
        if not self.fs_hz > 0:
            raise ConfigError(f"adc.fs_hz ({self.fs_hz}) must be > 0")
        if not 4 <= self.bits <= 24:
            raise ConfigError(f"adc.bits ({self.bits}) must be in [4, 24]")
        if not self.vfs_peak_v > 0:
            raise ConfigError(f"adc.vfs_peak_v ({self.vfs_peak_v}) must be > 0")


@dataclass(frozen=True)
class DecimationConfig:
    ratio: int = _f(8, "CONCEPT.md:54 (25 -> 3.125 MS/s)")
    numtaps: int = _f(128, "ASSUMPTION: one 128-tap equiripple FIR (D5); the FPGA plan is CIC + compensation FIR (PROCESSING.md:42)")
    f_pass_hz: float = _f(1.25e6, "ASSUMPTION: passband edge (D5)")
    f_stop_hz: float = _f(1.9e6, "CONCEPT.md:54, PROCESSING.md:22 (>= 60 dB above 1.9 MHz)")
    stop_weight: float = _f(10.0, "ASSUMPTION: remez stopband weight (D5)")
    alignment: str = _f("inside", "D16, owner 2026-12-03 (PROCESSING.md): no raw sample before the 12 us window start ('inside'); 'preroll' lets the FIR reach back to 6.92 us")

    def __post_init__(self):
        if self.ratio < 1:
            raise ConfigError(f"decimation.ratio ({self.ratio}) must be >= 1")
        if self.numtaps < 2:
            raise ConfigError(f"decimation.numtaps ({self.numtaps}) must be >= 2")
        if not 0 < self.f_pass_hz < self.f_stop_hz:
            raise ConfigError(
                f"decimation.f_pass_hz ({self.f_pass_hz}) must be > 0 and below f_stop_hz ({self.f_stop_hz})")
        if self.alignment not in ("preroll", "inside"):
            raise ConfigError(f"decimation.alignment ({self.alignment!r}) must be 'preroll' or 'inside'")


@dataclass(frozen=True)
class ProcessingConfig:
    n_fft_range: int = _f(512, "ASSUMPTION: next power of two above 446 samples (D9)")
    range_window: str = _f("hann", "PROCESSING.md:48, link_budget.py:57 (Hann range window)")
    doppler_window: str = _f("hann", "link_budget.py:57 (Doppler window 1.8 dB)")
    clutter: str = _f("mean", "ASSUMPTION: zero-Doppler notch by mean subtraction per Tx; 'background' = EMA; 'none'")
    bg_alpha: float = _f(0.1, "ASSUMPTION: EMA coefficient of the background subtractor")
    notch_halfwidth: int = _f(1, "ASSUMPTION: Hann spreads the mean-subtraction null over Doppler bins 0, +-1")
    tdm_compensation: bool = _f(True, "CONCEPT.md:52 (TDM-MIMO phase compensation)")
    cfar_guard: tuple = _f((2, 2), "ASSUMPTION: CA-CFAR guard cells (range, Doppler)")
    cfar_train: tuple = _f((8, 4), "ASSUMPTION: CA-CFAR training cells per side (range, Doppler)")
    cfar_pfa: float = _f(1e-6, "CONCEPT.md:64, link_budget.py:57 (Pfa 1e-6)")
    n_beams: int = _f(64, "PROCESSING.md:48-52, CONCEPT.md:64 (64 beams)")
    beamformer: str = _f("fft", "PROCESSING.md:48-52 ('fft' zero-padded DFT or 'steering')")
    angle_taper: tuple = _f(("taylor", 4, 25), "ASSUMPTION: Taylor n=4, -25 dB, consistent with link_budget.py:57 (0.5 dB)")
    channel_cal: tuple | None = _f(None, "per-virtual-channel calibration as (re, im) pairs, from angle.estimate_calibration")
    min_range_m: float | None = _f(None, "ASSUMPTION: no minimum range gate")
    max_range_m: float | None = _f(None, "ASSUMPTION: no maximum range gate")

    def __post_init__(self):
        object.__setattr__(self, "cfar_guard", tuple(int(v) for v in self.cfar_guard))
        object.__setattr__(self, "cfar_train", tuple(int(v) for v in self.cfar_train))
        object.__setattr__(self, "angle_taper", tuple(self.angle_taper))
        if self.channel_cal is not None:
            object.__setattr__(self, "channel_cal", tuple(
                (float(complex(c).real), float(complex(c).imag)) if not isinstance(c, (tuple, list)) else (float(c[0]), float(c[1]))
                for c in self.channel_cal))
        if self.clutter not in ("mean", "none", "background"):
            raise ConfigError(f"processing.clutter ({self.clutter!r}) must be 'mean', 'none' or 'background'")
        if self.beamformer not in ("fft", "steering"):
            raise ConfigError(f"processing.beamformer ({self.beamformer!r}) must be 'fft' or 'steering'")
        for name in ("range_window", "doppler_window"):
            if getattr(self, name) not in ("hann", "hamming", "rect"):
                raise ConfigError(f"processing.{name} ({getattr(self, name)!r}) must be 'hann', 'hamming' or 'rect'")
        if not 0 < self.cfar_pfa < 1:
            raise ConfigError(f"processing.cfar_pfa ({self.cfar_pfa}) must be in (0, 1)")
        if self.n_beams < 2:
            raise ConfigError(f"processing.n_beams ({self.n_beams}) must be >= 2")
        if self.notch_halfwidth < 0:
            raise ConfigError(f"processing.notch_halfwidth ({self.notch_halfwidth}) must be >= 0")
        if len(self.cfar_guard) != 2 or len(self.cfar_train) != 2 or min(self.cfar_guard) < 0 or min(self.cfar_train) < 1:
            raise ConfigError("processing.cfar_guard / cfar_train must be (range, Doppler) pairs, guard >= 0, train >= 1")

    @property
    def cal_array(self):
        import numpy as np
        if self.channel_cal is None:
            return None
        return np.array([complex(re, im) for re, im in self.channel_cal])


@dataclass(frozen=True)
class FixedPointConfig:
    fir: bool = _f(False, "switch: fixed-point FIR decimator")
    range_fft: bool = _f(False, "switch: fixed-point window + range FFT")
    doppler_fft: bool = _f(False, "switch: fixed-point window + Doppler FFT")
    fir_coef_bits: int = _f(18, "PROCESSING.md:81 (18-bit multipliers)")
    fir_acc_bits: int = _f(40, "PROCESSING.md:81 (>= 24-bit accumulators); ASSUMPTION: 40")
    fir_out_bits: int = _f(16, "PROCESSING.md:34 (16-bit UDP samples)")
    fft_data_bits: int = _f(18, "PROCESSING.md:81 (18-bit data path); ASSUMPTION: 18")
    fft_twiddle_bits: int = _f(18, "PROCESSING.md:81; ASSUMPTION: 18")
    window_bits: int = _f(18, "PROCESSING.md:81; ASSUMPTION: 18")
    fft_scaling: object = _f("bfp", "PROCESSING.md:81 (block floating point or per-stage scaling): 'bfp' or a tuple of per-stage shifts")
    rounding: str = _f("half_up", "ASSUMPTION: round half up, (x + 2^(s-1)) >> s (D10)")

    def __post_init__(self):
        if not isinstance(self.fft_scaling, str):
            object.__setattr__(self, "fft_scaling", tuple(int(s) for s in self.fft_scaling))
        elif self.fft_scaling != "bfp":
            raise ConfigError(f"fixed.fft_scaling ({self.fft_scaling!r}) must be 'bfp' or a tuple of shifts")
        if self.rounding not in ("half_up", "truncate"):
            raise ConfigError(f"fixed.rounding ({self.rounding!r}) must be 'half_up' or 'truncate'")
        for name in ("fir_coef_bits", "fir_acc_bits", "fir_out_bits", "fft_data_bits", "fft_twiddle_bits", "window_bits"):
            if not 4 <= getattr(self, name) <= 62:
                raise ConfigError(f"fixed.{name} ({getattr(self, name)}) must be in [4, 62]")
        # int64 headroom: the butterfly product (data x twiddle) and the window product must stay exact
        if self.fft_data_bits + self.fft_twiddle_bits > 62:
            raise ConfigError(
                f"fixed.fft_data_bits ({self.fft_data_bits}) + fixed.fft_twiddle_bits ({self.fft_twiddle_bits}) must be <= 62")
        if max(self.fir_out_bits, self.fft_data_bits) + self.window_bits > 62:
            raise ConfigError(
                f"max(fixed.fir_out_bits, fixed.fft_data_bits) ({max(self.fir_out_bits, self.fft_data_bits)}) "
                f"+ fixed.window_bits ({self.window_bits}) must be <= 62")


@dataclass(frozen=True)
class RadarConfig:
    waveform: WaveformConfig = _f(WaveformConfig(), "see waveform.*")
    array: ArrayConfig = _f(ArrayConfig(), "see array.*")
    receiver: ReceiverConfig = _f(ReceiverConfig(), "see receiver.*")
    adc: AdcConfig = _f(AdcConfig(), "see adc.*")
    decimation: DecimationConfig = _f(DecimationConfig(), "see decimation.*")
    processing: ProcessingConfig = _f(ProcessingConfig(), "see processing.*")
    fixed: FixedPointConfig = _f(FixedPointConfig(), "see fixed.*")

    # ---- derived (L = numtaps, R = ratio) ----
    @property
    def fs_dec_hz(self):
        return self.adc.fs_hz / self.decimation.ratio

    @property
    def n_dec(self):
        fs, r, L = self.adc.fs_hz, self.decimation.ratio, self.decimation.numtaps
        n = self.waveform.t_win_len_s * fs
        if self.decimation.alignment == "inside":
            n -= L - 1
        return int(math.floor(n / r + 1e-9))

    @property
    def n_adc(self):
        return self.n_dec * self.decimation.ratio + self.decimation.numtaps - 1

    @property
    def t_adc0_s(self):
        if self.decimation.alignment == "inside":
            return self.waveform.t_win_start_s
        return self.waveform.t_win_start_s - (self.decimation.numtaps - 1) / self.adc.fs_hz

    @property
    def n_dop(self):
        return self.waveform.n_chirps // self.array.n_tx

    @property
    def rx_spacing(self):
        return self.waveform.wavelength_m / 2 if self.array.rx_spacing_m is None else self.array.rx_spacing_m

    @property
    def tx_spacing(self):
        return self.waveform.wavelength_m if self.array.tx_spacing_m is None else self.array.tx_spacing_m

    def __post_init__(self):
        w, a, r, p = self.waveform, self.array, self.receiver, self.processing
        span = math.sin(math.radians(a.el_max_deg)) - math.sin(math.radians(a.el_min_deg))
        if a.n_tx > 1 and self.tx_spacing * span > w.wavelength_m * (1 + 1e-9):
            raise ConfigError(
                f"array.tx_spacing_m ({self.tx_spacing:.4g}) is too wide for the elevation interval "
                f"[{a.el_min_deg}, {a.el_max_deg}] deg: d_tx (sin el_max - sin el_min) must be <= lambda")
        if w.n_chirps % a.n_tx:
            raise ConfigError(f"waveform.n_chirps ({w.n_chirps}) must be a multiple of array.n_tx ({a.n_tx})")
        if self.n_dec < 1:
            raise ConfigError(f"waveform.t_win_len_s ({w.t_win_len_s}) is too short for the decimator: n_dec = {self.n_dec}")
        tol = 1e-9
        t_end = self.t_adc0_s + (self.n_adc - 1) / self.adc.fs_hz
        if self.t_adc0_s < -tol or t_end > w.t_ramp_s + tol:
            raise ConfigError(
                f"waveform.t_win_len_s ({w.t_win_len_s}): raw ADC span [{self.t_adc0_s:.3e}, {t_end:.3e}] s "
                f"must lie inside the ramp [0, {w.t_ramp_s}] s")
        if p.n_fft_range < self.n_dec:
            raise ConfigError(f"processing.n_fft_range ({p.n_fft_range}) must be >= n_dec ({self.n_dec})")
        for name, n in (("ch_gain_db", a.n_rx), ("ch_phase_deg", a.n_rx), ("ch_hpf_tol", a.n_rx),
                        ("tx_gain_db", a.n_tx), ("tx_phase_deg", a.n_tx)):
            v = getattr(r, name)
            if v is not None and len(v) != n:
                which = "array.n_rx" if name.startswith("ch") else "array.n_tx"
                raise ConfigError(f"receiver.{name} (length {len(v)}) must have length {which} ({n})")
        if p.channel_cal is not None and len(p.channel_cal) != a.n_virtual:
            raise ConfigError(f"processing.channel_cal (length {len(p.channel_cal)}) must have length {a.n_virtual} (n_virtual)")
        if self.fixed.fir and self.adc.bits + self.fixed.fir_coef_bits > self.fixed.fir_acc_bits:
            raise ConfigError(
                f"fixed.fir_acc_bits ({self.fixed.fir_acc_bits}) must be >= adc.bits ({self.adc.bits}) "
                f"+ fixed.fir_coef_bits ({self.fixed.fir_coef_bits}), the width of one FIR product")
        if self.fixed.range_fft and not _is_pow2(p.n_fft_range):
            raise ConfigError(f"processing.n_fft_range ({p.n_fft_range}) must be a power of two when fixed.range_fft is set")
        if self.fixed.doppler_fft and not _is_pow2(w.n_chirps // a.n_tx):
            raise ConfigError(
                f"waveform.n_chirps ({w.n_chirps}) / array.n_tx ({a.n_tx}) must be a power of two when fixed.doppler_fft is set")

    # ---- presets ----
    @classmethod
    def default(cls):
        return cls()

    @classmethod
    def bench(cls):
        """TESTBENCH.md: one Tx, two Rx channels, one face. Rx spacing lambda (owner 2026-12-03): two panels cannot sit at
        lambda/2; set the measured centre distance d (unambiguous angle +-arcsin(lambda / 2d), +-30 deg at lambda)."""
        base = cls()
        return replace(base, array=replace(base.array, n_rx=2, n_tx=1, face_boresights_deg=(0.0,), face_index=0,
                                           rx_spacing_m=base.waveform.wavelength_m))

    @classmethod
    def afe5809(cls):
        """AFE5809 fallback (AFE_SELECTION.md:59): 14 bit, 77 dBFS."""
        base = cls()
        return replace(base, adc=replace(base.adc, bits=14, snr_dbfs=77.0))

    # ---- serialisation ----
    def to_dict(self):
        return dataclasses.asdict(self)

    def fingerprint(self):
        text = json.dumps(self.to_dict(), sort_keys=True, default=str)
        return hashlib.sha256(text.encode()).hexdigest()

    def parameter_table(self):
        return parameter_table(self)


def parameter_table(cfg):
    """(dotted path, value, src) for every leaf field of ``cfg``."""
    rows = []

    def walk(obj, prefix):
        for f in dataclasses.fields(obj):
            value = getattr(obj, f.name)
            if dataclasses.is_dataclass(value):
                walk(value, prefix + f.name + ".")
            else:
                rows.append((prefix + f.name, value, f.metadata["src"]))

    walk(cfg, "")
    return rows
