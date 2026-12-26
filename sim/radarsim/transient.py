"""IF coupling-network transient at the start of each chirp (AFE_SELECTION.md:46, decision "coupling settling vs window").

The Tx is muted during the down-ramp and the dwell (LO_DESIGN_INPUT.md section 3.2: HSWA2 / GPIO2), so the Tx->Rx
leakage beat is a gated near-DC burst, not a steady tone. The high-passes in front of the ADC turn the burst's
turn-on edge into a decaying exponential that is still there when the ADC window opens 12 us into the ramp.
``frontend.py`` (decision D3) uses the steady-state |H(f)| and cannot show it; this module models it in the time
domain, beside the main pipeline (nothing here is wired into ``simulate_frame``).

Method. The chain is linear and time invariant and the drive repeats every ``n_tx`` chirps (the Tx alternate every chirp),
so its periodic steady state (what the hardware settles to after many chirps) is exact in the frequency domain:
``y = irfft(rfft(u) H(f))`` over ``n_tx`` chirp periods on a grid of ``oversample`` x the ADC rate
(``periodic_steady_state``; the test compares it with the closed form of a gated burst through one pole). The drive ``u``
is the mixer output:

1. the leakage of the active Tx, ``g_k A cos(phi + phi_k + 2 pi tau f_LO(t))`` with tau = f_b / S, while Tx k is on.
   f_LO(t) follows the ramp program (LO_DESIGN_INPUT.md section 3.2): up-ramp over ``t_ramp``, linear down-ramp over
   ``t_down_s``, dwell. On the up-ramp this is the beat ``cos(2 pi f_b t + phi)``; on the retrace and dwell it is not a
   tone. A from the sim's own leakage level (Tx power - isolation + g_if, as in ``beat.py``); g_k, phi_k per Tx
   (``tx_gain``, ``tx_phase_deg``: two Tx antennas couple differently). Each Tx is on from ``t_unmute_s`` to
   ``t_mute_s`` of its own chirp: 0 to the ramp end is the built behaviour (muted over the retrace and dwell); a negative
   ``t_unmute_s`` turns it on that long before its ramp, during the previous chirp's retrace / dwell
   (``gated=False``: on from the previous ramp end, i.e. a Tx is always on);
2. the mixer DC offset from LO self-mixing: a value at the ramp start, a value at the ramp end (linear in between)
   and a value outside the ramp. No data exists: parameters, default 0;
3. a glitch from the HSWA2 at each mute / un-mute edge (opposite signs; parameters, default 0).

All metrics use the total waveform the ADC sees (leakage, DC, glitch): with the Tx gated there is no separate steady
leakage tone, so nothing is subtracted. ``tone_dbfs`` only reports what the steady-state model (``frontend.py``,
``link_budget.py``) would give for comparison.

Chain, with the schematic references (hand-owned sheets, read only; UNVERIFIED = assumed here):

* RF card ``if`` sheet: C201 4.7 nF C0G (47 nF before rev 0.3.9) + R201 1.1 kOhm to VREF_MID, with ~50 Ohm of
  mixer-port source in series (UNVERIFIED) -> 29.4 kHz, tau 5.4 us (2.94 kHz, 54 us before); U200 OPA1611, G = 1 + 90.9/10.0 = 10.1 (the config's x10 is used, as the sim does);
  C202 100 uF (corner ~160-500 Hz, UNVERIFIED) is ignored: it is ~100 x slower than the window; R204 100 Ohm +
  C206 330 pF low-pass (4.8 MHz).
* Carrier ``afe`` sheet: per leg 3.3 nF C0G coupling (C1001, C1002, C1004, C1005, C1007, C1010, C1011, C1013, C1020, C1022, C1025, C1027 on the IF legs; the J3 path is C1004/C1005/C1011/C1013; which pair is a given bench channel is UNVERIFIED, all are identical) against the AFE5801 internal 5 kOhm bias: 9.6 kHz, tau 16.5 us.
* AFE5801 (SLOS591D): register 7[1] INTERNAL_AC_COUPLING, "VGA coupling. 0: AC-coupled. 1: DC-coupled" (register table,
  p. 21); the datasheet gives no corner for the internal high-pass, so ``f_internal_hz`` is a parameter (UNVERIFIED).
  LOW_FREQUENCY_NOISE_SUPPRESSION (1[11], p. 20) moves ADC noise towards fS/2 and adds no deterministic transient.
* VGA gain, AAF (3rd-order Butterworth 7.5 MHz) as in ``frontend.py``.

Everything after the chain reuses the real stages: ``decimate`` FIR, Hann window + range FFT (``range_fft``), and the
zero-Doppler notch (``clutter.remove_static``). Levels are in dBFS of the ADC (peak of a full-scale sine = 0 dBFS);
power per range bin is compared with the thermal + ADC noise per bin from ``frontend.synthesize_if`` and ``adc.digitize``.
"""
from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass

import numpy as np
from scipy.interpolate import CubicSpline

from . import adc as adc_mod
from . import frontend
from .analytic import window_coeffs
from .clutter import remove_static
from .config import C, ConfigError
from .decimate import decimate_float, design_fir
from .range_fft import range_axis_m, range_fft
from .scene import Scene


@dataclass(frozen=True)
class TransientConfig:
    """Drive and coupling-network parameters. Voltages are at the mixer IF port (before C201)."""
    # leakage
    isolation_db: float = 50.0          # Tx->Rx isolation (CONCEPT.md: -41 dBm at the LNA for 9 dBm conducted)
    f_beat_hz: float = 1000.0           # beat on the up-ramp, 2 S tau; 0.6-2 kHz
    phase_deg: float = 0.0              # leakage phase at the ramp start (0 = full cosine step when the Tx turns on)
    tx_gain: tuple | None = None        # leakage amplitude per Tx relative to A (None = 1 for every Tx)
    tx_phase_deg: tuple | None = None   # leakage phase offset per Tx (None = 0)
    # Tx on-time per chirp, from the start of its own ramp
    gated: bool = True                  # False: each Tx on from the previous ramp end to its own (no mute at all)
    t_unmute_s: float = 0.0             # Tx on at its ramp start (ASSUMPTION: GPIO2 synchronised); < 0 = earlier
    t_mute_s: float | None = None       # None = end of the up-ramp
    t_down_s: float = 25e-6             # LO down-ramp (LO_DESIGN_INPUT.md section 3.2: 20-25 us), then dwell
    # mixer DC offset (LO self-mixing) and HSWA2 mute glitch: no data, parameters
    dc_ramp_start_v: float = 0.0
    dc_ramp_end_v: float = 0.0
    dc_mute_v: float = 0.0
    glitch_v: float = 0.0
    glitch_s: float = 1e-6
    # RF card (if sheet): C201 / R201, mixer-port source resistance
    c201_f: float = 4.7e-9             # RF rev 0.3.9 (47 nF before)
    r201_ohm: float = 1100.0
    r_source_ohm: float = 50.0          # UNVERIFIED
    # carrier (afe sheet): series C (3.3 nF C0G) into the AFE's 5 kOhm bias
    c_afe_f: float = 3.3e-9
    r_afe_ohm: float = 5000.0
    # AFE5801 register 7[1]: 0 = AC-coupled VGA (internal high-pass), 1 = DC-coupled
    internal_ac_bit: int = 1
    f_internal_hz: float = 10e3         # only for 7[1] = 0; not in SLOS591D. Board 1 (2026-12-26): the AC coupling rings at
                                        # ~33 kHz, zeta ~0.24 (a servo loop, not this first-order model); the bench uses 1
    oversample: int = 4                 # simulation grid = oversample x ADC rate

    def __post_init__(self):
        if self.internal_ac_bit not in (0, 1):
            raise ConfigError(f"transient.internal_ac_bit ({self.internal_ac_bit}) must be 0 or 1")
        for name in ("f_beat_hz", "c201_f", "r201_ohm", "c_afe_f", "r_afe_ohm", "f_internal_hz", "glitch_s", "t_down_s"):
            if not getattr(self, name) > 0:
                raise ConfigError(f"transient.{name} ({getattr(self, name)}) must be > 0")
        if self.oversample < 1:
            raise ConfigError(f"transient.oversample ({self.oversample}) must be >= 1")
        if self.t_unmute_s > 0:
            raise ConfigError(f"transient.t_unmute_s ({self.t_unmute_s}) must be <= 0 (the Tx is on for the whole ramp)")

    @property
    def hpf_rf_hz(self):
        return 1 / (2 * math.pi * self.c201_f * (self.r201_ohm + self.r_source_ohm))

    @property
    def hpf_afe_hz(self):
        return 1 / (2 * math.pi * self.c_afe_f * self.r_afe_ohm)


def _hpf(f, fc):
    jf = 1j * np.asarray(f, dtype=float) / fc
    return jf / (1 + jf)


def chain_response(f_hz, tcfg, cfg):
    """Complex voltage gain from the mixer IF port to the ADC input (preamp and VGA gain included)."""
    r = cfg.receiver
    f = np.asarray(f_hz, dtype=float)
    h = _hpf(f, tcfg.hpf_rf_hz) * r.preamp_gain_v / (1 + 1j * f / r.lpf_rc_hz) * _hpf(f, tcfg.hpf_afe_hz)
    if tcfg.internal_ac_bit == 0:
        h = h * _hpf(f, tcfg.f_internal_hz)
    return h * 10 ** (r.afe_gain / 20) * frontend.aaf_only(f, cfg)


def periodic_steady_state(u, fs_hz, h_of_f):
    """Response of an LTI system to a signal repeating with period ``len(u) / fs_hz``, once it has settled (exact)."""
    u = np.asarray(u, dtype=float)
    f = np.fft.rfftfreq(len(u), 1 / fs_hz)
    return np.fft.irfft(np.fft.rfft(u) * h_of_f(f), n=len(u))


def leak_amplitude_v(tcfg, cfg):
    """Peak of the leakage beat at the mixer IF port: as in ``beat.py`` (Tx power - isolation + g_if into 50 Ohm)."""
    p_dbm = cfg.array.eirp_dbm - cfg.array.tx_gain_dbi - tcfg.isolation_db + cfg.receiver.g_if_db
    return math.sqrt(2) * math.sqrt(10 ** (p_dbm / 10) / 1000 * 50)


def _t_mute(tcfg, cfg):
    return cfg.waveform.t_ramp_s if tcfg.t_mute_s is None else tcfg.t_mute_s


def _t_unmute(tcfg, cfg):
    return _t_mute(tcfg, cfg) - cfg.waveform.t_chirp_s if not tcfg.gated else tcfg.t_unmute_s


def _per_tx(values, n_tx, default):
    v = (default,) * n_tx if values is None else tuple(float(x) for x in values)
    if len(v) != n_tx:
        raise ConfigError(f"transient: per-Tx tuple {values} must have n_tx = {n_tx} entries")
    return np.asarray(v)


def lo_offset_hz(t, tcfg, cfg):
    """LO frequency above the ramp start, f_LO(t) - f_start, for t in one chirp period [0, T)."""
    w = cfg.waveform
    t = np.asarray(t, dtype=float)
    up = w.bandwidth_hz * t / w.t_ramp_s
    down = w.bandwidth_hz * (1 - (t - w.t_ramp_s) / tcfg.t_down_s)
    return np.where(t < w.t_ramp_s, up, np.where(t < w.t_ramp_s + tcfg.t_down_s, down, 0.0))


def mixer_drive(tcfg, cfg):
    """``n_tx`` chirp periods of the mixer-port voltage on the simulation grid -> (t, u, fs_sim)."""
    w, n_tx = cfg.waveform, cfg.array.n_tx
    fs = cfg.adc.fs_hz * tcfg.oversample
    n = int(round(w.t_chirp_s * fs))
    if abs(n / fs - w.t_chirp_s) > 1e-12:
        raise ConfigError("transient: the chirp period is not a whole number of simulation samples")
    if w.t_ramp_s + tcfg.t_down_s > w.t_chirp_s:
        raise ConfigError("transient: up-ramp + down-ramp longer than the chirp period")
    t_mute, t_unmute = _t_mute(tcfg, cfg), _t_unmute(tcfg, cfg)
    if t_mute - t_unmute > w.t_chirp_s + 1e-12:
        raise ConfigError("transient: a Tx on for longer than one chirp period would overlap the next Tx")
    period = n_tx * w.t_chirp_s
    t = np.arange(n_tx * n) / fs
    t_in = np.mod(t, w.t_chirp_s)
    tau = tcfg.f_beat_hz / w.slope_hz_per_s
    phase = math.radians(tcfg.phase_deg) + 2 * math.pi * tau * lo_offset_hz(t_in, tcfg, cfg)
    g, ph = _per_tx(tcfg.tx_gain, n_tx, 1.0), np.radians(_per_tx(tcfg.tx_phase_deg, n_tx, 0.0))
    a = leak_amplitude_v(tcfg, cfg)
    u = np.zeros_like(t)
    for k in range(n_tx):
        rel = np.mod(t - k * w.t_chirp_s - t_unmute, period)          # time since Tx k turned on
        on = rel < t_mute - t_unmute
        u += np.where(on, g[k] * a * np.cos(phase + ph[k]), 0.0)
        t_on = np.mod(k * w.t_chirp_s + t_unmute, period)
        t_off = np.mod(k * w.t_chirp_s + t_mute, period)
        u += tcfg.glitch_v * (np.mod(t - t_off, period) < tcfg.glitch_s)
        u -= tcfg.glitch_v * (np.mod(t - t_on, period) < tcfg.glitch_s)
    ramp = t_in < w.t_ramp_s
    u += np.where(ramp, tcfg.dc_ramp_start_v + (tcfg.dc_ramp_end_v - tcfg.dc_ramp_start_v) * t_in / w.t_ramp_s,
                  tcfg.dc_mute_v)
    return t, u, fs


@dataclass(frozen=True)
class TransientResult:
    tcfg: TransientConfig
    cfg: object
    t: np.ndarray        # simulation grid over n_tx chirp periods (s)
    y: np.ndarray        # periodic steady state at the ADC input (V)
    fs_sim_hz: float

    def spline(self):
        """Callable v(t) (periodic cubic spline over n_tx periods) for jittered sampling."""
        period = self.cfg.array.n_tx * self.cfg.waveform.t_chirp_s
        sp = CubicSpline(np.append(self.t, period), np.append(self.y, self.y[0]), bc_type="periodic")
        return lambda t: sp(np.mod(t, period))

    def adc_window(self, tx=0):
        """ADC samples over the window of a chirp of Tx ``tx`` (volts) -> (t_s, v)."""
        cfg = self.cfg
        step = self.tcfg.oversample
        n_per = int(round(cfg.waveform.t_chirp_s * self.fs_sim_hz))
        i0 = tx * n_per + int(round(cfg.t_adc0_s * cfg.adc.fs_hz)) * step
        idx = i0 + step * np.arange(cfg.n_adc)
        return self.t[idx], self.y[idx]

    def within_ramp(self, tx=0):
        """(t from the ramp start, y) over the up-ramp of a chirp of Tx ``tx``."""
        n_per = int(round(self.cfg.waveform.t_chirp_s * self.fs_sim_hz))
        n_ramp = int(round(self.cfg.waveform.t_ramp_s * self.fs_sim_hz))
        return self.t[:n_ramp], self.y[tx * n_per: tx * n_per + n_ramp]


def simulate_transient(tcfg=None, cfg=None):
    """Periodic steady state of the whole IF chain over n_tx chirp periods."""
    from .config import RadarConfig
    tcfg = TransientConfig() if tcfg is None else tcfg
    cfg = RadarConfig.default() if cfg is None else cfg
    t, u, fs = mixer_drive(tcfg, cfg)
    y = periodic_steady_state(u, fs, lambda f: chain_response(f, tcfg, cfg))
    return TransientResult(tcfg=tcfg, cfg=cfg, t=t, y=y, fs_sim_hz=fs)


def dbfs(v, cfg):
    """Peak level in dBFS (a full-scale sine peak = 0 dBFS); floors at -300."""
    return 20 * np.log10(np.maximum(np.abs(v), 1e-15) / cfg.adc.vfs_peak_v)


# ---- processing through the real stages -----------------------------------------------------------------------

def _one_rx(cfg):
    return dataclasses.replace(cfg, array=dataclasses.replace(cfg.array, n_rx=1))


def process_chirps(x, cfg, blank_s=0.0, fir=None):
    """(n_chirps, n_adc) volts -> complex range spectra (n_chirps, N_fft/2): FIR /8, optional blanking, Hann, FFT.

    ``blank_s`` zeroes the first decimated outputs (ceil(blank_s x fs_dec) of them) before the window: the
    processing-side blanking option (the ADC window is unchanged).
    """
    x = np.atleast_2d(np.asarray(x, dtype=float))
    fir = design_fir(cfg) if fir is None else fir
    dec = decimate_float(x, fir, cfg.decimation.ratio)
    nb = int(math.ceil(blank_s * cfg.fs_dec_hz - 1e-9)) if blank_s > 0 else 0
    dec[:, :nb] = 0.0
    cfg1 = dataclasses.replace(_one_rx(cfg), waveform=dataclasses.replace(cfg.waveform, n_chirps=len(x)))
    return range_fft(dec[None], cfg1)[0]


@dataclass(frozen=True)
class NoiseReference:
    bin_power: np.ndarray    # mean |X_k|^2 per range bin (V^2, same scale as ``process_chirps``)
    adc_rms_dbfs: float      # rms of the noise at the ADC input, dBFS of a full-scale sine's rms (-52 dBFS expected)


def matching_cfg(tcfg, cfg):
    """``cfg`` with the front end's two high-pass corners set from ``tcfg`` (so the noise reference matches the option)."""
    return dataclasses.replace(cfg, receiver=dataclasses.replace(cfg.receiver, hpf_rf_hz=tcfg.hpf_rf_hz,
                                                                 hpf_carrier_hz=tcfg.hpf_afe_hz))


def noise_reference(cfg, n_chirps=64, seed=1, blank_s=0.0):
    """Thermal + ADC noise per range bin from the sim's own front end (no targets, no leakage), one Rx."""
    cfgn = dataclasses.replace(cfg, waveform=dataclasses.replace(cfg.waveform, n_chirps=n_chirps))
    rng = np.random.default_rng(seed)
    v_front = frontend.synthesize_if(Scene(noise=True, seed=seed), cfgn, rng)[0]
    v = adc_mod.digitize(v_front, cfgn, rng).codes * adc_mod.lsb_v(cfgn)
    p = np.mean(np.abs(process_chirps(v, cfgn, blank_s)) ** 2, axis=0)
    rms = math.sqrt(float(np.mean(v_front ** 2)) + adc_mod.added_noise_sigma_v(cfg) ** 2 + adc_mod.lsb_v(cfg) ** 2 / 12)
    return NoiseReference(bin_power=p, adc_rms_dbfs=20 * math.log10(rms / adc_mod.fs_rms_v(cfg)))


def bin_dbfs(power, cfg):
    """Power per range bin as the dBFS of the tone that would give it: A = 2 |X| / sum(w)."""
    w = window_coeffs(cfg.processing.range_window, cfg.n_dec)
    return 20 * np.log10(2 * np.sqrt(np.maximum(power, 1e-300)) / w.sum() / cfg.adc.vfs_peak_v)


def chirp_stack(res, cfg, sigma_amp=0.0, sigma_t_s=0.0, n_chirps=None, seed=1):
    """(n_chirps, n_adc) ADC samples, one row per chirp; chirp m is a chirp of Tx m % n_tx.

    The waveform repeats every n_tx chirps; each chirp is scaled by (1 + amplitude jitter) and sampled at t + timing
    jitter (both normal, per chirp; the jitter of the leakage, DC and glitch against the ADC clock).
    """
    n_chirps = cfg.waveform.n_chirps if n_chirps is None else n_chirps
    n_tx = cfg.array.n_tx
    rng = np.random.default_rng(seed)
    gain = 1 + sigma_amp * rng.standard_normal(n_chirps)
    windows = [res.adc_window(k) for k in range(n_tx)]
    tx = np.arange(n_chirps) % n_tx
    if sigma_t_s == 0:
        return gain[:, None] * np.stack([windows[k][1] for k in tx])
    sp = res.spline()
    dt = sigma_t_s * rng.standard_normal(n_chirps)
    return gain[:, None] * sp(np.stack([windows[k][0] for k in tx]) + dt[:, None])


def notch_residual(res, cfg, sigma_amp=0.0, sigma_t_s=0.0, n_chirps=64, seed=1, blank_s=0.0):
    """Per-bin power before and after the zero-Doppler notch -> (raw, residual), each mean |X|^2 over chirps."""
    x = chirp_stack(res, cfg, sigma_amp, sigma_t_s, n_chirps, seed)
    cube = process_chirps(x, cfg, blank_s)
    cfgn = dataclasses.replace(cfg, waveform=dataclasses.replace(cfg.waveform, n_chirps=n_chirps))
    out = remove_static(cube[None], cfgn, np.arange(n_chirps) % cfg.array.n_tx)[0]
    return np.mean(np.abs(cube) ** 2, axis=0), np.mean(np.abs(out) ** 2, axis=0)


def jitter_limit(res, cfg, noise, kind="amplitude", blank_s=0.0, n_chirps=64, seed=1):
    """Jitter at which the notch residual in the worst range bin equals the noise per bin (sigma, 1 = 100 % / seconds).

    The residual power grows as sigma^2 for small jitter (checked by the tests), so one reference run scales exactly.
    """
    ref = 1e-3 if kind == "amplitude" else 1e-9
    kw = {"sigma_amp": ref} if kind == "amplitude" else {"sigma_t_s": ref}
    _, resid = notch_residual(res, cfg, n_chirps=n_chirps, seed=seed, blank_s=blank_s, **kw)
    worst = float(np.max(resid / noise.bin_power))
    return math.inf if worst <= 0 else ref / math.sqrt(worst)


def resolution_m(cfg, blank_s=0.0):
    """Rayleigh range resolution c / (2 S T_eff), T_eff = the decimated record length (after blanking)."""
    nb = int(math.ceil(blank_s * cfg.fs_dec_hz - 1e-9)) if blank_s > 0 else 0
    t_eff = (cfg.n_dec - nb) / cfg.fs_dec_hz
    return C / (2 * cfg.waveform.slope_hz_per_s * t_eff)


def with_window_start(cfg, t_start_s):
    """Same config with the ADC window opening at ``t_start_s`` and still ending with the up-ramp."""
    w = cfg.waveform
    end = w.t_win_start_s + w.t_win_len_s
    return dataclasses.replace(cfg, waveform=dataclasses.replace(w, t_win_start_s=t_start_s, t_win_len_s=end - t_start_s))


def level_vs_time(res, t_us, tx=0):
    """|y| in dBFS at the given times from the ramp start (chirp of Tx ``tx``)."""
    t, y = res.within_ramp(tx)
    idx = np.clip(np.rint(np.asarray(t_us) * 1e-6 * res.fs_sim_hz).astype(int), 0, len(y) - 1)
    return dbfs(y[idx], res.cfg)


@dataclass(frozen=True)
class Summary:
    start_dbfs: float           # largest |y| over the Tx at the first ADC sample of the window
    peak_dbfs: float            # largest |y| over the window (> 0: the ADC clips)
    rms_dbfs: float             # rms over the window, dBFS of a full-scale sine's rms
    tone_dbfs: float            # what the steady-state model (frontend.py, link_budget.py) gives for the leakage
    noise_rms_dbfs: float       # thermal + ADC noise rms at the ADC input
    peak_bin_db_re_noise: float # worst range bin of one chirp vs the noise per bin
    peak_bin_range_m: float
    notched_peak_db_re_noise: float   # same after the zero-Doppler notch with the given jitter
    notched_extent_m: float     # farthest range bin where that residual is above the noise (0: nowhere)
    resolution_m: float


def evaluate(tcfg=None, cfg=None, noise=None, sigma_amp=0.0, sigma_t_s=0.0, blank_s=0.0, n_chirps=64, seed=1):
    """Numbers for one configuration: dBFS at the window start and across it, per-bin effect, what the notch leaves."""
    from .config import RadarConfig
    tcfg = TransientConfig() if tcfg is None else tcfg
    cfg = RadarConfig.default() if cfg is None else cfg
    res = simulate_transient(tcfg, cfg)
    noise = noise_reference(matching_cfg(tcfg, cfg), seed=seed, blank_s=blank_s) if noise is None else noise
    win = np.stack([res.adc_window(k)[1] for k in range(cfg.array.n_tx)])
    raw, resid = notch_residual(res, cfg, sigma_amp, sigma_t_s, n_chirps, seed, blank_s)
    ratio = 10 * np.log10(np.maximum(raw, 1e-300) / noise.bin_power)
    kpk = int(np.argmax(ratio))
    ratio_n = 10 * np.log10(np.maximum(resid, 1e-300) / noise.bin_power)
    tone = abs(chain_response(tcfg.f_beat_hz, tcfg, cfg)) * leak_amplitude_v(tcfg, cfg)
    return Summary(
        start_dbfs=float(dbfs(np.max(np.abs(win[:, 0])), cfg)),
        peak_dbfs=float(dbfs(np.max(np.abs(win)), cfg)),
        rms_dbfs=float(20 * np.log10(max(np.sqrt(np.mean(win ** 2)), 1e-15) / adc_mod.fs_rms_v(cfg))),
        tone_dbfs=float(dbfs(tone, cfg)),
        noise_rms_dbfs=noise.adc_rms_dbfs,
        peak_bin_db_re_noise=float(ratio[kpk]),
        peak_bin_range_m=float(range_axis_m(cfg)[kpk]),
        notched_peak_db_re_noise=float(np.max(ratio_n)),
        notched_extent_m=float(range_axis_m(cfg)[np.nonzero(ratio_n > 0)[0][-1]]) if np.any(ratio_n > 0) else 0.0,
        resolution_m=resolution_m(cfg, blank_s),
    )
