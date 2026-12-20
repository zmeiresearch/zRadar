"""IF coupling-network transient at the chirp start: is the ADC window start at 12 us adequate? (AFE_SELECTION.md:46)

    python3 -I sim/examples/05_coupling_transient.py [--out DIR] [--quick] [--show]

Time-domain model of the IF chain in periodic steady state over two chirps (``radarsim.transient``): the Tx leakage
following the LO ramp program and gated by the Tx mute, through C201/R201 (2.94 kHz), U200 (x10), the carrier's
3.3 nF C0G coupling into the AFE's 5 kOhm (9.6 kHz), the AFE's optional internal high-pass, VGA and AAF; then the real
FIR, Hann window, range FFT and zero-Doppler notch against the sim's own noise per bin.

Prints the level vs time for the built behaviour and for the Tx-on alternatives, then one table of options, each at its
worst case over the leakage phase (0-180 deg, set by the leakage path, unknown before the bench) and the beat
(0.6-2 kHz): level at the window start and peak over the window (> 0 dBFS: the ADC clips; the model is linear),
one chirp's worst range bin and what the notch leaves with 0.1 % amplitude + 1 ns timing jitter, the jitter that lifts
the notched residual to the noise, and the range resolution. Nothing is decided here. PNGs go to
``sim/examples/out/`` (git-ignored) unless ``--out`` says otherwise.
"""
import dataclasses
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # python -I drops the script directory

import numpy as np

from radarsim import RadarConfig, plots
from radarsim import transient as tr
from radarsim.range_fft import range_axis_m

SIGMA_AMP, SIGMA_T = 1e-3, 1e-9      # reference jitter for the notch column
TIMES_US = (12, 16, 20, 30, 50, 80, 120, 159)
BUILT = "C201 4.7 nF, muted, window 12 us (built)"


def worst(tcfg, cfg, noise, nch, seed, phases, beats, blank=0.0):
    """Worst case of each metric over the phase x beat grid -> (dict, (phase, beat) of the worst notched case)."""
    rows = []
    for p in phases:
        for f in beats:
            s = tr.evaluate(dataclasses.replace(tcfg, phase_deg=p, f_beat_hz=f), cfg, noise=noise, sigma_amp=SIGMA_AMP,
                            sigma_t_s=SIGMA_T, blank_s=blank, n_chirps=nch, seed=seed)
            rows.append((p, f, s))
    w = max(rows, key=lambda r: r[2].notched_peak_db_re_noise)
    return {"start": max(r[2].start_dbfs for r in rows), "peak": max(r[2].peak_dbfs for r in rows),
            "bin": max(r[2].peak_bin_db_re_noise for r in rows),
            "notched": w[2].notched_peak_db_re_noise, "extent": max(r[2].notched_extent_m for r in rows),
            "res": rows[0][2].resolution_m}, (w[0], w[1])


def main(argv=None):
    ap = plots.base_parser(__doc__.split("\n")[0])
    args = ap.parse_args(argv)
    nch = 16 if args.quick else 64
    phases = (0, 90) if args.quick else tuple(range(0, 181, 15))
    beats = (1000.0,) if args.quick else (600.0, 1000.0, 2000.0)
    cfg = RadarConfig.default()
    base = tr.TransientConfig()
    noise = tr.noise_reference(cfg, n_chirps=nch, seed=args.seed)

    print("chain (hand-owned sheets, read only):")
    print(f"  RF card  C201 {base.c201_f * 1e9:.2g} nF (RF rev 0.3.9) + R201 1.1 kOhm (+{base.r_source_ohm:.0f} Ohm source, UNVERIFIED): {base.hpf_rf_hz:.0f} Hz,"
          f" tau {1e6 / (2 * np.pi * base.hpf_rf_hz):.1f} us; U200 x10; R204/C206 4.8 MHz")
    print(f"  carrier  3.3 nF C0G per leg (afe sheet, C1001..C1027) into 5 kOhm: {base.hpf_afe_hz:.0f} Hz, "
          f"tau {1e6 / (2 * np.pi * base.hpf_afe_hz):.1f} us")
    print(f"  AFE5801  register 7[1] INTERNAL_AC_COUPLING 0 = AC (corner not in SLOS591D: {base.f_internal_hz / 1e3:.0f} kHz "
          "UNVERIFIED), 1 = DC")
    print(f"  LO ramp  up {cfg.waveform.t_ramp_s * 1e6:.0f} us, down {base.t_down_s * 1e6:.0f} us, dwell "
          f"{(cfg.waveform.t_chirp_s - cfg.waveform.t_ramp_s - base.t_down_s) * 1e6:.0f} us; ADC window from "
          f"{cfg.waveform.t_win_start_s * 1e6:.0f} us; {cfg.array.n_tx} Tx alternating")
    print(f"  leakage  {base.isolation_db:.0f} dB isolation; steady-state model's tone at 1 kHz: "
          f"{tr.evaluate(base, cfg, noise=noise, n_chirps=nch).tone_dbfs:.1f} dBFS (what link_budget.py calls the leakage level)")
    print(f"  noise    {noise.adc_rms_dbfs:.1f} dBFS rms at the ADC input (per option, shaped by its own high-passes)")

    modes = [("muted over retrace + dwell (built)", base),
             ("C201 47 nF (before rev 0.3.9), muted", dataclasses.replace(base, c201_f=47e-9)),
             ("Tx on from the dwell start (-15 us)", dataclasses.replace(base, t_unmute_s=-15e-6)),
             ("Tx always on, equal Tx", dataclasses.replace(base, gated=False))]
    print("\nlevel |y| at the ADC (dBFS) vs time from the ramp start, worst over the leakage phase, 1 kHz beat:")
    print(f"{'':38}" + "".join(f"{t:>6}us" for t in TIMES_US))
    for label, tc in modes:
        lv = np.max([tr.level_vs_time(tr.simulate_transient(dataclasses.replace(tc, phase_deg=p), cfg), TIMES_US)
                     for p in phases], axis=0)
        print(f"  {label:36}" + "".join(f"{v:8.1f}" for v in lv))

    c20 = tr.with_window_start(cfg, 20e-6)
    options = [
        (BUILT, base, cfg, 0.0),
        ("C201 47 nF (before RF rev 0.3.9)", dataclasses.replace(base, c201_f=47e-9), cfg, 0.0),
        ("C201 10 nF (14 kHz)", dataclasses.replace(base, c201_f=10e-9), cfg, 0.0),
        ("window from 20 us", base, c20, 0.0),
        ("blank first 20 us of the record", base, cfg, 20e-6),
        ("carrier C 1 nF (32 kHz)", dataclasses.replace(base, c_afe_f=1e-9), cfg, 0.0),
        ("carrier C 330 pF (96 kHz)", dataclasses.replace(base, c_afe_f=330e-12), cfg, 0.0),
        ("AFE AC-coupled, 10 kHz (UNVERIFIED)", dataclasses.replace(base, internal_ac_bit=0), cfg, 0.0),
        ("isolation 60 dB", dataclasses.replace(base, isolation_db=60.0), cfg, 0.0),
        ("Tx on from the dwell start", modes[2][1], cfg, 0.0),
        ("Tx always on, equal Tx", modes[3][1], cfg, 0.0),
        ("Tx always on, Tx2 -1 dB / +20 deg", dataclasses.replace(modes[3][1], tx_gain=(1.0, 0.89),
                                                                   tx_phase_deg=(0.0, 20.0)), cfg, 0.0),
        ("Tx always on, Tx2 -3 dB / +60 deg", dataclasses.replace(modes[3][1], tx_gain=(1.0, 0.71),
                                                                   tx_phase_deg=(0.0, 60.0)), cfg, 0.0),
    ]
    print(f"\noptions, worst case over phase {phases[0]}-{phases[-1]} deg x beat "
          f"{min(beats) / 1e3:.1f}-{max(beats) / 1e3:.1f} kHz (> 0 dBFS = ADC clips):")
    print(f"{'option':46}{'start':>7}{'peak':>7}{'bin':>8}{'notch':>8}{'to':>6}{'amp lim':>9}{'t lim':>7}{'res':>6}")
    print(f"{'':46}{'dBFS':>7}{'dBFS':>7}{'dB re n':>8}{'dB re n':>8}{'m':>6}{'%':>9}{'ns':>7}{'m':>6}")
    results = {}
    for label, tc, c, blank in options:
        n = tr.noise_reference(tr.matching_cfg(tc, c), nch, args.seed, blank_s=blank)   # noise shaped by this option's corners
        m, (pw, fw) = worst(tc, c, n, nch, args.seed, phases, beats, blank)
        rw = tr.simulate_transient(dataclasses.replace(tc, phase_deg=pw, f_beat_hz=fw), c)
        la = tr.jitter_limit(rw, c, n, "amplitude", blank, nch, args.seed)
        lt = tr.jitter_limit(rw, c, n, "time", blank, nch, args.seed)
        results[label] = (tc, c, pw, fw)
        print(f"{label:46}{m['start']:7.1f}{m['peak']:7.1f}{m['bin']:8.1f}{m['notched']:8.1f}{m['extent']:6.1f}{la * 100:9.3f}{lt * 1e9:7.1f}"
              f"{m['res']:6.2f}")
    print(f"('bin': one chirp's worst range bin; 'notch': after the zero-Doppler notch with {SIGMA_AMP * 100:.1f} % amplitude "
          f"+ {SIGMA_T * 1e9:.0f} ns timing jitter, 'to' the farthest range where it is above the noise; 'lim': jitter that lifts the notched residual to the noise, at the worst "
          "phase / beat)")

    print(f"\nmixer DC offset and HSWA2 glitch alone (UNVERIFIED sizes), built timing:")
    for label, tc in (("DC 1 mV at the ramp start", dataclasses.replace(base, isolation_db=300.0, dc_ramp_start_v=1e-3)),
                      ("DC drifts 1 mV over the ramp", dataclasses.replace(base, isolation_db=300.0, dc_ramp_end_v=1e-3)),
                      ("glitch 5 mV / 1 us", dataclasses.replace(base, isolation_db=300.0, glitch_v=5e-3))):
        s = tr.evaluate(tc, cfg, noise=noise, n_chirps=nch, seed=args.seed)
        print(f"  {label:32} start {s.start_dbfs:6.1f} dBFS, worst bin {s.peak_bin_db_re_noise:5.1f} dB re noise")

    plt = plots.pyplot(args.show)
    out = Path(args.out)
    fig, ax = plots.new_figure(plt)
    a = ax[0][0]
    for (label, key), col in zip((("muted (built)", BUILT),
                                  ("Tx always on, equal Tx", "Tx always on, equal Tx"),
                                  ("Tx always on, Tx2 -3 dB / +60 deg", "Tx always on, Tx2 -3 dB / +60 deg")),
                                 plots.SERIES):
        tc, c, pw, fw = results[key]
        r = tr.simulate_transient(dataclasses.replace(tc, phase_deg=pw, f_beat_hz=fw), c)
        t, y = r.within_ramp(0)
        a.plot(t * 1e6, tr.dbfs(y, cfg), color=col, linewidth=1.5, label=f"{label} (phase {pw} deg, {fw / 1e3:.1f} kHz)")
    a.axvline(cfg.waveform.t_win_start_s * 1e6, color=plots.MUTED, linewidth=0.8)
    a.axhline(0.0, color=plots.MUTED, linewidth=0.8, linestyle="--")
    a.set_ylim(-60, 15)
    plots.style(a, "time from ramp start (us)", "|ADC input| (dBFS)",
                "IF at the ADC over the ramp, worst notched case (window opens at the line, 0 dBFS dashed)")
    plots._legend(a, loc="upper right")
    plots.save(fig, out / "transient_time.png", args.show)

    fig, ax = plots.new_figure(plt)
    a = ax[0][0]
    r_m = range_axis_m(cfg)
    for (label, key), col in zip((("muted (built)", BUILT),
                                  ("Tx always on, Tx2 -3 dB / +60 deg", "Tx always on, Tx2 -3 dB / +60 deg")), plots.SERIES):
        tc, c, pw, fw = results[key]
        r = tr.simulate_transient(dataclasses.replace(tc, phase_deg=pw, f_beat_hz=fw), c)
        raw, resid = tr.notch_residual(r, cfg, SIGMA_AMP, SIGMA_T, nch, args.seed)
        a.plot(r_m, 10 * np.log10(np.maximum(raw, 1e-300) / noise.bin_power), color=col, linewidth=1.5,
               label=f"{label}: one chirp")
        a.plot(r_m, 10 * np.log10(np.maximum(resid, 1e-300) / noise.bin_power), color=col, linewidth=1.0, linestyle="--",
               label=f"{label}: after the notch")
    a.set_xlim(0, 40)
    a.set_ylim(-30, None)
    plots.style(a, "range (m)", "power per bin re noise (dB)", "leakage per range bin (notch with 0.1 % / 1 ns jitter)")
    plots._legend(a, loc="upper right")
    plots.save(fig, out / "transient_range_bins.png", args.show)
    print("plots written to", args.out)


if __name__ == "__main__":
    main()
