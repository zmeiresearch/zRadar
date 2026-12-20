"""Digital beamforming: azimuth from the Rx array, elevation from the Tx phase, calibration helpers.

Cone angle: a horizontal uniform linear array measures the direction cosine u = cos(el) sin(az), not the azimuth.
The elevation from the Tx phase comes first and az = arcsin(u / cos(el)) corrects for it (az_from_u).
"""
from __future__ import annotations

import math

import numpy as np
from scipy.signal.windows import taylor

from .scene import rx_positions, tx_positions


def _positions(cfg):
    return rx_positions(cfg)[:, 0], tx_positions(cfg)[:, 2]


def steering_vector(u_x, cfg):
    """a_n = exp(-j 2 pi u x_n / lambda) for the Rx elements (matches the phase the beat model produces)."""
    x, _ = _positions(cfg)
    return np.exp(-2j * math.pi * u_x * x / cfg.waveform.wavelength_m)


def taper_weights(cfg, taper=True):
    n = cfg.array.n_rx
    if not taper or cfg.processing.angle_taper is None or n < 3:
        return np.ones(n)
    kind, nbar, sll = cfg.processing.angle_taper
    if kind != "taylor":
        raise ValueError(f"angle_taper kind {kind!r} must be 'taylor'")
    return taylor(n, nbar=int(nbar), sll=float(sll))


def beam_value(snapshot_rx, u, cfg, taper=True):
    """Complex beam output b(u) = sum_n w_n x_n exp(+j 2 pi u x_n / lambda)."""
    x, _ = _positions(cfg)
    w = taper_weights(cfg, taper)
    return np.sum(w * np.asarray(snapshot_rx) * np.exp(2j * math.pi * u * x / cfg.waveform.wavelength_m), axis=-1)


def beam_spectrum(snapshot_rx, cfg, taper=True):
    """(u_grid, power) of ``n_beams`` beams.

    ``fft``: b_k = sum_n x_n exp(+j 2 pi k n / n_beams) = n_beams ifft(zero-padded snapshot): the conjugate of the
    steering phase, so positive u peaks at positive k (a plain fft would mirror the azimuth). u_k = k lambda /
    (n_beams d); beams with |u_k| > 1 are invisible and dropped. ``steering``: n_beams beams uniform in u over the
    face's +-90 degrees.
    """
    snap = np.asarray(snapshot_rx, dtype=complex)
    nb = cfg.processing.n_beams
    if cfg.processing.beamformer == "fft":
        xw = snap * taper_weights(cfg, taper)
        pad = np.zeros(nb, dtype=complex)
        pad[: len(xw)] = xw
        b = np.fft.fftshift(nb * np.fft.ifft(pad))
        k = np.arange(nb) - nb // 2
        u = k * cfg.waveform.wavelength_m / (nb * cfg.rx_spacing)
        vis = np.abs(u) <= 1.0 + 1e-12
        return u[vis], np.abs(b[vis]) ** 2
    u = np.linspace(-1.0, 1.0, nb)
    return u, np.array([abs(beam_value(snap, uk, cfg, taper)) ** 2 for uk in u])


def estimate_u(snapshot_rx, cfg, taper=True):
    """Direction cosine of the strongest beam, refined by a parabola through the dB spectrum around the peak.

    A 2-D snapshot (n_tx, n_rx) sums the beam powers of the rows (a non-coherent combination over Tx).
    """
    snap = np.atleast_2d(np.asarray(snapshot_rx, dtype=complex))
    power = 0.0
    for row in snap:
        u, p = beam_spectrum(row, cfg, taper)
        power = power + p
    k = int(np.argmax(power))
    if 0 < k < len(u) - 1 and power[k - 1] > 0 and power[k + 1] > 0 and power[k] > 0:
        y0, y1, y2 = (10 * np.log10(power[k + j]) for j in (-1, 0, 1))
        den = y0 - 2 * y1 + y2
        delta = 0.5 * (y0 - y2) / den if den < 0 else 0.0
        return float(u[k] + delta * (u[1] - u[0]))
    return float(u[k])


def estimate_elevation(beams_per_tx, cfg):
    """el = arcsin(-dphi lambda / (2 pi d_tx)) from the Tx-to-Tx beam phase; LS slope for n_tx > 2; NaN for one Tx.

    The phase only fixes sin(el) modulo lambda / d_tx (= 1 at d_tx = lambda, a 60 deg span around the horizon). The
    result is placed in the configured interval [el_min_deg, el_max_deg] (-5...+55 deg, owner 2026-12-03) by wrapping
    around the interval centre in sin(el); a return from outside the interval (e.g. a ground-bounce image below the
    horizon) aliases into it.
    """
    b = np.asarray(beams_per_tx, dtype=complex)
    if len(b) < 2:
        return float("nan")
    lam, d = cfg.waveform.wavelength_m, cfg.tx_spacing
    if len(b) == 2:
        dphi = np.angle(b[1] * np.conj(b[0]))
    else:
        phase = np.unwrap(np.angle(b * np.conj(b[0])))
        i = np.arange(len(b))
        dphi = np.sum(i * phase) / np.sum(i * i)
    s = -dphi * lam / (2 * math.pi * d)
    a, period = cfg.array, lam / d
    s_c = (math.sin(math.radians(a.el_min_deg)) + math.sin(math.radians(a.el_max_deg))) / 2
    s = s_c + (s - s_c + period / 2) % period - period / 2
    return math.degrees(math.asin(float(np.clip(s, -1.0, 1.0))))


def az_from_u(u_x, el_deg):
    """Azimuth from the direction cosine and the elevation (el = NaN is treated as 0)."""
    el = 0.0 if not np.isfinite(el_deg) else el_deg
    return math.degrees(math.asin(float(np.clip(u_x / math.cos(math.radians(el)), -1.0, 1.0))))


def virtual_steering(u, el_deg, cfg):
    """Steering vector over the n_virtual channels (index tx * n_rx + rx), the Tx term from the elevation."""
    x, z = _positions(cfg)
    s_el = 0.0 if not np.isfinite(el_deg) else math.sin(math.radians(el_deg))
    phase = (u * x[None, :] + s_el * z[:, None]) / cfg.waveform.wavelength_m
    return np.exp(-2j * math.pi * phase).reshape(-1)


def coherent_snr_db(snapshot_virtual, u, el_deg, noise_per_channel, cfg):
    """(|b|^2 - N_b) / N_b with b = sum_v conj(a_v) x_v (uniform weights, no taper) and N_b = sum_v sigma_v^2."""
    a = virtual_steering(u, el_deg, cfg)
    b = np.sum(np.conj(a) * np.asarray(snapshot_virtual))
    n_b = float(np.sum(noise_per_channel))
    return 10 * math.log10(max((abs(b) ** 2 - n_b) / n_b, 1e-12))


def estimate_calibration(snapshot_virtual, az_deg, el_deg, cfg):
    """Per-virtual-channel complex correction a(theta) / x of a reflector at a known (face-relative) direction,
    normalised so channel 0 = 1."""
    u = math.cos(math.radians(el_deg)) * math.sin(math.radians(az_deg))
    cal = virtual_steering(u, el_deg, cfg) / np.asarray(snapshot_virtual)
    return cal / cal[0]


def apply_calibration(rd, cal):
    """Multiply channel (tx, rx) of ``rd`` (n_tx, n_rx, ...) by cal[tx * n_rx + rx]; returns a new array."""
    rd = np.asarray(rd)
    n_tx, n_rx = rd.shape[:2]
    return rd * np.asarray(cal).reshape((n_tx, n_rx) + (1,) * (rd.ndim - 2))
