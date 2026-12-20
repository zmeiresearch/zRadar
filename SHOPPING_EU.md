# Bench Shopping List B — own RF board, EU/China sourcing

Variant B (chosen): own 1-ch RF boards ×2 (PMA3-83LN, runtime LNA2 bypass, MCA1-80LH+ passive mixer, OPA1611 IF preamp, ground-sensed IF output) + own LO board + Kuhne reference LNA. Alternative: `SHOPPING_MC.md`.

Prices in **EUR, ex VAT** (add your country's VAT, roughly 20%). Collected 2026-10-03/04, stock re-checked 2026-10-12.
**C** = confirmed on a vendor page, **E** = estimate, so get a quote or check it. USD converted at 0.89.
Link preference: Mouser > Farnell > DigiKey > EU shops > Alibaba > AliExpress > US stock; cheaper or only-in-stock sources are listed too. Mouser links are canonical ProductDetail URLs (Mouser blocks scripted access).
Not listed (assumed available): bench DC power supply, hand tools, soldering/reflow equipment.

## RF

| Item | Part | Qty | Unit € | Subtotal € | St | Order from | Buy | Notes |
|---|---|---|---|---|---|---|---|---|
| Passive mixer (LTCC, integrated baluns, level 10) — 2 + spare | Mini-Circuits MCA1-80LH+ | 3 | 10 | 30 | C | JLC assembly (LCSC C41800776) / Mini-Circuits | [Mini-Circuits](https://www.minicircuits.com/WebStore/dashboard.html?model=MCA1-80LH%2B) · [LCSC / JLC](https://www.lcsc.com/product-detail/C41800776.html) | 6.37 dB CL, LO–RF 38.8 dB, LO–IF 34.5 dB @5.8 GHz; drop-in for the MCA1-60LH+ (not orderable, 2026-11-20): same DZ885 case, PL-045 layout and pins. JLC-assembled on both cards; one spare. Price is the MCA1-60LH+ figure (UNVERIFIED for the 80LH). MAC-80LH+ is its datasheet-recommended replacement |
| LNA2 bypass switch (SPDT, 2 per channel + spare) | Mini-Circuits JSW2-63DR+ | 5 | 5 | 23 | C | Mini-Circuits / Mouser EU | [Mini-Circuits](https://www.minicircuits.com/WebStore/dashboard.html?model=JSW2-63DR%2B) · [Mouser EU](https://eu.mouser.com/ProductDetail/Mini-Circuits/JSW2-63DR%2B) | 0.57 dB IL / 21 dB isol. typ @5–6 GHz, single supply, 1 control line. Budget alt: Skyworks SKY13370-374LF (~€0.6, LCSC) |
| Tx mute switch (absorptive SPDT, LO board) + spare | Mini-Circuits HSWA2-63DR+ | 2 | 4 | 9 | C | Mini-Circuits / Mouser EU | [Mini-Circuits](https://www.minicircuits.com/WebStore/dashboard.html?model=HSWA2-63DR%2B) · [Mouser EU](https://eu.mouser.com/ProductDetail/Mini-Circuits/HSWA2-63DR%2B) | 44 min / 48 typ dB isolation @5–6 GHz, single supply, internal driver |
| IF low-noise stage 1 (2 + spare) | TI OPA1611AIDR | 3 | 2 | 5 | C | TI direct (DDP) | [TI](https://www.ti.com/product/OPA1611/part-details/OPA1611AIDR) | 1.1 nV/√Hz, G≈10 (single per channel) |
| Temperature sensor, I²C (2 RF + 1 LO + spare) | TI TMP117AIDRVR | 4 | 2–4 | 10–16 | C | TI direct (DDP) |  | PRICE IS AN ESTIMATE. Fitted since RF rev 0.3.4 (gain/phase drift compensation) and LO rev 0.3.15 (U5, PMA3 temperature); WSON-6, thermal pad unsoldered |
| Inter-stage / guard band-pass (LTCC 1206, footprint option) | Mini-Circuits BFCN-5750+ | 3 | 5 | 15 | C | Mini-Circuits / Mouser EU |  | 5650–5850 MHz, 1.85 dB IL; −44 dB @2 GHz, only −5.3 dB @5.2 GHz |
| PMA3 #2 bias load switch (one per RF card, at 5.0 V; max VIN 5.5 V) + spare | TI TPS22918DBVR | 3 | 0 | 0 | C | TI direct (DDP) |  |  |
| Tx harmonic low-pass (LTCC) | Mini-Circuits LFCN-6000+ | 3 | 3–8 | 9–24 | E | Mouser / DigiKey EU (DDP) |  | 0.75 dB @6 GHz, 30.8 dB @12 GHz (datasheet); 2nd harmonic → ETSI spurious margin |
| RF switch test connectors (normally-through) | Murata MM8130-2600RB8 (Mouser 81-MM8130-2600RB8) | 11 | 0–2 | 6–16 | E | Mouser / DigiKey EU |  | DFT at stage boundaries (LO + RF boards); needs the matching probe cable |
| U.FL connectors + U.FL–U.FL cables | Hirose U.FL / generic | 1 | 15–30 | 15–30 | E | Mouser / LCSC |  | REF 100 MHz fallback (carrier REF OUT → LO board REF_ALT pair) |
| SMA M-M cables for the LO links (edge to edge, ~10 and ~20 cm) | generic RG316 / RG405 | 2 | 8–20 | 16–40 | E | TME / Farnell / AliExpress |  | Equal-length not required (calibrated). PRICE IS AN ESTIMATE |
| ID EEPROM, logic gates, shield frames/lids | 24C02-class, 74LVC1G, Würth/Laird shield | 1 | 15–40 | 15–40 | E | Mouser / LCSC |  | Per mezzanine |
| PLL chip (ramp/chirp generator) | TI LMX2491RTWR | 2 | 4 | 7 | C | TI direct (DDP) — same order as the AFE | [TI](https://www.ti.com/product/LMX2491/part-details/LMX2491RTWR) · [Mouser](https://eu.mouser.com/ProductDetail/Texas-Instruments/LMX2491RTWR) · [Farnell €5.63](https://be.farnell.com/en-BE/texas-instruments/lmx2491rtwr/rf-pll-fractional-n-6-4ghz-wqfn/dp/3008457) | 6.4 GHz ramp PLL for an external VCO: −227 dBc/Hz FOM, PFD ≤ 200 MHz, multi-segment ramps, Vcp ≤ 5.25 V. Replaces the ADF4159 (−224 FOM, CP only ~0.5–2.9 V). LO board derived from Forstén's fmcw2 (github.com/Ttl/fmcw2) |
| VCO, alternative (footprint kept; was primary until rev 0.3.9) | ADI HMC431LP4E | 2 | 26–27 | 51–53 | C | DigiKey (0, due 27-Oct; €25.67 on digikey.si) / Mouser | [Mouser](https://eu.mouser.com/ProductDetail/Analog-Devices/HMC431LP4E) · [DigiKey](https://www.digikey.com/en/products/detail/analog-devices-inc/HMC431LP4E/5359937) | 5.5–6.1 GHz, +2 dBm, Vtune 0–10 V (datasheet). The 100 MHz chirp needs ~3.1–4.7 V over temperature: passive LF on the LMX2491 is marginal when hot, so keep the active-LF footprint. Proven in fmcw2 |
| VCO, primary for the pilot boards (rev 0.3.9) | Z-Comm V940ME03-LF | 2 | 68 | 137 | C | Z-Comm web store (bought; DigiKey marketplace 5 pcs, ~60 days, 2026-11-08) | [DigiKey](https://www.digikey.com/en/products/result?keywords=V940ME03-LF) · [Z-Comm](https://www.zcomm.com/products/vco) | Ordered: 2 pcs from the Z-Comm web store (owner, 2026-11-09), €137 paid for both incl. shipping to the US freight forwarder; US→EU shipping and import duty still to come; ECCN EAR99, Z-Comm requires a BIS-711 end-use statement. Replaces the ROS-5776-119+ (NRND, PCN 2026-06-08). 5725–5875 MHz at Vtune 0.5–4.5 V (passive LF), +2 dBm, −110 dBc/Hz @100 kHz, 5 V from its own TPS7A47 + 4.7 ohm RC. Hard to source: alternatives in design/VCO_OPTIONS.md |
| LO board: PCB + regulators + passives | own design (fmcw2-derived) | 1 | 50–100 | 50–100 | E | JLCPCB / PCBWay + Mouser | [JLCPCB](https://jlcpcb.com/pcb-assembly) · [fmcw2 ref.](https://github.com/Ttl/fmcw2) | LMX2491 + V940ME03-LF (+ HMC431 footprint) + loop filter + two PMA3 stages (Tx arm, LO arm) + resistive PLL-feedback tap + Tx-mute + two LO outputs (edge SMA). 95 × 65 mm. SPI from the FPGA, 100 MHz REF via RMI |
| 100 MHz low-phase-noise XO | Crystek CCHD-950-25-100.000 | 1 | 22–28 | 22–28 | E | Mouser (138 pcs earlier; DigiKey non-stock, MOQ 25) | [Mouser](https://eu.mouser.com/ProductDetail/Crystek-Corporation/CCHD-950-25-100.000) · [DigiKey](https://www.digikey.com/en/products/detail/crystek-corporation/CCHD-950-25-100-000/1936838) | 3.3 V. Common reference for the PLL and the AFE clock (coherence) |
| 1-ch RF board: PCB (4-layer, 95 × 65 mm; 2 boards + spares) | own design (1-ch RF board) | 1 | 40–90 | 40–90 | E | JLCPCB / PCBWay | [JLCPCB](https://jlcpcb.com/pcb-assembly) · [fmcw2 ref.](https://github.com/Ttl/fmcw2) | PMA3 → JSW2─[PMA3|bypass]─JSW2 → MCA1-80LH+ → OPA1611 → IF_P/IF_N; LO in on an edge SMA (no splitter on this board); one design, two cards (RF1, RF2). Outline 95 × 65 mm, same as the LO board |
| LNA / gain chip (2 per Rx channel ×2 + 2 LO-board gain stages (Tx arm, LO arm) + 1 spare) | Mini-Circuits PMA3-83LN+ | 7 | 5–14 | 34–98 | C | LCSC ($5.38, 1.3k pcs) / Mouser·DigiKey EU (DDP) | [LCSC](https://www.lcsc.com/product-detail/RF-Amplifiers_Mini-Circuits-PMA3-83LN_C879858.html) · [Mouser $23.61](https://eu.mouser.com/ProductDetail/Mini-Circuits/PMA3-83LN%2B) · [Mini-Circuits $15.71](https://www.minicircuits.com/WebStore/dashboard.html?model=PMA3-83LN%2B) | At 5.8 GHz: NF ~1.6 dB, G ~21 dB, P1dB +19 dBm |
| Thin-film chip attenuators (3/6/10 dB assortment) | Susumu PAT1220-C-xDB | 12 | 0 | 3 | C | LCSC / Mouser | [LCSC 10 dB](https://www.lcsc.com/product-detail/rf-attenuators_susumu-pat1220-c-10db-t5_c2649465.html) · [LCSC 3 dB](https://www.lcsc.com/product-detail/RF-attenuator_SUSUMU-PAT1220-C-3DB-T5_C2654158.html) · [Mouser](https://www.mouser.com/ProductDetail/Susumu/PAT1220-C-10DB-T5) | DC–10 GHz. LO pads, PLL-feedback pad, level trims |
| SMA end-launch connectors ≥6 GHz | Cinch/Johnson 142-0701-801 (0.062" board) | 16 | 6–9 | 96–144 | E | DigiKey / Mouser / Farnell / TME |  | TX OUT, antenna inputs, coupons and LNA carriers (owner, 2026-11-05); since 2026-11-16 also LO1/LO2 and each RF card's LO IN (+4; replaces the vertical 142-0701-201 jacks, whose top-fed pin simulated at S11 −1.7 dB). 0–18 GHz; vendor launch dimensions are for 2-layer FR4: on the 4-layer stack cut back L2/L3 under the pin pad and verify (openEMS, coupon, VNA) |
| Reference LNA (known-good, connectorised) | Kuhne MKU LNA 571 B | 1 | 177 | 177 | E | shop.kuhne-electronic.com (Germany) | [Kuhne shop](https://shop.kuhne-electronic.de/) · [572 BF](https://shop.kuhne-electronic.com/kuhne/en/shop/empfangsverstaerker/MKU+LNA+572+BF/) | Documented 5760 MHz LNA, baseline for the own RF board. Alt: MKU LNA 572 BF (€368, built-in band-pass) |
| SMA attenuators (3 dB ×1, 10 dB ×2, 20 dB ×2) | Huber+Suhner 68xx.19.A / Radiall R4118… | 5 | 25–55 | 125–275 | E | Farnell / RS / TME | [H+S 3 dB (Farnell)](https://uk.farnell.com/huber-suhner/6803-19-a/) · [H+S 20 dB (Farnell)](https://uk.farnell.com/huber-suhner/6820-19-a/) · [Radiall 10 dB (RS)](https://uk.rs-online.com/web/p/rf-attenuators/2859551) | EU brands, DC–18 GHz. Delay-line loop + Tx EIRP trim (on-board pads are chips now). Confirm part numbers/prices |
| 50 Ω SMA terminations | Telegärtner / Radiall SMA load | 3 | 6–15 | 18–45 | E | Farnell / TME |  |  |
| SMA M-M semi-flex cables 30 cm | generic RG405 semi-flex / Huber+Suhner | 6 | 6–25 | 36–150 | E | TME / Farnell / AliExpress |  | Measure loss with the VNA |
| **RF subtotal** | | | | **949–1559** | | | | |

## Digitiser

| Item | Part | Qty | Unit € | Subtotal € | St | Order from | Buy | Notes |
|---|---|---|---|---|---|---|---|---|
| 8-ch VGA + 12-bit ADC (+1 spare) | TI AFE5801IRGCT | 2 | 54 | 108 | C | TI direct (DDP); DigiKey/Mouser as alternates | [TI](https://www.ti.com/product/AFE5801/part-details/AFE5801IRGCT) · [TI product page](https://www.ti.com/product/AFE5801) | QFN-64; 12-bit, 2 Vpp differential inputs, digital gain. Review: design/AFE_SELECTION.md. Check TI stock/lifecycle at order time |
| FPGA module (bench + spare) | Colorlight i9 v7.2 (LFE5U-45F-6BG381C) | 2 | 37–45 | 74–90 | C | Alibaba / AliExpress | [Alibaba](https://www.alibaba.com/product-detail/_1600590396126.html) · [AliExpress](https://www.aliexpress.com/item/1005007788475037.html) | One i9 per face (phase 1 uses two), so the second unit is both spare and phase-1 stock. Confirm v7.x and 45F in the listing |
| SODIMM-200 socket | TE 1473149-4 | 2 | 7 | 15 | C | Mouser (10k pcs) | [Mouser](https://eu.mouser.com/ProductDetail/TE-Connectivity/1473149-4) | 1 + spare |
| RJ45 magjack 1000BASE-T | Amphenol RJMG201K21120FR | 2 | 3 | 6 | C | Mouser | [Mouser](https://eu.mouser.com/ProductDetail/Amphenol-Commercial-Products/RJMG201K21120FR) | One per carrier (1 + spare) |
| Clock divider/buffer 100 → 25 MHz | ADI AD9508BCPZ | 1 | 13–14 | 13–14 | C | Mouser | [Mouser](https://eu.mouser.com/ProductDetail/Analog-Devices/AD9508BCPZ) | Has dividers. (The LMK1C1104 the agent also suggested is only a fanout buffer and **can't divide**) |
| Film caps 2.2 µF 63 V (AC coupling) | WIMA MKS2C042201K00 | 10 | 1–2 | 8–16 | E | Mouser | [Mouser](https://eu.mouser.com/ProductDetail/WIMA/MKS2C042201K00JSSD) | Radial THT, 5 mm pitch |
| Loop-filter op-amp (LO board, active-filter option) | TI OPA210 (single, 2.2 nV/√Hz) | 3 | 2–4 | 8–12 | E | TI direct (DDP) |  | Replaces the TLV271: its 39 nV/√Hz on the tune port would give −100 dBc/Hz at 300 kHz. 10 V rail |
| Ultra-low-noise LDO 1 A (AFE 3.3/1.8 V, clock 3.3 V, PLL 3.3 V; RF card 3.3 V with PG since RF rev 0.3.4) | TI TPS7A9401DSCR | 7 | 3 | 23 | C | TI direct (DDP) | [TI](https://www.ti.com/product/TPS7A94/part-details/TPS7A9401DSCR) | 0.46 µVrms; replaces the LT3045 option |
| Low-noise LDO 36 V (6V5-rail users: LO 6.0 V + 5.0 V + VCO 5.1 V, RF 5.0 V ×2, 10 V from 12 V: LO, RF ×2) | TI TPS7A4700RGWR | 9 | 2 | 22 | C | TI direct (DDP) | [TI](https://www.ti.com/product/TPS7A47/part-details/TPS7A4700RGWR) | TPS7A94 (5.7 V) and TPS7A20 (6.0 V) cannot take the 6.5 V rail; 8 needed + 1 spare (the carrier 3V3_AON moved to an LM78L33, rev 0.4.8) |
| Carrier 3V3_AON and 3V3_D LDOs (SOT-223): U83 from 12V_PROT, U92 from +5V0 | Microchip MCP1703T-3302E/DB | 4 | 1 | 4 | E | JLC assembly (LCSC C148040) | [Microchip](https://www.microchip.com/en-us/product/MCP1703) | 250 mA, 2.7-16 V in; the MCP1703A had no stock (2026-11-20) |
| Small LDOs (digital 1.8/3.3 V) | TI TPS7A20xx (fixed-voltage variants) | 4 | 0 | 0 | C | TI direct (DDP) | [TI](https://www.ti.com/product/TPS7A20) | Pick fixed-voltage variants |
| Low-noise sync buck 17 V in, 3 A (5V0_D, 3V8, 2V4 rails) | TI TPS62913RPUR | 5 | 1 | 5 | C | TI direct (DDP) | [TI](https://www.ti.com/product/TPS62913/part-details/TPS62913RPUR) | S-CONF 4.87 kΩ → 2.2 MHz, no spread, sync 1.9–2.42 MHz (2.000 MHz from the FPGA); 5V0_D, 3V8, 2V4 rails + spare |
| Level shifter AFE SDOUT (1.8 V) → FPGA 3.3 V | TI SN74AXC4T774PWR | 2 | 0 | 1 | C | TI direct (DDP) | [TI](https://www.ti.com/product/SN74AXC4T774/part-details/SN74AXC4T774PWR) | AFE inputs accept 3.3 V (VIH 2.0–3.3 V); only SDOUT (VOH = DVDD = 1.8 V) needs shifting |
| Passives, connectors, misc | various | 1 | 25–50 | 25–50 | E | Mouser / LCSC |  |  |
| Carrier PCB fab + assembly (6L, ~100×80 mm, 5 bare / 2 assembled) | own design | 1 | 200–500 | 200–500 | E | JLCPCB / PCBWay / Eurocircuits | [JLCPCB](https://jlcpcb.com/pcb-assembly) · [PCBWay](https://www.pcbway.com/pcb-assembly.html) · [Eurocircuits](https://www.eurocircuits.com/pcba-services/) | One carrier per face: 1 AFE5801 (LVDS on i9 bank 2) + 1 i9 + 1 RJ45. Same design reused in phase 1 (2 carriers sharing the 100 MHz reference and chirp trigger). Very rough; get a real quote from Gerbers |
| Sync buck for the 6.5 V slot rail (SYNC pin + FPWM pin) | TI LM53603AMPWPT | 2 | 2 | 5 | C | TI direct (DDP) | [TI](https://www.ti.com/product/LM53603/part-details/LM53603AMPWPT) | 3.5–36 V in, 3.3–10 V adj. out, 3 A, SYNC 1.9–2.3 MHz, FPWM, 2.1 MHz |
| 12 V input eFuse, hand-solderable SOIC-8 (OVP 15.3 V, ILIM 1.5 A; or fit the 0 ohm bypass instead) | TI TPS25921ADR | 2 | 2 | 3 | E | TI direct / DigiKey | [TI](https://www.ti.com/product/TPS25921A) | price is an estimate (not checked on a vendor page); TPS25921AD = tube version |
| USB-JTAG + UART for the i9 | FTDI FT2232HL + 12 MHz crystal + EEPROM | 1 | 6–10 | 6–10 | E | Mouser / LCSC |  | openFPGALoader-supported |
| Connectors: RMI 2×20 sockets, U.FL ×8, barrel jack, LEDs | various | 1 | 15–30 | 15–30 | E | Mouser / LCSC |  |  |
| Buck SYNC buffers (open-drain for TPS62913 EN/SYNC, push-pull for LM53603) | TI SN74LVC1G07 + SN74LVC1G17 | 4 | 0 | 0 | E | TI direct (DDP) |  | Open-drain + pull-up to 5V0_A keeps the bucks running when the FPGA is not configured |
| **Digitiser subtotal** | | | | **540–915** | | | | |

## Antennas

| Item | Part | Qty | Unit € | Subtotal € | St | Order from | Buy | Notes |
|---|---|---|---|---|---|---|---|---|
| Directional panel, linear (Rx1 + Rx2, matched pair) | L-com HG5811P (11 dBi, SMA-F) | 2 | 111–122 | 223–244 | C | L-com direct (181 in stock, $136.99) / ITM Components UK (£114.96) | [L-com (181 pcs)](https://www.l-com.com/wireless-antenna-58-ghz-11-dbi-flat-patch-antenna-sma-female-connector) · [ITM Components UK](https://itm-components.co.uk/products/58-ghz-11-dbi-flat-patch-antenna-sma-female-connector) | Linear (V/H) polarisation; CP FPV patches are unsuitable (odd-bounce targets reverse handedness). Re-check stock at order time. Beamwidth not published on the pages seen: measure it |
| Log-periodic PCB antenna, linear (Tx floodlight + spare/beacon) | HTOOL HT5 LPDA 1.3–10 GHz, 6–9 dBi | 2 | 11–23 | 23–45 | C | AliExpress | [AliExpress HT5](https://www.aliexpress.com/item/1005012084601596.html) · [AliExpress A10G-HT5](https://www.aliexpress.com/item/1005010239390505.html) · [HT6 0.6–10 GHz (alt.)](https://www.aliexpress.com/item/1005012882888583.html) | LPDAs are inherently linear. Tx: wide beam (~60–70°), ~7 dBm conducted for 14 dBm EIRP. Spare: VNA work, HackRF beacon, polarisation checks |
| SMA adapter kit ≥6 GHz (M-M, F-F, right angle) | Amphenol RF / generic kit | 1 | 12–33 | 12–33 | E | Mouser / Amazon.de | [Mouser SMA adapters](https://www.mouser.com/c/connectors/rf-interconnects/rf-adapters/?rf+series=SMA) | Pick from Mouser's SMA adapter category or a generic Amazon.de kit |
| **Antennas subtotal** | | | | **258–322** | | | | |

## Test

| Item | Part | Qty | Unit € | Subtotal € | St | Order from | Buy | Notes |
|---|---|---|---|---|---|---|---|---|
| VNA 6.3 GHz | LiteVNA 64 | 1 | 156 | 156 | C | passion-radio.com (sale) | [Passion Radio](https://www.passion-radio.com/analyzer-spectrum/lite-vna64-2730.html) | Alt: SDRStore.eu ~€237 incl. VAT |
| Spectrum analyser 7.3 GHz | tinySA Ultra+ ZS-407 | 1 | 211 | 211 | C | sdrstore.eu (discounted) | [SDRStore.eu](https://www.sdrstore.eu/test-and-measurement/spectrum-analyzer/2025-tinysa-ultra-plus-zs407-7-3ghz-handheld-spectrum-analyzer-3-95-touch-screen-built-in-battery/) | For calibrated EIRP checks; HackRFs cover the rest |
| 10 m low-loss coax SMA M-M (delay line) | Getic HF240 (LMR-240 equiv.) 10 m SMA M-M | 1 | 45 | 45 | C | getic.com | [getic.com](https://www.getic.com/product/sma-male-to-sma-male-10m-twin-coaxial-cable-hf240-lmr240-equivalent-) · [Aaronia (premium)](https://aaronia.com/en/low-loss-sma-cable-10m) | ~7 dB loss at 5.8 GHz, fine for a delay line. Premium alternative: Aaronia 10 m (€239) |
| Murata probe with measurement cable for the MM8130 test connectors (2) | Murata MXHS83QH3000 (probe for MM8130-2600/MM8430-2610, 300 mm 0.8D cable to SMA-J; owner 2026-11-12, over the MXHS83QE3000: same price, sturdier) | 2 | 60–150 | 120–300 | E | Mouser / Murata (check) |  | PRICE IS AN ESTIMATE. Part number and dimensions from the Murata probe drawing (owner); tip dia. 3.2 mm, 3.4 mm up to 12 mm: fits the 3.4 x 3.4 mm MM8130 courtyard |
| **Test subtotal** | | | | **532–712** | | | | |

## Mech

| Item | Part | Qty | Unit € | Subtotal € | St | Order from | Buy | Notes |
|---|---|---|---|---|---|---|---|---|
| Aluminium sheet 1–2 mm (reflectors 5/10/20 cm) | STAHLOG aluminium sheet (cut to size) | 1 | 8–25 | 8–25 | E | Amazon.de / local metal shop | [Amazon.de](https://www.amazon.de/ALUMINIUMBLECH-PLATTE-ALU-ALUMINIUM-STAHLOG/dp/B00B0LVI0Y) | DIY trihedrals |
| Light stands 2.8 m, 1/4" (2-pack) | Amazon.de B09G34RVS8 (or K&F Concept KF34.043) | 1 | 39–67 | 39–67 | E | Amazon.de / kentfaith | [Amazon.de](https://www.amazon.de/Lichtstativ-Federged%C3%A4mpftes-Einstellbarer-Lichtst%C3%A4nder-Fotografie/dp/B09G34RVS8) | Price not captured; K&F single stands €47–70 |
| **Mech subtotal** | | | | **48–92** | | | | |

## Total: **€2327–3600 ex VAT** (≈ €2792–4320 incl. 20% VAT)

## Open issues before ordering
- [x] EV-ADF4159EB1Z rejected (onboard VCO 11.4–12.8 GHz); integrated PLL+VCO parts (LMX2594, LMX2572, LMX2694-SEP, LMX8410L) rejected, checked against the datasheets 2026-11-11 (no continuous 100 MHz chirp without VCO recalibration, or no ramp generator; design/VCO_OPTIONS.md §4). LO = own LMX2491 board (fmcw2-derived).
- [x] HMC431: Vtune 0–10 V; 5.75–5.85 GHz at ≈ 3.1–4.7 V over −20…+60 °C. Chirp 100 MHz.
- [ ] HMC431 stock: ~12 weeks lead time, LCSC 1 + more in 1–2 days (owner, 2026-11-08). Avoid brokers. The pilot boards use the Z-Comm V940ME03-LF instead (2 ordered by the owner, 2026-11-09; ROS-5776-119+ is NRND).
- [x] AFE5801 chosen (design/AFE_SELECTION.md): ~$59–61 at TI, 12-bit, QFN. Check TI stock/lifecycle before ordering. Fallback: AFE5809.
- [x] CCHD-950-25-100.000: 3.3 V; Mouser stock (DigiKey non-stock). For an outdoor unit consider the X option CCHD-950X-25-100.000 (−40…+85 °C): stock not checked.
- [x] Antennas: 2× L-com HG5811P (181 in stock at L-com; ITM Components UK) + 2× HT5 LPDA. Measure gain/beamwidth on arrival.
- [x] DDP: Mouser EU and DigiKey EU (UPS/FedEx) ship duties-paid; Farnell/TME/RS are EU-based; LCSC and minicircuits.com are not DDP.
- [x] Removed with the AFE change: REF5025 and OPA2210 (VCNTL chain, difference receivers). TPS7A47 kept for the mezzanines' 10 V rails.
- [x] No US-only parts. Splitters/coupler printed on PCB (Wilkinson, microstrip coupler) and characterised with the VNA.
- [ ] Confirm Huber+Suhner/Radiall part numbers and EUR prices at Farnell/TME; SKY65404 (fmcw2 LNA) is an alternative LNA chip if PMA3 stock moves.
- [x] RF board: passive MCA1-80LH+ mixers (MCA1-60LH+ until 2026-11-20), runtime LNA2 bypass (JSW2-63DR+), permanent OPA1611 IF preamp; LO board: HSWA2-63DR+ mute, two LO outputs ~+12 dBm.
- [ ] Mini-Circuits parts (MCA1, JSW2, HSWA2, PMA3, BFCN, LFCN): check Mouser EU stock (DDP) before ordering direct from Mini-Circuits; 

Regenerate with `python3 shopping.py`.
