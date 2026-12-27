"""Non-coherent sum over virtual channels and 2-D cell-averaging CFAR."""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy.ndimage import maximum_filter, uniform_filter1d
from scipy.special import betaincinv

from .config import expect_shape
from .range_fft import range_axis_m


def nci(rd):
    """(n_tx, n_rx, n_dop, n_rng) -> (n_dop, n_rng): sum of |X|^2 over the virtual channels."""
    rd = np.asarray(rd)
    return (np.abs(rd) ** 2).sum(axis=(0, 1))


@lru_cache(maxsize=None)
def _scale(pfa, n_train, dof):
    # CUT ~ Gamma(K), training sum ~ Gamma(N K): CUT / (CUT + sum) ~ Beta(K, N K). With s = 1 - t the
    # complementary quantile, t / (1 - t) = (1 - s) / s; computed through the small tail for precision.
    s = betaincinv(n_train * dof, dof, pfa)
    return float((1.0 - s) / s)


def ca_cfar_scale(pfa, n_train, dof):
    """Factor on the training SUM so that CUT > factor * sum has false-alarm probability ``pfa``.

    Exact for ``dof`` i.i.d. complex-Gaussian channels summed non-coherently and ``n_train`` independent training
    cells; window correlation between neighbouring cells makes the realised Pfa approximate. For dof = 1 it is
    the classic Pfa^(-1/N) - 1.
    """
    return _scale(float(pfa), int(n_train), int(dof))


def _box_sum(x, half_dop, half_rng):
    """Sum over a (2 half_dop + 1) x (2 half_rng + 1) window; the Doppler axis (0) wraps, range (1) is zero padded."""
    s = uniform_filter1d(x, 2 * half_dop + 1, axis=0, mode="wrap") * (2 * half_dop + 1)
    return uniform_filter1d(s, 2 * half_rng + 1, axis=1, mode="constant", cval=0.0) * (2 * half_rng + 1)


def notched_rows(cfg):
    """Doppler-bin indices (fft-shifted) the zero-Doppler notch has emptied; none when clutter == 'none'."""
    if cfg.processing.clutter == "none":
        return ()
    hw = cfg.processing.notch_halfwidth
    return tuple(range(cfg.n_dop // 2 - hw, cfg.n_dop // 2 + hw + 1))


def cfar_2d(power, cfg, exclude_doppler_bins=None, dof=None):
    """2-D CA-CFAR on the NCI map -> (detection mask, per-cell mean training power).

    Guard / training half-sizes are ``cfar_guard`` / ``cfar_train`` as (range, Doppler). The Doppler axis wraps,
    the range axis does not: cells without a full training window, and cells whose training power is zero, are not
    tested. Notched Doppler rows (default:
    ``notched_rows(cfg)``) are left out of the training averages and are not tested; the training count N of each
    cell is its actual count, and the threshold factor follows it.
    """
    power = np.asarray(power, dtype=float)
    expect_shape("cfar_2d", power, ("n_dop", "n_rng"), (cfg.n_dop, cfg.processing.n_fft_range // 2))
    p = cfg.processing
    (g_r, g_d), (t_r, t_d) = p.cfar_guard, p.cfar_train
    dof = cfg.array.n_virtual if dof is None else dof
    rows = notched_rows(cfg) if exclude_doppler_bins is None else tuple(exclude_doppler_bins)
    allowed = np.ones_like(power)
    allowed[list(rows), :] = 0.0
    full = (g_d + t_d, g_r + t_r)
    guard = (g_d, g_r)
    # the difference of two box sums can round to a tiny negative value where the power is (nearly) zero
    train_sum = np.maximum(_box_sum(power * allowed, *full) - _box_sum(power * allowed, *guard), 0.0)
    count = np.rint(_box_sum(allowed, *full) - _box_sum(allowed, *guard)).astype(int)

    valid = np.zeros(power.shape, dtype=bool)
    valid[:, g_r + t_r: power.shape[1] - (g_r + t_r)] = True
    valid &= allowed > 0
    valid &= count > 0
    valid &= train_sum > 0          # no training power (e.g. a constant input after clutter removal): no threshold, not tested
    if p.min_range_m is not None or p.max_range_m is not None:
        r = range_axis_m(cfg)
        ok = np.ones(len(r), dtype=bool)
        if p.min_range_m is not None:
            ok &= r >= p.min_range_m
        if p.max_range_m is not None:
            ok &= r <= p.max_range_m
        valid &= ok[None, :]

    factor = np.zeros(power.shape)
    for n in np.unique(count[valid]):
        factor[valid & (count == n)] = ca_cfar_scale(p.cfar_pfa, int(n), dof)
    mask = valid & (power > factor * train_sum)
    noise = np.full(power.shape, np.nan)
    noise[valid] = train_sum[valid] / count[valid]
    return mask, noise


def group_peaks(mask, power, tested=None):
    """Keep only detections that are 3 x 3 local maxima (Doppler wraps, range edge does not): [(dop_bin, rng_bin)].

    ``tested`` (bool map, default: every cell) marks the cells CFAR examined; the others (notched rows, range
    edges and gates) do not compete, so a strong untested neighbour cannot discard a real detection.
    """
    power = np.asarray(power, dtype=float)
    if tested is not None:
        power = np.where(tested, power, -np.inf)
    local_max = power >= maximum_filter(power, size=3, mode=("wrap", "constant"), cval=-np.inf)
    keep = np.asarray(mask) & local_max
    dop, rng = np.nonzero(keep)
    return list(zip(dop.tolist(), rng.tolist()))
