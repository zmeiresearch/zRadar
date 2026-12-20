# DIY Drone-Detection Radar — Concept Notes

Status: concept / brainstorming. Figures marked *(verify)* are from memory and must be checked against current regulations or datasheets.

## 1. Requirements

| Item | Target |
|---|---|
| Licensing | Licence-exempt (ISM / SRD), **EU (CEPT/ETSI) initially** |
| Target | Mini drone, design RCS σ = 0.01 m² (−20 dBsm) |
| Range | 100–200 m minimum, more is better |
| Coverage | 180° azimuth × 60° elevation |
| Angle measurement | Digital beamforming (DBF) |

## 2. Band selection

**Chosen: 5.725–5.875 GHz ISM.** Easy construction, components readily available.

- EU: 25 mW (+14 dBm) EIRP, **no duty-cycle restriction** (confirmed by the user).
- US (for reference): FCC §15.245 (5785–5815 MHz) allows about +18.8 dBm, but only 30 MHz of bandwidth *(verify)*.
- **100 MHz sweep (5.75–5.85 GHz) → 1.5 m range resolution.** Chosen over 150 MHz to keep ~25 MHz guard bands (ramp flyback/overshoot, reference tolerance) and stay inside narrow-band VCO options (the alternative V940ME03-LF covers 5725–5875 MHz; `design/VCO_OPTIONS.md`). Detection range is unaffected.

Bands rejected: 433/915 MHz (too little bandwidth, the drone is smaller than λ), 2.4 GHz (crowded, poor Doppler resolution), 61 GHz and above (O₂ absorption, too hard for DIY).

Possible later upgrades:
- **24.0–24.25 GHz**: 100 mW EIRP (ETSI), about 1.9 W EIRP under FCC §15.245 *(verify)*.
- **10.5–10.6 GHz**: licence-exempt for radiodetermination, possibly 500 mW EIRP in the EU *(verify national plan)*.

Key insight: the regulations limit **EIRP**, not the receive antenna. For a fixed receive aperture, range is set by EIRP · A_e · T_int. Wavelength cancels out of the equation.

## 3. Architecture decisions

| Decision | Choice | Reason |
|---|---|---|
| Waveform | **FMCW, chirp sequence** | Under an EIRP cap a pulsed radar loses its duty cycle in average power. FMCW also needs only a low-rate ADC (beat signal < 2 MHz). |
| Tx | **One wide-beam floodlight** (~180° × 60°, ~5 dBi, ~9 dBm conducted) | Tx gain buys nothing under the EIRP cap. Lighting the whole volume gives every direction 100% dwell. |
| Rx | **Two flat faces at ±45°**, each scanning ±45° | A single face can't cover ±90°. Three faces would cost 24 channels. |
| Rx face (baseline) | 8 columns × 8 patches, λ/2 = 2.59 cm, ~21 × 21 cm | 8 Rx channels per face, 16 in total |
| Elevation coverage | **Fixed csc² pattern** via a passive feed network in each column | High-elevation targets are close, so gain is concentrated near the horizon |
| Elevation angle | **2 Tx stacked vertically, time-multiplexed MIMO**, spacing ≤ λ; Tx alternate every chirp; **elevation interval −5…+55°** (owner, 2026-12-03) | Phase comparison gives elevation without doubling the Rx channels. At spacing λ the phase spans exactly 60° of elevation; the processing maps it onto −5…+55° (centred on the interval in sin(el)), so returns from outside it (e.g. the ground-bounce image) alias into it. Interleaved Tx keeps the two measurements 200 µs apart (block order would double the unambiguous velocity but make the elevation depend on exact velocity compensation) |
| Beamforming | **Fully digital** in azimuth | Analog beamformers (e.g. ADAR1000, which is 8–16 GHz anyway) scan one beam at a time and lose dwell (≈ −8.5 dB) |
| Mixer | Real (non-IQ) at first | Costs 3 dB of noise figure. IQ is an upgrade path (+19% range, 2× ADC channels). |

The main FMCW difficulty is Tx→Rx leakage. Mitigations: separate Tx and Rx antennas, ≥ 50 dB isolation, AC coupling and an IF high-pass filter, background subtraction.

## 4. Waveform parameters

| Parameter | Value |
|---|---|
| Sweep | 100 MHz (5.75–5.85 GHz) in a 160 µs active ramp, repeated every 200 µs |
| Beat slope | 4.17 kHz/m (beat frequency at 300 m: 1.25 MHz) |
| Frame | 256 chirps (2 Tx × 128) = 51.2 ms, 36.5 ms coherent (142.7 µs effective record per chirp), ~20 frames/s |
| Velocity | ±32 m/s unambiguous, 0.51 m/s resolution |
| ADC | 25 MS/s, decimated ×8 to 3.125 MS/s per channel (Nyquist 1.56 MHz ≈ 375 m, 500 samples per chirp; decimation FIR ≥ 60 dB stopband above ~1.9 MHz) |

## 5. Link budget (summary of `link_budget.py`)

Receive chain (RF card, `design/rf_cascade.py`): PMA3-83LN+ LNA (NF 1.56 dB, 20.7 dB) → JSW2 switches with a second PMA3 or a bypass (sensitive / robust mode; BFCN band-pass optional) → MCA1-80LH+ passive mixer → HPF ~3 kHz → IF preamp (×10) → HPF 9.6 kHz / VGA / anti-alias filter → ADC.

- SSB noise figure 1.88 dB in sensitive mode (2.02 dB robust). Effective 4.9 dB with the real mixer. (Until 2026-12-04 a generic cascade gave 1.4 / 4.4 dB and ~205 m.)
- Receiver gain (RF board mode + AFE VGA: sensitive +8 dB, robust +26 dB) puts thermal noise ≈ 17–19 dB above the 12-bit ADC's noise density in band (< 0.1 dB penalty), ≈ −52 dBFS rms over the ~5 MHz noise bandwidth (counting the real mixer's image-band noise).
- Processing gain: 36.5 ms coherent × 8 channels. Losses 7.85 dB: Hann range and Doppler windows 1.8 + 1.8, detector 3.75 (CA-CFAR on the non-coherent sum of 16 channels, incl. range/Doppler straddle; measured, `sim/examples/06_detection_loss.py`), radome 0.5 (owner, 2026-12-05; replaced angle taper 0.5 + straddle 1.0).

| Detection (σ = 0.01 m², fluctuating, false-alarm rate 10⁻⁶) | Boresight | 45° edge | With IQ mixers |
|---|---|---|---|
| 50% detection per frame (relies on tracking) | **~172 m** | ~149 m | 204 / 177 m |
| 90% detection per frame | ~106 m | ~92 m | 126 / 109 m |

These use the coherent detection threshold (12.8 / 21.2 dB) plus the measured 3.75 dB detector loss (2026-12-05; until then ~200 / 124 m without it). Coherent detection (beamform every cell, then CFAR) would recover most of the 3.1 dB non-coherent-sum part: an option after bring-up (`PROCESSING.md` §3).

Levels and dynamic range:
- Tx leakage is −41 dBm at the LNA input; its beat sits at 0.6–2 kHz. Two first-order high-passes take it down: the RF card's ~29 kHz coupling ahead of the IF preamp (C201 4.7 nF since RF rev 0.3.9; 3 kHz before) and the carrier's 9.6 kHz coupling into the AFE. The Tx is muted over the retrace, so the leakage turns on as a step at every ramp start: the transient model (`sim/radarsim/transient.py`, example 05) gives ≤ −7.9 dBFS over the ADC window in sensitive mode at 50 dB isolation (worst phase; with 3 kHz it was +2.8 dBFS, clipping). `link_budget.py`'s leakage columns are a steady-sine approximation and understate it.
- There is no R⁴-compensating filter (an early ~210 kHz 2nd-order HPF is not in the design): the two RF-card modes and the AFE gain handle the dynamic range, and the high-pass corners cost < 0.3 dB above ~40 kHz (≈ 10 m).
- Worst-case clutter (1000 m² at 30 m) reaches ≈ −12 dBFS (sensitive) / −15 dBFS (robust): no clipping, but in sensitive mode such a wall clips inside ≈ 15 m. Requirements on the AFE/ADC: `design/AFE_SELECTION.md`.

**Main risk: PLL phase noise reflected from strong nearby clutter.** With L = −105 dBc/Hz, a 1000 m² wall at 30 m raises the noise floor by about 3 dB (100 MHz chirp; it was ~5 dB at 150 MHz). Mitigations: siting, beam tilted up 2–3°, PLL at ≤ −110 dBc/Hz (high PFD frequency, clean reference), low elevation sidelobes.

## 6. Component requirements (phase 1)

| Block | Requirement |
|---|---|
| LNA | NF ≤ 1.2 dB, gain ≥ 15 dB |
| Band-pass filter | 5.725–5.875 GHz, insertion loss ≤ 2 dB, rejects 5.1–5.6 GHz WiFi |
| Mixer | Passive double-balanced, conversion loss ≤ 8 dB, LO +7…+13 dBm |
| LO distribution | 1:16 split with amplification, ~+25 dBm total |
| IF | AC coupling (film/C0G) + optional passive HPF/LPF in front of the AFE. The AFE replaces the preamp/VGA/AAF. |
| ADC | **TI AFE5801** 8-ch VGA + 12-bit ADC per face (differential 2 Vpp inputs, digital gain −5…+31 dB), 25 MS/s → decimated ×8 to 3.125 MS/s. See TESTBENCH.md §11, design/AFE_SELECTION.md. |
| PLL/VCO | Linear 100 MHz / 160 µs chirp: TI LMX2491 + HMC431 (or Z-Comm V940ME03-LF), ≤ −105 dBc/Hz in-band |
| Tx | ~9 dBm conducted into the floodlight antenna (14 dBm EIRP) |
| Processing | **Lattice ECP5, one Colorlight i9 module (LFE5U-45F) per face** on its own carrier (open toolchain): LVDS capture, ÷8 decimation, UDP/GbE streaming, one port per face. Faces share the 100 MHz reference and the chirp trigger. Upgrade path: own board with CABGA381 footprint (45F ↔ 85F drop-in). See PROCESSING.md. PC (CPU, no GPU needed) does range/Doppler FFT, DBF, CFAR and tracking. |

## 7. Build plan

1. One face, 1 Tx, 4–8 Rx, azimuth only. Validates the chirp, leakage, IF chain, calibration and processing.
2. Add the second Tx for elevation.
3. Add the second face for 180° coverage.
4. Optional: 12 columns per face, IQ mixers, horizontal MIMO, a band upgrade.

## 8. Open items

- [x] Bench variant: **B** (own RF board, EU/China sourcing), decided 2026-10-12. See `BOARDS.md`, `SHOPPING_EU.md`.

- [x] Regulatory region: EU. 5.725–5.875 GHz, 14 dBm EIRP, no duty-cycle limit.
- [ ] Antenna design: patch element, csc² column weights (the 11 dBi column gain is assumed), floodlight Tx, isolation layout (the 50 dB is assumed).
- [ ] Part selection and block schematic for phase 1.
- [x] ADC / AFE: TI AFE5801 (12-bit, QFN-64; reviewed against AFE5809/5401/5851, see design/AFE_SELECTION.md). FPGA: Lattice ECP5, one Colorlight i9 per face.
- [ ] Calibration method (corner reflector vs injected tone).
- [ ] Signal processing chain: CFAR, tracking, micro-Doppler classification (drone vs bird).
- [ ] Budget and fabrication capability.

## References

- `link_budget.py`: parametric link budget. Edit and rerun.
- `TESTBENCH.md`: spec for the 1 Tx / 2 Rx test bench.
- `PROCESSING.md`: FPGA resources and utilisation, data rates, PC pipeline load.
- `BOARDS.md`: what goes on each bench board, variant A vs B.
- `MEZZ_INTERFACE.md`: carrier ↔ mezzanine connector and pinout (RMI v1).
- `design/LO_DESIGN_INPUT.md` (+ `design/lo_loopfilter.py`): LO mezzanine design input.
- `design/RF_DESIGN_INPUT.md` (+ `design/rf_cascade.py`): RF mezzanine (1-channel receiver card, two on the bench) design input.
- `design/CARRIER_DESIGN_INPUT.md`: digitiser carrier design input.
- `design/SHIELD_CANS.md`: shield-can sizing rule (cavity resonance), compartment plan, candidate parts (unverified).
- `design/AFE_SELECTION.md`: AFE comparison (AFE5801 chosen).
- `SHOPPING.md` → `SHOPPING_MC.md` (Mini-Circuits blocks) / `SHOPPING_EU.md` (own RF board, EU/China sourcing), generated by `shopping.py`.
- Henrik Forstén's 6 GHz FMCW radar: a DIY reference design.
