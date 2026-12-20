"""Detection loss of the real detector (non-coherent sum + CA-CFAR) against link_budget.py's coherent threshold.

    python3 -I sim/examples/06_detection_loss.py [--trials N] [--levels 8:24:2] [--grid off|on|both]
                                                [--workers N] [--out DIR] [--quick]

link_budget.py turns SNR into range with the ideal coherent Swerling-1 threshold (12.8 dB at Pd 0.5, Pfa 1e-6, noise
known). The pipeline instead sums |X|^2 over the 16 virtual channels and runs a 2-D CA-CFAR on that sum. This example
measures the coherent SNR (``analytic.expected_snr_db``: actual windows, filters and noise; no straddle, angle taper
or radome) at which the full simulated chain reaches Pd 0.5 and 0.9, and splits the difference from 12.8 dB into:

* theory: the non-coherent sum and the CA-CFAR (``analytic.pd_swerling1_nci``);
* ``on`` grid: targets on range / Doppler bin centres (checks the simulator against theory);
* ``off`` grid: random range, velocity, azimuth and elevation (adds range / Doppler straddle);
* the realised false-alarm rate (correlated training cells) and what holding Pfa at exactly 1e-6 would cost.

One target per frame, Swerling 1, no clutter (leakage on, removed by the zero-Doppler notch): the loss is the
detector's own, against thermal noise. Each trial is a full 256-chirp frame (~1.1 s on one core).
"""
import dataclasses
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # python -I drops the script directory

import numpy as np

from radarsim import Leakage, RadarConfig, Scene, Target, analytic, plots, process_frame, simulate_frame

PFA = 1e-6


def make_cfg(quick):
    cfg = RadarConfig.default()
    if quick:
        cfg = dataclasses.replace(cfg, waveform=dataclasses.replace(cfg.waveform, n_chirps=64))
    return cfg


def draw_target(cfg, grid, rng):
    """A target with random position / velocity (``off``) or on a random range / Doppler / beam bin (``on``)."""
    face = cfg.array.face_boresight_deg
    if grid == "on":
        r_bin = int(rng.integers(82, 123))                       # ~120-180 m
        k_max = int(round(15.0 / analytic.velocity_resolution_mps(cfg)))
        dop = int(rng.integers(4, k_max + 1)) * int(rng.choice((-1, 1)))
        beam = int(rng.integers(-20, 21))                        # |u| <= 0.63 with 64 beams at lambda / 2
        return analytic.on_grid_target(cfg, r_bin, dop, beam, el_deg=0.0, rcs_m2=0.01, phase_rad=None,
                                       rcs_model="swerling1")
    v = float(rng.uniform(2.0, 15.0)) * float(rng.choice((-1.0, 1.0)))
    return Target(range_m=float(rng.uniform(120.0, 180.0)), az_deg=face + float(rng.uniform(-50.0, 50.0)),
                  el_deg=float(rng.uniform(0.0, 30.0)), velocity_mps=v, rcs_m2=0.01, rcs_model="swerling1")


def matched(det, truth, cfg, bins=1.5):
    r_bin, v_res = analytic.range_bin_m(cfg), analytic.velocity_resolution_mps(cfg)
    apparent = truth.range_m + truth.velocity_mps * cfg.waveform.f_center_hz / cfg.waveform.slope_hz_per_s
    return abs(det.range_m - apparent) <= bins * r_bin and abs(det.velocity_mps - truth.velocity_mps) <= bins * v_res


def run_trial(task):
    """One frame -> (hit, false alarms away from the target, cells CFAR tested)."""
    grid, level_db, seed, quick = task
    cfg = make_cfg(quick)
    rng = np.random.default_rng(seed)
    t = draw_target(cfg, grid, rng)
    # SNR is proportional to the mean RCS: scale it so the coherent SNR of the mean RCS is exactly level_db
    t = dataclasses.replace(t, rcs_m2=t.rcs_m2 * 10 ** ((level_db - analytic.expected_snr_db(t, cfg)) / 10))
    prod = process_frame(simulate_frame(Scene(targets=(t,), leakage=Leakage(), seed=seed), cfg), cfg)
    hit = any(matched(d, t, cfg) for d in prod.detections)
    fa = sum(not matched(d, t, cfg, bins=4.0) for d in prod.detections)
    return grid, level_db, hit, fa, int(np.count_nonzero(~np.isnan(prod.noise_map)))


def theory_curve(n_train):
    return lambda s: analytic.pd_swerling1_nci(s, PFA, 16, n_train=n_train)


def fit_shift(levels, hits, n, curve, rng=None, n_boot=0):
    """ML shift d of the theory curve Pd(X - d) to binomial counts; with n_boot, also a 90 % bootstrap interval."""
    shifts = np.arange(-4.0, 8.0, 0.01)
    x = np.asarray(levels)[None, :] - shifts[:, None]
    p = np.clip(curve(10 ** (x.ravel() / 10)).reshape(x.shape), 1e-9, 1 - 1e-9)

    def best(h):
        ll = (h * np.log(p) + (n - h) * np.log(1 - p)).sum(axis=1)
        return float(shifts[np.argmax(ll)])

    d = best(np.asarray(hits, dtype=float))
    if not n_boot:
        return d, None
    q = np.asarray(hits) / np.asarray(n)
    boots = [best(rng.binomial(n, q).astype(float)) for _ in range(n_boot)]
    return d, (float(np.percentile(boots, 5)), float(np.percentile(boots, 95)))


def main(argv=None):
    ap = plots.base_parser(__doc__.split("\n")[0])
    ap.add_argument("--trials", type=int, default=200, help="frames per SNR level and grid (default %(default)s)")
    ap.add_argument("--levels", default="8:24:2", help="coherent SNR start:stop:step in dB (default %(default)s)")
    ap.add_argument("--grid", choices=("off", "on", "both"), default="both")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1),
                    help="processes (default: cores - 1; 1 runs in this process)")
    args = ap.parse_args(argv)
    lo, hi, step = (float(v) for v in args.levels.split(":"))
    levels = [float(v) for v in np.arange(lo, hi + step / 2, step)]
    trials = 4 if args.quick else args.trials
    grids = ("off", "on") if args.grid == "both" else (args.grid,)
    cfg = make_cfg(args.quick)

    tasks = [(g, lv, args.seed * 1_000_003 + 10_007 * gi + 101 * li + 7919 * i, args.quick)
             for gi, g in enumerate(grids) for li, lv in enumerate(levels) for i in range(trials)]
    t0 = time.time()
    if args.workers > 1:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            results = list(ex.map(run_trial, tasks, chunksize=4))
    else:                                                         # also when imported by the smoke test
        results = [run_trial(t) for t in tasks]
    print(f"{len(tasks)} frames in {time.time() - t0:.0f} s on {args.workers} workers\n")

    hits = {g: np.zeros(len(levels), int) for g in grids}
    fa, cells = 0, 0
    for g, lv, h, f, c in results:
        hits[g][levels.index(lv)] += h
        fa, cells = fa + f, cells + c
    n = np.full(len(levels), trials)
    pfa_real = fa / cells

    coh = analytic.snr_db_for_pd(lambda s: analytic.pd_swerling1_coherent(s, PFA))
    coh90 = analytic.snr_db_for_pd(lambda s: analytic.pd_swerling1_coherent(s, PFA), 0.9)
    nci = analytic.snr_db_for_pd(lambda s: analytic.pd_swerling1_nci(s, PFA, 16))
    n_train = 248                                                 # guard (2, 2) and training (8, 4) per side
    th = theory_curve(n_train)
    cf50, cf90 = analytic.snr_db_for_pd(th), analytic.snr_db_for_pd(th, 0.9)
    # what the realised Pfa is worth: required SNR at Pfa 1e-6 minus at the realised Pfa (exact-noise NCI theory)
    pfa_pen = (nci - analytic.snr_db_for_pd(lambda s: analytic.pd_swerling1_nci(s, pfa_real, 16))
               if 0 < pfa_real < 0.1 else float("nan"))

    print(f"{'SNR dB':>7s}{'theory':>8s}" + "".join(f"{'Pd ' + g:>9s}" for g in grids))
    th_pd = th(10 ** (np.asarray(levels) / 10))
    for i, lv in enumerate(levels):
        print(f"{lv:7.1f}{th_pd[i]:8.3f}" + "".join(f"{hits[g][i] / trials:9.3f}" for g in grids))

    rng = np.random.default_rng(args.seed)
    summary = {"trials_per_level": trials, "levels_db": levels, "hits": {g: hits[g].tolist() for g in grids},
               "false_alarms": fa, "cells_tested": cells, "pfa_realised": pfa_real,
               "theory": {"coherent_pd50_db": coh, "coherent_pd90_db": coh90, "nci_fixed_pd50_db": nci,
                          "nci_cfar_pd50_db": cf50, "nci_cfar_pd90_db": cf90},
               "pfa_penalty_db": pfa_pen}
    print(f"\nRequired coherent SNR at Pd 0.5 (Pd 0.9), Pfa {PFA:g}, Swerling 1:")
    print(f"  ideal coherent detector (link_budget.py)       {coh:6.2f} ({coh90:5.2f}) dB")
    print(f"  theory: non-coherent sum of 16, exact noise    {nci:6.2f}          +{nci - coh:.2f}")
    print(f"  theory: + CA-CFAR, {n_train} training cells        {cf50:6.2f} ({cf90:5.2f})  +{cf50 - nci:.2f}")
    for g in grids:
        d, ci = fit_shift(levels, hits[g], n, th, rng, n_boot=0 if args.quick else 400)
        s50, s90 = cf50 + d, cf90 + d
        ci_txt = f", 90 % interval {cf50 + ci[0]:.2f} to {cf50 + ci[1]:.2f}" if ci else ""
        print(f"  simulated, {g:3s} grid                          {s50:6.2f} ({s90:5.2f})  {d:+.2f} vs theory{ci_txt}")
        summary[g] = {"shift_db": d, "pd50_db": s50, "pd90_db": s90, "ci90_db": ci}
    print(f"\nRealised false-alarm rate {pfa_real:.2e} ({fa} in {cells:.3g} tested cells; nominal {PFA:g}): "
          f"holding exactly {PFA:g} would cost {pfa_pen:+.2f} dB more")
    if "off" in grids:
        loss = summary["off"]["pd50_db"] - coh
        print(f"Detector loss for link_budget.py (off grid, Pd 0.5): {loss:.2f} dB "
              f"({loss + pfa_pen:.2f} dB at a true Pfa of {PFA:g})")
        summary["detector_loss_pd50_db"] = loss

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "detection_loss.json").write_text(json.dumps(summary, indent=2))
    plt = plots.pyplot(args.show)
    fig, ax = plots.new_figure(plt)
    a = ax[0][0]
    xs = np.linspace(min(levels) - 2, max(levels) + 2, 200)
    a.plot(xs, analytic.pd_swerling1_coherent(10 ** (xs / 10), PFA), color=plots.SERIES[0], linewidth=2,
           label="theory: coherent, noise known (link_budget.py)")
    a.plot(xs, th(10 ** (xs / 10)), color=plots.SERIES[1], linewidth=2, label="theory: 16-channel sum + CA-CFAR")
    for g, col in zip(grids, plots.SERIES[2:]):
        a.plot(levels, hits[g] / trials, color=col, linestyle="none", marker="o", markersize=8,
               markeredgecolor=plots.SURFACE, markeredgewidth=2, label=f"simulated, {g} grid ({trials}/point)")
    a.axhline(0.5, color=plots.MUTED, linewidth=0.8)
    a.set_ylim(-0.02, 1.02)
    plots.style(a, "coherent SNR of the mean RCS (dB)", "probability of detection",
                f"Pd vs SNR (Swerling 1, Pfa {PFA:g})")
    plots._legend(a, loc="lower right")
    plots.save(fig, out / "pd_vs_snr.png", args.show)
    print("results and plot written to", out)


if __name__ == "__main__":
    main()
