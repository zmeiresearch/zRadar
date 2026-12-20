# Mini-carrier: parts list (draft for the first Comet order)

Status: **rev 2, 2026-12-08, agent: complete against the generated schematic (BOM export) and the inventory sheet.** Quantities for **two mini-carriers, at least 3 of every cheap item** (owner 2026-12-08).
- Stock and prices were read from store.comet.bg on 2026-12-07/08 in the browser:
  - "Comet" = Comet's own Sofia stock (fast);
  - "Schukat" = the partner catalogue sold through Comet (7–10 days).

  Prices are at the break shown. **Every Comet item can be ordered from 1 piece:** the list pages show only the top three price tiers, the product page shows all of them (owner, 2026-12-08); quantities below are what is needed plus spares, not price-break minimums.
- "Owned" = in the owner's lab inventory sheet (Google Sheets, read 2026-12-08), with the box and count.
- Specs are from the Comet listing unless a datasheet is quoted. **Datasheets not yet checked: UNVERIFIED.**

Design background: `MINI_CARRIER_OPTIONS.md` §0, §8a. Assembly: hand soldering (0805, no QFN/DFN, LQFP 0.5 mm fine).

## To buy (quantities for 2 boards + spares)
| Role | Part | Per board | **Buy** | Source, stock | Price | Notes |
|---|---|---|---|---|---|---|
| MCU | ST **STM32G473RCT6** (256 KB, LQFP64) | 1 | **3** | Schukat, 1173, 7–10 days | 8.76 EUR @1 (7.41 @10) | VET6 (LQFP100) only if the RCT6 is not available |
| 100 MHz REF | Red Frequency **IO14M100.0** (`IO140100.000M03.3EB`), 3.3 V, 50 ppm (owner 2026-12-08) | 1 | **5** (multiples of 5) | Schukat, 945, 7–10 days | 2.02 EUR @5 | 5.0 × 3.2 mm, 1 E/D, 2 GND, 3 OUT, 4 VDD (`redfrequency_io14.pdf`) |
| Bucks (12 → 8.1 V for 6V5; 12 → 5.2 V for DevKit + logic) | TI **TPS54231D** (Comet id 43337) | 2 | **6** | Comet, 2290 | 0.23 USD @5 | 2 A, 570 kHz, non-synchronous (owned SS24) |
| 6V5 LDO, adjustable | **MIC29302WU** (UMW, Comet id 46550) | 1 | **3** | Comet, 920 | 0.76 USD @5 | 0.6 V dropout, DAC trim 6.0–7.0 V (owned LM317 is the fallback) |
| 3V3 analog + 3V3 digital | TI **TPS73633DCQR** (Comet id 15156) | 2 (U5, U6) | **4** (+ 1 owned; was 2 + 1 owned for U6 only: **add 2 to the pending Comet order**) | Comet, 499 | 1.01 EUR @5 | same part as the owned one, low noise, 400 mA; U5 moved from MCP1802 for heat (2026-12-16) |
| Current-sense amplifiers | Microchip **MCP6C04T-100E/CHY** (gain 100) | 2 | **6** | Comet, 5843 | 1.09 USD @5 | common-mode/supply UNVERIFIED |
| 6V5 shunt | EVER OHMS `MA251220FR010FZ` 10 mΩ 1 % 2 W | 1 | **3** | Comet, 3042 | 0.41 USD @1 | 1 V/A, 0–2.9 A |
| 12V shunt | UNI OHM 0.56 Ω 1 % 1206 | 1 | **5** | Comet, 38310 | ≈ 0.03 USD | 56 V/A, 0–52 mA |
| RMI card socket | CVILUX **PN2X20** (`CB91402V100`), 2×20, 2.54 mm, body height 8.5 mm | 1 | **3** | Comet, > 50000 | 0.37 USD @10 | 8.5 mm = insulator height of the 11 mm stack; length ≈ 50.8 mm |
| DevKitC-1 sockets | CVILUX **PN1X20** + **PN1X2** (8.5 mm, 2.54 mm; stitched 20 + 2) | 2 + 2 | **6 + 6** | Comet, 19490 / 250 | 0.28 / 0.06 USD @10 | or PN1X24 cut to 22; 3 footprints per board (J30, J31 at 900 mil, J32 at 1000 mil for the AliExpress clones), 2 fitted: quantity unchanged |
| Input TVS | `SMBJ15A` (unidirectional, as the carrier) | 1 | **5** | Comet, 29698 | ≈ 0.06 USD | |
| Barrel jack | Comet `DC2.1-F` 5.5/2.1 mm | 1 | **3** | Comet, 124 | 0.39 USD @10 | |
| Terminal block | DEGSON `DG301-5.0-02P-12` | 1 | **3** | Comet, > 10000 | ≈ 0.1 USD | |
| Buck inductors | **SRI0704-220M** 22 µH, 0.11 Ω, 1.95 A (Core Master, Comet; same part as the owned 2) | 2 | **3** (4 needed, 2 owned) | Comet 45469, 28030 | 0.44 USD @1 | need ≥ 1.5 A sat (SLUS851D eq. 8) |
| 6V5 polyfuse | Bourns **MF-MSMF110/16-2** (1812, 1.1 A hold, 16 V, 0.04–0.21 Ω) | 1 | **5** | Comet 18870, 30240 | 0.135 USD @1 | the 6 V-rated 1.1 A parts are below the 7.1 V trim maximum |
| 12V polyfuse | Bourns **MF-MSMF020-2** (1812, 0.2 A hold, 30 V, 0.4–6 Ω) | 1 | **5** | Comet 18838, > 50000 | 0.135 USD @1 | |
| Buck/eFuse input caps | 10 µF/50 V X7R 1210 (SAMWHA CS3225X7R106K500NRL) | 6 | **15** (12 needed) | Comet 37079, 120310 | 0.186 USD @10 | |
| Buck/LDO output caps | 22 µF/25 V X7R 1210 (SAMWHA CS3225X7R226K250NRL) | 5 | **15** (10 needed) | Comet 38079, 35850 | 0.172 USD @10 | |
| Compensation CZ, eFuse SS | 2.2 nF 50 V C0G 0805 | 3 | **100** | Comet 4091, 243350 | 0.012 USD @100 | |
| Compensation CP | 56 pF 50 V C0G 0805 (generic) | 2 | **100** | Comet 4526, 103190 | 0.014 USD @100 | |
| HSE load caps | 27 pF 50 V C0G 0805 (generic) | 2 | **100** | Comet 29729, 461130 | 0.010 USD @100 | owned 27 pF is 0603 |
| Front-end AC coupling | 33 nF 50 V X7R 0805 (generic) | 6 | **100** | Comet 4032, 8930 | 0.019 USD @100 | owned 33 nF is 0603 |
| Buck slow start | 15 nF 50 V X7R 0805 (generic) | 2 | **100** | Comet 5062, 50350 | 0.010 USD @100 | |
| Card-signal series resistors | UNI OHM **4D03WGJ0221T5E** RA1206 4 × 220 Ω 0603 concave array (RN1–RN8, owner 2026-12-13) | 8 | **20** | Comet 5665 (stock not read) | 0.023 USD @10 | replace the 29 discrete 220 R; R229 removed (2026-12-13) |
| eFuse ladder, ILIM | 0805 1 % (UNI OHM): **430k**, **150k**, **33k** | 1 / 1 / 2 | **100 each** (owner: 0805 parts in 100s) | Comet 3578 / 29764 / 3555, > 50000 | 0.006 USD @100 | E24 near the carrier's E96 set (Comet has few E96 0805 values) |
| REF link | 0 Ω: **owned 0603** (B3, 90); Comet lists no 0805 0 Ω | 1 | – | owned | – | footprint changed to 0603 |

**From the incoming Mouser order (receipt 93999640, no purchase):** **TPS25921AD ×10** (the carrier needs one). Per mini-carrier,
1 is used, on the 12 V input as on the carrier. **Both card rails (6V5 and 12V) use the same switch: IRLML6402 P-MOSFET + polyfuse +
STM32 comparator trip** (owner 2026-12-08: same setup on both rails).

## Owned (no purchase; from the inventory sheet)
| Role | Part (box, count) |
|---|---|
| Card 6V5 and 12V switches | IRLML6402 P-MOSFET (B2, 9; 4 needed for 2 boards) |
| Switch drivers, BOOT0/NRST | BSS138 (B2, 20+), IRLML2402 (B2, 31), BC817-40 (D49, 50+) |
| HSE crystal | 8 MHz HC-49 SMD (B5, 5) |
| 3V3 card side | **MCP1802T-3302I/OT** (B1, 13): SOT-23-5, 300 mA (rating UNVERIFIED); U9 (3V3_CARD) only since 2026-12-16 (U5 is a TPS73633DCQR: 0.17–0.19 W was +43…48 °C in SOT-23-5) |
| 3V3 analog and digital | **TPS73633DCQR** (B1, 1) + 4 bought: SOT-223-6, 400 mA low-noise LDO; U6 (replaces the LP5907 of the first draft) and U5 (replaces the MCP1802, 2026-12-16) |
| Buck Schottkys | SK24/SS24 (B4, 11) |
| Ferrite beads | BLM21PG600SN1D / BLM21PG300SN1D 0805 (D14, 50+ / 30); FB2 (XO supply, rev 0.3) is a BLM21PG300SN1D; FB3 (card 6V5, 2026-12-15) a BLM21PG600SN1D |
| Electrolytics | 100 µF/63 V low-ESR (D8, 19) for the input; 47 µF/63 V (D8, 22) for the card 12V filter |
| LEDs | 0805 red/orange/green OSx50805C1E (D51, 20+ each) |
| Resistors | 0805 1 %: 47k, 10k, 240k, 22k, 2.4k, 36k (10 pcs), 12k, 2.2k, 43k (10 pcs), 100k, 1k, 4.7k, 100R, 220R (60 needed, 100+ owned) (D1–D3, B3). The divider values were chosen from these (design input §2) |
| Capacitors | 0805: 100 nF, 10 nF, 1 µF/50 V; 1206: 10 µF/16 V X7R (21), 4.7 µF/25 V (40); 0603: 1 nF (100+, front-end anti-alias) (B6, D5, D6) |
| Card 12V filter inductor | 10 µH SPI0705 (D14, 9) |
| Schottky | SS14 (B4, 50+) for the DevKit 5V feed |
| Controller | ESP32-S3-DevKitC-1: **7 owned** (owner 2026-12-08; the sheet lists 1) |

## Dropped from the first draft
- **SMA scope outputs.** They were an agent proposal from the options study, so the low-rate ADC could be bypassed with a scope. The
  carrier has none (only U.FL test inputs). Test points or a 2-pin header (signal + GND) per channel do the same job.
- LD1117S33 and LP5907: owned parts cover them.
- The two-range 6V5 current measurement: one range plus oversampling.

**Basket (2026-12-08):** all Comet and Schukat lines above are in the owner's Comet basket (added by the agent next to the owner's existing lines, which were not touched). Already there from the owner: 22 µF/25 V SAMWHA ×10 (= the 10 needed, not added again), PN2X20 ×10, DC2.1-F ×3. 2.2 nF C0G is the generic Comet 4091 (the Samsung 6310 is out of stock). Mini-carrier share of the basket ≈ 30 EUR Comet + 36.4 EUR Schukat.

## Rough total (to buy, quantities above)
- **Comet own stock ≈ 30 EUR:** ICs ≈ 13 (bucks 2, MIC29302 2.5, TPS73633 2, MCP6C04 6.5), shunts 1.5, sockets/connectors/TVS 6.5,
  1210 capacitors 4.6, inductors 1.2, polyfuses 1.2, small passives ≈ 2. **≈ 10 EUR short of the 40 EUR limit if the Schukat items
  do not count towards it.**
- **Schukat ≈ 36 EUR:** STM32G473RCT6 3 × 8.76 + IO14M100.0 5 × 2.02.
- Not on the list: M3 × 11 mm standoffs (4 per board, MEZZ §1), the SWD 1×5 header (assumed owned with the pin headers), PCBs.

**Ordered (owner, 2026-12-10), expected 2026-12-16/17.**

Rev 0.3 of the design input (2026-12-10) adds only owned parts: FB2 BLM21PG300SN1D, C253 10 µF 1206, R254 10k; R229 (220 R) becomes DNP.

## Open
None for the parts. IO14 datasheet found (Schukat), 2026-12-10.
