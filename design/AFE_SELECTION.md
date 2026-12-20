# AFE selection review (2026-10-12)

Source: TI "Ultrasound AFEs" parametrics export (25 parts) + datasheets of the short-listed parts. The export's part-number column was empty, so parts were identified from their descriptions and TI product pages. Status: **decided 2026-10-12: AFE5801 adopted** (carrier design input rev 0.3). The AFE5809 remains the fallback if the bench shows the 12-bit headroom is insufficient.

## Performance specification (2026-12-01)
What the IF digitiser must do per face, derived from `CONCEPT.md` §4–5, `link_budget.py` (levels section, real gain plan), `design/rf_cascade.py` and `RF_DESIGN_INPUT.md` §3–4.5. Values derived by the agent and **agreed by the owner on 2026-12-04** (SFDR reworded to the operating level). Last column: the AFE5801 (SLOS591D figures as quoted in `CARRIER_DESIGN_INPUT.md` §5).

**Signal and channels**
| Parameter | Requirement | Why | AFE5801 |
|---|---|---|---|
| Channels | 8, simultaneous sampling (bench 2) | 8 Rx per face for DBF | 8 ✅ |
| Signal band | 5 kHz – 1.6 MHz | 4.17 kHz/m: ~1 m to 375 m | ✅ |
| Sample rate | ≥ 3.2 MS/s; ≥ 4× oversampling preferred | 1.56 MHz Nyquist after decimation; oversampling relaxes the AAF and gains ~9 dB at ×8 | 25 MS/s, ÷8 in the FPGA ✅ |
| Anti-alias | Reject above fs/2 − 1.6 MHz (10.9 MHz at 25 MS/s) | Aliases into the beat band | 3rd-order 7.5 MHz + FPGA FIR (≥ 60 dB above 1.9 MHz) ✅ |
| Input | Differential (ground-sensed pair), AC-coupled, ≥ 1 kΩ | RF card drives IF_P / IF_N through 49.9 Ω | 2 Vpp diff, 5 kΩ per leg ✅ |

**Noise, gain, dynamic range**
| Parameter | Requirement | Why | AFE5801 |
|---|---|---|---|
| Input-referred noise at the gain used | ≤ 8 nV/√Hz | Connector noise ≈ 34 nV/√Hz robust, ≈ 350 sensitive (`link_budget.py`, incl. the real mixer's image noise); ≤ ⅓ of it adds < 0.5 dB | 5.5 nV/√Hz at 31 dB ✅ |
| Gain range | ≥ +8 … +27 dB, steps ≤ 1 dB, digital | Thermal ≥ 10–12 dB above the ADC floor in both RF-card modes | −5…+31 dB, 0.125 dB ✅ |
| ADC SNR | ≥ 64 dBFS (12-bit class); ≥ 72 dBFS preferred | ≥ 52 dB from thermal to clipping; detection is thermal-limited either way, extra bits only buy headroom | 66 dBc: minimum met |
| Largest signal | Tx-leakage beat ≤ −6 dBFS after the high-passes | Always present; set by isolation and mounting | ≈ −9 dBFS at 2 kHz, −28 at 0.6 kHz (sensitive, `link_budget.py`) ✅ 3 dB margin. The −3 dBFS in "What it costs" below is the figure without the coupling high-pass |
| Strong clutter | No clipping for 1000 m² at 30 m | Clipping spreads spurs over every range bin of that chirp | ≈ −12 dBFS sensitive, −15 robust ✅ |
| SFDR / IMD | IMD3 ≤ −70 dBFS, two tones at −7 dBFS | Spurs of *static* clutter land at zero Doppler and go with background subtraction; only strong moving returns (cars) matter. Specified at the operating level: the largest signal sits at ≤ −6 dBFS, and 3rd-order products fall ~2 dB per dB of back-off, so a full-scale SFDR figure overstates them. ~80 dBc would be needed to hide every coherent spur, unreachable at 12–14 bits | IMD −70 dBFS typ (1 + 2 MHz, −7 dBFS each, 30 dB gain; SLOS591D p. 6) ✅ typ only, bench-verify. At −1 dBFS: SFDR 65 dBc typ, HD3 −65 typ / −55 max at 17 dB gain (−60 / −52 at 31 dB) |

**Timing and coherence**
| Parameter | Requirement | Why | AFE5801 / carrier |
|---|---|---|---|
| Sample clock | Derived from the chirp's 100 MHz reference | Chirp-to-chirp phase coherence (Doppler) | AD9508 ÷4 ✅ |
| Clock jitter | ≤ 30 ps rms | 70 dB jitter-limited SNR at 1.6 MHz (−20·log 2πfσ) | 450 fs aperture ✅ |
| Chirp start → first sample | Same sample offset every chirp, ≤ 1 ns rms (0.6° at 1.6 MHz) | Variation becomes Doppler-axis phase noise | gateware trigger on the common clock ✅ |
| Channel skew | ≤ 1 ns, constant | Calibrated once; varying skew = beam-pointing error | one chip, one clock ✅ |
| Gain / phase match | ≤ 1 dB / 10° raw; ≤ 0.2 dB / 2° stable after calibration over temperature | Tapered sidelobes −25…−30 dB | mostly RF cards and coupling C (C0G ±5 % → ~1–2° near the HPF corner) |
| Crosstalk | ≤ −50 dB | Below the DBF sidelobe level | 92 dB adjacent channel (3 MHz, −1 dBFS aggressor; SLOS591D p. 6) ✅; board and RF-card crosstalk will dominate |
| Overload recovery | ≤ 1 µs | Ramp-flyback transients just before the ADC window | 1 clock cycle (40 ns) for ≤ 6 dB overload, to within 1 %; clamp at +3 dB above full scale (SLOS591D p. 6) ✅. The limit is the coupling network's settling, not the AFE |

**Interface, power, build**
| Parameter | Requirement | AFE5801 |
|---|---|---|
| Data | 8 × 12 bit × 25 MS/s = 2.4 Gb/s per face into an ECP5 without SERDES: plain LVDS | 8 lanes × 300 Mb/s + DCLK + FCLK ✅ |
| Power | ≤ 1 W per 8 channels (linear supplies, enclosure) | ≈ 0.4 W ✅ |
| Temperature | −20…+60 °C working, −40 °C desirable | −40…85 °C ✅ |
| Package | No BGA preferred | VQFN-64 ✅ |

SFDR/IMD, crosstalk and overload recovery checked against SLOS591D (2026-12-04, table above; IMD is a typical value only). **Coupling-network settling vs the ADC window (sim 2026-12-05, `sim/radarsim/transient.py`, example 05, table in `sim/README.md`):** the Tx is muted over the retrace, so the leakage turns on as a step at each ramp start. With the RF card's 47 nF / 2.9 kHz coupling (τ 54 µs) it was +2.8 dBFS at 12 µs (50 dB isolation, worst leakage phase): the ADC clipped for ~2 µs, and the window start and blanking were not the lever. **Decided (owner, 2026-12-05): RF C201 4.7 nF (29 kHz, RF rev 0.3.9): −7.9 dBFS peak**, residual after the zero-Doppler notch within 1.5 m. Fallbacks if the bench shows less margin: carrier coupling 1 nF (rework), Tx on through the retrace, better isolation. Bench: raw samples at the window start.

## Requirements that matter for this radar
- 8 channels per face (bench: 2), simultaneous sampling, 25 MS/s, LVDS to the i9 (or a simple parallel bus), public datasheet.
- Works at 5 kHz–1.6 MHz (AC-coupled), takes our ground-sensed IF pair (IF_P signal, IF_N reference).
- Input swing that survives Tx-leakage beat + clutter after the RF board's ~10× preamp.
- The AFE's own noise is irrelevant: connector-level noise is ≥ 27 nV/√Hz (robust) / ~260 nV/√Hz (sensitive) versus 1–6 nV/√Hz for any of these parts. **ADC floor and headroom decide.**
- Low part count/power, easy assembly, reasonable price, −40 °C operation desirable.

## Candidates
| | **AFE5809** (current) | **AFE5801** | AFE5401-Q1 | AFE5851 |
|---|---|---|---|---|
| Channels | 8 | 8 | 4 (2 chips per face) | 16 |
| ADC | 14-bit, 65 MSPS, 77 dBFS | **12-bit, 65 MSPS, 66 dBc** | 12-bit, **25 MSPS max**, 65–67.7 dBFS | 12-bit, 32.5 MSPS/ch max |
| Input | LNA 12/18/24 dB, 1 Vpp (LNA 12), SE or diff, 50 Ω active termination option | **Differential buffered, 2 Vpp, 5 kΩ to 1.6 V bias, AC-coupled** | Differential, LNA 12–18 dB, **0.25–0.5 Vpp max**, 1 kΩ bias | Single-ended buffered, 1 Vpp |
| Gain | LNA 12/18/24 + PGA 24/30 − VCAT 0–40 dB (analog VCNTL, 35 dB/V) | **VGA −5…+31 dB, 0.125 dB digital steps (COARSE_GAIN/FINE_GAIN registers), no analog control** | 12–48 dB in 3 dB steps | −5…+31 dB, 0.125 dB |
| Input noise | 0.63–1.1 nV/√Hz | 5.5 nV/√Hz (31 dB) | 2.0–2.9 nV/√Hz | 5.5 nV/√Hz |
| Interface | Serial LVDS, 14-bit (350 Mb/s at 25 MS/s) | **Serial LVDS, 12-bit (300 Mb/s)** | 12-bit parallel CMOS, 4 channels multiplexed (100 MS/s bus) | Serial LVDS |
| Supplies | 5 V + 3.3 V + 1.8 V ×2 (+ optional 1.4 V) | **3.3 V + 1.8 V only** | 3.3 V + 1.8 V | 3.3 V + 1.8 V |
| Package | NFBGA-135 0.8 mm (X-ray, 4-layer+ escape) | **VQFN-64 9×9** | VQFN-64 9×9 | VQFN-64 9×9 |
| Power (8 ch at ~25–30 MSPS) | ~1.2 W (low-noise mode), ~0.8 W low-power | **~0.4 W (50 mW/ch at 30 MSPS)** | 4 × 64 mW per chip | ~39 mW/ch |
| Temperature | 0 to 85 °C | **−40 to 85 °C** | −40 to 125 °C (AEC-Q100 grade 1) | −40 to 85 °C |
| Price (TI, qty 1) | ~$129–150 (€) | **~$59** | ~$25 per chip ($50 for 8 ch) | ~$107 |
| Datasheet | public | public (2010, ACTIVE) | public | public |

(The sheet also lists JESD204B/BGA-289 16/32-channel parts, the 8-channel VGA-only VCA5807 (no ADC), and older 0–70 °C 8-channel parts. None fits better.)

## What the AFE5801 would change in the design
- **Removes** the VCNTL reference/buffer chain (REF5025 + OPA2210 + divider), the mode-A difference receivers (OPA2210 + 4 × 0.1 % resistors per channel) and the mode A/B 0 Ω links, the AFE 5 V LDO and the 1.4 V demodulator-LDO handling. The ground-sensed pair drives the AFE's differential input directly; for plain single-ended use, drive one input and AC-ground the other.
- **Gain** becomes a single SPI write (coarse + fine registers): sensitive ≈ +8 dB, robust ≈ +26 dB (see numbers below), no analog control voltage.
- **Analog HPF** is set by the AC-coupling capacitors and the internal 5 kΩ bias per leg (fc = 1/(2π·5 kΩ·C)): 100 nF gives ~318 Hz, 3.3 nF ~9.6 kHz, 100 pF ~318 kHz. Footprints for several values give the near-range dynamic-range shaping the AFE5809's INM-capacitor option gave.
- **Power** drops by ~0.4–0.8 W, and **assembly** gets easier (QFN, no X-ray needed).
- **Timing:** LVDS lanes run at 300 Mb/s (12 × 25 MS/s), DCLK 150 MHz (6 × the 25 MHz clock), FCLK 25 MHz; pin count unchanged (8 data + DCLK + FCLK; bank plan since rev 0.4.26 of the carrier: banks 2/6/7, `CARRIER_DESIGN_INPUT.md` §9c).
- **ADC clock:** 25 MHz LVDS from the AD9508 (AC-coupled, 0.25–0.7 Vpp spec) works.

## What it costs: 12 bits instead of 14
Numbers (ADC full scale 2 Vpp = 0.707 V rms, ADC floor ≈ 0.35 mV rms total; thermal kept 12 dB above it):
| Mode | Thermal noise at the AFE input (≈ 5 MHz noise bandwidth) | Gain needed | Within 31 dB max? |
|---|---|---|---|
| Robust | 27 nV/√Hz → ~60–76 µV rms | +25…+27 dB | yes (3.6–6 dB margin) |
| Sensitive | 260 nV/√Hz → ~0.58 mV rms | ≥ +8 dB | yes |

- **Clipping margin:** the time-domain dynamic range between thermal noise and clipping is ~52 dB with 12 bits against ~63 dB with the AFE5809's 14 bits.
  - A 1000 m² wall at 30 m sits +37 dB above thermal → ~15 dB below clipping (fine).
  - **Tx leakage in sensitive mode is the tightest case:** estimated ≈ 0.5 V rms at the AFE input at +8 dB gain (about −3 dBFS) — marginal, and independent of the AFE. Mitigations are cheap: raise the AC-coupling HPF corner (a ~10 kHz corner costs ~1 dB at ≥ 5 m targets and takes ~24 dB off a 0.6 kHz beat, ~14 dB off a 2 kHz beat), improve Tx/Rx isolation, or run robust mode.
- Quantisation noise is spread over the per-cell processing gain (~57 dB), so detection stays thermal-limited either way.

## Others
- **AFE5401-Q1** ($25, 4 ch, 25 MSPS, parallel CMOS, −40…125 °C): attractive on price and package, but **0.25–0.5 Vpp max input** (versus 2 Vpp), **12 dB minimum gain** in 3 dB steps, and 1 kΩ input bias leave too little headroom for the Tx-leakage beat. Not recommended here.
- **AFE5851:** single-ended only (no ground sensing), 16 channels in one chip does not match the one-carrier-per-face plan, $107.
- **VCA5807 / VGA-only parts:** no ADC; would need an external ADC.

## Recommendation
Switch to the **AFE5801** unless the extra 11 dB of clutter dynamic range of the AFE5809's 14-bit ADC is judged essential. Check TI stock and lifecycle for the AFE5801 before committing (the part is from 2008–2010, still ACTIVE).
Open if switched: re-do the carrier power tree (drop the 5 V analog rail and the VCNTL/receiver chain), AFE pinout/SPI details (register map: COARSE_GAIN, FINE_GAIN, power-down per channel, LVDS pattern modes), unused-input handling, and the LVDS lane/bit-order alignment.

## What the extra 11 dB (14-bit vs 12-bit) actually buys
It is **headroom against clipping, not sensitivity** (detection is thermal-limited either way). With thermal noise held 12 dB above the ADC floor, the margin from thermal noise to clipping is ~52 dB (12-bit) vs ~63 dB (14-bit).
- **Strong static reflectors:** a 1000 m² wall at 30 m sits +37 dB above thermal, so it clips at ~12.7 m (12-bit) vs ~6.7 m (14-bit) (return ∝ R⁻⁴). A 10 m² car clips at ~4 m vs ~2 m. Only large flat reflectors very close to the radar matter.
- **Tx leakage in sensitive mode:** ≈ −3 dBFS with 12 bits (marginal) vs ≈ −14 dBFS with 14 bits. This is the real risk: it is always present and depends on antenna isolation and mounting.
- **What clipping does:** distortion spurs across all range bins of that chirp, which raises the floor for a weak far drone. It is not just a lost strong target.
- **Cheap mitigations for 12 bits:** coupling high-pass corner (10 kHz or more), better Tx/Rx isolation, run robust mode when the site is cluttered. A site survey and the bench leakage measurement (level in dBFS) tell how much margin is really needed.
