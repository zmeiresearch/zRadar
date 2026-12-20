"""ADC bits 10-16 with a strong return next to a weak drone: where do more bits help?

    python3 -I sim/examples/03_adc_bits_sweep.py [--bits 10:16] [--strong wall|leakage] [--out DIR] [--quick] [--show]

The strong return is a 1000 m^2 wall at 20 m (``wall``) or the Tx->Rx leakage at 30 dB isolation (``leakage``; both optionally raised by ``--boost-db``),
the weak one a 0.01 m^2 drone at 150 m moving at 6 m/s. For each bit count two series run with an ideal quantiser
(``snr_dbfs = None``) so the bit count alone sets the ADC floor:

* "gain re-planned": the AFE gain is chosen so the front-end thermal noise sits 12 dB above the ADC floor
  (``analytic.gain_for_thermal_margin_db``, the AFE_SELECTION.md:82 rule), clamped to the AFE's -5..+31 dB;
* "fixed gain": the mode default (8 dB).

Two reference rows use the real presets (AFE5801 12 bit / 66 dBFS and AFE5809 14 bit / 77 dBFS). Reported:
clipping headroom (negative = the strong return clips), clip fraction, the noise-floor rise at the weak target's
range against the same scene without the strong return, before and after the zero-Doppler notch (clipping
spurs of a static return are static too and mostly notched, AFE_SELECTION.md:25; what survives is intermodulation
with moving returns and compression of the weak target), and the weak target's NCI-over-noise level and CFAR detection.
The leakage level is the steady-state value after the high-passes (the post-flyback transient is not modelled).
"""
import dataclasses
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # python -I drops the script directory

import numpy as np

from radarsim import Leakage, RadarConfig, Scene, Target, analytic, plots, process_frame, simulate_frame, wall_clutter
from radarsim.cfar import notched_rows
from radarsim.config import AFE_GAIN_RANGE_DB


def parse_bits(text):
    lo, hi = (int(v) for v in text.split(":"))
    return list(range(lo, hi + 1))


def ring_median(prod, cfg, r_bin, skip_notch):
    rows = [d for d in range(cfg.n_dop) if not (skip_notch and d in notched_rows(cfg))]
    return float(np.median(prod.rd_power[rows][:, max(r_bin - 3, 0): r_bin + 4]))


def measure(cfg, scene_strong, scene_ref, weak, seed):
    """-> dict of the reported quantities for one configuration."""
    notch = cfg
    nonotch = dataclasses.replace(cfg, processing=dataclasses.replace(cfg.processing, clutter="none"))
    fr = simulate_frame(scene_strong, cfg)
    ref_fr = simulate_frame(scene_ref, cfg)
    # unclipped peak of the strong scene: same front end, a huge ADC full scale (no clipping, 24 bit)
    huge = dataclasses.replace(cfg, adc=dataclasses.replace(cfg.adc, bits=24, snr_dbfs=None, vfs_peak_v=1e3))
    unclipped = simulate_frame(scene_strong, huge).stats["peak_dbfs"] + 20 * math.log10(1e3 / cfg.adc.vfs_peak_v)
    p_n, p_r_n = process_frame(fr, notch), process_frame(ref_fr, notch)
    p_u, p_r_u = process_frame(fr, nonotch), process_frame(ref_fr, nonotch)
    r_bin = int(round(weak.range_m / analytic.range_bin_m(cfg)))
    det = next((d for d in p_n.detections if abs(d.range_m - weak.range_m) <= 2 * analytic.range_bin_m(cfg)
                and abs(d.velocity_mps - weak.velocity_mps) <= 1.5 * analytic.velocity_resolution_mps(cfg)), None)
    db = lambda a, b: 10 * math.log10(a / b)
    # detection-independent: the strongest NCI cell within one bin of the truth over the ring noise (after the notch)
    d_bin = int(round(weak.velocity_mps / analytic.velocity_resolution_mps(cfg))) + cfg.n_dop // 2
    cell = p_n.rd_power[d_bin - 1: d_bin + 2, r_bin - 1: r_bin + 2].max()
    return {
        "afe_gain": cfg.receiver.afe_gain,
        "headroom_db": -unclipped,
        "clip_fraction": fr.stats["clip_fraction"],
        "rise_before_db": db(ring_median(p_u, cfg, r_bin, False), ring_median(p_r_u, cfg, r_bin, False)),
        "floor_rise_db": db(ring_median(p_n, cfg, r_bin, True), ring_median(p_r_n, cfg, r_bin, True)),
        "snr_db": db(cell, ring_median(p_n, cfg, r_bin, True)),
        "detected": det is not None,
    }


def main(argv=None):
    ap = plots.base_parser(__doc__.split("\n")[0])
    ap.add_argument("--bits", default="10:16", help="lo:hi ADC bits (default %(default)s)")
    ap.add_argument("--strong", choices=("wall", "leakage"), default="wall")
    ap.add_argument("--boost-db", type=float, default=0.0,
                    help="raise the strong return by this many dB (wall RCS up / leakage isolation down); "
                         "the default scenario does not clip, try 12 or 20 to see clipping spurs")
    args = ap.parse_args(argv)
    bits_list = [12, 14] if args.quick else parse_bits(args.bits)

    base = RadarConfig.default()
    base = dataclasses.replace(base, waveform=dataclasses.replace(base.waveform, n_chirps=64 if args.quick else 256))
    face = base.array.face_boresight_deg
    weak = Target(range_m=150.0, az_deg=face - 10.0, velocity_mps=6.0, rcs_m2=0.01, phase_rad=0.5)
    if args.strong == "wall":
        strong_targets, leak = wall_clutter(
            20.0, face + 20.0, 5.0, 0.0, 1000.0 * 10 ** (args.boost_db / 10), 6 if args.quick else 8, seed=args.seed), None
    else:
        strong_targets, leak = (), Leakage(isolation_db=30.0 - args.boost_db)
    scene_strong = Scene(targets=strong_targets + (weak,), leakage=leak, seed=args.seed)
    scene_ref = Scene(targets=(weak,), seed=args.seed)

    def variant(bits, snr, gain):
        cfg = dataclasses.replace(base, adc=dataclasses.replace(base.adc, bits=bits, snr_dbfs=snr))
        if gain == "replan":
            g = analytic.gain_for_thermal_margin_db(cfg, 12.0)
            cfg = dataclasses.replace(cfg, receiver=dataclasses.replace(cfg.receiver, afe_gain_db=g))
        return cfg

    print(f"strong return: {args.strong} (+{args.boost_db:g} dB); weak drone 0.01 m^2 at 150 m; expected SNR {analytic.expected_snr_db(weak, base):.1f} dB (12 bit, 66 dBFS)")
    header = f"{'config':26s}{'AFE dB':>7s}{'headroom':>9s}{'clip %':>8s}{'rise pre':>9s}{'rise post':>10s}{'weak/noise':>11s}{'det':>5s}"
    rows = {"gain re-planned": [], "fixed gain": []}
    print(header)
    for label, gain in (("gain re-planned", "replan"), ("fixed gain", "default")):
        for bits in bits_list:
            cfg = variant(bits, None, gain)
            m = measure(cfg, scene_strong, scene_ref, weak, args.seed)
            note = " (clamped)" if gain == "replan" and m["afe_gain"] in AFE_GAIN_RANGE_DB else ""
            rows[label].append(m)
            print(f"{f'{label} {bits} bit':26s}{m['afe_gain']:7.1f}{m['headroom_db']:9.1f}{100 * m['clip_fraction']:8.2f}"
                  f"{m['rise_before_db']:9.1f}{m['floor_rise_db']:10.1f}{m['snr_db']:11.1f}{'yes' if m['detected'] else 'no':>5s}{note}")
    for label, cfg in (("AFE5801 12 bit / 66 dBFS", RadarConfig.default()), ("AFE5809 14 bit / 77 dBFS", RadarConfig.afe5809())):
        cfg = dataclasses.replace(cfg, waveform=base.waveform)
        m = measure(cfg, scene_strong, scene_ref, weak, args.seed)
        print(f"{label:26s}{m['afe_gain']:7.1f}{m['headroom_db']:9.1f}{100 * m['clip_fraction']:8.2f}"
              f"{m['rise_before_db']:9.1f}{m['floor_rise_db']:10.1f}{m['snr_db']:11.1f}{'yes' if m['detected'] else 'no':>5s}")
    print()
    print("headroom = 20 log10(FS / unclipped peak of the strong return), < 0 clips; rise = median NCI power in the weak target's")
    print("range ring with / without the strong return (pre / post = before / after the zero-Doppler notch).")
    print("weak/noise = strongest NCI cell at the weak target over that ring's median noise (dB, after the notch); det = CFAR detection.")
    print("Takeaway (AFE_SELECTION.md:102-107): extra bits buy headroom, not sensitivity, until clipping spurs raise the floor.")

    out = Path(args.out)
    plt = plots.pyplot(args.show)
    fig, axes = plots.new_figure(plt, 1, 3, size=(5.2, 4.0))
    series = {k: {key: [m[key] for m in v] for key in ("headroom_db", "floor_rise_db", "snr_db")} for k, v in rows.items()}
    plots.plot_bits_sweep(axes[0], bits_list, series)
    plots.save(fig, out / "bits_sweep.png", args.show)
    print("plots written to", out)


if __name__ == "__main__":
    main()
