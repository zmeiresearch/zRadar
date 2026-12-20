# Test Bench Spec — 5.8 GHz FMCW, 1 Tx / 2 Rx

Purpose: check the main assumptions in `CONCEPT.md` with hardware before designing the multi-channel PCB.
Approach: **modular, connectorised (SMA) RF blocks** plus a small custom IF board. Every block can be measured on its own and reused later.

Part numbers are suggestions from memory. **Check the frequency range, availability and price before ordering.**

> **Decided 2026-10-12: variant B.** Two identical 1-channel RF cards (PMA3-83LN LNAs with runtime LNA2 bypass → MCA1-60LH+ passive mixer → low-noise IF preamp; RF design input rev 0.3), "full" LO board (LMX2491 + HMC431 + 2 PMA3 gain stages + resistive PLL tap + printed splitters, two LO outputs), digitiser carrier with three RMI slots. Mezzanines are 95 × 65 mm. Kuhne MKU LNA 571 B as the known-good reference. Board contents, interconnect and design-for-test: `BOARDS.md`. Parts: `SHOPPING_EU.md`.

## 1. Objectives and pass criteria

| # | What we measure | Compared against | Pass criterion |
|---|---|---|---|
| 1 | Tx EIRP and spectrum | ETSI limits | ≤ 14 dBm EIRP, sweep inside 5.725–5.875 GHz, spurs and harmonics within the SRD mask |
| 2 | Chirp linearity | ideal ramp | Delay-line beat tone at its theoretical width, range sidelobes ≤ −30 dB with a window |
| 3 | PLL phase noise | −105 dBc/Hz assumed | ≤ −105 dBc/Hz in-band (aim for −110) |
| 4 | Tx→Rx isolation | 50 dB assumed | ≥ 50 dB with the narrow-beam antennas. Also measure with a wide-beam Tx and fences. |
| 5 | Receiver noise floor and NF | 4.9 dB effective (real mixer, sensitive mode) | Within 1 dB of prediction (terminated input) |
| 6 | SNR vs range on corner reflectors | `link_budget.py` | Within ±3 dB of prediction at 20–150 m |
| 7 | Site clutter and phase-noise floor | ~5 dB floor rise from a large wall | Record range-Doppler maps of the empty scene and quantify the floor rise |
| 8 | Drone signature | σ = 0.01 m² assumed | RCS estimate (vs reference reflector), micro-Doppler visible |
| 9 | 2-channel phase comparison | DBF assumptions | Calibrated angle error ≤ 2° on a reflector |

## 2. Block diagram

Full diagram: `diagrams/bench.drawio` (PNG: `diagrams/bench.png`; regenerate with `python3 diagrams/gen_bench.py`).

```
                           ┌──────────────── LO board (95 × 65) ──────────────────────────────────────────┐
100 MHz REF (from carrier) ─► LMX2491 ─► loop filter ─► HMC431 ─► pad ─► W0 ─┬─► PMA3-T ─► tap ─► mute ─► LPF ─► pad ─► Tx out ─► Tx LPDA
                           │      ▲                                          │            │ (−17 dB)                     │
                           │      └──────────── PAT1220 pad ◄────────────────┼────────────┘                              │
                           │                                                 └─► PMA3-L ─► W2 ─┬─► LO1 ─────────┐      │
                           │                                                                   └─► LO2 ──────┐  │      │
                           └─────────────────────────────────────────────────────────────────────────────┼──┼──────┘
                           ┌── RF1 card (95 × 65) ─────────────────────────────────────────────────────┐ │  │
Rx ant 1 (L-com) ─► SMA ─► PMA3 ─► JSW2─[PMA3|bypass]─JSW2 ─► MCA1-80LH+ ─► OPA1611 ─► IF1 (ground-sensed) ┐ ◄──┘  │
                           └──────────────────────────────────────────────────────────────────────┼────────┘     │
                           ┌── RF2 card (identical) ───────────────────────────────────────────────────┐          │
Rx ant 2 (L-com) ─► SMA ─► PMA3 ─► JSW2─[PMA3|bypass]─JSW2 ─► MCA1-80LH+ ─► OPA1611 ─► IF1 (ground-sensed) ┤ ◄───────┘
                           └──────────────────────────────────────────────────────────────────────┼────────┘
                           ┌──────────────── digitiser carrier (3 RMI slots: RF1 | RF2 | LO) ────────▼─────┐
                           │ C0G coupling ─► AFE5801 ─► LVDS ─► Colorlight i9 (ECP5) ─► RJ45 ─► PC       │
                           │ XO 100 MHz ─► AD9508 (pin-strapped: 25 MHz ADC clk, 100 MHz REF out)         │
                           └─────────────────────────────────────────────────────────────────────────────┘
Reference tests: Kuhne MKU LNA 571 B in front of an RF-card input.
```

## 3. Bill of materials

### RF (variant B)

Itemised with links and prices in `SHOPPING_EU.md`; board contents in `BOARDS.md`.

| Block | Qty | Part |
|---|---|---|
| Ramp PLL | 1 (+1) | TI LMX2491 on the LO board |
| VCO | 1 (+1) | ADI HMC431LP4E (Z-Comm V940ME03-LF footprint as fallback) |
| Gain / LNA chips | 4 LNA (2 per channel, LNA2 switchable) + 2 LO-board gain stages | Mini-Circuits PMA3-83LN+ |
| Mixer | 2 (+1) | Mini-Circuits MCA1-80LH+ (drop-in for the MCA1-60LH+ since 2026-11-20; passive LTCC, integrated baluns, level 10, 6.4 dB CL at 5.8 GHz; IF DC-coupled → OPA1611 IF preamp, ground-sensed output) |
| LNA2 bypass / Tx mute | 4 (+1) / 1 (+1) | Mini-Circuits JSW2-63DR+ (runtime sensitive/robust mode) / HSWA2-63DR+ (absorptive, 44–48 dB) |
| Coupler, splitters | — | Printed (microstrip coupler, Wilkinson), plus test coupons |
| Pads | — | Susumu PAT1220 thin-film chip attenuators |
| Reference LNA | 1 | Kuhne MKU LNA 571 B |
| Connectorised pads/loads/cables | 5 / 3 / 6 | Huber+Suhner / Radiall / Telegärtner, semi-flex cables |
| Reference XO | 1 | Crystek CCHD-950-25-100.000 (3.3 V, on the carrier) |

### Antennas

| Item | Qty | Spec | Notes |
|---|---|---|---|
| Narrow-beam panel, **linear polarisation** | 2 | 5.8 GHz, 11 dBi | **L-com HG5811P** (SMA-F) as the matched **Rx1/Rx2 pair**. Not CP FPV patches: odd-bounce targets (plates, trihedrals) reverse handedness. Mounting distance d sets the 2-channel unambiguous angle ±arcsin(λ/2d) (±30° at λ, ±12° at 12 cm); λ/2 is impossible with two panels, so calibrate the phase with the beacon at a known angle and set d in `sim` `bench()` |
| Log-periodic (LPDA), linear | 2 | 1.3–10 GHz, 6–9 dBi, ~60–70° | **HTOOL HT5**: **Tx floodlight** (~7 dBm conducted for 14 dBm EIRP; same architecture as the final radar) + spare for VNA, beacon and polarisation checks |
| *(later)* Own 1×8 csc² column PCB | 1–2 | — | Once the antenna design is done. Checks the 11 dBi column gain. |

### IF and digitisation (custom digitiser board)

The discrete IF chain after the RF board is gone: the RF board's OPA1611 drives a ground-sensed pair straight into the AFE5801's differential inputs (§11), with C0G coupling caps (default 3.3 nF → ~9.6 kHz HPF).

| Item | Spec | Candidate |
|---|---|---|
| ADC + FPGA | 8 ch AFE (2 used on the bench), 12 bit, 25 MS/s → decimated ×8 to 3.125 MS/s, trigger, SPI, GbE streaming | **Decided: own carrier board with TI AFE5801 + Colorlight i9 (ECP5) module** (see §11, §13) |

### Test equipment and targets

| Item | Use | Candidate |
|---|---|---|
| Oscilloscope (**owned**) | Bring-up: Vtune ramp, IF signals, delay-line beat captured to Python | — |
| VNA to 6 GHz | Antenna S11, Tx→Rx isolation (S21), filter checks | LiteVNA / NanoVNA class |
| Spectrum analyser to ≥ 6 GHz | EIRP, spurs, chirp, phase-noise estimate | tinySA Ultra class (check the 5.8 GHz specs) or a lab SA |
| Trihedral corner reflectors | Calibrated targets: σ = 4πa⁴/3λ² | **a = 5 cm → 0.010 m² (≈ drone)**, 10 cm → 0.16 m², 20 cm → 2.5 m² |
| Tripods / mast | Antennas 2–3 m above ground | — |
| Drones (**several owned**) | Signature and RCS comparison across types | — |

## 4. Bench waveform

Same as the final design, so all results carry over: 100 MHz (5.75–5.85 GHz) / 160 µs active ramp / 200 µs period, 3.125 MS/s effective, 256 chirps per frame.

Tx level: 0 dBm conducted into 14 dBi, or about 8–9 dBm into 5–6 dBi. **Measure the EIRP before radiating.**

## 5. Expected performance (σ = 0.01 m², steady target, 13 dB)

*(Computed for 14 dBi Rx antennas. With the 11 dBi L-com Rx pair (Tx gain is irrelevant at fixed EIRP), ranges are ~16 % lower: ~115 m with 1 channel, ~136 m with 2.)*

Assumptions: 14 dBi Rx antenna, effective NF ~5.4 dB including ~1 dB of cables, 41 ms coherent, 5.6 dB losses. With the real RF-card cascade (2026-12-04) the effective NF is ~5.9 dB: SNRs 0.5 dB and ranges ~3 % below the table.

| Range | 50 m | 100 m | 150 m | 200 m | Max range |
|---|---|---|---|---|---|
| SNR, 1 Rx channel | 30.5 dB | 18.4 dB | 11.4 dB | 6.4 dB | ~137 m |
| SNR, 2 Rx combined | 33.5 dB | 21.4 dB | 14.4 dB | 9.4 dB | ~162 m |

That is enough to check the link-budget model against the 5 cm reflector out to 100–150 m.

## 6. Items to manufacture

1. Digitiser carrier board (`design/CARRIER_DESIGN_INPUT.md`): AFE5801 (8 ch, 2 used on the bench), coupling caps, coherent 25 MHz clocking (AD9508), SYNC'd power tree, SODIMM-200 socket for the Colorlight i9, RJ45, 3 RMI sockets. Fab-made, **directly reusable in phase 1**.
2. **LO board** ("full", variant B, two LO outputs) and the **1-channel RF card** (built twice), each 95 × 65 mm, with the test coupons (panel or separate orders, see `BOARDS.md`).
3. Corner reflectors (aluminium sheet or copper-clad FR4).
4. Mounting plate with an adjustable Tx/Rx separation and removable absorber/fence.
5. *(Superseded by variant B: the RF board is now the main RF chain.)* RF layout notes still apply:
   - Grounded coplanar waveguide (GCPW), impedance from the fab's stackup calculator.
   - Rogers RO4350B for the RF layer, or a hybrid with FR4.
   - Via fencing at ~2–3 mm.
   - Copy the vendor reference layouts (PMA3, MCA1-80LH+, JSW2/HSWA2 switches), including exposed-pad via patterns.
   - Proper end-launch SMA footprints, verified with the VNA via coupons.

## 7. Test sequence

0. Carrier bring-up (power, clocks, i9, AFE, test tones): `design/CARRIER_BRINGUP.md`.
1. Lab, conducted: block gains and NF, LO levels, PLL lock and ramp, spectrum and EIRP setup (objectives 1–3, 5).
2. Lab, delay line: linearity, range sidelobes, phase-noise floor (2–3).
3. Antennas, VNA: S11 and isolation in several configurations (4).
4. Outdoor: reflectors at 20/50/100/150 m (6), empty-scene clutter (7), 2-channel angle (9), drone (8).

## 8. Software (shared with the simulator)

- Digitiser: triggered multi-channel capture with decimation in the FPGA, streamed or buffered to the PC.
- PLL configuration over SPI.
- Python: range FFT, range-Doppler, 2-channel phase comparison, micro-Doppler spectrogram, logging.

## 9. Open questions

- [x] Equipment: good oscilloscope and several drones owned. **Need to buy a VNA and a spectrum analyser.**
- [x] Configuration: **option B** (connectorised RF + own digitiser).
- [x] PCB capability: 20+ years of high-speed digital and low-noise mixed-signal design, limited RF. Bench RF stays connectorised; the IF board is custom; an RF channel board is optional.
- [ ] Scope model: memory depth and bit depth decide whether it can stand in for the digitiser during lab bring-up.

## 10. Cost breakdown (EUR, rough)

> **Superseded by `SHOPPING.md`** (verified prices and current part choices). This section is kept for history.

Prices are from memory and **likely out of date**: the Red Pitaya came in at about 2× my earlier guess. VAT, customs and shipping are not included; for US-sourced parts such as Mini-Circuits, add about 20–25%.

| Group | Item | Qty | Unit | Subtotal |
|---|---|---|---|---|
| RF | 100 MHz low-phase-noise XO + carrier | 1 | 20–40 | 20–40 |
| RF | ADF4159 eval board (drive it from your own MCU instead of ADI's SDP controller) | 1 | 150–250 | 150–250 |
| RF | 5.8 GHz VCO (HMC431 on your own carrier, or a module) | 1 | 30–150 | 30–150 |
| RF | Gain block (ZX60-V63+ class) | 2 | 60–90 | 120–180 |
| RF | Directional coupler | 1 | 50–100 | 50–100 |
| RF | 2-way splitter | 2 | 50–100 | 100–200 |
| RF | LNA (ZX60-83LN-S+ class) | 2 | 100–140 | 200–280 |
| RF | 5.8 GHz BPF | 2 | 40–80 | 80–160 |
| RF | Mixer (ZX05-83+ class) | 2 | 50–80 | 100–160 |
| RF | SMA attenuator set | 1 | 60–120 | 60–120 |
| RF | SMA cables, adapters, loads | 1 | 80–150 | 80–150 |
| RF | 10 m coax delay line | 1 | 20–40 | 20–40 |
| Antennas | 14 dBi panel | 3 | 20–40 | 60–120 |
| Antennas | Wide-beam patch | 1 | 15–30 | 15–30 |
| IF | (merged into the digitiser board, §11) | — | — | — |
| Test | LiteVNA class | 1 | 120–160 | 120–160 |
| Test | tinySA Ultra class | 1 | 130–170 | 130–170 |
| Mech | Corner reflectors, tripods, mounting | 1 | 50–120 | 50–120 |
| **Subtotal without digitiser** | | | | **~1390–2430** |

The connectorised RF blocks alone come to **~1000–1800**, which is most of the cost.

### Digitiser options

| Option | Cost | Notes |
|---|---|---|
| Red Pitaya STEMlab 125-14 | ~1000 | Ready to use, 2 ch, Zynq. Expensive for what it does here. |
| **Own digitiser board** | **~150–300** | Multi-channel simultaneous-sampling ADC (e.g. AD7380-4 class, 4 ch × 16 bit × 4 MS/s, verify) + FPGA dev board (Artix-7/ECP5, ~100–200) + USB (FT2232H/FT601) or Ethernet. **Doubles as the phase 1 digitiser prototype.** |
| USB audio interface + slow chirp | ~100–200 | 192 kS/s means stretching the chirp to ~2 ms, so only ±6.5 m/s unambiguous velocity. Fine for first light, not representative of the final design. |

### Bench totals

*(Superseded by the itemised, mostly confirmed list in `SHOPPING.md`: ~€2.1–2.8k ex VAT, 2026-10-03.)*

| Configuration | Total |
|---|---|
| A: connectorised RF + Red Pitaya | ~2.5–3.6k |
| **B: own RF boards + AFE5801/ECP5 digitiser (chosen)** | **~1.6–2.7k** |
| C: own LO board + own RF channel board + own digitiser | ~0.95–1.7k (more RF layout risk) |

Recommended path: start with **B**, and move towards **C** by adding the optional RF channel board (§6). The connectorised chain then serves as the "known-good" reference to compare against.

## 11. Digitiser: AFE — decided: TI AFE5801 (2026-10-12)

**Choice: TI AFE5801** (8 ch, **12-bit, 65 MSPS (25 MS/s used), serial LVDS, VQFN-64 9×9, −40…85 °C, ACTIVE, ~$59–61 at ti.com**), reviewed against the AFE5809/5812/5401-Q1/5851 in **`design/AFE_SELECTION.md`**; carrier details in `design/CARRIER_DESIGN_INPUT.md`.

Why it fits better than the AFE5809 for this radar:
- Our IF noise at the AFE (≥ 27 nV/√Hz) makes the AFE's own noise irrelevant; **ADC floor and headroom** are what matter.
- **Differential buffered inputs, 2 Vpp:** take the ground-sensed IF pair directly, no external receiver.
- **Digital gain −5…+31 dB in 0.125 dB steps** (COARSE/FINE_GAIN registers), no VCNTL analog chain.
- **3.3 V + 1.8 V supplies only** (no 5 V analog rail), **~0.4 W** at 8 ch, **QFN** instead of BGA, **−40 °C** capable, ~$59 vs ~$130–200.
- Cost: **12-bit instead of 14-bit** → ~11 dB less headroom against clipping (mitigated by the coupling HPF corner, robust mode, Tx/Rx isolation; fallback to the AFE5809 if the bench shows it is needed).

Key numbers (datasheet): input 5 kΩ per leg to a 1.6 V bias (AC-coupled: fc = 1/(2π·5 kΩ·C)), SNR 66 dBc, input noise 5.5 nV/√Hz at 31 dB, AAF 7.5/10/14 MHz, DCLK = 6 × fCLK (150 MHz DDR → 300 Mb/s/lane at 25 MS/s), FCLK = fCLK, SPI ≤ 20 MHz with a 1.8 V SDOUT.

Gain plan (see the carrier document): sensitive mode +8 dB (COARSE_GAIN 13), robust mode +26 dB (COARSE_GAIN 31); thermal noise held 10–12 dB above the ADC floor.

## 12. HackRF One ×2 (owned)

| Use | Value | Notes |
|---|---|---|
| Band and interference survey (`hackrf_sweep`) | ✅ High | WiFi/FPV activity at 5.8 GHz on site, choice of the quietest sub-band, confirmation that the chirp stays inside 5.725–5.875 GHz |
| Relative spectrum checks | ✅ | Chirp occupancy and spurs. Levels are uncalibrated: **use the tinySA/SA for EIRP compliance** |
| CW test source / beacon at 5.8 GHz | ✅ High | Far-field source at known angles for 2-ch phase calibration, antenna patterns (one HackRF transmits, the other receives), LNA/mixer checks. Keep it in-band and low-level. |
| Passive drone RF detection | ✅ Bonus | Listen for 2.4/5.8 GHz control and video links. A future cue or fusion sensor. |
| Toy bistatic radar | ⚪ Optional | Shared clock (CLKOUT→CLKIN), ≤ 20 MHz bandwidth (7.5 m resolution), 8 bit. A software exercise only. |
| As the radar front-end | ❌ | Half-duplex, ≤ 20 MHz bandwidth, 8-bit, high NF at 5.8 GHz |
| Target simulator (delay/Doppler repeater) | ❌ | USB latency is milliseconds, far longer than the echo delays we need to emulate |
| VNA replacement | ❌ | Still buy the VNA for S11 and isolation |

## 13. FPGA — decided: Lattice ECP5, open-source toolchain

Constraints: Lattice (good past experience), **no Xilinx**.

**Choice: Colorlight i9 v7.x module, one per face** (LFE5U-45F-6BG381C, 8 MB SDRAM, 8 MB SPI flash, 2× GbE PHY, SODIMM-200, ~€30–60 on AliExpress): the bench uses one, phase 1 two (one carrier per face, sharing the 100 MHz reference and chirp trigger). Upgrade path in PROCESSING.md (own CABGA381 board, 45F ↔ 85F drop-in). It plugs into the digitiser carrier.

| Option | FPGA | Notes | Verdict |
|---|---|---|---|
| **Colorlight i9 v7.x** | LFE5U-45F-6 | 2 GbE PHYs (one used; the second is headroom), cheap, available, well supported by LiteX/LiteEth. Pinout documented by wuxx/Colorlight-FPGA-Projects. | ✅ **Chosen** |
| ButterStick r1.0 | LFE5UM5G-85F-8 | 2× SYZYGY with **10 diff pairs each = exactly one AFE** (8 data + DCLK + FCLK), DDR3, GbE, USB2 HS. **Sold out** at GroupGets; open hardware (CERN OHL), so you could build it yourself. | ⚪ Best technical fit, availability is the problem |
| ECP5 directly on our own board | 45F/85F | Cleanest LVDS and clocking. Use the ButterStick design as reference. | ⚪ Possible phase 1 end state |
| Lattice Nexus (CertusPro-NX etc.) | — | Faster LVDS, but open-toolchain support (Project Oxide) is less mature. Radiant is free. | ❌ Not needed |

### Role of the FPGA (keep it simple)

- Configure the AFE (SPI) and PLL (SPI), and handle the chirp/frame trigger.
- Deserialise the LVDS (IDDRX2 gearing), decimate ×8 (CIC + compensation FIR, ≥ 60 dB stopband above ~1.9 MHz), and add timestamps and frame headers.
- **Stream raw decimated samples over UDP/GbE. Do the range/Doppler FFT, DBF and CFAR on the PC.**
  - Bench, 2 ch × 3.125 MS/s × 16 bit ≈ 12.5 MB/s.
  - Phase 1, with ÷8 and only the active ramp sent: **40 MB/s per face, one i9 and one GbE port per face** (both faces would also fit one port at 80 MB/s, if ever needed).
  - **Bench: populate one RJ45.** Keep the second footprint for phase 1.
- A range FFT in the FPGA is a later optimisation if the link or the PC becomes the bottleneck. 45F (72 multipliers) is enough per face.

### Toolchain

Yosys + nextpnr-ecp5 + Project Trellis, openFPGALoader. LiteX + LiteEth for the UDP streamer and the soft CPU (control). Amaranth or Verilog for the datapath. Lattice Diamond is a fallback for timing analysis.

### To verify

- [x] **True differential pairs on the SODIMM** (Project Trellis iodb, LFE5U-45F CABGA381 × wuxx i9 pinout; 106 FPGA balls on the SODIMM):
  - **Bank 2 (right): 16 pairs**, 14 of them on adjacent or same-side SODIMM pins. Clock-capable: PCLKT2_0 (J20/K20, SODIMM 89/85) and PCLKT2_1 (J19/K19, 91/87). **→ AFE #1 (bench).** (Carrier since 2026-10-24: lanes on banks 2/6/7 for the routing, `design/I9_SODIMM_ASSIGN.md`.)
  - **Bank 7 (left): 13 pairs**, 9 on adjacent or same-side pins, plus PCLKT7_0/1. Only needed if two AFEs ever share one i9 (decided: one i9 per face, so each AFE uses bank 2). Put the low-speed FCLK on one of the split pairs (e.g. F4/E3).
  - Both are left/right banks, so IDDRX2 gearing is available (fabric at 87.5 MHz). IDDRX1 (175 MHz fabric) also works as a fallback.
  - The pairs are probably not impedance-controlled on the module. Use ECP5 DELAYF per-lane deskew plus the AFE test patterns for lane/word alignment.
- [x] **LVDS input, from the ECP5 datasheet** (FPGA-DS-02014, the Automotive variant; the I/O architecture is the same as commercial ECP5):
  - **Differential inputs exist only on the left/right banks (2, 3, 6, 7).** Banks 2 and 7 qualify; the top/bottom banks would not have worked.
  - The LVDS receiver is powered from VCCAUX. **The sysIO usage guide (FPGA-TN-02032 §4.10) states that all differential and referenced inputs are supported independent of VCCIO** (confirmed 2026-10-13, after your note), so the bank VCCIO does not matter for the AFE LVDS lanes; the datasheet's DC spec conditions list VCCIO = 2.5 V or 3.3 V. Input range 0–2.4 V, VCM 0.05–2.35 V, threshold ±100 mV, so the AFE5801 LVDS (VOS 0.9–1.5 V, VOD 270–490 mV) is fine.
  - **On-chip 100 Ω differential termination** (DIFFRESISTOR = 100, ±20 %, left/right banks only, available on the differential IO types incl. LVDS25). The single-ended parallel termination to VCCIO/2 (TERMINATION = 50/75/150 Ω) is a separate attribute for referenced single-ended standards (SSTL/HSUL), not an option for LVDS25, and **the datasheet says VCCIO/2 termination and the differential termination resistor are mutually exclusive within a bank** (one setting per bank). We use only the differential one on bank 2.
  - Timing: GDDRX1 ≤ 500 Mb/s, GDDRX2 ≤ 624 Mb/s (-6/-7 grade) with a centered clock on a PCLK pin. Our link is **300 Mb/s** with the AFE5801's centred DCLK (6× fCLK = 150 MHz DDR).
  - Gearing (AFE5801): 12 bits per frame, DCLK 150 MHz DDR (300 Mb/s per lane, FCLK 25 MHz). **GDDRX1 centred** input (limit 500 Mb/s, tSU/tHD 0.52 ns vs ~1.35 ns available) plus a 6→12 bit gearbox aligned with FCLK sampled as an extra lane.
- [x] Remaining minor items: the i9 bank VCCIO no longer matters for the LVDS inputs, but it still sets the level of the single-ended pins (slot GPIOs, AFE control, SDOUT shifter VCCB, LEDs and the reset button): **measured 3.3 V** (2026-12-18, idle-high FPGA UART output on the Colorlight i5 board, `design/CARRIER_BRINGUP.md` step −1). ~~DNP 0402 100 Ω fallback at the SODIMM pins~~: dropped (owner 2026-10-18), the on-chip DIFFRESISTOR is the only termination.
