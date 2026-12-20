# RF Mezzanine (1-channel receiver) — Design Input (rev 0.3.9, 2026-12-05)

**rev 0.3.9 (IF high-pass, owner decision 2026-12-05):** **C201 47 nF → 4.7 nF C0G 0805** (Murata GRM2165C1H472JA01D, LCSC C77063, 50 V): with R201 1.1 kΩ (+ ~50 Ω mixer-port source, UNVERIFIED) the high-pass moves from 2.9 to **29 kHz**. Reason: the Tx is muted over the retrace, so the leakage turns on as a step at each ramp start; the 54 µs tail of the 2.9 kHz corner kept it at +2.8 dBFS when the ADC window opens at 12 µs (worst leakage phase, 50 dB isolation, sensitive mode: the ADC clips for ~2 µs) and across the whole window. With 4.7 nF: −7.9 dBFS peak over the window; after the zero-Doppler notch the residual stays within 1.5 m (sim example 05, `design/AFE_SELECTION.md`, `sim/README.md`). Cost: targets lose 1.75 dB at 10 m (42 kHz), 0.5 dB at 20 m, 4.8 dB at 5 m; the steady leakage beat is 18–20 dB lower. Schematic changed by the agent with the owner's OK (value + LCSC field); **PCB needs Update from Schematic (F8)**, footprint unchanged. Other options kept as fallbacks if the bench still shows clipping: carrier coupling 3.3 nF → 1 nF (rework), Tx on through the retrace (GPIO2 timing). (Problem and options: worca run + agent; decided by: owner.)

**rev 0.3.8 (mixer U35 → MCA1-80LH+, owner decision 2026-11-20):** the MCA1-60LH+ is not orderable (owner). **MCA1-80LH+** (Mini-Circuits; datasheet `datasheets/MCA1-80LH+.pdf`, obtained from LCSC C41800776) is a drop-in: case DZ885 with outline dimensions A–M identical to the MCA1-60LH+, suggested layout PL-045 (the land pattern `radar:MCL_DZ885` was checked against), same pins (LO 10, RF 5, IF 3, GND 1, 2, 4, 6–9), level 10 (LO +10 dBm), LO/RF 2.8–8 GHz. At 5.8 GHz (LO +10 dBm, datasheet table): **conversion loss 6.37 dB, LO–RF isolation 38.8 dB, LO–IF isolation 34.5 dB** (MCA1-60LH+: ≈ 5.8 dB, 27 dB, ≈ 16 dB): 0.6 dB more loss, about 12 / 18 dB better isolation, so ≈ −20 dBm of LO reaches the IF port instead of ≈ −5 dBm. Its datasheet names the MAC-80LH+ (DZ1650, `datasheets/MAC-80LH+.pdf`; 6.49 dB / 44.8 / 27.7 dB at 5.8 GHz) as the recommended replacement, so buy the spares now. JLC stock 10 on 2026-11-20 → **JLC-assembled** (LCSC C41800776; U35 no longer excluded in `jlc.toml`). `rf_cascade.py` mixer loss −6.5 → −7.1 dB: §3 updated (sensitive-mode NF unchanged, robust mode 1.99 → 2.02 dB). New library symbol `radar:MCA1-80LH+` (`gen_lib.py`), U35 relinked; netlist unchanged apart from the value. Alternatives checked (JLC stock and LCSC datasheets): MAC-80LH+ (fits the DZ885 pads, stock 1), MCA1-85L+ (level 4, LO max +7 dBm: overdriven, stock 5); off-footprint options (HMC218B/219B, LTC5552) not pursued. (Search and recommendation: agent; decided by: owner.)

**rev 0.3.7 (owner, PCB placement, 2026-11-19):** U33 (second JSW2) RF1/RF2 swapped for the routing: **U33 RF1 = bypass, RF2 = LNA2 path**; its Control is driven through **U34 74LVC1G04** (SOT-23-5, +3V3, C338 100 nF) from RMI_GPIO4, so GPIO4 high = sensitive on both switches as before (U31 unchanged, still direct). **R340 (0 Ω bypass beside FL340) removed:** the empty 0402 gap would couple around the filter (≈ 0.03 pF ≈ −27 dB at 2.4 GHz, agent's estimate, against 44 dB rejection) and pads under FL340 would break the PL-305 ground; FL340 keeps the plain PL-305 land, bypass = a 1206 0 Ω hand-soldered across pads 1 and 3 (one of the two must be fitted). **Cans (owner, placed on the board):** SH301 **BMI-S-209** over the whole RF chain (PMA3 #1, U31, PMA3 #2, U33, FL340, MM8130 J31 inside: probing at J31 needs the lid off); SH302 **BMI-S-202** over the mixer (U35, C200/R200 at its IF pin); SH201 **BMI-S-209** over the IF section. J34, the LO pad U36 and J36 stay outside; the LO line enters the mixer can directly, so the LO never runs past the LNA input (isolation LNA input ↔ LO rests on distance and the separate mixer can; measure the LO leak at J34 with the input terminated).

**rev 0.3.6 (owner's schematic review, 2026-11-18):** the rev 0.3.5 choices below stand. TMP117 (U15, C150) moved to the `rmi` sheet; U200 on the stock op-amp symbol (`Amplifier_Operational:OPA1641`, as the LO OPA210 option); **D2 orange** (sensitive mode); `rmi`/`power` placement taken over from the LO sheets. All RF sheets, the root and the project are hand-owned. PCB started from the LO board (`hw/tools/pcb_from_lo.py`). D300 = PGB1010402 (DNP), FB200 = BLM18HE601SN1D. Still open: LCSC fields (LCSC stocks both: C10676 PGB1010402KR, C88979 BLM18HE601SN1D, UNVERIFIED distributor listing).

**rev 0.3.5 (all four sheets drafted by the agent in `gen_projects.py`, for the owner's review; LO-card sizes: RF-line parts 0402, the rest 0603, LEDs 0805):** choices made while drawing that the text above left open (proposed by: agent, pending the owner's review):
- **PMA3 bias:** two TPS22918 in cascade: U13 (ON = GPIO5) → `+5V0_LNA1` (PMA3 #1 and U14's input), U14 (ON = GPIO4) → `+5V0_LNA2` (PMA3 #2): PMA3 #2 runs only with GPIO5 AND GPIO4, no gate. CT 1 nF (≈ 2.5 ms rise), QOD to VOUT. PMA3 at +5.0 V, 60 mA (datasheet p. 2), the LO card's bias network.
- **JSW2:** Control high = COM–RF1 (truth table), so RF1 = LNA2 path and RF2 = bypass on both switches and GPIO4 needs no inverter (superseded for U33 in rev 0.3.7: ports swapped, Control via the U34 inverter). 1 kΩ on Control, Enable and VDD per the datasheet application circuit; VDD decoupling 100 nF DNP (not in the datasheet circuit).
- **IF stage:** R201 1.1 kΩ to VREF_MID with C201 4.7 nF C0G (0805; 47 nF until rev 0.3.9): HPF 29 kHz. G = 1 + 90.9/10.0; R203 returns through C202 100 µF to GND, so the DC gain is 1 and the output sits at VREF_MID. VREF_MID from 10k/10k + 10 µF. LPF 100 Ω / 330 pF (4.8 MHz) then 49.9 Ω; **IF_N gets the same 100 Ω / 330 pF / 49.9 Ω network from VREF_MID** so both legs have the same source impedance (0.1 % parts). C203 100 pF DNP across R202. FB200 part not chosen.
- **LO pad:** Susumu PAT1220-C-0DB (0 dB) fitted by default on the PAT1220 footprint; swap for -1…-3DB if needed.
- **ESD at the antenna input:** D300 = **Littelfuse PGB1010402** (owner, rev 0.3.6; polymer, 0.04 pF typ at 250 MHz, 12 VDC rated, clamp ~250 V typ at IEC 8 kV contact, datasheet p.1), 0402, DNP for the first boards. Trade-off accepted: a silicon TVS (e.g. ESD101) clamps far lower, but needs its own footprint; the PGB clamp is close to the PMA3's HBM class 1A (250–500 V) rating, so it limits rather than prevents ESD stress.
- **RMI input ferrites (owner, 2026-11-20):** FB1 (6V5_RMI) and FB2 (12V_RMI) = **Murata BLM21PG600SN1D** (0805, 60 Ω at 100 MHz, 3.5 A, 20 mΩ max per LCSC C18305, UNVERIFIED against the datasheet), as on the LO card.
- **IF ferrite:** FB200 = **Murata BLM18HE601SN1D** (owner, rev 0.3.6; 0603, 600 Ω ±25 % at 100 MHz, 600 Ω typ at 1 GHz, 0.25 Ω max DC, datasheet p.2): stays high-impedance at GHz, so leaked LO stays out of the OPA1611 input.
- **RMI:** D2 = mode (RMI_GPIO4 via R30 fitted: lit in sensitive mode); unused RMI pins (SPI, GPIO1–3, REF, IF2) carry no-connect flags (`check_rmi.py` knows the list); PGOOD pull-up 10 k as on the LO card.
- **Cans:** SH301/SH302 BMI-S-209 (front, back), SH201 BMI-S-203 (IF) (superseded in rev 0.3.7: SH301 BMI-S-209 RF chain, SH302 BMI-S-202 mixer, SH201 BMI-S-209 IF).


**rev 0.3.4 (schematic start, owner decisions 2026-11-17):**
- **3.3 V from a TPS7A94** (from 5V_LNA; VIN 5.0 V < 5.7 V max) instead of the TPS7A2033: its open-drain PG is **RMI_PGOOD**, as on the LO card. Covers 3.3 V and, indirectly, 5V_LNA (it feeds the TPS7A94); the 10 V rail is not monitored (test point). Same part as on the LO card and the carrier. Closes the PG open item of §4.8. (Options: TPS7A94 / supervisor on 5V_LNA / none, by: agent, who recommended the TPS7A94; decided by: owner.)
- **MM8130 at the mixer LO input dropped**; the two in the RF path stay (after PMA3 #1 and at the mixer RF input). Saves ≈ 0.3 dB of LO drive (UNVERIFIED loss figure) where the worst case is marginal (+8.6 dBm vs level 10); the LO level is checked at the LO card's output. (Options by: agent; decided by: owner.)
- **TMP117 fitted** (was optional): TMP117AIDRVR on I²C, own footprint `radar:TI_DRV0006B_WSON-6_2x2mm` from TI's example layout (no exposed-pad land: the thermal pad stays unsoldered, datasheet SNOSD82D §10.1). Address 0x48 (ADD0 to GND; EEPROM at 0x50). (Decided by: owner.)
- Mixer footprint `radar:MCL_DZ885` checked against the MCA1-60LH+ datasheet p. 1 (outline and Suggested PCB Layout PL-045): pads, pitch, span and pin order match. The vendor library zip is no longer needed (it would only add a 3D model).

**rev 0.3.3 (LO IN on an edge-launch SMA, owner decision 2026-11-16):** LO IN moves from the vertical through-hole SMA to an **edge-launch Cinch 142-0701-801 on the far short edge, beside the antenna input**, with the LO card's J35 footprint and launch recipe (`LO_DESIGN_INPUT.md` rev 0.3.14 and §5). Reason: the LO card's vertical jack simulated at S11 −1.7 dB at 5.8 GHz as laid out (top-fed pin = open stub); one connector type for every RF link, reachable with the cards in their slots. Cost: the LO path runs from the edge to the mixer in the back can (longer than "next to the mixer": ≈ 0.2 dB/cm on this FR4, UNVERIFIED for the final route; the LO budget below has ~1.1 dB allowance plus the pad footprint).

**SMA parts (owner, 2026-11-05; LO IN changed in rev 0.3.3):** LO IN = Cinch/Johnson 142-0701-801 edge launch since rev 0.3.3 (was 142-0701-201 vertical), antenna input = Cinch/Johnson 142-0701-801 (edge launch, 0.062"); details and the 4-layer launch caveat in `LO_DESIGN_INPUT.md`.

**rev 0.3.2 (connectors, owner decision 2026-11-05; LO IN superseded by rev 0.3.3):** LO IN is **one vertical SMA jack next to the mixer** (anywhere on the card, just outside the back can), not two U.FL footprints on the long edges: nothing protrudes into the 10 mm gap between cards, SMA survives far more mating cycles, the LO path to the mixer is short, and one footprint serves both slots (the mirrored-footprint scheme and its open item are dropped). The antenna input stays an edge-launch SMA on the far short edge.

Scope: **1-channel** receiver card for bench variant B; the bench uses two identical cards (RF1 in J1, RF2 in J2; RMI, `MEZZ_INTERFACE.md`). Inputs: 1× antenna (SMA), LO from the LO board (~+12 dBm, edge SMA, rev 0.3.3). Output: 1× ground-sensed IF pair through RMI (IF1) to the carrier. Calculations: `design/rf_cascade.py`.

**rev 0.3.1 (datasheet pass, 2026-10-13; datasheets in `datasheets/`):**
- **Mixer stays MCA1-60LH+** (decided 2026-10-13: in stock, not deprecated, better at 5.8 GHz). The MCA1 datasheet lists the MAC-60LH+ as the "Recommended Replacement" (hermetic, same pinout); compared in §4.4. The MAC-60LH+ symbol and footprint stay in the library as an alternative.
- **JSW2-63DR+ has an Enable input (pad 8)** besides Control (pad 7): Enable must be tied high (shutdown when low) or controlled. The case is MT1818 (2 × 2 mm, 12 pads), not "MCLP-12".
- **LDO and load-switch input limits:** TPS7A94 (VIN max 5.7 V, absolute max 6.0 V), TPS7A20 (6.0 V recommended, 6.5 V absolute max) and TPS22918 (5.5 V) cannot run from the 6.5 V rail. §4.8 now uses TPS7A47 for the 5.0 V rail and the TPS7A20 behind it.
- `design/rf_cascade.py` now uses the OPA1611 noise (the old script still had the OPA1632 term); table in §3 updated (MCA1 conversion loss unchanged).

**rev 0.3 (1-channel card, 95 × 65 mm):**
- One channel per board (was two): the LO splitter, the channel-2 chain and the channel-match requirement within a board are gone; the LO board now provides two LO outputs.
- **Outline 95 × 65 mm**, RMI header on the short edge, antenna SMA on the opposite short edge (`MEZZ_INTERFACE.md` §1a).
- **LO IN: edge-launch SMA on the far short edge** (rev 0.3.3; was one vertical SMA next to the mixer, rev 0.3.2, and two edge U.FL footprints before). Since 2026-10-22 the slot order is RF1 | RF2 | LO (J1 | J2 | J3): the cable to RF1 is longer and runs above the RF2 card.
- A **2-channel card** (same width, ~125 mm long, uses IF1 + IF2 and an on-board splitter) is a possible later variant.

**rev 0.2.1:** IF output is **ground-sensed pseudo-differential** (OPA1611 only; OPA1632 stage removed). The carrier selects ground-sensed or plain single-ended reception by populating 0 Ω links.

**rev 0.2 changes:**
- ADL5801 active mixer → **passive LTCC mixer (Mini-Circuits MCA1-60LH+)**: integrated baluns, single-ended ports, ~6–7 dB NF instead of 16 dB.
- **LNA2 bypass selectable at runtime** (2× Mini-Circuits JSW2-63DR+ per channel).
- **Permanent low-noise IF preamp.**
- Removed: baluns, ADL5801 IF bias networks, DETO/ADS1115.

## 1. Requirements
| Item | Requirement |
|---|---|
| RF band | 5.75–5.85 GHz (100 MHz chirp), receiver usable 5.65–5.95 GHz |
| Channels | 1 per card; card-to-card gain ±0.5 dB, phase stable. Offsets (card-to-card and LO-cable) are calibrated and stored in the EEPROM |
| Noise figure (SSB cascade) | ≤ 2 dB with LNA2 in; ≤ 3 dB with LNA2 bypassed (robust mode). Real homodyne → effective system NF ~+3 dB (image-noise folding) |
| Runtime modes | **Sensitive** (LNA2 in, ~33 dB RF gain) / **Robust** (LNA2 bypassed, ~12.5 dB): selected by firmware per site. Fine gain on the carrier (AFE5801 VGA, 0.125 dB steps) |
| Linearity | No compression with Tx leakage (−41 dBm at the antenna port) + strongest clutter in either mode; in robust mode, operate with a −20 dBm 5 GHz WiFi blocker |
| IF output | Ground-sensed pseudo-differential (IF_P signal, IF_N reference, matched 49.9 Ω), 30 kHz–1.6 MHz (HPF ~29 kHz since rev 0.3.9, LPF ~5 MHz), noise ≥ 15 nV/√Hz at the connector, max ~1 Vpp |
| LO input | **≈ +12.7 dBm typ (+9.7 worst case) from the LO board** (LO rev 0.3.6) on an edge SMA (rev 0.3.3) → ≈ +11.9 dBm typ (≈ +8.9 worst case) at the MCA1-80LH+ after ~0.8 dB of cable/connector/trace loss (no MM8130 since rev 0.3.4); pad footprint for excess (default 0 Ω) |
| Card-to-card isolation | Separate boards; the LO feed through the LO board's W2 (≥ 20 dB isolation) is the only coupling path |
| Supply | 6V5 (≤ 0.2 A) + 12V (≤ 20 mA) from RMI; linear regulators only |
| Size | **95 × 65 mm**, 4-layer FR4 (JLC impedance stack) |

## 2. Block diagram
```
SMA RX_n ─[DNP ESD]─► PMA3 #1 ─► JSW2 ─┬─► PMA3 #2 ─┬─► JSW2 ─[BFCN-5750+ | 1206 0 Ω]─[MM8130]─► MCA1-80LH+ RF
                                         └── bypass ──┘                                         LO ◄─ ~+10 dBm
SMA LO IN (≈ +12 dBm, edge launch, far short edge) ─[0 Ω / PAT1220 pad footprint]────────────────────────────────┘

MCA1-80LH+ IF (SE, DC-coupled) ─► diplexer (HF: 100 pF + 49.9 Ω to GND │ LF: series ferrite/R) ─► C0G 4.7 nF (HPF ~29 kHz, rev 0.3.9)
   ─► OPA1611 non-inverting, G ≈ 10, low-value gain resistors ─► RC LPF ~5 MHz ─► 49.9 Ω ─► RMI IFn_P
   Vref_mid (stage-1 reference, decoupled at the OPA1611) ──────────────────────────► 49.9 Ω ─► RMI IFn_N
   (carrier: AFE5801 differential input, coupling caps ~9.6 kHz HPF; plain SE option by leaving IF_N unused)
```

## 3. Gain / noise (computed at 5.8 GHz)
| Mode | NF (SSB) | + IF preamp | RF gain | IF noise (SE, mixer out) | Tx leak at the mixer | −20 dBm WiFi at the mixer |
|---|---|---|---|---|---|---|
| **Sensitive** (LNA2 in) | 1.88 dB | +0.01 dB | 32.9 dB | 24 nV/√Hz | −1.0 dBm | +20 dBm ❌ |
| **Robust** (LNA2 bypassed) | 2.02 dB | +1.30 dB (OPA1611) | 11.9 dB | 2.2 nV/√Hz | −22 dBm | −1 dBm ✅ |
| Sensitive + BFCN-5750+ | 1.88 dB | +0.02 dB | 31.0 dB | 20 nV/√Hz | −2.9 dBm | +18 dBm ❌ |

- In sensitive mode a strong 5 GHz WiFi blocker compresses LNA2 (P1dB +19 dBm). Firmware switches to robust mode when the noise floor/clipping statistics show it.
- Stability: the loop around LNA2 through both switches (RF1↔RF2 isolation 22 dB typ each) has ≈ −23 dB loop gain → no oscillation. Verify on the bench (S21 sweep in both modes).

## 4. Block design

### 4.1 Input and LNAs: Mini-Circuits PMA3-83LN+
- SMA edge launch → GCPW 50 Ω → DNP low-capacitance ESD footprint → PMA3 #1.
- PMA3: 5 V bias per the datasheet test circuit (RF choke + DC blocks; output choke L301/L321 = Murata LQW15AN39NG00D instead of the Coilcraft 0402CS-39NXGLW since 2026-11-20, reasoning in `LO_DESIGN_INPUT.md`, "PMA3 output choke"), ~60 mA; gain 20.7 dB, NF 1.56 dB, P1dB +19 dBm at 5.8 GHz.
- **PMA3 #2 bias is switched off in robust mode** (it's out of the path; saves ~60 mA and avoids any leakage path).

### 4.2 LNA2 bypass: 2× Mini-Circuits JSW2-63DR+ per channel
- SPDT, reflective, 5–6000 MHz, **0.57 dB IL typ (0.80 max) and 21 dB isolation typ (18 min) at 5–6 GHz**, RF1↔RF2 22 dB typ, single supply +2.3…+4.8 V (absolute max 5.0 V), internal driver with **Control (pad 7) and Enable (pad 8, high = active, low = shutdown)**, case MT1818 (2 × 2 mm, 12 pads + paddle). ~$5.19 (qty 1–20).
- Both switches follow one Control signal (path select; U33 has RF1/RF2 swapped and its Control inverted by U34 74LVC1G04, rev 0.3.7); **Enable is tied to VDD** (datasheet test circuit: 1 kΩ in series with Control, Enable and VDD). DC blocks per the datasheet (ports DC-free unless external DC).
- **Budget alternative:** Skyworks SKY13370-374LF (absorptive, 1.15 dB IL / 24 dB isolation typ at 3.8–5.85 GHz, ~€0.5–0.8 at LCSC; two complementary control lines, different footprint).

### 4.3 Optional band-pass: Mini-Circuits BFCN-5750+
- 1206 LTCC, 5650–5850 MHz, 1.85 dB IL; −44 dB at 2 GHz, −26 dB at 4.3 GHz, only −5.3 dB at 5.2 GHz. One footprint (PL-305); bypass = a 1206 0 Ω across pads 1 and 3, hand-fitted (rev 0.3.7). Guards against 2.4 GHz, images and harmonics; not a 5 GHz WiFi filter.

### 4.4 Mixer: Mini-Circuits MCA1-80LH+ since rev 0.3.8 (passive LTCC double-balanced; the MCA1-60LH+ notes below are the original selection)
- **MCA1-60LH+** (LTCC, plastic encapsulation on a ceramic base, case DZ885: 7.62 × 6.35 × 2.16 mm, 10 terminations): 1.7–6 GHz RF/LO (usable to 8 GHz), IF DC–2 GHz, **level 10 (LO +10 dBm)**, −55…+100 °C, RF power 50 mW, IF current 40 mA, P1dB +5 dBm.
- Datasheet (LO +10 dBm): conversion loss **5.76 dB at 5.7 GHz**, 5.50–5.92 dB over 5.1–5.7 GHz, 6.73 dB at 6.0 GHz (typical 6.0, max 8.3 over 4.4–6 GHz); LO–RF isolation 27 dB at 5.7 GHz (20 dB min over 4.4–6 GHz); LO–IF isolation 17.8 dB at 5.7 GHz, 11.8 dB at 6.0 GHz (≈ 16 dB at 5.8 GHz).
- **vs MAC-60LH+** (hermetic, case DZ1650, 1.52 mm tall, −55…+125 °C): at 5.8 GHz the MAC has 6.16 dB conversion loss, 24 dB LO–RF isolation and only 12.3 dB LO–IF isolation, so the MCA1 is 0.4 dB better in conversion loss and about 3 dB / 4 dB better in LO–RF / LO–IF isolation; its worst-case (max) conversion loss is higher (8.3 vs 7.7 dB). The MAC's advantage is the hermetic seal if the board sits outdoors uncoated; with the MCA1 conformal-coat or enclose the board. The two are described as footprint compatible but the land patterns differ slightly (outer span 7.52 mm for DZ885 vs 6.86 mm for DZ1650, same 2.16 mm pads); the library has both.
- Pins: LO 10, RF 5, IF 3, GND 1, 2, 4, 6, 7, 8, 9. Price $11.12 (qty 1), in stock per the user.
- **Single-ended RF, LO and IF ports (baluns integrated), IF DC-coupled**: no supply, no baluns.
- No alternative mixer footprint (decided).
- **IF port termination (diplexer):** a passive mixer wants a broadband 50 Ω at its IF port; the LO–IF isolation (≈ 16 dB at 5.8 GHz) leaves ≈ −5 dBm of LO at the IF port, which the same termination sinks. Terminate HF (sum products, LO feedthrough ≥ tens of MHz) with **100 pF + 49.9 Ω to GND**; pass the LF beat band to the high-impedance preamp through a series ferrite bead/small R. The 50 Ω resistor adds no noise at kHz (isolated by 100 pF).

### 4.5 IF preamp (permanently fitted)
- **Stage 1 — low-noise SE gain:** **TI OPA1611** (single; 1.1 nV/√Hz, 40 MHz GBW, $1.75), non-inverting, G ≈ 10 with low-value resistors (e.g. 10 Ω / 90 Ω) so resistor noise stays ≤ ~0.4 nV/√Hz. **Decided:** single OPA1611; the ~1 dB robust-mode NF penalty is accepted (no LMH6629, no paralleling).
- **AC coupling / HPF** before stage 1: C0G 47 nF + bias resistor sets ~3 kHz (Tx-leakage beat ≈ 0.6 kHz; nearest useful target ≥ 21 kHz). *Superseded in rev 0.3.9: 4.7 nF, ~29 kHz, for the leakage turn-on transient.* Stage 1 input bias returned to a mid-supply reference.
- **LPF** ~5 MHz (RC) after stage 1.
- **Output: ground-sensed pseudo-differential.** IF_P = stage-1 output (after the LPF) via 49.9 Ω; IF_N = stage-1 reference node Vref_mid (the same point the OPA1611 is referenced to) via a matched 49.9 Ω. Route IF_P/IF_N as a pair to the connector. The card's header faces outwards (owner, 2026-11-05): the IF pair's skew and uncoupled fan-out at the carrier's RMI socket (rule: skew ≤ 5 mm, uncoupled ≤ 10 mm, `CARRIER_DESIGN_INPUT.md` §9b) are taken into account when routing IF on the card. The carrier's receiver measures IF_P − IF_N, so ground/common-mode noise across the connector cancels (CMRR set by 0.1 % resistor matching, ~50–60 dB at kHz). In plain-SE mode the carrier uses IF_P only and AC-grounds INM (see `MEZZ_INTERFACE.md`).
- Supply: 12V → TPS7A47 → 10 V; Vref_mid = 5 V (divider + buffer/decoupling), also the IF_N reference. Keep the IF section on its own quiet rail.
- Connector-level noise (IF_P − IF_N): sensitive ~260 nV/√Hz, robust ~25–30 nV/√Hz. Both are ≫ the carrier receiver noise; the carrier/AFE gain is trimmed at runtime.

### 4.6 LO input
- **Edge-launch SMA on the far short edge** (rev 0.3.3; J35 launch recipe from the LO card) → 50 Ω GCPW to the back can → **0 Ω / PAT1220 pad footprint** (0 Ω by default; pad if the LO board delivers more) → mixer LO port (no MM8130 since rev 0.3.4). No splitter on this board.
- **Level:** LO board output ≈ +12.7 dBm typ (+9.7 worst case at minimum VCO power; LO rev 0.3.6) − cable ~0.3 − SMA ~0.2 − trace ~0.3 ≈ **+11.9 dBm typ at the mixer** (level 10: +10; MM8130 removed in rev 0.3.4). Worst case ≈ +8.9 dBm: check the MCA1-80LH+ conversion loss at that drive on the bench (open item).
- The cable from the LO board is a short SMA cable (U.FL until rev 0.3.2); **RF1 and RF2 used identical cables** (equal length, symmetric slots) **until the slot rearrangement of 2026-10-22: the cables are now unequal (about 75 mm to RF2, 150 mm to RF1), the fixed phase offset is removed by calibration; the extra loss is UNVERIFIED.**

### 4.7 Housekeeping and ID (I²C)
- **Status LEDs (added 2026-10-13):** **D1 green = power OK** (RMI_PGOOD, the wired-AND of the local PG outputs, with a local 100 kΩ pull-up, buffered by a 74LVC1G17); **D2 = card dependent** (RF card: orange = sensitive mode, rev 0.3.6): its buffer input LED2_SRC (100 kΩ pull-down) is fed through DNP 0 Ω links from candidate nets, default candidates **mode (RMI_GPIO4: lit in sensitive mode)** or the spare RMI_GPIO0. 1 kΩ series, ~1.2 mA each, 3.3 V rail. In the generated `rmi` sheet.
- 24C02 EEPROM (type **0x02**, revision, serial, gain/phase calibration, mode-dependent gain offsets).
- **TMP117 temperature sensor, fitted** (rev 0.3.4; channel gain/phase drift compensation), address 0x48.

### 4.8 Power (linear only)
**The 6.5 V RMI rail is above the limits of TPS7A94 (VIN 5.7 V rec. / 6.0 V abs. max), TPS7A20 (6.0 V rec. / 6.5 V abs. max) and TPS22918 (5.5 V), so only the 5.0 V LDO sits on 6V5 and the rest hang off 5.0 V.**

| Rail | Regulator | Loads | Current |
|---|---|---|---|
| 5V_LNA (5.0 V) | **TPS7A47** (from 6V5, VIN 3–35 V, dropout ~0.3 V at 1 A) | PMA3 #1 (always), PMA3 #2 (sensitive mode only, via a TPS22918 at 5.0 V: within its 5.5 V limit); also feeds the 3.3 V LDO | 60–120 mA + 10 mA |
| 3.3 V | **TPS7A94** (from the 5.0 V rail, VIN ≤ 5.7 V; rev 0.3.4, was TPS7A20) | JSW2 switches (µA), EEPROM, TMP117, logic; **PG = RMI_PGOOD** | ~10 mA |
| 10 V | TPS7A47 (from 12V) | OPA1611, Vref_mid | ~8–10 mA |
- ~0.8 W from 6V5 + ~0.1 W from 12V per card. **RMI_PGOOD = the TPS7A94 PG** (rev 0.3.4; the TPS7A47 has no PG pin): 3.3 V and indirectly 5V_LNA monitored, 10 V not. Power tree: `design/RF_POWER_TREE.png` (`design/power_tree.py`).
- **LDO dissipation per card (`design/power_dissipation.py`, Ignd and θJA from the datasheets; TPS7A20 Ignd and θJA UNVERIFIED, negligible):** robust mode (one PMA3, 60 mA): 5.0 V TPS7A47 0.11 W, 3.3 V TPS7A20 0.02 W, 10 V TPS7A47 0.03 W = **≈ 0.15 W**; sensitive mode (both PMA3, 120 mA): 5.0 V LDO 0.20 W, **≈ 0.25 W total**; ≤ 7 K rise per LDO. 6V5 draw 0.07 / 0.13 A.

### 4.9 RMI profile (type 0x02)
| Pin | Use |
|---|---|
| GPIO4 | **Mode select: high = sensitive (LNA2 in + LNA2 bias on), low/pull-down = robust (bypass, LNA2 off)** |
| GPIO5 | LNA bias enable (all PMA3; pull-down = off) |
| GPIO0–3 | Spare (e.g. a future cal-tone switch) |
| SPI | Unused (CS lines pulled up) |
| IF1 | The channel's ground-sensed IF pair |
| IF2 | Not connected (a future 2-channel card would use it) |
| AUX | NC (DNP 0 Ω to the stage-1 outputs for scope monitoring) |
| I²C | EEPROM 0x50, TMP117 0x48 |

## 5. Design for test
| Feature | Location |
|---|---|
| MM8130 switch connectors | After PMA3 #1, after the second JSW2 (mixer RF input); none at the mixer LO (rev 0.3.4) |
| IF test points | Mixer IF (after the diplexer), stage-1 output, IF_P/IF_N at the connector |
| Per-rail 0 Ω jumpers + current test points | 5V_LNA (per PMA3), 3.3 V, 10 V |
| Test header | 6V5, 12V, GND, I²C, GPIO4/5 (bench operation off the carrier) |
| Coupons (shared panel) | PMA3 single stage, JSW2 bypass pair (both states), through-lines, BFCN-5750+ footprint, MCA1-80LH+ (RF/LO/IF on SMA); the Wilkinson coupon is on the LO board's panel |
| Bring-up order | Rails → S21 per channel in both modes (VNA via MM8130; check stability/ripple) → LO level per mixer (tinySA) → mixer + IF with the LO board in CW and a HackRF CW at LO + Δf (Δf 5 kHz–2 MHz; IF response/HPF/LPF) → noise floor per mode (terminated input) → card-to-card match with one CW source split between the two cards (Wilkinson coupon) |

## 6. Layout and mechanics
- Stack-up as the LO board (L1 RF, L2 GND, L3 power/IF, L4 GND facing the carrier). GCPW 50 Ω per the JLC calculator.
- Shield-can compartments (`design/SHIELD_CANS.md`, rev 0.3.7): **RF chain** (PMA3 #1, both JSW2, PMA3 #2, BFCN-5750+ option; BMI-S-209), **mixer** (MCA1-60LH+, diplexer HF termination; BMI-S-202), **IF** (OPA1611 stage and output networks; BMI-S-209).
- Bypass line: same electrical length class as the LNA2 path is not required (phase per mode is calibrated), but keep both paths short and fenced.
- **Outline 95 × 65 mm** (`MEZZ_INTERFACE.md` §1a): signal flows along the long axis, antenna SMA on the far short edge → front can → back can → IF can → RMI header (short edge, IF toward the carrier's AFE). LO in on an edge-launch SMA on the far short edge beside the antenna SMA (rev 0.3.3). Free area ≈ 50 % beyond cans/LDOs/EEPROM.

## 7. Parts vs `SHOPPING_EU.md`
- Removed: ADL5801, Johanson baluns, ADS1115, SN74LVC1G04, OPA2210 (IF).
- Added (two cards + spares): **MCA1-80LH+** ×3 (MCA1-60LH+ until rev 0.3.8), **JSW2-63DR+** ×5, **OPA1611** ×3, **TMP117** ×3 (fitted since rev 0.3.4). (OPA1632 removed in rev 0.2.1.)

## 8. Open items
- [ ] HackRF site survey → default mode and whether to populate the BFCN-5750+.
- [ ] MCA1-80LH+ at 5.8 GHz with ~+10 dBm LO: confirm conversion loss on the coupon.
- [x] No SIM-83LH+ alternative footprint.
- [x] IF preamp: single OPA1611, G ≈ 10 (gain plan closed in the carrier input: AFE5801 VGA COARSE/FINE_GAIN over SPI: sensitive +8 dB, robust +26 dB).
- [x] Carrier receiver (difference amp, AC-coupled inputs, 0.1 % resistors) and the mode A/B 0 Ω link footprint: defined in `design/CARRIER_DESIGN_INPUT.md` §6.
- [x] Shield cans chosen and placed (owner, rev 0.3.7): BMI-S-209 RF chain, BMI-S-202 mixer, BMI-S-209 IF.
- [x] Common outline/standoff grid: 95 × 65 mm, `MEZZ_INTERFACE.md` §1a.
- [ ] MCA1-80LH+ conversion loss versus LO drive (+8…+11 dBm): confirm on the coupon.
