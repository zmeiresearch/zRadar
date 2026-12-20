# sim/: FMCW-DBF radar simulator (Python golden reference)

A Python model of the whole 5.8 GHz signal chain: point targets in 3-D, the dechirped IF, the analog front end and
noise, the 25 MS/s ADC, the ÷8 decimator, range FFT, clutter removal, Doppler FFT with TDM-MIMO compensation,
non-coherent sum and CA-CFAR, digital beamforming and the detection list. Two jobs:

1. **A learning tool.** Every stage is explained in its module docstring and in the section "Signal chain" below.
2. **A golden reference.** The FIR decimator, window and FFT stages also exist as integer versions with
   configurable word widths and an exporter for test vectors, so bench software and FPGA stages can be checked
   bit for bit (`PROCESSING.md`, "Prototype on the PC first").

One face is simulated at a time (the face boresight is a parameter); targets behind it are dropped.

## Quick start

The system `python3` may lack scipy, matplotlib and pytest. Use a venv (outside the repo or as `.venv/`, which is git-ignored):

```
python3 -m venv .venv && .venv/bin/pip install -r sim/requirements.txt
.venv/bin/python -I -m pytest sim -q -m "not slow"     # fast suite (a few seconds)
.venv/bin/python -I -m pytest sim -q                   # + full-frame SNR checks and example smoke runs (~25 s)
.venv/bin/python -I sim/examples/01_single_target.py          # add --bench for 1 Tx / 2 Rx, --fixed for integers
.venv/bin/python -I sim/examples/02_drone_vs_wall.py --trials 10   # about 5 minutes: 90 full frames
.venv/bin/python -I sim/examples/03_adc_bits_sweep.py [--strong leakage] [--boost-db 12]
.venv/bin/python -I sim/examples/04_fixed_point.py
.venv/bin/python -I sim/examples/05_coupling_transient.py    # IF coupling transient at the chirp start (about 1 minute)
.venv/bin/python -I sim/examples/06_detection_loss.py           # Pd vs SNR, detector loss; ~15 min on 9 cores (3600 frames)
```

`python -I` ignores the script directory, so the examples add `sim/` to `sys.path` themselves and
`pytest.ini` sets `pythonpath = .`. Every example takes `--out`, `--show`, `--seed` and `--quick`; PNGs go to
`sim/examples/out/` by default. `python3 -I link_budget.py` is read, never modified (`analytic.load_link_budget`
runs it with its output swallowed).

```python
from radarsim import RadarConfig, Scene, Target, simulate_frame, process_frame
cfg = RadarConfig.default()                       # or .bench(), .afe5809(); dataclasses.replace(...) for variants
scene = Scene(targets=(Target(range_m=120, az_deg=60, el_deg=5, velocity_mps=8, rcs_m2=0.05),), seed=1)
products = process_frame(simulate_frame(scene, cfg), cfg)
print(products.detections)                         # range, velocity, azimuth, elevation, SNR
```

## Signal chain

```
Target(R, az, el, v, RCS) ──► dechirp beat ──► RF/IF gain + thermal noise ──► HPF 29 kHz, HPF 9.6 kHz, RC LPF, AFE VGA, AAF 7.5 MHz
   scene.py        beat.py                              frontend.py
──► ADC 25 MS/s, N bit, clip ──► ÷8 FIR ──► window + range FFT ──► zero-Doppler notch ──► Doppler FFT + TDM compensation
      adc.py                    decimate.py    range_fft.py            clutter.py                doppler.py
──► NCI + 2-D CA-CFAR ──► DBF azimuth, Tx phase elevation, SNR on the detected cells ──► detections
      cfar.py                              angle.py, pipeline.py
```

* **Dechirp beat (`beat.py`).** Mixing the received chirp with the transmitted one leaves a tone at
  f_b = 2 R S / c + 2 v / λ, S = 625 GHz/ms (4.17 kHz per metre). Its phase carries everything else: the Doppler
  phase per chirp 4π v T_c / λ, the Rx element phase −2π d u_x / λ and the Tx phase −2π d_tx sin(el) / λ. The IF is
  computed straight at the ADC instants (an out-of-band tone aliases exactly as in hardware).
* **Real mixer, image noise.** The mixer is real (not IQ), so noise from the image band folds in: +3 dB on the noise
  figure (`receiver.image_noise_db`).
* **High-passes matter for leakage.** The Tx→Rx leakage is a near-DC beat (0.6-2 kHz); the 29 kHz (RF rev 0.3.9) and 9.6 kHz
  high-passes cut it by 37-58 dB in steady state (2 kHz / 0.6 kHz); its turn-on transient is in `transient.py`. Strong static returns set the ADC headroom, not the target.
* **Why ×8 oversampling.** The ADC runs at 25 MS/s but the beat band needs 3.1 MS/s. A 128-tap FIR with ≥ 60 dB above
  1.9 MHz removes everything that would alias, so the analog AAF can stay a mild 3rd-order 7.5 MHz filter.
* **Windows and their losses.** Hann windows (range and Doppler) cut the sidelobes from −13 to −31 dB and cost
  1.76 dB of coherent gain each. They also widen the mainlobe (−3 dB width 1.44 × the Rayleigh resolution 1.68 m): two
  equal targets are resolved at 2.5 × 1.68 m but not at 2 ×, where in-phase Hann responses form a flat top.
* **Zero-Doppler notch.** A static scatterer has the same range-FFT value on every chirp of a Tx. Subtracting each Tx's
  mean over chirps removes the wall and the leakage before the Doppler FFT. The price: a hovering drone (v = 0) is
  removed too (`test_hovering_drone_is_notched`). The Doppler bins |k| ≤ 1 are then treated as notched and excluded from CFAR.
* **TDM compensation.** Tx 1 fires one T_c after Tx 0. A mover has gained 2π k i / (n_dop n_tx) extra phase by then; without
  removing it the Tx1/Tx0 phase would be read as an elevation. Valid only for |v| < λ/(4 n_tx T_c) = 32 m/s.
* **NCI + CFAR.** Powers are summed over the 16 virtual channels, and a 2-D cell-averaging CFAR (guard 2/2, training 8/4) sets
  the threshold from the training sum with the *exact* Beta-distribution factor for a sum of 16 Gamma-distributed channels
  at Pfa 1e-6 (`cfar.ca_cfar_scale`). Windowed neighbours are correlated, so the realised Pfa is approximate: about 1e-5
  measured on 177k noise cells (2 alarms), i.e. within an order of magnitude.
* **DBF cone angle.** A horizontal array measures u = cos(el) sin(az), not the azimuth. The elevation from the Tx phase is
  estimated first and az = arcsin(u / cos el) corrects for it. With d_tx = λ the phase fixes sin(el) only modulo 1 (a 60° span); the estimate is placed in the interval −5…+55° (owner,
  2026-12-03: horizon-referenced, csc² beam tilted slightly up) by wrapping around its centre in sin(el). A return from outside
  it aliases in: −20° (a ground-bounce image) reads as 41° (`test_elevation_outside_interval_aliases`).
* **Calibration.** `angle.estimate_calibration` turns a reflector at a known direction into a per-channel complex correction
  (channel 0 = 1); `ProcessingConfig.channel_cal` applies it before the angle estimate.

## Conventions

* SI units internally, angles in degrees at the API, dB only at interfaces.
* Global frame: x right, y = system boresight, z up. Azimuth from +y toward +x (positive = right), elevation positive up.
  The face frame is the global frame rotated by `array.face_boresight_deg`; Rx elements lie on its x′ axis at
  (n − (N−1)/2)·d, Tx i at z = i·d_tx.
* Radial velocity v = dR/dt: receding is positive and maps to a positive Doppler bin.
* TDM order: chirp m is sent by Tx `m % n_tx` (interleaved, owner 2026-12-03; it is what gives `CONCEPT.md`'s ±32 m/s). Virtual channel index = `tx * n_rx + rx`.
* `ConfigError` (at config construction, names the dotted field), `ScenarioError` (invalid target), `ValueError` (stage
  shape mismatch). A refused call changes nothing; no stage mutates its inputs; the same config, scene and seed give
  identical output.

## Parameter provenance

Every config field carries its source: a repository document line, or `ASSUMPTION` where nothing fixes it.
Table generated by `RadarConfig.default().parameter_table()` (a test refuses a field without a source). The assumptions
to confirm with the measured hardware are the ones starting with `ASSUMPTION` (FIR design, AFE noise at every gain, CFAR and
clutter settings). The bench Rx spacing is λ in `bench()` until the panels are mounted: set the measured distance.

| parameter | default | source |
|---|---|---|
| `waveform.f_start_hz` | `5750000000.0` | CONCEPT.md:50 (sweep 5.75-5.85 GHz) |
| `waveform.bandwidth_hz` | `100000000.0` | CONCEPT.md:50 |
| `waveform.t_ramp_s` | `0.00016` | LO_DESIGN_INPUT.md:68 (160 us up-ramp) |
| `waveform.t_chirp_s` | `0.0002` | LO_DESIGN_INPUT.md:134 (200 us period, Tx muted in the down-ramp) |
| `waveform.t_win_start_s` | `1.2e-05` | LO_DESIGN_INPUT.md:135 (ADC window starts 12 us into the ramp) |
| `waveform.t_win_len_s` | `0.000148` | LO_DESIGN_INPUT.md:135 (148 us window, 92.5 MHz used) |
| `waveform.n_chirps` | `256` | CONCEPT.md:52 (256 chirps = 2 Tx x 128) |
| `array.n_rx` | `8` | CONCEPT.md:37 (8 Rx columns per face) |
| `array.rx_spacing_m` | `None` | CONCEPT.md:37 (None = lambda/2 = 2.59 cm); bench(): lambda, owner 2026-12-03 (panels, likely wider) |
| `array.n_tx` | `2` | CONCEPT.md:40 (2 Tx stacked vertically, TDM) |
| `array.tx_spacing_m` | `None` | CONCEPT.md:40 (<= lambda); None = lambda, fits the elevation interval below |
| `array.el_min_deg` | `-5.0` | CONCEPT.md section 3, owner 2026-12-03 (elevation interval -5...+55 deg) |
| `array.el_max_deg` | `55.0` | CONCEPT.md section 3, owner 2026-12-03 (elevation interval -5...+55 deg) |
| `array.face_boresights_deg` | `(-45.0, 45.0)` | CONCEPT.md:37 (faces at +-45 deg) |
| `array.face_index` | `1` | ASSUMPTION: the +45 deg face is simulated; one face at a time (clarify answer) |
| `array.scan_loss_45_db` | `2.5` | link_budget.py:83 (-2.5 dB at 45 deg) |
| `array.rx_gain_dbi` | `11.0` | link_budget.py:16 (one Rx column) |
| `array.eirp_dbm` | `14.0` | link_budget.py:16 (ETSI 25 mW) |
| `array.tx_gain_dbi` | `5.0` | link_budget.py:17 (flood Tx) |
| `receiver.rf_mode` | `sensitive` | link_budget.py:94 (sensitive / robust) |
| `receiver.afe_gain_db` | `None` | AFE5801 VGA -5..+31 dB in 0.125 dB steps (CARRIER_DESIGN_INPUT.md:277); None = mode default |
| `receiver.image_noise_db` | `3.0` | link_budget.py:43 (real mixer, image-band noise folds in) |
| `receiver.preamp_gain_v` | `10.0` | link_budget.py:97 (OPA1611 x10) |
| `receiver.preamp_en_v` | `1.3e-09` | link_budget.py:98, rf_cascade.py:15 (V/rtHz at the preamp input) |
| `receiver.afe_en_v` | `5.5e-09` | AFE_SELECTION.md:62 (5.5 nV/rtHz at 31 dB); ASSUMPTION: used at every gain (D13) |
| `receiver.hpf_rf_hz` | `29400.0` | RF_DESIGN_INPUT.md rev 0.3.9 (1.1 kOhm + ~50 Ohm source / 4.7 nF) |
| `receiver.hpf_carrier_hz` | `9600.0` | CARRIER_DESIGN_INPUT.md:279 (3.3 nF / 5 kOhm) |
| `receiver.lpf_rc_hz` | `4800000.0` | RF_DESIGN_INPUT.md:12 (100 Ohm / 330 pF); link_budget.py uses 5 MHz |
| `receiver.aaf_hz` | `7500000.0` | CARRIER_DESIGN_INPUT.md:267 (AFE5801 AAF) |
| `receiver.aaf_order` | `3` | CARRIER_DESIGN_INPUT.md:267 (3rd order) |
| `receiver.aaf_type` | `butter` | ASSUMPTION: Butterworth; the datasheet gives corner and order only |
| `receiver.ch_gain_db` | `None` | ASSUMPTION: per-channel gain error, None = ideal (AFE_SELECTION.md:34 raw <= 1 dB) |
| `receiver.ch_phase_deg` | `None` | ASSUMPTION: per-channel phase error, None = ideal (AFE_SELECTION.md:34 raw <= 10 deg) |
| `receiver.ch_hpf_tol` | `None` | ASSUMPTION: per-channel HPF corner tolerance, None = 0 (C0G +-5 %, AFE_SELECTION.md:34) |
| `receiver.tx_gain_db` | `None` | ASSUMPTION: per-Tx gain error, None = ideal |
| `receiver.tx_phase_deg` | `None` | ASSUMPTION: per-Tx phase error, None = ideal |
| `adc.fs_hz` | `25000000.0` | CARRIER_DESIGN_INPUT.md:267 (AFE5801 25 MS/s) |
| `adc.bits` | `12` | CARRIER_DESIGN_INPUT.md:276 (12 bit, two's complement) |
| `adc.vfs_peak_v` | `1.0` | CARRIER_DESIGN_INPUT.md:267 (2 Vpp differential full scale) |
| `adc.snr_dbfs` | `66.0` | link_budget.py:100 (AFE5801 66 dBc); None = ideal quantiser |
| `decimation.ratio` | `8` | CONCEPT.md:54 (25 -> 3.125 MS/s) |
| `decimation.numtaps` | `128` | ASSUMPTION: one 128-tap equiripple FIR (D5); the FPGA plan is CIC + compensation FIR (PROCESSING.md:42) |
| `decimation.f_pass_hz` | `1250000.0` | ASSUMPTION: passband edge (D5) |
| `decimation.f_stop_hz` | `1900000.0` | CONCEPT.md:54, PROCESSING.md:22 (>= 60 dB above 1.9 MHz) |
| `decimation.stop_weight` | `10.0` | ASSUMPTION: remez stopband weight (D5) |
| `decimation.alignment` | `inside` | D16, owner 2026-12-03 (PROCESSING.md): no raw sample before the 12 us window start ('inside'); 'preroll' lets the FIR reach back to 6.92 us |
| `processing.n_fft_range` | `512` | ASSUMPTION: next power of two above 446 samples (D9) |
| `processing.range_window` | `hann` | PROCESSING.md:48, link_budget.py:57 (Hann range window) |
| `processing.doppler_window` | `hann` | link_budget.py:57 (Doppler window 1.8 dB) |
| `processing.clutter` | `mean` | ASSUMPTION: zero-Doppler notch by mean subtraction per Tx; 'background' = EMA; 'none' |
| `processing.bg_alpha` | `0.1` | ASSUMPTION: EMA coefficient of the background subtractor |
| `processing.notch_halfwidth` | `1` | ASSUMPTION: Hann spreads the mean-subtraction null over Doppler bins 0, +-1 |
| `processing.tdm_compensation` | `True` | CONCEPT.md:52 (TDM-MIMO phase compensation) |
| `processing.cfar_guard` | `(2, 2)` | ASSUMPTION: CA-CFAR guard cells (range, Doppler) |
| `processing.cfar_train` | `(8, 4)` | ASSUMPTION: CA-CFAR training cells per side (range, Doppler) |
| `processing.cfar_pfa` | `1e-06` | CONCEPT.md:64, link_budget.py:57 (Pfa 1e-6) |
| `processing.n_beams` | `64` | PROCESSING.md:48-52, CONCEPT.md:64 (64 beams) |
| `processing.beamformer` | `fft` | PROCESSING.md:48-52 ('fft' zero-padded DFT or 'steering') |
| `processing.angle_taper` | `('taylor', 4, 25)` | ASSUMPTION: Taylor n=4, -25 dB, consistent with link_budget.py:57 (0.5 dB) |
| `processing.channel_cal` | `None` | per-virtual-channel calibration as (re, im) pairs, from angle.estimate_calibration |
| `processing.min_range_m` | `None` | ASSUMPTION: no minimum range gate |
| `processing.max_range_m` | `None` | ASSUMPTION: no maximum range gate |
| `fixed.fir` | `False` | switch: fixed-point FIR decimator |
| `fixed.range_fft` | `False` | switch: fixed-point window + range FFT |
| `fixed.doppler_fft` | `False` | switch: fixed-point window + Doppler FFT |
| `fixed.fir_coef_bits` | `18` | PROCESSING.md:81 (18-bit multipliers) |
| `fixed.fir_acc_bits` | `40` | PROCESSING.md:81 (>= 24-bit accumulators); ASSUMPTION: 40 |
| `fixed.fir_out_bits` | `16` | PROCESSING.md:34 (16-bit UDP samples) |
| `fixed.fft_data_bits` | `18` | PROCESSING.md:81 (18-bit data path); ASSUMPTION: 18 |
| `fixed.fft_twiddle_bits` | `18` | PROCESSING.md:81; ASSUMPTION: 18 |
| `fixed.window_bits` | `18` | PROCESSING.md:81; ASSUMPTION: 18 |
| `fixed.fft_scaling` | `bfp` | PROCESSING.md:81 (block floating point or per-stage scaling): 'bfp' or a tuple of per-stage shifts |
| `fixed.rounding` | `half_up` | ASSUMPTION: round half up, (x + 2^(s-1)) >> s (D10) |

## Golden-reference use

* Fixed stages: the FIR decimator (`fixedpoint.fir_decimate_fixed`), the window (`window_fixed`) and the radix-2 FFT
  (`fft_fixed`), used for the range FFT, the Doppler FFT and the clutter mean. Switch each with `cfg.fixed.fir / range_fft /
  doppler_fft`; any mix works (a float stage after a fixed one gets the integers converted back).
* Word widths (defaults from `PROCESSING.md`): ADC 12, FIR coefficients 18 (Q1.17), accumulator 40, FIR output 16, FFT data 18,
  twiddles 18, window 18. The accumulator rule `bits + coef_bits + ceil(log2(Σ|h_q| / 2^(coef_bits−1)))` is checked before the FIR
  runs; a violation raises `ConfigError`.
* Rounding: `half_up` = `(x + 2^(s−1)) >> s` or `truncate` = `x >> s` (arithmetic shift). Overflow saturates and is counted
  (`saturations`), it never wraps. Output scaling: FIR output shift = coef_frac + in_bits − out_bits, so ADC full scale maps
  to output full scale. Twiddles are `round(W·2^(tw−1))`, clamped to ±(2^(tw−1) − 1).
* FFT scaling: a tuple of per-stage shifts (applied unconditionally), or `"bfp"`: per stage the shift is 0 / 1 / 2 chosen
  from the maximum over the whole call (T = 54290 at 18 bit; a radix-2 butterfly grows a component by at most 1 + √2, so
  this never saturates). One call = one block = one exponent: the pipeline makes one call per frame, so the Doppler FFT stays
  coherent. A streaming FPGA FFT cannot know the frame maximum; vectors meant for one should use a shift schedule.
  `value ≈ float_fft · 2^(−exponent)`.
* Vectors: `vectors.write_vectors(dir, name, arrays, widths, cfg, exponents)` writes `name.npz`, one `name_<array>.hex`
  per array (two's complement, ⌈bits/4⌉ hex digits per line, row-major) and `manifest.json` (shapes, widths, exponents,
  BFP threshold, `cfg.fingerprint()` and the full config). `read_hex(path, bits, shape)` reads one back.
  Example 04 writes the ADC codes, FIR output and range-FFT output of a small frame.
* The independent scalar references in `tests/test_fixedpoint.py` pin the FFT and FIR bit for bit.

## Comparison with link_budget.py

`analytic.expected_snr_db` is the link-budget formula extended with the real filters, preamp, AFE and ADC noise and the actual
windows. With only the front-end thermal noise on, it differs from `link_budget.snr()` by a fixed list, pinned by
`test_expected_snr_decomposes_against_link_budget` and printed by example 02 (simulator minus link_budget):

| item | dB |
|---|---|
| effective record 142.7 µs (D16 `inside`; link_budget.py uses the same since 2026-12-05) | 0.00 |
| actual Hann range + Doppler losses instead of 1.8 + 1.8 | +0.08 |
| detector loss 3.75 (example 06) and radome 0.5 not applied | +4.25 |
| sensitive-mode NF vs the cascade table NF (both 1.88 dB since 2026-12-04; was 1.42 dB, −0.46) | 0.00 |
| preamp + AFE + ADC noise on top of thermal | ≈ −0.07 |

Example 02 sweeps a drone from 50 to 250 m beside a wall and reports Pd over Swerling-1 trials, the range where Pd = 0.5 and
`link_budget.rmax(12.8)` (≈ 172 m since the detector loss was booked, 2026-12-05; ≈ 201 m before). The simulator uses the 256-chirp coherent gain and the steady-state filter response;
the comparison is informative, not a pass band. A 10-trial run (about 4 minutes) gave Pd 1.0 at 50 m, 0.7 at 125-150 m, 0.4 at
175 m, 0.2 at 200 m and Pd = 0.5 near 167 m against 207 m from `link_budget.rmax(12.8)` at the time (201 m with the aligned NF): the CFAR on the non-coherent sum of
16 channels needs more SNR than the coherent 12.8 dB threshold (the integration loss between coherent and non-coherent
detection), and the realised Pfa is about 10× nominal. Above ~175 m the measured SNR is biased upward because only cells that
crossed the threshold are measured. **80-trial rerun (2026-12-05, 100-225 m in 12.5 m steps, wall at 120 m, D16 `inside`, detector
loss booked; about 50 min):** Pd 0.94 at 100 m, 0.68 at 150 m, 0.53 at 175 m, 0.49 at 188 m, 0.39 at 200 m; **Pd = 0.5 at 183 m
against 172 m** from `link_budget.rmax(12.8)`. The binomial error at 80 trials is ±0.056 per point, about ±9 m on the crossing.
The 11 m (0.6 dB) margin is mostly the 0.5 dB radome loss that link_budget books and the simulator does not model, plus the
realised Pfa (1.6e-6, +0.12 dB in example 06). The wall at 120 m leaves no visible dip. The booking is confirmed, slightly conservative.

**Detector loss (example 06, 2026-12-05, 200 Swerling-1 frames per point, 8-24 dB, D16 `inside`, no clutter).** Required
coherent SNR (`expected_snr_db`, i.e. actual windows, no straddle / angle taper / radome) at Pd 0.5 (Pd 0.9), Pfa 1e-6:

| detector | Pd 0.5 dB | Pd 0.9 dB |
|---|---|---|
| ideal coherent, noise known (link_budget.py's 12.8 / 21.2) | 12.77 | 21.14 |
| theory: non-coherent sum of 16 channels, exact noise | 15.86 (+3.09) | |
| theory: + CA-CFAR, 248 training cells (`analytic.pd_swerling1_nci`) | 15.88 (+0.02) | 24.19 |
| simulated, targets on range / Doppler bin centres | 16.08 (90 %: 15.82-16.38) | 24.39 |
| simulated, random range, velocity (2-15 m/s), azimuth, elevation | **16.40** (90 %: 16.11-16.69) | 24.71 |

The on-grid simulation agrees with theory (the chain behaves as an ideal square-law detector); range / Doppler straddle
adds ~0.3 dB. Realised Pfa without clutter 1.6e-6 (168 false alarms in 1.06e8 cells), worth 0.12 dB: the "about 10x"
above came from the run with the wall (clutter edges in the training cells). **Detector loss against link_budget.py:
3.63 dB at Pd 0.5 (3.75 dB at a true Pfa of 1e-6)**, almost all of it the non-coherent channel sum; coherent detection
would recover most of it (option after bring-up, `PROCESSING.md` §3). Booked in link_budget.py (owner, 2026-12-05) as a 3.75 dB "detector" loss replacing angle taper 0.5 + straddle 1.0, with the 142.7 µs record: 172 m / 149 m at 45° (Pd 0.5).

## Coupling-network transient (`transient.py`, example 05)

Modelled beside the pipeline, not in it (decision "coupling settling vs window", `AFE_SELECTION.md:46`; pending, owner).
The Tx leakage follows the LO ramp program (up 160 µs, down 25 µs, dwell 15 µs) and is gated by the Tx mute; it goes
through C201/R201 (29.4 kHz, τ 5.4 µs since RF rev 0.3.9; 2.94 kHz / 54 µs before), U200 ×10, the carrier's 3.3 nF C0G coupling into 5 kΩ (9.6 kHz, τ 16.5 µs)
and optionally the AFE's internal high-pass (register 7[1]; corner not in SLOS591D, 10 kHz UNVERIFIED). The periodic steady
state over two chirps (the Tx alternate; each Tx has its own leakage amplitude and phase, and the turn-off tail of one
carries into the next chirp) is exact in the frequency domain; it then goes through the real FIR, Hann window, range FFT
and zero-Doppler notch. All metrics use the total waveform at the ADC. 50 dB isolation, sensitive mode, worst case over the
leakage phase 0–180° (unknown before the bench) and beat 0.6–2 kHz (2026-12-05):

| option (each with C201 4.7 nF unless named) | window start dBFS | peak dBFS | after notch, dB re noise / out to | resolution |
|---|---|---|---|---|
| **built since RF rev 0.3.9: C201 4.7 nF (29 kHz), Tx muted, window 12 µs** | −10.1 | **−7.9** | 13 / 1.5 m | 1.68 m |
| C201 47 nF (3 kHz, before rev 0.3.9) | **+2.8** | +2.8 | 25 / 2.9 m | 1.68 m |
| C201 10 nF (14 kHz) | −8.0 | −5.4 | 18 / 1.5 m | 1.68 m |
| window from 20 µs | −8.1 | −8.1 | 14 / 1.5 m | 1.78 m |
| blank the first 20 µs of the record | −10.1 | −7.9 | 12 / 1.5 m | 1.96 m |
| carrier C 1 nF (32 kHz) | −7.6 | −7.6 | 2 / 0 m | 1.68 m |
| carrier C 330 pF (96 kHz) | −16.4 | −16.4 | −7 / 0 m | 1.68 m |
| AFE AC-coupled (10 kHz UNVERIFIED) | −4.6 | −4.5 | 8 / 1.5 m | 1.68 m |
| isolation 60 dB | −20.1 | −17.9 | 3 / 0 m | 1.68 m |
| Tx on through the retrace (equal / −3 dB +60° Tx) | −9.1 / −9.8 | −9.1 / −9.8 | 10 / 1.5 m | 1.68 m |

* With 47 nF the ADC clipped for the first ~2 µs of the window at the worst phase, and the 54 µs tail set the level
  across the whole window, so the window start and blanking were not the lever. **Decided (owner, 2026-12-05): C201
  4.7 nF** (RF rev 0.3.9). Cost: targets lose 1.75 dB at 10 m, 0.5 dB at 20 m, 4.8 dB at 5 m (first order, 29.4 kHz).
* With 4.7 nF the two corners (29 and 9.6 kHz) undershoot: the peak (−7.9 dBFS) is a few µs after the window start.
  The remaining options are fallbacks if the bench shows less margin (lower isolation, other leakage phase): carrier
  coupling 1 nF (rework, 2 caps per channel; 0.7 dB more loss at 10 m), Tx on through the retrace (GPIO2 timing only,
  ~1 dB here; it removes the step but not the ramp's own leakage, which at a 2 kHz beat swings 115° of phase per ramp),
  better isolation. The window start and blanking still buy almost nothing.
* After the notch the residual stays within ~1.5 m with 0.1 % amplitude + 1 ns timing jitter per chirp (it reaches the
  noise at 0.022 % / 9.8 ns): a near-range effect only. Noise per bin is shaped by each option's own high-passes.
* Mixer DC (1 mV at the ramp start: −53 dBFS) and an HSWA2 glitch (5 mV / 1 µs: −52 dBFS) are small; sizes UNVERIFIED.
* UNVERIFIED: R_source 50 Ω, the AFE internal corner, DC / glitch sizes; ADC and preamp clipping are not modelled.

## What is not modelled

Known gaps (each is a possible next stage):

* **PLL phase noise**, the main risk in `CONCEPT.md` §5: recommended next stage. Also chirp nonlinearity, PLL settling at the
  ramp start and the integer-boundary spur (`LO_DESIGN_INPUT.md` §3.2).
* **Rotor micro-Doppler** (asked for later; the scatterer interface is the extension point).
* ADC clipping by the transient below (the transient model is linear and does not feed `simulate_frame`; integration
  is a later step after the owner decides, see "Coupling-network transient").
* ADC SFDR / INL, VGA compression, crosstalk, channel timing skew, multipath, the csc² elevation pattern, merging both faces
  into one list, tracking.
* Noise is shaped per chirp record in the frequency domain (circular, poor below ~7 kHz where the high-passes remove
  everything anyway) and the filters act on tones in steady state: start-of-record transients are ignored.

Limits to keep in mind:

* |v| < 32 m/s for the TDM compensation (beyond it the Doppler bin aliases and the compensation is off by 2π / n_tx).
* Elevation −5…+55° with d_tx = λ (returns outside alias into it); `ConfigError` if d_tx (sin el_max − sin el_min) > λ.
* Range migration of fast targets (1.6 m per frame at 32 m/s) is simulated but costs coherent SNR; range–Doppler coupling
  (0.28 m at 30 m/s) is left in the reported range.
* A hovering drone is notched; the notch also costs targets near v = 0 (bins |k| ≤ 1, about ±0.5 m/s).
* The FFT windows are not normalised (their coherent gain is kept, and `analytic.expected_snr_db` accounts for it).

**D16, FIR alignment (decided by the owner, 2026-12-03): `inside`.** The ADC window starts at 12 µs for PLL settling
(`LO_DESIGN_INPUT.md` §3.2) and a 128-tap FIR needs 5.08 µs of samples per output, so no raw sample before 12 µs is used:
raw 12-159.8 µs, 446 outputs whose FIR centres span 14.5-157.3 µs (142.7 µs effective, 1.68 m, −0.15 dB against `preroll`).
`"preroll"` (FIR reaching back to 6.92 µs, 462 outputs, 1.62 m) stays available for comparison; revisit once the PLL settling
is measured on the bench. The rule, not the sample count, is the FPGA contract (the FPGA plans CIC + compensation FIR).
The example-02 range numbers above were run with `preroll`. Values to override once measured: the bench Rx spacing (`bench()` default λ: two panels give ±arcsin(λ / 2d) unambiguous, ±30° at λ, less when wider).
