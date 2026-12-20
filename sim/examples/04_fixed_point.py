"""Fixed-point stages against the float reference, and integer test vectors for the FPGA.

    python3 -I sim/examples/04_fixed_point.py [--widths 12:24] [--out DIR] [--quick] [--show]

For each word width w the FIR (coefficients and output), the range FFT and the Doppler FFT (data, twiddle and
window width) are run in integers and compared with the float stage on the same input. The SQNR rises ~6 dB per
bit; read it against the scene's own noise floor to see how many bits keep the quantisation error well below
the noise (the error only matters once it approaches the thermal/ADC noise). Then one small frame's stage vectors (ADC codes, FIR output, range-FFT output and its BFP exponent)
are written with ``vectors.write_vectors`` (npz + hex + manifest.json) to ``<out>/vectors``.
"""
import dataclasses
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # python -I drops the script directory

import numpy as np

from radarsim import RadarConfig, Scene, Target, plots, simulate_frame, wall_clutter
from radarsim import fixedpoint as fx
from radarsim.clutter import remove_static
from radarsim.doppler import doppler_fft, doppler_fft_fixed
from radarsim.range_fft import range_fft, range_fft_fixed
from radarsim.vectors import write_vectors


def sqnr_db(ref, got):
    return 10 * math.log10(float(np.sum(np.abs(ref) ** 2) / np.sum(np.abs(got - ref) ** 2)))


def main(argv=None):
    ap = plots.base_parser(__doc__.split("\n")[0])
    ap.add_argument("--widths", default="12:24", help="lo:hi word widths (default %(default)s)")
    args = ap.parse_args(argv)
    lo, hi = (int(v) for v in args.widths.split(":"))
    widths = [14, 18] if args.quick else list(range(lo, hi + 1, 2))

    cfg = RadarConfig.default()
    cfg = dataclasses.replace(cfg, waveform=dataclasses.replace(cfg.waveform, n_chirps=16 if args.quick else 64))
    face = cfg.array.face_boresight_deg
    targets = wall_clutter(30.0, face + 15.0, 5.0, 0.0, 1000.0, 6, seed=args.seed) + (
        Target(range_m=80.0, az_deg=face - 10.0, velocity_mps=7.0, rcs_m2=0.5, phase_rad=0.3),)
    scene = Scene(targets=targets, seed=args.seed)
    frame = simulate_frame(scene, cfg)
    tx = frame.tx_of_chirp
    ref_dec = frame.decimated                                   # float FIR on the ADC codes
    ref_rng = range_fft(ref_dec, cfg)
    ref_dop = doppler_fft(remove_static(ref_rng, cfg, tx), cfg, tx)

    print(f"{'width':>6s}{'FIR dB':>9s}{'range FFT dB':>14s}{'Doppler FFT dB':>16s}{'saturations':>13s}")
    series = {"FIR": [], "range FFT": [], "Doppler FFT": []}
    for w in widths:
        fixed = dataclasses.replace(cfg.fixed, fir=True, fir_coef_bits=w, fir_out_bits=w, fft_data_bits=w,
                                    fft_twiddle_bits=w, window_bits=w)
        c = dataclasses.replace(cfg, fixed=fixed)
        f_fir = simulate_frame(scene, c)                         # same seed: the same ADC codes, integer FIR
        s_fir = sqnr_db(ref_dec, f_fir.decimated)
        # range FFT alone: integers in, the float FFT of the same samples as reference
        codes, _ = fx.quantize(ref_dec, w - 1, w)
        out = range_fft_fixed(codes, c)
        s_rng = sqnr_db(range_fft(codes / 2.0 ** (w - 1), c), fx.to_float(out, 2.0 ** -(w - 1)))
        # Doppler FFT alone: the float cleaned range cube in, normalised and quantised to w bits
        clean = remove_static(ref_rng, c, tx)
        rd, d_out = doppler_fft_fixed(clean, c, tx)
        s_dop = sqnr_db(doppler_fft(clean, c, tx), rd)
        sat = out.saturations + d_out.saturations + f_fir.stats["fir_saturations"]
        for k, v in zip(series, (s_fir, s_rng, s_dop)):
            series[k].append(v)
        print(f"{w:6d}{s_fir:9.1f}{s_rng:14.1f}{s_dop:16.1f}{sat:13d}")
    print(f"SQNR rises ~6 dB per bit; the scene's noise floor is {frame.stats['noise_rms_dbfs']:.0f} dBFS rms, "
          "so a stage is noise-limited once its SQNR (re. the signal) is well above the signal-to-noise ratio of the data.")

    # one small frame's vectors at the default widths
    vec_cfg = dataclasses.replace(cfg, waveform=dataclasses.replace(cfg.waveform, n_chirps=4),
                                  fixed=dataclasses.replace(cfg.fixed, fir=True, range_fft=True))
    vf = simulate_frame(scene, vec_cfg)
    r_out = range_fft_fixed(vf.decimated_codes, vec_cfg)
    path = write_vectors(
        Path(args.out) / "vectors", "frame",
        {"adc_codes": vf.adc_codes, "fir_out": vf.decimated_codes, "range_fft_re": r_out.re, "range_fft_im": r_out.im},
        {"adc_codes": vec_cfg.adc.bits, "fir_out": vec_cfg.fixed.fir_out_bits,
         "range_fft_re": vec_cfg.fixed.fft_data_bits, "range_fft_im": vec_cfg.fixed.fft_data_bits},
        vec_cfg, exponents={"range_fft": r_out.exponent})
    print(f"vectors written to {path} (range-FFT BFP exponent {r_out.exponent}, saturations {r_out.saturations})")

    plt = plots.pyplot(args.show)
    fig, ax = plots.new_figure(plt)
    plots.plot_sqnr_vs_width(ax[0][0], widths, series)
    plots.save(fig, Path(args.out) / "sqnr_vs_width.png", args.show)
    print("plots written to", args.out)


if __name__ == "__main__":
    main()
