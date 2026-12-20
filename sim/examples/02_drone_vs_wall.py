"""A drone 50-250 m away beside a 1000 m^2 wall: SNR and Pd against link_budget.py.

    python3 -I sim/examples/02_drone_vs_wall.py [--trials N] [--ranges 50:250:25] [--out DIR] [--quick] [--show]

Per range: (a) the measured coherent SNR of a constant-RCS drone, next to the analytic value and next to
link_budget.py's own snr(R); (b) Pd over N Swerling-1 trials at Pfa 1e-6; (c) the range where Pd = 0.5 against
link_budget.rmax(12.8) (~172 m, detector loss included since 2026-12-05). Each trial is a full 256-chirp frame (~4 s); --quick shrinks everything.
"""
import dataclasses
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # python -I drops the script directory

import numpy as np

from radarsim import Leakage, RadarConfig, Scene, Target, analytic, plots, process_frame, simulate_frame, wall_clutter
from radarsim.config import RF_MODES


def parse_ranges(text):
    lo, hi, step = (float(v) for v in text.split(":"))
    return np.arange(lo, hi + step / 2, step)


def detected(prod, truth, cfg):
    """The detection matching the truth (range within 1.5 bins, velocity within 1.5 bins), or None."""
    r_bin, v_res = analytic.range_bin_m(cfg), analytic.velocity_resolution_mps(cfg)
    apparent = truth.range_m + truth.velocity_mps * cfg.waveform.f_center_hz / cfg.waveform.slope_hz_per_s
    for d in prod.detections:
        if abs(d.range_m - apparent) <= 1.5 * r_bin and abs(d.velocity_mps - truth.velocity_mps) <= 1.5 * v_res:
            return d
    return None


def r50(ranges, pd):
    """Range where the Pd curve falls through 0.5 (linear interpolation), or None."""
    for (r0, p0), (r1, p1) in zip(zip(ranges, pd), zip(ranges[1:], pd[1:])):
        if p0 >= 0.5 > p1:
            return float(r0 + (p0 - 0.5) / (p0 - p1) * (r1 - r0))
    return None


def main(argv=None):
    ap = plots.base_parser(__doc__.split("\n")[0])
    ap.add_argument("--trials", type=int, default=20, help="Swerling-1 trials per range (default %(default)s)")
    ap.add_argument("--ranges", default="50:250:25", help="start:stop:step in m (default %(default)s)")
    args = ap.parse_args(argv)
    ranges = parse_ranges("100:200:100" if args.quick else args.ranges)
    trials = 2 if args.quick else args.trials

    cfg = RadarConfig.default()
    cfg = dataclasses.replace(cfg, waveform=dataclasses.replace(cfg.waveform, n_chirps=64 if args.quick else 256))
    lb = analytic.load_link_budget()
    face = cfg.array.face_boresight_deg
    wall = wall_clutter(120.0, face + 20.0, 5.0, 0.0, 1000.0, 6 if args.quick else 8, seed=args.seed)

    def scene(rng_m, model, seed):
        drone = Target(range_m=float(rng_m), az_deg=face - 10.0, velocity_mps=6.0, rcs_m2=0.01, rcs_model=model, phase_rad=0.5)
        return drone, Scene(targets=wall + (drone,), leakage=Leakage(), seed=seed)

    # offsets between the simulator's expected SNR and link_budget.py's (the same list test_link_budget_consistency pins)
    l_rng = 10 * math.log10(analytic.window_loss_lin(analytic.window_coeffs("hann", cfg.n_dec)))
    l_dop = 10 * math.log10(analytic.window_loss_lin(analytic.window_coeffs("hann", cfg.n_dop)))
    t_win = 10 * math.log10(analytic.t_win_eff_s(cfg) / lb["T_win"])
    print("Why the simulator's SNR differs from link_budget.py (dB, simulator minus link_budget):")
    print(f"  record length vs link_budget      {t_win:+.2f}")
    print(f"  actual Hann range / Doppler loss {l_rng + 1.8 + l_dop + 1.8:+.2f}   (link_budget assumes 1.8 + 1.8)")
    print(f"  detector loss + radome           {lb['losses']['detector (16-ch sum + CFAR + straddle)'] + lb['losses']['radome/misc']:+.2f}   (not in the analytic value; the simulated "
          "drone is off grid, so its measured SNR loses 0-2 dB of straddle)")
    print(f"  mode NF vs the cascade table NF  {lb['NF_ssb'] - RF_MODES[cfg.receiver.rf_mode][2]:+.2f}   "
          f"(sensitive mode {RF_MODES['sensitive'][2]} dB vs table {lb['NF_ssb']:.2f} dB)")
    thermal_only = dataclasses.replace(
        cfg, receiver=dataclasses.replace(cfg.receiver, preamp_en_v=0.0, afe_en_v=0.0),
        adc=dataclasses.replace(cfg.adc, bits=24, snr_dbfs=None))
    for r in (100.0, 200.0):
        f_b = analytic.beat_frequency_hz(r, 0.0, cfg)
        extra = 10 * math.log10(float(analytic.noise_density_at_adc(f_b, thermal_only) / analytic.noise_density_at_adc(f_b, cfg)))
        print(f"  preamp + AFE + ADC noise at {r:3.0f} m {extra:+.2f}   (link_budget's snr() counts the thermal noise only)")
    print()
    print(f"{'R m':>6s}{'sim SNR':>9s}{'analytic':>10s}{'link_bud':>10s}{'Pd':>7s}")
    snr_sim, snr_exp, snr_lb, pd = [], [], [], []
    for r in ranges:
        drone, sc = scene(r, "constant", args.seed)
        det = detected(process_frame(simulate_frame(sc, cfg), cfg), drone, cfg)
        snr_sim.append(det.snr_db if det else float("nan"))
        snr_exp.append(analytic.expected_snr_db(drone, cfg))
        snr_lb.append(lb["snr"](r))
        hits = 0
        for i in range(trials):
            drone, sc = scene(r, "swerling1", args.seed + 1000 * (i + 1))
            hits += detected(process_frame(simulate_frame(sc, cfg), cfg), drone, cfg) is not None
        pd.append(hits / trials)
        print(f"{r:6.0f}{snr_sim[-1]:9.1f}{snr_exp[-1]:10.1f}{snr_lb[-1]:10.1f}{pd[-1]:7.2f}")

    ref = lb["rmax"](12.8)
    sim50 = r50(list(ranges), pd)
    print()
    print(f"Pd = 0.5 at {sim50:.0f} m (simulator, {trials} trials/range)" if sim50 else
          "Pd = 0.5 not crossed inside the swept ranges", f"| link_budget.rmax(12.8) = {ref:.0f} m")
    print(f"(binomial Pd error at {trials} trials: about +-{math.sqrt(0.25 / trials):.2f} per point near Pd 0.5)")

    out = Path(args.out)
    plt = plots.pyplot(args.show)
    fig, ax = plots.new_figure(plt)
    plots.plot_snr_vs_range(ax[0][0], ranges, [("simulated (constant RCS)", snr_sim, "marker"),
                                               ("analytic", snr_exp, "line"), ("link_budget.py", snr_lb, "line")])
    plots.save(fig, out / "snr_vs_range.png", args.show)
    fig, ax = plots.new_figure(plt)
    plots.plot_pd(ax[0][0], ranges, pd, sim50, ref)
    plots.save(fig, out / "pd_vs_range.png", args.show)
    print("plots written to", out)


if __name__ == "__main__":
    main()
