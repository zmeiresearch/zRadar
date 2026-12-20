"""÷R decimation: one equiripple FIR (D5) and a float polyphase-style reference implementation."""
from __future__ import annotations

import numpy as np
from scipy.signal import remez


def design_fir(cfg):
    """Equiripple low-pass FIR, DC gain 1: pass 0..f_pass, stop f_stop..fs/2 (weighted ``stop_weight``).

    The ADC runs at 8x the rate the beat band needs, so only a 1.9 MHz-wide transition has to be filtered
    (not the 7.5 MHz AFE corner): that is what lets the analog AAF stay a mild 3rd-order filter.
    """
    d, fs = cfg.decimation, cfg.adc.fs_hz
    h = remez(d.numtaps, [0.0, d.f_pass_hz, d.f_stop_hz, fs / 2], [1.0, 0.0], weight=[1.0, d.stop_weight], fs=fs)
    return h / h.sum()


def n_outputs(n_in, numtaps, ratio):
    return (n_in - numtaps) // ratio + 1


def decimate_float(x, h, ratio):
    """Output k = sum_i h[i] x[(L-1) + ratio k - i], valid samples only; works on the last axis.

    Accumulated tap by tap (strided slices), which keeps memory at one output array instead of one
    (n_out x L) window matrix per channel.
    """
    x = np.asarray(x, dtype=float)
    h = np.asarray(h, dtype=float)
    L = len(h)
    n_out = n_outputs(x.shape[-1], L, ratio)
    acc = np.zeros(x.shape[:-1] + (n_out,))
    for i in range(L):
        start = L - 1 - i
        acc += h[i] * x[..., start:start + ratio * n_out:ratio]
    return acc
