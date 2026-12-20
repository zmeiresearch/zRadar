"""Static clutter and leakage removal.

A static scatterer (and the Tx->Rx leakage) has the same range-FFT value on every chirp of a given Tx, so it lives
only in Doppler bin 0. Subtracting the per-Tx mean over chirps removes it before the Doppler FFT (zero-Doppler
notch). The price: a target with v = 0 (a hovering drone) is removed too, and the Hann Doppler window spreads the
null over bins 0, +-1 (``notch_halfwidth``).
"""
from __future__ import annotations

import numpy as np

from . import fixedpoint as fx


def _int_mean(total, n):
    """Mean of integer sums, rounded half up: a shift when n is a power of two, else integer division."""
    if n & (n - 1) == 0:
        return fx.round_shift(total, n.bit_length() - 1, "half_up")
    return (total + n // 2) // n


def remove_static(range_cube, cfg, tx_of_chirp):
    """Subtract the mean over the chirps of each Tx separately; returns a new array.

    ``range_cube`` is a complex array (n_rx, n_chirps, n_bins) or, in the fixed path, an ``(re, im)`` pair of
    integer arrays (the mean is then rounded in integers).
    """
    tx_of_chirp = np.asarray(tx_of_chirp)
    if isinstance(range_cube, tuple):
        outs = []
        for part in range_cube:
            part = np.asarray(part, dtype=np.int64)
            out = part.copy()
            for tx in range(cfg.array.n_tx):
                idx = tx_of_chirp == tx
                out[:, idx, :] -= _int_mean(part[:, idx, :].sum(axis=1, keepdims=True), int(idx.sum()))
            outs.append(out)
        return tuple(outs)
    cube = np.asarray(range_cube)
    out = cube.copy()
    for tx in range(cfg.array.n_tx):
        idx = tx_of_chirp == tx
        out[:, idx, :] -= cube[:, idx, :].mean(axis=1, keepdims=True)
    return out


class BackgroundSubtractor:
    """EMA background per (Tx, Rx, bin) built from the per-frame mean over chirps, alpha = ``bg_alpha``.

    ``update`` subtracts the background estimated from the *previous* frames, then folds this frame in. The first
    call has no history: it initialises the background from the frame itself and returns the frame minus that
    background (identical to the per-Tx mean subtraction). Unlike the mean subtraction, a slowly changing static
    scene is followed with a time constant of 1/alpha frames while a hovering target stays visible until the
    background has absorbed it.
    """

    def __init__(self, cfg):
        self.cfg = cfg
        self.alpha = cfg.processing.bg_alpha
        self.background = None   # (n_tx, n_rx, n_bins) complex

    def _frame_mean(self, cube, tx_of_chirp):
        return np.stack([cube[:, tx_of_chirp == tx, :].mean(axis=1) for tx in range(self.cfg.array.n_tx)])

    def update(self, range_cube, tx_of_chirp=None):
        cube = np.asarray(range_cube)
        if tx_of_chirp is None:
            tx_of_chirp = np.arange(cube.shape[1]) % self.cfg.array.n_tx
        tx_of_chirp = np.asarray(tx_of_chirp)
        mean = self._frame_mean(cube, tx_of_chirp)
        if self.background is None:
            self.background = mean
            used = mean
        else:
            used = self.background
            self.background = (1 - self.alpha) * self.background + self.alpha * mean
        out = cube.copy()
        for tx in range(self.cfg.array.n_tx):
            out[:, tx_of_chirp == tx, :] -= used[tx][:, None, :]
        return out
