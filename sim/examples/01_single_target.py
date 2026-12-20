"""One drone beside a wall: the whole chain end to end, three plots.

    python3 -I sim/examples/01_single_target.py [--bench] [--fixed] [--out DIR] [--quick] [--show]

What to look at:
* rd_map.png - the zero-Doppler row is empty: the wall (1000 m^2) and the Tx leakage are static, so the notch
  (mean subtraction per Tx) removes them. The drone stands out at its range and velocity.
* angle_spectrum.png - the 64 beams at the detected cell; the peak gives sin(az) (cone angle, see README).
* detections.png - truth against the detection in range and azimuth.
"""
import dataclasses
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # python -I drops the script directory

import numpy as np

from radarsim import Leakage, RadarConfig, Scene, Target, analytic, angle, plots, process_frame, simulate_frame, wall_clutter


def main(argv=None):
    ap = plots.base_parser(__doc__.split("\n")[0])
    ap.add_argument("--bench", action="store_true", help="bench setup: 1 Tx / 2 Rx, one face")
    ap.add_argument("--fixed", action="store_true", help="fixed-point FIR and FFTs")
    ap.add_argument("--rcs", type=float, default=0.05, help="drone RCS in m^2 (default %(default)s)")
    args = ap.parse_args(argv)

    cfg = RadarConfig.bench() if args.bench else RadarConfig.default()
    cfg = dataclasses.replace(cfg, waveform=dataclasses.replace(cfg.waveform, n_chirps=64 if args.quick else 256))
    if args.fixed:
        cfg = dataclasses.replace(cfg, fixed=dataclasses.replace(cfg.fixed, fir=True, range_fft=True, doppler_fft=True))
    face = cfg.array.face_boresight_deg
    drone = Target(range_m=120.0, az_deg=face + 15.0, el_deg=5.0, velocity_mps=8.0, rcs_m2=args.rcs, rcs_model="constant")
    wall = wall_clutter(40.0, face - 20.0, 6.0, 0.0, 1000.0, 12, seed=args.seed)
    scene = Scene(targets=wall + (drone,), leakage=Leakage(), seed=args.seed)

    frame = simulate_frame(scene, cfg)
    prod = process_frame(frame, cfg)
    print(f"{cfg.array.n_rx} Rx x {cfg.array.n_tx} Tx, {cfg.waveform.n_chirps} chirps, ADC peak {frame.stats['peak_dbfs']:.1f} dBFS, "
          f"clipped {frame.stats['clip_count']} samples, noise {frame.stats['noise_rms_dbfs']:.1f} dBFS rms")
    print(f"expected coherent SNR of the drone (analytic): {analytic.expected_snr_db(drone, cfg):.1f} dB")
    print(f"{'':10s}{'range m':>9s}{'v m/s':>8s}{'az deg':>8s}{'el deg':>8s}{'SNR dB':>8s}")
    print(f"{'truth':10s}{drone.range_m:9.1f}{drone.velocity_mps:8.1f}{drone.az_deg:8.1f}{drone.el_deg:8.1f}{'':>8s}")
    for d in prod.detections:
        print(f"{'detected':10s}{d.range_m:9.1f}{d.velocity_mps:8.1f}{d.az_deg:8.1f}{d.el_deg:8.1f}{d.snr_db:8.1f}")
    if len(prod.detections) > 1:
        print("(extra detections are CFAR false alarms in the noise: the realised Pfa is ~1e-5, see README)")
    if not prod.detections:
        print("(no detection: the drone is below the CFAR threshold with this RCS / setup)")
    if prod.fixed:
        print("fixed-point stages:", prod.fixed)

    out = Path(args.out)
    plt = plots.pyplot(args.show)
    fig, ax = plots.new_figure(plt)
    im = plots.plot_rd_map(prod, ax[0][0], prod.detections)
    fig.colorbar(im, ax=ax[0][0]).set_label("dB")
    plots.save(fig, out / "rd_map.png", args.show)

    fig, ax = plots.new_figure(plt)
    if prod.detections:
        d = prod.detections[0]
        snap = prod.rd_cube[:, :, d.doppler_bin, d.range_bin]
        u_grid, p = None, 0.0
        for row in snap:
            u_grid, pr = angle.beam_spectrum(row, cfg)
            p = p + pr
        plots.plot_angle_spectrum(u_grid, p, ax[0][0], truth=drone.az_deg - face)
    plots.save(fig, out / "angle_spectrum.png", args.show)

    fig, ax = plots.new_figure(plt)
    plots.plot_detection_overlay(prod, (drone,), ax[0][0])
    plots.save(fig, out / "detections.png", args.show)
    print("plots written to", out)
    return prod


if __name__ == "__main__":
    main()
