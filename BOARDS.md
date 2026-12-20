# Bench Boards — Variant A vs B

> **Decided: variant B** (2026-10-12). Variant A is kept below for reference only.

| Board | Variant A (Mini-Circuits blocks) | Variant B (own RF board) |
|---|---|---|
| Digitiser carrier | ✅ same | ✅ same |
| LO board | ✅ "bare" LO: PLL + VCO, RF out + feedback in | ✅ "full" LO: + gain stage, coupler, Tx/LO split |
| PMA3 amplifier carrier | ✅ ×2 (same design): Rx ch2 LNA, LO driver | — |
| RF board | — | ✅ 1-channel card (LNA + mixer), ×2 on the bench |

Levels are nominal planning values.

## Architecture (decided 2026-10-12): carrier + plug-in mezzanines

| Item | Decision |
|---|---|
| EDA | **KiCad** (fmcw2 reference design is KiCad too) |
| Boards | **Digitiser carrier** on the baseplate; **LO** and two **1-channel RF** cards plug on top as mezzanines (3 slots J1..J3, order RF1 \| RF2 \| LO since 2026-10-22). Common mezzanine outline **95 × 65 mm**, header on the short edge, 4 × M3 holes 3.5 mm from the corners (`MEZZ_INTERFACE.md` §1a). Later options: 2-channel RF card (same width, ~125 mm long), separate LO distribution board for the 8-channel face |
| PCB orders | **RF boards:** LO and RF cards (each 95 × 65 mm, inside JLCPCB's 100 × 100 mm tier) + test coupons, 4-layer: as one panel or as separate designs, decide at order time. **Digital:** carrier, **4-layer planned, 6-layer fallback** (the 6 layers were for the AFE5809 BGA; the AFE5801 is a QFN). Separate orders (different stack-ups, assembly and re-spin cycles) |
| Material, spin 1 | **4-layer FR4, JLCPCB impedance-controlled stack** for the RF panel (~$40–80 / 5 pcs). Coupons quantify FR4 loss/εr at 5.8 GHz; re-spin as a hybrid RO4350B+FR4 (Multi-CB / PCBWay, ~€150–400) only if needed. Carrier: 220 × 100 mm (rev 0.4.33, was 220 × 180), beyond the 100 × 100 mm tier: reprice at order time (my estimate is $100–250 / 5 pcs for 4 layers, unverified; more at 6 layers) |
| Power | Carrier: 12 V in → **SYNC-capable buck** (forced PWM, clocked from the radar reference at a multiple of the chirp rate) → LC → LDOs. Carrier generates **~6.5 V** and passes **12 V** to the mezzanines via the B2B connector. **Mezzanines are linear-only** (own LDOs: 5 / 3.3 / 3.0 V, op-amp rail from 12 V). Reason: any spur at f in the IF band appears as a ghost target at R = f / 4.17 kHz/m |
| Board-to-board | **2.54 mm dual-row header/socket** (Samtec TSM/SSW or generic), stack height **11 mm** (standard socket + header); 3–4 pins each for power and return, many GND pins; IF as differential pairs with GND between. 1.27 mm for the phase-1 RF boards if density is needed |
| Coax | SMA: LO out → RF board; Tx out → antenna; antennas → RF cards (SMAs on the short edge opposite the header, overhanging the carrier, or U.FL→SMA bulkheads); **LO board → RF cards: two SMA cables between edge-launch SMAs on the far short edges (owner, 2026-11-16; vertical jacks placed freely on the cards from 2026-11-05, U.FL at the long edges before), of unequal length (RF1 | RF2 | LO since 2026-10-22: about 75 mm to RF2, 150 mm to RF1, the latter runs above the RF2 card; cable loss UNVERIFIED, see `design/CARRIER_DESIGN_INPUT.md` rev 0.4.22)**; **100 MHz REF carrier → LO board as LVDS on RMI REF_P/N** (U.FL input on the LO board for off-carrier use) |
| IF | Ground-sensed pseudo-differential through the B2B: passive-mixer IF → OPA1611 on the RF board (IF_P signal, IF_N reference); **diff→SE receiver on the carrier at the AFE input**; U.FL test points optional |
| Mechanics | Aluminium baseplate = common ground reference; carrier on 5–8 mm M3 standoffs; mezzanines on 11 mm M3 standoffs at the two header-end corners (through the carrier, GND-bonded) and on base-plate standoffs of carrier standoff + 12.6 mm at the far corners (the cards overhang the carrier by 80 mm, carrier rev 0.4.33; far-hole bonding open); standoffs carry the load, connectors only signals |
| Mezzanine standalone test | Small power/control test header on each mezzanine (bench-powered off the carrier) |

### Layout rules for stacking
1. No bucks, inductors, FPGA/i9 or Ethernet under the mezzanine footprints. Since carrier rev 0.4.33 only the 15 mm header end of each card lies over the carrier; that strip is a solid GND pour on L1 (and L4).
2. Mezzanine L4 is solid GND facing the carrier (and, beyond the carrier edge, the base plate), so the noisy carrier never faces the RF side directly.
3. Shield-can footprints: LO board VCO/PLL, RF board LNA + mixer. Keep the LO mezzanine away from the RF inputs.
4. The RF mezzanine must not sit over the i9 (SODIMM height, ~2–3 W heat).

Diagram: `diagrams/mezz.drawio` (PNG `diagrams/mezz.png`).

### Side view (section through the slot row; mezzanines 95 mm deep, header on the short edge)
```
   RF1 card (95×65)           RF2 card (95×65)            LO card (95×65)
 ┌────────────────────┐   ┌─────────────────────┐   ┌────────────────────┐
 │ [can][can] [IF]    │    │ [can][can] [IF]     │    │ [A][B1][B2]        │ ◄── SMA Rx ant (far short edge)
 └─┬──────╥──────────┬┘◄──►└┬────────╥─────────┬┘◄──►└┬─────╥───────────┬─┘
   ▓      ║ 2×20     ▓      ▓        ║ 2×20    ▓      ▓     ║ 2×20      ▓    ◄ 11 mm ► M3 standoffs (GND)
═══╧══════╩══════════╧══════╧════════╩═════════╧══════╧═════╩═══════════╧═════════════════════
   Digitiser carrier (4L FR4, 220×100 mm): bucks + LDOs | AFE5801 | SODIMM → i9 | AD9508/XO, USB, RJ45
   (the carrier ends 15 mm past the headers: the cards overhang it by 80 mm, far standoffs go to the baseplate; LO board Tx SMA on the far short edge)
═══════════════════════════════════════════════════════════════════════════════════════════
   ▓  M3 standoffs ~5–8 mm, bonded to the baseplate (GND)
███████████████████████████████████████████████████████████████████████████████████████████
   Aluminium baseplate (common ground reference; mount holes for antennas/mast)
```

### Carrier top view (rough, 220 × 100 mm since rev 0.4.33; cards overhang the top edge, placement of rev 0.4.25 moved up 80 mm)
```
  far end of the cards (SMAs); far M3 holes on baseplate standoffs (carrier standoff + 12.6 mm)
    ┌───────────────────┐    ┌───────────────────┐    ┌───────────────────┐
    │ ○ RF1 card  J1  ○ │    │ ○ RF2 card  J2  ○ │    │ ○ LO card  J3   ○ │  95 × 65 each,
    │ 95 × 65           │◄──►│ 95 × 65           │◄──►│ 95 × 65           │  80 mm beyond the edge
┌───┼───────────────────┼────┼───────────────────┼────┼───────────────────┼────────────────────┐
│ ○ │ ╔═ socket ═╗      │    │ ╔═ socket ═╗      │    │      ╔═ socket ═╗ │ ○                  │
│   │ ○             ○   │    │ ○             ○   │    │ ○             ○   │  ◄ near card holes │
│   └─────────┬─────────┘    └────┬──────────────┘    └──────────┬────────┘                    │
│             └─ IF ─┐ ┌── IF ────┘                      REF LVDS │ (pins 27/28)               │
│                  [AFE5801]══LVDS══►┌──────────┐┌──┐        [XO]─►[AD9508] + REF OUT U.FL     │
│   [6V5 buck]                       │ i9 module││S │          25 MHz to AFE and i9            │
│   [12 V in]  [LDOs]                │ along y  ││O │        [FT2232H]──[USB-C] ◄ right edge   │
│   [eFuse]  [3× TPS62913, SYNC'd]   │          ││D │                                          │
│                                    └──────────┘└──┘   [RJ45 J20] [RJ45 J21 DNP] ◄ bottom     │
│ ○ M3                         ○ M3                                                    ○ M3    │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

Detailed to-scale floorplan: `design/CARRIER_DESIGN_INPUT.md` §9a (`diagrams/carrier.png`).

### PCB layer stack-ups
```
LO / RF mezzanine — 4-layer FR4 (JLC impedance-controlled stack, ~1.6 mm)
 L1  RF signals (GCPW 50 Ω ≈ 0.35 mm), components, shield-can fence
     prepreg ~0.2 mm  (thin → narrow 50 Ω lines, tight via fences)
 L2  GND (solid, reference for all RF)
     core ~1.1 mm
 L3  Power islands (5 V / 3.3 V / 3.0 V / 12 V) + slow control
     prepreg ~0.2 mm
 L4  GND (solid; faces the carrier) + B2B connector, few routes

Digitiser carrier — 4-layer FR4 (~1.6 mm, standard JLC stack) [planned]
 L1  Components, AFE breakout, short IF pairs, LVDS 100 Ω diff (microstrip over L2), clocks
 L2  GND (solid; no splits)
 L3  Power pours (split per rail; nothing under the slot areas but GND) + slow routes
 L4  GND pour + slow signals (SPI, control); GND pour under the slots

Digitiser carrier — 6-layer fallback (if the SODIMM fan-out does not route on 4 layers)
 L1 components/AFE/IF/LVDS, L2 GND, L3 LVDS + clocks (stripline), L4 power, L5 GND, L6 slow signals + GND pour
```
(Exact dielectric thicknesses: take them from the chosen JLC impedance stack-up.)

### Power budget (rough)
| Board | Loads | Power |
|---|---|---|
| LO mezzanine | LMX2491, Vcp, V940ME03-LF VCO, 2× PMA3 gain, OPA210 option | ~2 W |
| RF mezzanine (each of 2) | 1–2× PMA3, 2× JSW2 switches, IF preamp (passive mixer needs no supply) | ~0.9 W |
| Carrier | AFE5801 ~0.4 W (8 ch), i9 ~2–3 W, AD9508, XO | ~3.5–4.5 W |
| **Total** | | **~9–11 W from 12 V** |

### Next: design inputs
1. **B2B connector definition**: draft in `MEZZ_INTERFACE.md` (RMI, 2×20 2.54 mm, common to all slots, outline §1a).
2. LO mezzanine. 3. RF mezzanine. 4. Carrier.

## 1. Digitiser carrier (both variants)
- **AFE5801** (8 ch, 12-bit, QFN-64; the bench uses 2: ch7/ch5 from J1/J2 IF1, ch1/ch8 test inputs): differential IF inputs with footprints for all 8 (bench populates 2); per leg a C0G coupling cap (default 3.3 nF → ~9.6 kHz HPF). Gain via SPI (COARSE/FINE_GAIN). No VCNTL, no external receivers.
- **Clock:** CCHD-950 100 MHz XO → AD9508: pin-strapped (no SPI): 25 MHz to the AFE ADC clock and the FPGA, 100 MHz LVDS to the LO board over the RMI REF pair. REF OUT U.FL pair (LO coax fallback / master reference). No REF_IN or trigger connector on the current carrier: multi-carrier slave mode is a documented future option (`design/CARRIER_DESIGN_INPUT.md` §4a).
- **FPGA:** SODIMM-200 socket for the Colorlight i9. AFE LVDS (8 data + DCLK + FCLK) on the even SODIMM pins 80–150 (banks 2/6/7), DCLK on PCLKT7_1 (option A, `design/CARRIER_DESIGN_INPUT.md` §9c), terminated by the on-chip 100 Ω DIFFRESISTOR (no external termination, owner 2026-10-18). JTAG header.
- **Control:** SPI to the AFE (3.3 V into the AFE is fine) + **SN74AXC4T774 for SDOUT (1.8 V → 3.3 V)**. Per slot (RMI v1): SPI, GPIO0–5 (board profile), I²C, PGOOD, PRSNT_N on dedicated FPGA pins.
- **RJ45 magjacks** (one GbE; second jack for PHY2 DNP), bottom edge right.
- **Layout:** three 95 × 65 mm slots (J1 RF1 | J2 RF2 | J3 LO, overhanging the top edge) + digital strip, 220 × 100 mm, 4 layers (6 as fallback), see `design/CARRIER_DESIGN_INPUT.md` §9.
- **Power tree:** 12 V in → TPS62130 (forced PWM) → LC → TPS7A94 / TPS7A47 / TPS7A20. Rails: AFE AVDD_5V, AVDD 3.3 V, AVDD_ADC 1.8 V (~190 mA), DVDD 1.8 V (~80 mA); AD9508/XO 3.3 V; i9 5 V.

## 2. LO board

### Common core
- **LMX2491** (ramp generator) + loop filter: passive, plus an **OPA210 active-filter option** (0 Ω/DNP selectable). Designed with PLLatinum Sim, ~200 kHz BW.
- **Z-Comm V940ME03-LF** VCO, main for the pilot boards since 2026-11-09 (Vtune ≈ 1.7–3.4 V for 5.75–5.85 GHz; own TPS7A47 + RC filter), with the **HMC431** footprint kept as the alternative (Vtune ≈ 3.1–4.7 V; 3.1 V supply by straps). The V940 replaced the NRND ROS-5776-119+ as the alternative on 2026-11-08 (`design/VCO_OPTIONS.md`).
- **Absorptive SPST Tx-mute switch** footprint (ramp reset), driven by a **local hardware interlock**: Tx on only if FPGA unmute AND PLL locked AND rails good (see `MEZZ_INTERFACE.md` §4c).
- **Connectors:** SMA REF in (100 MHz), Vtune test point, RMI v1 connector to the carrier (SPI, GPIO0–5 = trigger/MUXOUT/mute/lock/enables, I²C).
- **Power:** 12 V in → 5 V (LMX2491 Vcp), 3.3 V (LMX2491), 3.0 V (VCO), ~12 V (op-amp); low-noise LDOs.

### Variant A additions ("bare" LO)
- **SMA RF out** (+2 dBm) → external ZX60-V63 → ZADC-10-63 coupler → splitter → Tx / LO driver.
- **SMA RF feedback in:** from the coupler's coupled port via a 6 dB pad to the LMX2491 RFin (≈ −4 dBm).

### Variant B additions ("full" LO, rev 0.3: two LO outputs)
- **Split first, then amplify:** VCO → 3 dB pad → printed Wilkinson W0 → **PMA3-T** (Tx arm, PLL tap) and **PMA3-L** (LO arm) → Wilkinson W2 → **LO1 / LO2** (edge-launch SMAs on the far short edge, ≈ +12 dBm each; LO rev 0.3.14).
- **PLL feedback via a resistive tap** on the PMA3-T output (270–330 Ω, ≈ −17 dB) + PAT1220 pad → LMX2491 Fin (a printed 10 dB coupler isn't manufacturable on 0.2 mm FR4; a 20 dB coupled line is the alternative). No external feedback cable.
- **Tx out** (≈ +7 dBm after mute, LPF and the 6 dB trim pad, for 14 dBm EIRP with the LPDA) on the SMA at the far short edge.
- Details and the level plan: `design/LO_DESIGN_INPUT.md` (rev 0.3).

## 3. PMA3 amplifier carrier (variant A only, one design used ×2)
- PMA3-83LN+ on GCPW (RO4350B), bias network per the datasheet test circuit (RF choke + DC blocks), 5–6 V LDO, 2× edge-launch SMA, optional PAT1220 pad footprints at input/output.
- **Uses:** Rx ch2 LNA (gain ~21 dB, NF ~1.6 dB) and the LO driver (+8 → ~+17 dBm).

## 4. RF board, 1 channel (variant B only; two cards on the bench)

Details: `design/RF_DESIGN_INPUT.md` (rev 0.3). Outline 95 × 65 mm, header on the short edge.
- **Inputs:** 1× RF SMA (antenna, or via the Kuhne reference LNA), 1× LO (edge-launch SMA on the far short edge, ≈ +12 dBm from the LO board; RF rev 0.3.3).
- **Chain:** PMA3-83LN LNA1 → **JSW2-63DR+ ─[PMA3 LNA2 | bypass]─ JSW2-63DR+** (runtime sensitive/robust mode) → 0 Ω / BFCN-5750+ footprint → **MCA1-80LH+ passive mixer** (MCA1-60LH+ until 2026-11-20, same footprint) (integrated baluns, single-ended, IF DC-coupled).
- **LO:** direct from the SMA to the mixer through a 0 Ω / PAT1220 pad footprint (no splitter on the card; ≈ +11 dBm at the mixer).
- **IF:** diplexer termination (HF to 50 Ω) → C0G AC coupling (~3 kHz HPF) → **OPA1611** low-noise stage (G ≈ 10) → LPF ~5 MHz → **ground-sensed pair** (IF_P signal / IF_N reference, matched 49.9 Ω) → RMI IF1. The AFE5801 takes IF_P/IF_N directly as its differential input (ground-sensed); plain SE use = leave IF_N unused (INM AC-grounded) via a 0 Ω/cap option.
- **NF (SSB cascade):** 1.9 dB sensitive / ~3 dB robust (incl. the single OPA1611). Robust mode tolerates a −20 dBm 5 GHz WiFi blocker.
- **Power:** ~0.9 W per card, linear only (5V_LNA with load switches, 3.3 V, 10 V for the IF).
- **Future variant:** 2-channel card (same width, ~125 mm, adds an on-board LO splitter and the second chain; IF1 + IF2).
- *(rev 0.1 used an ADL5801 active mixer + baluns + 50 Ω IF bias; superseded. rev 0.2 had two channels per board and an on-board Wilkinson.)*

## Interconnect summary
| Link | Variant A | Variant B |
|---|---|---|
| 100 MHz REF | Carrier → LO board (SMA) | Carrier → LO mezzanine: LVDS on RMI REF_P/N; coax fallback 2× U.FL from the carrier's REF OUT (OUT3) to the LO board's alternative pair; a bench generator goes single-ended into one U.FL of that pair (LO rev 0.3.6) |
| Control / power | Carrier ↔ LO board header (SPI, MUXOUT, mute) | Through the RMI connectors (SPI, generic GPIO0–5 per board profile, I²C; 6.5 V + 12 V) |
| LO/Tx RF | LO board → V63 → coupler → splitter → (Tx pad → LPDA) / (LO driver → splitter → pads → 2× ZX05 mixers) | LO board Tx out (+7 dBm) → LPDA; LO1/LO2 (≈ +12 dBm each, SMA cables of unequal length since 2026-10-22, edge-launch SMAs since 2026-11-16) → RF1/RF2 |
| PLL feedback | Coupler → 6 dB pad → LO board (SMA) | On the LO board (printed coupler) |
| Rx RF | Antenna → ZX60-83LN (ch1) / PMA3 carrier (ch2) → ZX05 mixer | Antenna → RF board (or Kuhne LNA → RF board for reference tests) |
| IF | Mixer IF → carrier (SMA, AC coupled on the carrier) | RF card → B2B connector (ground-sensed pair, IF1) → AFE5801 differential input on the carrier |
| Data | Carrier RJ45 → PC | same |

## Design for test (variant B)

**Principle:** every RF stage can be isolated, and every printed passive also exists as an SMA test coupon on the same panel.

| Feature | Purpose |
|---|---|
| **RF switch test connectors** between stages (Murata MM8130 / Hirose MS-156 class, ~6 GHz; normally-through, a probe cable breaks the path) or removable 0402 DC-block + coax pigtail pad | Insert the VNA/tinySA/HackRF at any stage boundary |
| **Test coupons on the panel edge:** through-line (2 lengths, for de-embedding the SMA launch), Wilkinson splitter, 10 dB coupler, one single PMA3 amplifier | Full VNA characterisation of the printed parts. The Wilkinson coupon doubles as a test splitter |
| **0 Ω links in the loop filter** + Vtune test pad | Break the PLL and drive Vtune from a bench supply → open-loop VCO tune curve (Kv) |
| **LMX2491 CW mode** (fixed frequency) | All RF tests before ramping |
| **MUXOUT lock-detect LED / test point** | Lock status, ramp trigger |
| **Per-stage power jumpers / 0 Ω** + current test points | Bring-up stage by stage, bias check |
| **IF test and injection points** (mixer output, before/after the diff→SE stage) | Test the IF network at baseband with a generator/AWG |

### What can be measured separately
| Item | How | Instrument |
|---|---|---|
| Power rails, bias currents | Per-stage jumpers | DMM, scope |
| SMA launches, Wilkinson, coupler | Coupons | VNA |
| VCO tune curve, Kv, output power, harmonics | Open loop via the 0 Ω links | Bench supply + tinySA |
| PLL lock, CW frequency, spurs | CW mode, test port after the VCO | tinySA |
| Ramp shape | Vtune waveform | Scope |
| Gain stage / LNA gain, match, compression | Switch connectors or the PMA3 coupon | VNA; tinySA with the VCO as source |
| LO level at each mixer, Tx-out level, Tx-mute isolation | Switch connectors | tinySA |
| Mixer conversion gain + **IF response 5 kHz–2 MHz** | LO board in CW, HackRF CW at LO + Δf (sweep Δf) | Scope / AFE |
| IF diff→SE stage | Baseband injection | Scope AWG / generator |
| Card-to-card gain/phase match | One CW source through the Wilkinson coupon into both Rx inputs | AFE capture |

### Only measurable at system level
- **Noise figure of individual stages:** no NF meter or calibrated noise source. Compare the system noise floor with and without the Kuhne reference LNA in front, or relative Y-factor with a cheap uncalibrated noise source.
- **Phase noise:** tinySA dynamic range is limited. Measure it via the delay-line dechirp noise floor.
- **Chirp linearity:** delay-line test (Tx out → pad → 10 m cable → RF board), beat tone width / range sidelobes.
