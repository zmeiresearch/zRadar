"""matplotlib helpers (Agg backend, PNGs). matplotlib is imported inside the functions so the core package works
without it.

Style follows the dataviz skill: one categorical hue order (blue, orange, aqua, magenta), a single-hue
light-to-dark ramp for magnitude (the range-Doppler map), thin marks, hairline grid, text in ink colours never in
the series colour, a legend whenever two or more series share an axis.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np

SURFACE, INK, INK2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
SERIES = ("#2a78d6", "#eb6834", "#1baf7a", "#e87ba4")        # blue, orange, aqua, magenta (fixed order)
BLUE_RAMP = ("#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b")


def base_parser(description, default_out="sim/examples/out"):
    """Argument parser shared by the examples: --out, --show, --seed, --quick."""
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--out", default=default_out, help="directory for PNGs and vectors (default: %(default)s)")
    p.add_argument("--show", action="store_true", help="open a window as well as writing the PNGs")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--quick", action="store_true", help="reduced chirps, ranges and trials (smoke test)")
    return p


def pyplot(show=False):
    import matplotlib
    if not show:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    return plt


def new_figure(plt, nrows=1, ncols=1, size=(7.0, 4.2)):
    fig, axes = plt.subplots(nrows, ncols, figsize=(size[0] * ncols, size[1] * nrows), squeeze=False)
    fig.patch.set_facecolor(SURFACE)
    return fig, axes


def style(ax, xlabel=None, ylabel=None, title=None):
    ax.set_facecolor(SURFACE)
    ax.grid(True, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=INK2, labelsize=8)
    if xlabel:
        ax.set_xlabel(xlabel, color=INK2, fontsize=9)
    if ylabel:
        ax.set_ylabel(ylabel, color=INK2, fontsize=9)
    if title:
        ax.set_title(title, color=INK, fontsize=10, loc="left")
    return ax


def save(fig, path, show=False):
    fig.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, facecolor=SURFACE)
    import matplotlib.pyplot as plt
    if show:
        plt.show()
    plt.close(fig)
    return path


def _legend(ax, **kw):
    leg = ax.legend(frameon=False, fontsize=8, **kw)
    for t in leg.get_texts():
        t.set_color(INK2)


def plot_rd_map(products, ax, detections=None, floor_db=None, span_db=45.0):
    """Range x velocity map of the non-coherent sum in dB above the median noise; detections as open circles."""
    from matplotlib.colors import LinearSegmentedColormap
    p = products.rd_power
    ref = np.nanmedian(p) if floor_db is None else 10 ** (floor_db / 10)
    db = 10 * np.log10(np.maximum(p, 1e-30) / ref)
    r, v = products.range_axis_m, products.velocity_axis_mps
    cmap = LinearSegmentedColormap.from_list("blue_ramp", BLUE_RAMP)
    im = ax.imshow(db, origin="lower", aspect="auto", cmap=cmap, vmin=0, vmax=span_db,
                   extent=(r[0], r[-1], v[0], v[-1]))
    style(ax, "range (m)", "velocity (m/s)", "range-Doppler map, dB above the median noise")
    ax.grid(False)
    ax.text(r[-1] * 0.99, 1.2, "zero-Doppler notch (static clutter and leakage removed)", ha="right", va="bottom",
            fontsize=7, color=INK2)
    if detections:
        ax.scatter([d.range_m for d in detections], [d.velocity_mps for d in detections], s=90, facecolors="none",
                   edgecolors=SERIES[1], linewidths=1.5, label="detections")
        _legend(ax, loc="upper right")
    return im


def plot_angle_spectrum(u_grid, p, ax, truth=None):
    """Beam power (dB, peak = 0) against azimuth at el = 0; ``truth`` is the true face-relative azimuth in degrees."""
    az = np.degrees(np.arcsin(np.clip(u_grid, -1, 1)))
    ax.plot(az, 10 * np.log10(np.maximum(p, 1e-30) / np.max(p)), color=SERIES[0], linewidth=1.5, label="beam power")
    if truth is not None:
        ax.axvline(truth, color=SERIES[1], linewidth=1.2, linestyle="--", label="truth")
    ax.set_ylim(-50, 3)
    style(ax, "azimuth in the face frame (deg, el = 0)", "dB below peak", "angle spectrum at the detected cell")
    _legend(ax, loc="lower center")
    return ax


def plot_detection_overlay(products, truth_targets, ax):
    """Truth (rings) and detections (dots) in range and global azimuth."""
    truth = [t for t in truth_targets]
    ax.scatter([t.az_deg for t in truth], [t.range_m for t in truth], s=110, facecolors="none", edgecolors=SERIES[1],
               linewidths=1.5, label="truth")
    dets = products.detections
    ax.scatter([d.az_deg for d in dets], [d.range_m for d in dets], s=40, color=SERIES[0], label="detected")
    style(ax, "azimuth (deg, global)", "range (m)", "truth vs detections")
    _legend(ax, loc="best")
    return ax


def plot_snr_vs_range(ax, ranges, series, title="coherent SNR vs range"):
    """``series``: list of (label, values, kind) with kind 'line' or 'marker'; fixed hue order."""
    for i, (label, vals, kind) in enumerate(series):
        c = SERIES[i % len(SERIES)]
        if kind == "marker":
            ax.plot(ranges, vals, linestyle="none", marker="o", markersize=7, color=c, label=label)
        else:
            ax.plot(ranges, vals, color=c, linewidth=1.5, label=label)
    style(ax, "range (m)", "SNR (dB)", title)
    _legend(ax, loc="upper right")
    return ax


def plot_pd(ax, ranges, pd, r50=None, r50_ref=None):
    ax.plot(ranges, pd, color=SERIES[0], linewidth=1.5, marker="o", markersize=7, label="simulated Pd")
    ax.axhline(0.5, color=MUTED, linewidth=0.8)
    if r50 is not None:
        ax.axvline(r50, color=SERIES[0], linewidth=1.0, linestyle="--", label=f"simulated Pd 0.5: {r50:.0f} m")
    if r50_ref is not None:
        ax.axvline(r50_ref, color=SERIES[1], linewidth=1.0, linestyle="--", label=f"link_budget.py: {r50_ref:.0f} m")
    ax.set_ylim(-0.02, 1.02)
    style(ax, "range (m)", "probability of detection", "Pd vs range (Swerling 1, Pfa 1e-6)")
    _legend(ax, loc="lower left")
    return ax


def plot_bits_sweep(axes, bits, rows):
    """``rows``: dict series label -> dict with arrays 'headroom_db', 'floor_rise_db', 'snr_db' per bit count."""
    titles = (("headroom_db", "clipping headroom (dB, < 0 clips)"),
              ("floor_rise_db", "noise-floor rise at the weak target's range, after the notch (dB)"),
              ("snr_db", "weak target over noise, NCI (dB)"))
    for ax, (key, title) in zip(axes, titles):
        for i, (label, vals) in enumerate(rows.items()):
            ax.plot(bits, vals[key], color=SERIES[i % len(SERIES)], linewidth=1.5, marker="o", markersize=7, label=label)
        style(ax, "ADC bits", None, title)
        _legend(ax, loc="best")


def plot_sqnr_vs_width(ax, widths, series):
    for i, (label, vals) in enumerate(series.items()):
        ax.plot(widths, vals, color=SERIES[i % len(SERIES)], linewidth=1.5, marker="o", markersize=7, label=label)
    style(ax, "word width (bits)", "SQNR vs float (dB)", "fixed-point stages against the float reference")
    _legend(ax, loc="upper left")
    return ax
