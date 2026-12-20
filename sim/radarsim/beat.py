"""Noise-free IF beat tones before the analog filters.

For each scatterer and Rx the generator yields the instantaneous phase per (chirp, sample) and the beat frequency
per chirp, so the front end can apply H(f_beat) per tone (frontend.py).

Dechirp model, Tx i = tx_of_chirp[m], Rx n, absolute time t_abs = t_offset + m T_c + t (t from the ramp start):

    tau(t_abs) = [2 (R0 + v t_abs) - u . (p_tx,i + p_rx,n)] / c        (far field)
    phi        = 2 pi (f_start tau + S tau t - S tau^2 / 2) + phi_target

so Doppler, range migration within the frame and the per-element (Rx) and per-Tx phase are all inside phi.
f_b = S tau + 2 v / lambda, taken at the window centre of each chirp.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import analytic
from .config import C
from .scene import leakage_arrays, rx_positions, tx_positions


@dataclass
class ToneBlock:
    rx: int
    v_rms: float                  # rms volts at the mixer IF port (50 ohm)
    phase: np.ndarray             # (n_chirps, n_adc) radians
    f_beat: np.ndarray            # (n_chirps,) Hz at the window centre
    weight: np.ndarray | None = None   # (n_chirps,) per-chirp amplitude factor (None = 1)
    kind: str = "target"


def _v_rms_from_dbm(p_dbm):
    return math.sqrt(10 ** (p_dbm / 10) / 1000 * 50)


def beat_tones(resolved, leakage, cfg, t_fast, t_offset_s=0.0):
    """Yield one ToneBlock per (scatterer, Rx); leakage yields one block per (Tx, Rx), active on that Tx's chirps."""
    w = cfg.waveform
    n_chirps, n_tx = w.n_chirps, cfg.array.n_tx
    tx_of_chirp = np.arange(n_chirps) % n_tx
    t_chirp0 = t_offset_s + np.arange(n_chirps) * w.t_chirp_s
    t_abs = t_chirp0[:, None] + t_fast[None, :]
    t_mid = 0.5 * (t_fast[0] + t_fast[-1])
    p_rx, p_tx = rx_positions(cfg), tx_positions(cfg)
    s, f0, lam = w.slope_hz_per_s, w.f_start_hz, w.wavelength_m

    def phase_of(tau):
        return 2 * math.pi * (f0 * tau + s * tau * t_fast[None, :] - s * tau ** 2 / 2)

    for rt in resolved:
        tgt = rt.target
        pr_dbm = analytic.received_power_dbm(tgt, cfg, rcs_m2=rt.rcs_m2)
        if not math.isfinite(pr_dbm):
            continue
        v_rms = _v_rms_from_dbm(pr_dbm + cfg.receiver.g_if_db)
        tx_term = (p_tx[tx_of_chirp] @ rt.u)[:, None]
        two_way = 2 * (tgt.range_m + tgt.velocity_mps * t_abs) - tx_term
        two_way_mid = 2 * (tgt.range_m + tgt.velocity_mps * (t_chirp0 + t_mid)) - tx_term[:, 0]
        for rx in range(cfg.array.n_rx):
            rx_term = float(p_rx[rx] @ rt.u)
            phase = phase_of((two_way - rx_term) / C) + rt.phase_rad
            f_beat = s * (two_way_mid - rx_term) / C + 2 * tgt.velocity_mps / lam
            yield ToneBlock(rx, v_rms, phase, f_beat)

    if leakage is not None:
        iso, delay, ph0 = leakage_arrays(leakage, cfg)
        p_tx_dbm = cfg.array.eirp_dbm - cfg.array.tx_gain_dbi   # conducted Tx power, as in link_budget.py
        for tx in range(n_tx):
            on = (tx_of_chirp == tx).astype(float)
            for rx in range(cfg.array.n_rx):
                tau = np.full((n_chirps, 1), delay[tx, rx])
                phase = np.broadcast_to(phase_of(tau[:1]) + ph0[tx, rx], (n_chirps, len(t_fast)))
                f_beat = np.full(n_chirps, s * delay[tx, rx])
                v_rms = _v_rms_from_dbm(p_tx_dbm - iso[tx, rx] + cfg.receiver.g_if_db)
                yield ToneBlock(rx, v_rms, phase, f_beat, weight=on, kind="leakage")
