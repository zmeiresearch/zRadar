# Shield cans — LO and RF mezzanines (draft, 2026-10-12)

Scope: two-piece SMD shields (frame soldered to a ground ring on L1, removable lid) over the sensitive sections of the LO and RF boards. The 11 mm stack does not constrain can height: cans sit on the mezzanine's top side (L1), the underside faces the carrier and is plain ground.

**Verified 2026-11-07** (drawings in `datasheets/_incoming/cans/`): BMI-S-203-F, BMI-S-209-F/C, SMS-202 size; the rest stays unverified. **Source and confidence:** part numbers, sizes and prices below come from a web-search agent and **could not be verified** (manufacturer and distributor pages were blocked from the research environment). Outer dimensions of the Laird BMI-S frames match my recollection of that family; the Würth (WE-SHC), Leader Tech and Harwin part numbers and all prices need checking at Mouser/Farnell/DigiKey before ordering. The vendor shielding-effectiveness figures (quoted up to ~3 GHz) are not valid at 5.8 GHz; see §4.

## 1. Size rule: cavity resonance
A compartment resonates at its lowest mode TE110: f = (c/2)·√(1/a² + 1/b²), independent of height for low cans. **It must stay well above 5.875 GHz** (target ≥ 7 GHz, including ~6 % downshift from the FR4 floor and inner walls ≈ 1 mm smaller than the outer size).

| Candidate can (outer, mm) | Family / part (unverified) | Lowest mode (inner, loaded) | Verdict |
|---|---|---|---|
| 23 × 23 | Leader Tech SMS-201 | 9.1 GHz | ✅ |
| 25 × 25 | WE-SHC 25×25 | 8.3 GHz | ✅ |
| 26.2 × 26.2 | Laird BMI-S-203 (sales sheet) | 7.9 GHz | ✅ |
| ~~27 × 27~~ | ~~Leader Tech SMS-202~~ (drawing, 2026-11-07: 16.51 × 16.51 mm, not 27 × 27) | – | – |
| 29.4 × 18.5 | Laird BMI-S-209 (sales sheet) | 9.5 GHz | ✅ |
| 30 × 20 | Harwin S01-30200500 | 8.9 GHz | ✅ |
| 37.7 × 25 | WE-SHC 37.7×25 | 7.0 GHz | ✅ marginal |
| 38.1 × 25.4 | Laird BMI-S-205 (sales sheet) | 6.9 GHz | ⚠️ add absorber |
| 30 × 30 | WE-SHC 30×30, Harwin S01-30300500 | 6.9 GHz | ⚠️ add absorber |
| 32 × 32 | Laird BMI-S-204 (catalog) | 6.4 GHz | ❌ absorber required |
| 36.8 × 33.7 | Laird BMI-S-206 (catalog) | 5.8 GHz | ❌ **in band** |
| 44 × 30.5 | Laird BMI-S-210 (catalog) | 5.8 GHz | ❌ **in band** |
| 39.6 × 39.6 | Laird BMI-S-208 (catalog) | 5.2 GHz | ❌ just below the band |
| 50 × 50 | WE-SHC 50×50 | 4.1 GHz | ❌ |

**Rule: use cans of about 27 × 27 mm or smaller, or long and narrow (30 × 20).** Larger standard cans need a divider wall or a lid lining of RF absorber.

## 2. Compartment plan (matching the layouts in the design inputs)
| Board | Compartment | Contents | Approx. footprint | Candidate can |
|---|---|---|---|---|
| LO | A | LMX2491, loop filter, HMC431 (V940ME03-LF alt. footprint, 12.7 × 12.7 × 3.3 mm module), 3 dB pad (W0 stays outside, unshielded: owner, space) | ≤ 25 × 25 | **Laird BMI-S-203-F + BMI-S-203-C** (owner, 2026-11-12: Würth 3670257 hard to source, BMI-S in stock at Mouser and DigiKey; 5.21 mm assembled, ~1.5 mm over the 3.30 mm V940) |
| LO | B1 | **LO arm:** PMA3-L, Wilkinson W2, the two LO launches (U.FL on opposite long edges, B1 centred between them) | ~29 × 18 | BMI-S-209 / Harwin 30×20 |
| LO | B2 | **Tx arm:** PMA3-T, PLL tap, Tx mute switch, LFCN-6000+, trim pad, Tx launch | ~29 × 18 | BMI-S-209 / Harwin 30×20 |
| LO | (C) | W0 alone: **not used** (owner: no space; W0 is left unshielded) | ~25 × 20 | BMI-S-203 / WE-SHC 25×25 |
| RF (1-ch card) | RF chain (SH301) | PMA3 #1, both JSW2, PMA3 #2, BFCN-5750+ option, MM8130 J31 | 29.4 × 18.5 | **Laird BMI-S-209** (owner, 2026-11-19; one can instead of front/back: LNA input and LO entry at opposite ends) |
| RF (1-ch card) | mixer (SH302) | MCA1-80LH+ (same DZ885 body as the MCA1-60LH+), diplexer HF termination (C200/R200); LO pad, J34 and the LO SMA outside | 16.5 × 16.5 | **Laird BMI-S-202** (owner, 2026-11-19; 3.60 mm, ≈ 1.2 mm over the mixer) |
| RF (1-ch card) | IF (SH201) | OPA1611 stage, HPF/LPF and output networks, IF test points | 29.4 × 18.5 | **Laird BMI-S-209** (owner, 2026-11-19) |

- **Both mezzanines are 95 × 65 mm** (`MEZZ_INTERFACE.md` §1a); the cans above take roughly half of the free area. **LO board:** the two PMA3 stages sit in different compartments (B1/B2) on purpose.
- **Why not one big can per channel:** a 50 × 20 strip would resonate at ~7.6 GHz (OK) but no standard frame has that size. Two 29 × 18 frames end to end with a shared wall reach the same result and each stays at 9.5 GHz.
- **Multi-compartment frames** are not standard parts. Use adjacent single frames with the ground-ring pads shared (frames' feet need ≥ 1 mm spacing), or custom laser-cut nickel-silver frames (Masach Tech and similar, 3–4 weeks; only if the standard sizes prove awkward).
- **Cable/SMA exits:** place SMA launches and the RMI header outside the cans; RF lines cross the can wall through a ground-guarded gap under the frame (microstrip/GCPW stays on L1; the frame foot sits on the ground pour each side of the line).

## 2a. Footprints (2026-11-12)
`radar:Laird_BMI-S-<n>-F` for n = 202, 203, 204, 205, 206, 208, 209, 210, generated by `hw/tools/gen_lib.py` (`BMI` table, `laird_bmi_fp`). Laird's land pattern for the whole family: 1.00 mm pads along the wall, outer pad edges 0.40 mm outside the frame, equal straight segments centred on each side, L-shaped corners; all pads = pin 1 (GND). F.Fab shows the frame, the cover and a component keep-out 0.5 mm inside the 0.75 mm foot flange; no courtyard (parts sit inside the frame).
- Sources: **203** BMI-S-203-SALES 08/03/23 (`datasheets/_incoming/cans/bmi-s-203-sales.pdf`: corners 3.41 mm, 5.21 mm assembled), **205** BMI-S-205-SALES 05/11/12 (`bmi-s-205-sales.pdf`: corners 3.35 / 3.00 mm, 6.13 mm assembled), **209** BMI-S-209-SALES 07/14/20 (catalog agrees); 204, 206, 208, 210 from the catalog (`laird_board_level_shields_catalog.pdf`, pp. 10–15). Generated pad edges match these to ≤ 0.01 mm.
- Catalog errors: 203 corners drawn 3.57 / 3.24 mm (sales sheet: 3.41 / 3.41); **205 drawn with 3.30 mm segments and 2.70 mm gaps, the sales sheet has 3.80 / 2.20 like the rest of the family** (first footprint from the catalog, symmetrised, was off by up to 0.6 mm; replaced 2026-11-12). Trust the sales sheets; the catalog-only footprints (204, 206, 208, 210) are self-consistent but should be checked against their sales sheets before use.
- **202** (added 2026-11-19 for the RF card's mixer and IF cans, owner): 16.50 × 16.50 × 3.60 mm, cover BMI-S-202-C 16.96 × 16.96 mm, catalog p. 8 only (no sales sheet in the repo): pad span 17.30, L corners 4.55, one 3.80 mm segment per side, 2.20 mm gaps; the drawing is self-consistent with the family rule. Usable area inside the keep-out 14 × 14 mm; about 1.2 mm over the MCA1-60LH+ (2.16 mm). The frame has a cross brace with a round pick-up disc across its top (catalog photo). Leader Tech SMS-202 (16.51 × 16.51 × 3.60, drawing in the repo) is the same size; its land pattern is not checked against this footprint.
- BMI-S-211: no footprint (not needed, owner 2026-11-12).
- Pads connect solid to zones (no thermal reliefs); four F.Cu rule areas (no footprints; tracks, vias, pads, pour allowed) cover the band from the outer pad edge to the keep-out line, so DRC flags parts under the wall, foot or cover skirt (2026-11-12).
- **Schematic:** one stock `Device:RFShield_TwoPieces` per frame, pin 1 on GND, Value = frame part number, field `Cover` = cover part number. LO card: SH201 (A, BMI-S-203, pll sheet), SH301 (B2) and SH302 (B1) (BMI-S-209, rf sheet). Frames and covers are fitted by hand: `SH*` excluded in `hw/radar_lo/jlc.toml` (owner, 2026-11-12).

## 3. Mechanics and layout rules
- **Ground ring on L1:** copper, ~1 mm wide, via-stitched to L2 every 2–3 mm (λ/20 ≈ 2.6 mm at 5.8 GHz), solder-mask opened. Keep-out of ≥ 0.5 mm between components and the frame foot (frame feet are ~0.3–0.5 mm wide; check the datasheet land patterns).
- **Height:** pick 3–5 mm. Since 2026-11-08 the LO alternative VCO is the V940ME03-LF (3.30 mm, MINI-14S-L), so a 5.08 mm frame (BMI-S-203-F) clears it; the earlier ≥ 6 mm requirement came from the ROS-5776 (5.59 mm, CK1113), now NRND and removed.
- **Lid:** snap-on covers allow rework and probing; for RF measurements, 2 mm snap-on lids work with the MM8130 test connectors outside the cans (probe cables exit through the wall gaps) or with the lid removed for tuning.
- **Absorber:** line the inside of the lid of any 30 × 30 or larger can with a thin sheet (0.5–1 mm). It must be rated for 5.8 GHz: Laird Eccosorb HR (5–90 GHz) qualifies; **Würth WE-FAS is listed as 0.5–5 GHz and is out of band**, so do not use it. Leave the lid-to-component clearance ≥ 1 mm; no absorber over switch/PA parts that dissipate.

## 4. Verification on the bench
- Real shielding effectiveness at 5.8 GHz is set by the seams and the ground-ring stitching, not by the catalogue number. **Measure**: two loop/stub probes (or antennas) on the LiteVNA, S21 with and without the can on the LO board PA/VCO compartment, expect ≥ 25–30 dB; compare with the Tx → Rx coupling test (isolation ≥ 50 dB target).
- A cavity resonance would show as a narrow notch/peak in S21 across 5–7 GHz with the lid on; fix with absorber or an extra wall.

## 5. Candidate parts (unverified, from the research agent)
| Family | Part | Outer (mm) | Height (mm) | Price (qty 1) | Source |
|---|---|---|---|---|---|
| Würth WE-SHC frame | 36103255 | 25 × 25 | 3 | ~$3.8 | DigiKey/Mouser |
| Würth WE-SHC cover | 36003250 | 25 × 25 | – | ~$3.3 | DigiKey |
| Würth WE-SHC frame | 36103305 | 30 × 30 | 3 | ~$4.2 | DigiKey |
| Laird BMI-S frame | BMI-S-203-F | 26.21 × 26.21 (drawing ✅) | 5.08 (drawing ✅) | ~$2–3 | Farnell/DigiKey |
| Laird BMI-S frame | BMI-S-209-F | 29.36 × 18.50 (drawing ✅) | 7.00, 7.20 with cover (drawing ✅; footprint: segmented 1.00 mm pads) | ~$1.5–2.5 | Farnell/DigiKey |
| Laird BMI-S cover | BMI-S-209-C | 29.96 × 19.1 | 3 | ~$1–1.5 | DigiKey |
| Leader Tech frame | SMS-202F | **16.51 × 16.51** (drawing; was listed as ~27 × 27) | ~3.6 | ~$0.8 | DigiKey |
| Harwin one-piece can | S01-30200500 | 30 × 20 | 5 | ~£5–7 | Farnell UK (one-piece can on separate SMT clips, not frame + lid) |
| Laird Eccosorb HR (5–90 GHz) | 78820179/181 (check) | 1–25 mm sheet | | ~$2–8 small pieces, ~$105 per 610 × 610 mm × 25 mm | Mouser EU/DigiKey |

Also get the frame and cover of the same family and **check the lid height versus the tallest component**.

## 6. Open items
- [x] Land patterns: BMI-S footprints in `radar.pretty` (§2a, 2026-11-12); 203, 205, 209 from sales sheets.
- [ ] Verify stock and the cover heights (BMI-S-203-C vent holes: hole size not on the drawings) before ordering.
- [x] LO alternative VCO: V940ME03-LF, 3.30 mm high (ROS-5776 removed, 2026-11-08); a 5.08 mm frame would do; Würth 3670257 replaced by BMI-S-203 (owner, 2026-11-12).
- [ ] Absorber sample for 5.8 GHz (Eccosorb HR, small piece).
- [ ] Measure shielding effectiveness and look for cavity notches on the first boards.
