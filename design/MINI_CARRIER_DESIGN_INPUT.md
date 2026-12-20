# Mini-carrier design input (rev 0.3, 2026-12-10: open data verified, XO filter and enable pull-down, GPIO46 strap fix; ready for layout)

Bench tester for **one mezzanine card in isolation** (owner's purpose). It provides the card's two supplies (switched, measured),
the 100 MHz reference, every card digital signal (driven or sampled by an STM32G473 and/or an ESP32-S3), and captures both IF outputs
plus AUX.
- History, options and the owner's decisions: `MINI_CARRIER_OPTIONS.md`. Parts and sourcing: `MINI_CARRIER_PARTS.md`.
- KiCad project: `hw/radar_minicarrier`, same workflow as the other boards (generator → owner's layout).
- Hand assembly: 0805 passives, no QFN/DFN, LQFP 0.5 mm OK. Two boards are planned.
- Values quoted from datasheets name the document; others are marked UNVERIFIED.

**Datasheets (local copies in `datasheets/`):**
- `stm32g474.pdf` (DS12288 Rev 6, covers G473); `tps25921a.pdf`, `tps7a47.pdf`, `lmx2491.pdf` (already present);
- `tps54231.pdf` (SLUS851D), `tps736.pdf`, `mic29302_umw.pdf` (UMW MIC29302), `mcp6c04.pdf` (DS20006179A), `mcp1802.pdf` (22053C),
  `irlml6402.pdf`: added with this revision.
- Rev 0.3 (2026-12-10): `redfrequency_io14.pdf` (Red Frequency/Intertec IO 14), `coremaster_sri0704-220m.pdf` (MY0281123),
  `coremaster_spi0705.pdf`, `SCH_ESP32-S3-DevKitC-1_V1.1_20221130.pdf`, `DXF_ESP32-S3-DevKitC-1_V1.1_20220429.pdf` (dimensions),
  `esp32-s3_datasheet_v2.2.pdf`, `an2606.pdf` (Rev 71). RM0440 Rev 9 was read online (39 MB, not stored).
- STM32 pins checked 2026-12-10: all 64 LQFP64 pin numbers against DS12288 Figure 7, every alternate function used here against
  ST's `STM32_open_pin_data` (`STM32G473R(B-C-E)Tx.xml`): QUADSPI1, SPI1, I2C3, USART3, TIM3/TIM4, OPAMP1/5, ADC pairs, COMP3/5, DAC1. The 2026-12-13 re-pin (I2C1 on PA15/PB7, TIM3_CH1–4 on PC6–PC9, TIM1_CH3/TIM2_CH4 on PA10) is checked against DS12288 Rev 6 Table 13.

## 1. Block diagram
```
12 V (barrel jack ‖ terminal) ─ SMBJ15A ─ TPS25921A eFuse (OVP 15.1 V, 1.6 A) ─ 12V_PROT ─┬─ BUCK1 TPS54231 → 8.1 V ─ MIC29302 (6.0–7.0 V, DAC trim) ─ 6V5_REG
                                                                                       │                                         └─ shunt 10 mΩ ─ MCP6C04 ─ P-FET ─ PTC ─ card 6V5
                                                                                       ├─ BUCK2 TPS54231 → 5.2 V ─┬─ SS14 ─ DevKitC-1 5V pin
                                                                                       │                          ├─ TPS73633 → +3V3 (digital: STM32 VDD, LEDs, pull-ups, XO)
                                                                                       │                          └─ TPS73633 → +3V3A (VDDA, VREF+ source, front end)
                                                                                       └─ shunt 0.56 Ω ─ MCP6C04 ─ P-FET ─ PTC ─ LC filter ─ card 12V
card 6V5 (switched) ─ MCP1802 → 3V3_CARD (carrier-side pull-ups: I²C, PGOOD; on only while the card is powered)
STM32G473RCT6: card SPI/I²C/GPIO, TIM3 → TRIG + TX_MUTE + ADC trigger, OPAMP5/1 PGAs → ADC5/ADC1 (IF1/IF2), ADC2 (AUX + rails), ADC3 (V_12V),
               overcurrent trip (ADC2 analog watchdog), DAC (6V5 trim), QUADSPI master → ESP32-S3 (SPI slave HD, QIO), USART3 ↔ ESP32 (commands, bootloader)
ESP32-S3-DevKitC-1 (plugged in): Wi-Fi / USB serial to the PC, PSRAM bursts, card signals in parallel (high-Z unless it owns a pin), STM32 BOOT0/NRST
IO14 100 MHz XO → passive network → card REF_P/REF_N (no external REF input: removed by the owner 2026-12-12)
```

## 2. Power
| Block | Part | Design | Source |
|---|---|---|---|
| Input | barrel jack 5.5/2.1 ‖ 2-pin 5.0 mm terminal block; SMBJ15A; 100 µF/63 V low-ESR (owned) | as the carrier | `CARRIER_DESIGN_INPUT.md` rev 0.4.5 |
| eFuse | TPS25921A (Mouser order) | R1 430k / R2 33k / R3 47k → **OVP 1.39 V × 510/47 = 15.1 V, UVLO 1.39 V × 510/80 = 8.9 V** (V(OVPR), V(ENR) 1.39 V typ); R_ILIM 150k → **1.57 A typ at 1 V drop, 1.34 A at 12 V** (datasheet table); C_SS 2.2 nF C0G; FLT → STM32 input | E24 values close to the carrier rev 0.4.5 set (442k / 33.2k / 47.5k / 143k), since Comet has few E96 0805 values; load here ≈ 0.6–0.8 A at 12 V |
| Buck 1 | TPS54231D, 570 kHz | **8.13 V**: R5 = 22k, R6 = 2.4k (VREF 0.8 V, `Vout = 0.8 (1 + R5/R6)`; owned E24). L = **22 µH SRI0704** (Lmin = Vout(Vinmax − Vout)/(Vinmax · 0.3 · Iout · fsw) = 21.8 µH at 15 V, 1 A). Cout 2 × 22 µF/25 V X7R 1210. Boot 0.1 µF (datasheet: "must be 0.1 µF"). SS 15 nF, Schottky SS24 (owned). **Compensation (SLUS851D eq. 19–27, which reproduce TI's 3.3 V example exactly): RZ 36k, CZ 2.2 nF C0G, CP 56 pF C0G → fco 17 kHz at 30 µF effective, PM 64°; over Co(eff) 20–44 µF: fco 12–26 kHz, PM 60–65°** (computed for fco 18 kHz: RZ 37.3k, CZ 1.18 nF, CP 48 pF; the owned/stock values put the zero lower, which adds phase). EN divider 240k/47k (eq. 1–2): start 7.4 V, stop 6.7 V | SLUS851D §9.2 |
| Buck 2 | TPS54231D | **5.16 V**: R5 = 12k, R6 = 2.2k (owned E24; DevKit gets ≈ 4.8 V after the SS14). L 22 µH SRI0704 (19.5 µH min). Cout 2 × 22 µF/25 V (a 10 V part would lose most of its capacitance at 5 V). Same boot/SS/Schottky/EN. **RZ 22k, CZ 2.2 nF, CP 56 pF → fco 14–16 kHz, PM 63–64°; over Co(eff) 20–44 µF: fco 11–25 kHz, PM 61–64°** | SLUS851D §9.2 |
| 6V5 regulator | MIC29302WU (UMW), TO-263-5: 1 EN, 2 IN, 3/tab GND, 4 OUT, 5 ADJ; ADJ = 1.24 V; IN ≤ 16 V | **6.57 V nominal**: R1 (OUT–ADJ) = 43k (owned E24), R2 (ADJ–GND) = 10k. **Trim:** STM32 DAC1_OUT1 (PA4, 0–2.48 V) → R_T 100k → ADJ: ΔVout = −R1 (V_DAC − 1.24 V)/R_T = ∓0.53 V → **6.04 … 7.10 V**. DAC high-Z at reset (no current) = 6.57 V. EN tied to IN via 10k. Cin 10 µF, Cout 22 µF + 100 nF. Dissipation (8.13 − 6.5) × 0.45 A ≈ 0.7 W in TO-263 | UMW MIC29302 pin table |
| 3V3 digital | **U5 TPS73633DCQ** (SOT-223-6: 1 IN, 2 OUT, 3/6 GND, 4 NR, 5 EN; 400 mA), changed from the MCP1802 (SOT-23-5) for heat (owner 2026-12-16) | from +5V, EN to IN, NR 10 nF (C58, as C57 on U6; optional on the digital rail, owner added it 2026-12-16), C53/C54 1 µF in/out (no output-capacitor requirement for stability, `tps736.pdf` §1, pin table); tab = GND: GND pour as heat sink, ≈ +14…23 °C at 0.19 W (76–119 °C/W, §5.4/§5.5) | `tps736.pdf` |
| 3V3 analog | TPS73633DCQ, SOT-223-6: 1 IN, 2 OUT, 3/6 GND, 4 NR, 5 EN; 400 mA; noise 8.5 × V_OUT ≈ 28 µVrms (10 Hz–100 kHz) with C_NR = 10 nF, 27 × V_OUT without (`tps736.pdf` spec table; noise vs C_NR characterised only up to 10 nF, Figs. 5-33/5-34) | from +5V, EN to IN, **NR 10 nF (C57)** (owner 2026-12-16; was 100 nF from the datasheet's front-page "0.1 µF" bullet, a value no spec condition uses; NR is a 27 kΩ + C_NR low-pass, ≈ 590 Hz at 10 nF, start-up 600 µs specified at 10 nF), 2.2 µF in/out. Feeds VDDA, VREF+ (VREFBUF 2.9 V needs VDDA ≥ 3.135 V, RM0440 Rev 9 §6.1: met), the front end and the MCP6C04 current-sense amplifiers | `tps736.pdf` Table 4-1 |
| Card-side 3V3 | MCP1802T-3302 (owned) from the switched card 6V5 | **3V3_CARD**, only while the card is powered: I²C and PGOOD pull-ups, so nothing back-feeds an unpowered card | |
| DevKit supply | SS14 Schottky (owned) from +5V to the DevKit's 5V pin | DevKit v1.1 schematic: both USB VBUS inputs reach VCC_5V through 1N5819s, and header J1 pin 21 is VCC_5V directly. So the DevKit cannot back-feed a USB host; the SS14 stops USB from powering this board through the 5V pin | DevKit schematic 20221130 |

**Card rail switches (both rails identical, owner 2026-12-08):**
- Shunt (on the always-powered side, so the MCP6C04's VIP stays ≥ 3 V; datasheet VIP range 3–52 V) → **IRLML6402** P-MOSFET → PTC →
  the card. The 12V rail adds the carrier's per-slot LC filter (ferrite + 10 µH + 10 µF ‖ 47 µF/63 V): it is raw input voltage carrying the bucks' 570 kHz input ripple, and the cards' op-amp rails come from it. The 6V5 rail gets the carrier's per-slot ferrite + 10 µF (owner 2026-12-15: FB3 BLM21PG600SN1D after F1, C63 10 µF/16 V 1206 at the card side; C90 1 µF is U9's input cap), so the card sees the same supply network on the bench as on the carrier; R66 (V_6V5) measures on the card side of FB3.
- **IRLML6402 VGS max is ±8 V** (`irlml6402.pdf` absolute maximum ratings; the Comet listing said ±12 V). So the gate is driven
  through a divider:
  - 10k gate–source, plus R2 to a BSS138 low-side driver (gate from the STM32, 100k pull-down = off at reset);
  - **12V: R2 = 12k → VGS = −5.5 V**; **6V5: R2 = 2.2k → VGS = −4.9 … −5.7 V** over 6.0–7.0 V;
  - RDS(on) 43 mΩ at −4.5 V (datasheet), ≈ 20 mV at 0.45 A.
- PTC (1812, Comet): 6V5 **Bourns MF-MSMF110/16-2** (1.1 A hold, 16 V, 0.04–0.21 Ω: ≤ 0.09 V drop at the LO card's 0.45 A, which the DAC trim
  can make up; the 6 V-rated 1.1 A parts are below the 7 V trim range); 12V **MF-MSMF020-2** (0.2 A hold, 30 V, ≤ 6 Ω: ≤ 0.12 V at 20 mA).
- **Overcurrent trip: ADC analog watchdog** (owner 2026-12-15, after the I/V sense swap): ADC2 scans I_6V5 (PC0) and I_12V (PC2) with
  an analog-watchdog threshold per channel; the AWD interrupt clears the driver GPIO, response ≈ one ADC2 scan (a few µs); the PTC is the
  backstop. Firmware must keep ADC2 scanning whenever a card rail is on. Was a comparator on each I channel (COMP3_INP PC1, COMP5_INP PB13)
  against an internal DAC threshold; after the swap PC0 is only COMP3_INM and PC2 has no comparator input, and a comparator's INP takes only
  pins (DS12288 Table 12). Not chosen: an external threshold on a COMP INP pin, swapping the pairs back.

**Current and voltage sense:**
- MCP6C04-100 (gain 100, SOT-23-6: 1 VOUT, 2 VSS, 3 VIP, 4 VIM, 5 VREF, 6 VDD), supplied from +3V3A, VREF pin to GND (unidirectional),
  bandwidth 500 kHz (datasheet). Output into a 1k + 10 nF RC to the ADC pin.
- **6V5: 10 mΩ → 1 V/A, 0–2.9 A** at the 2.9 V ADC reference; 12 bit = 0.7 mA, oversampled ≈ 0.1–0.2 mA.
- **12V: 0.56 Ω → 56 V/A, 0–52 mA.**
- Voltages: dividers 100k/33k (6V5, ≤ 8.8 V full scale) and 100k/22k (12V, ≤ 16 V full scale), 100 nF at the pin.

**3V3 current and regulator heat (estimate 2026-12-16; DS12288 typ at 25 °C unless noted):**
- **+3V3 (U5) ≈ 60 mA without the XO, 75–90 mA with it, ≈ 100 mA worst case:** STM32 core at 170 MHz 29.5 mA (Table 21; 42 mA max at
  85 °C), peripherals in use ≈ 9 mA (Table 35, ≈ 50 µA/MHz), pin switching (QSPI) 3–5 mA, X1 up to 30 mA (max only in the IO 14
  datasheet), D6 and D10 ≈ 1.2 mA each (green Vf ≈ 2.1 V UNVERIFIED), pull-ups ≈ 0.5 mA. U5 dissipates (5.16 − 3.3) V × 0.09–0.1 A
  = 0.17–0.19 W: +43…48 °C in the MCP1802's SOT-23-5 (256 °C/W, JESD51-7), so U5 is a **TPS73633DCQ** (owner 2026-12-16): 76–119 °C/W
  (TPS736 §5.4/§5.5, tab on a GND pour with vias) → **+14…23 °C**; give its GND tab copper and vias.
- **+3V3_A (U6) ≈ 7 mA (≈ 10 mA max):** ADC1/ADC2/ADC5 at 4 MS/s 3 × 0.59 mA, ADC3 ≤ 0.16 mA (Table 66), VREF+ load via VREFBUF ≈ 1 mA
  (V_BIAS divider 0.145 mA, ADC reference current, DAC1), DAC1 buffer 0.32 mA, OPAMP1/5 2 × 1.3–1.4 mA (Table 80), MCP6C04 2 × 0.5 mA.
  U6 dissipates ≈ 13 mW: no thermal copper needed.

## 3. STM32G473RCT6 (LQFP64): pin assignment
Clock: 8 MHz crystal (owned HC-49 SMD) on PF0/PF1; SYSCLK 170 MHz from the PLL. VREFBUF 2.9 V on VREF+ (needs VDDA ≥ 3.135 V,
RM0440 Rev 9 §6.1; +3V3_A is 3.3 V), so the ADC full scale is 2.9 V. Decoupling: 100 nF per VDD pin + 4.7 µF; VDDA 1 µF + 100 nF (from +3V3A); VREF+
1 µF + 100 nF; VBAT to VDD; NRST 100 nF.

| Function | Pins | Notes |
|---|---|---|
| **IF1** (differential, PGA) | IF1_P (J20.31) → **PB14** (OPAMP5_VINP); IF1_N (J20.32) → **PB15** (OPAMP5_VINM0) **and PA9** (ADC5_IN2); OPAMP5 out **PA8** (ADC5_IN1, `PGA1_OUT`) | **ADC5 differential channel 1 = G × (IF1_P − IF1_N)**. IF1 and IF2 swapped between OPAMP1 and OPAMP5 for routing (owner 2026-12-15), names follow the card channel all the way (`IF1_*_AC`, `FE_IF1_*`, `PGA1_OUT`); P/N not crossed. Both channels are identical (fast ADC channels, same PGA and front end). PB15 and PA9 joined on the board |
| **IF2** (differential, PGA) | IF2_P (J20.35) → **PA1** (OPAMP1_VINP0); IF2_N (J20.36) → **PA3** (OPAMP1_VINM0 and ADC1_IN4); OPAMP1 out **PA2** (ADC1_IN3, `PGA2_OUT`) |  OPAMP1 PGA_GAIN 01xxx = "non-inverting gain G with VINM0 pin for input or bias" (RM0440 Table 204 and OPAMPx_CSR): Vout = G (VINP − VINM0) + VINM0; **ADC1 differential channel 3 (IN3 − IN4) = G × (IF2_P − IF2_N)**. ×1 = follower mode. Gain ×2…×64, start ×8 (code 01010). The internal R1 = 10 kΩ (DS12288 Table 80, ±15 %) loads the IF_N leg (on both channels): its coupling corner is ≈ 1 kHz against ≈ 0.5 kHz on IF_P; 33 nF kept (owner 2026-12-10) |
| **AUX** (differential, ×1) | AUX_P → **PC5** (ADC2_IN11), AUX_N → **PB2** (ADC2_IN12) | ADC2 differential channel 11, interleaved with the rails (AUX ≈ 2 MS/s); unbuffered: settling with the bias network to check |
| Rail sense | I_6V5 → **PC0** (ADC12_IN6, COMP3_INM); V_6V5 → **PC1** (ADC12_IN7, COMP3_INP); I_12V → **PC2** (ADC12_IN8); V_12V → **PB13** (ADC3_IN5, COMP5_INP) | I and V swapped per rail for layout (owner 2026-12-15). ADC2 scans AUX, I_6V5, V_6V5, I_12V; ADC3 on V_12V. Overcurrent trip by the ADC2 analog watchdog on the I channels (§2) |
| 6V5 trim | **PA4** DAC1_OUT1 | → 100k → MIC29302 ADJ |
| IF/AUX front end | per input: 33 nF coupling (card legs sit at ≈ 5 V), 10k to V_BIAS, 100 Ω + 1 nF to GND anti-alias (≈ 1.6 MHz) | V_BIAS = VREF+/2 from a 10k/10k divider + 10 µF; coupling corner with 10k ≈ 0.5 kHz |
| Card SPI | SCLK **PB3** (SPI1_SCK), MISO **PB4**, MOSI **PB5**; CS0_N **PB12**, CS1_N **PC6** (GPIO) | PB3 = SWO and PB4 = JTRST, not needed with SWD. SPI1 is fixed on the top edge while its array pads sit low in the column: the three SPI nets take one bottom-layer hop each |
| Card I²C | SCL **PA15**, SDA **PB7** (I2C1, DS12288 Table 13) | pull-ups 4.7k to 3V3_CARD; moved from I2C3 PC8/PC9 for the fan-out order (owner 2026-12-13); I2C1 is not a ROM-bootloader port (AN2606), I2C3 was |
| Card GPIO | GPIO0 TRIG → **PC7** (TIM3_CH2); GPIO1 ramp flag → **PC8** (TIM3_CH3 capture); GPIO2 TX_MUTE → **PC9** (TIM3_CH4); GPIO3 LOCK → **PA10** (TIM1_CH3 / TIM2_CH4 capture); GPIO4 → **PA11**; GPIO5 → **PA12** | TIM3 also triggers the ADCs (TRGO from OC1REF–OC4REF via MMS, RM0440, UNVERIFIED), so samples lock to the chirps; the ramp flag is captured in the same time base. Generic GPIO roles per board type (MEZZ §4). Pins in array order along the right side (owner 2026-12-13) |
| Card status | PGOOD → **PC12**; PRSNT_N → **PD2** | PGOOD pull-up 10k to 3V3_CARD; PRSNT_N pull-up 100k to +3V3 (works with the card unpowered: the pin is grounded on the card) |
| Rail switches | EN_6V5 → **PC14**, EN_12V → **PC3** (pin 11) (BSS138 gates, 100k pull-downs) | static use; analog high-Z after reset, so the pull-downs keep both rails off. EN_12V moved from PC15 for layout (owner 2026-12-16); PC3 chosen over PA0 to keep PA0 (COMP3_INP) free for a possible comparator trip. PC14 is in the backup domain (3 mA sink, ≤ 2 MHz, DS12288 Table 12 note 2): fine for a gate |
| eFuse fault | FLT → **PA5** | TPS25921A open drain, 10k pull-up |
| ESP32 link | QUADSPI bank 1: CLK **PB10**, NCS **PB11**, IO0 **PB1**, IO1 **PB0**, IO2 **PA7**, IO3 **PA6**; DATA_READY → **PB9** | STM32 = master, ESP32 SPI slave HD in QIO (`MINI_CARRIER_OPTIONS.md` §5) |
| ESP32 command UART / bootloader | USART3: TX **PC10**, RX **PC11** | STM32 ROM bootloader on USART3 PC10/PC11: **AN2606 Rev 71 Table 118** (G47x/48x). The bootloader also listens on USART1/2, I2C2/3/4, SPI1/2 and USB; some of those pins carry card signals (PA3 = IF2_N), but the card is unpowered in bootloader mode (EN pins pulled low), so the ESP32's 0x7F arrives first |
| Boot / reset | BOOT0 = **PB8** (10k pull-down; ESP32 drives it high for the bootloader); NRST (pin 7) from the ESP32 (open drain) and the SWD header | |
| XO enable | **PB6** → IO14 E/D, **10k pull-down** | moved from PC3 for a cleaner layout (owner 2026-12-14). REF off until firmware drives PB6 high (owner 2026-12-10); PB6 is analog high-Z after reset. PB6 is UCPD1_CC1: a 5.1 kΩ Rd pull-down is active while PA9 (UCPD1_DBCC1, here IF2_N at V_BIAS) is high, and the same applies to PB4 (SPI MISO) whenever PA10 (card GPIO3) is high (DS12288 Table 12 note 6); firmware sets PWR_CR3.UCPD1_DBDIS = 1 first thing. E/D polarity not given in the IO14 datasheet: high = on assumed (UNVERIFIED, check on the bench) |
| Status LED | **PC4** | |
| SWD | PA13 SWDIO, PA14 SWCLK, NRST, 3V3, GND: 1×5 2.54 mm header | |
| Spare | PA0 (ADC12_IN1, COMP3_INP), PC13, PC15 | |

## 4. ESP32-S3-DevKitC-1 (N16R8): pin assignment
The DevKit plugs into two 1×22 sockets (stitched 1×20 + 1×2). Header pin lists from the DevKitC-1 v1.1 user guide (J1/J3 tables).
**Rows 22.86 mm (900 mil) apart** on the Espressif board: its dimension drawing (DXF_..._20220429) shows a 25.40 mm wide board with the pin centres 1.27 mm
inside each edge. **AliExpress clones (owner has 6, plus 1 Espressif): same pinout, rows 25.40 mm (1000 mil) apart** (owner 2026-12-17), so J3 has two
footprints: **J31 at 900 mil, J32 at 1000 mil** from J30, wired in parallel pin for pin; fit one of them at assembly. board 62.74 mm long plus the USB connectors. Pin lists checked against the v1.1 schematic (J1, J3). Not used: GPIO35–37 (octal PSRAM), GPIO43/44
(UART0 = the USB-UART port), GPIO19/20 (native USB), GPIO38 (RGB LED), GPIO45 (flash-voltage strap).

| Function | ESP32-S3 GPIO | Notes |
|---|---|---|
| QUADSPI slave (SPI2, IO_MUX pins) | CLK **12**, CS **10**, D/IO0 **11**, Q/IO1 **13**, WP/IO2 **14**, HD/IO3 **9** | IO_MUX pins allow > 40 MHz (ESP-IDF `spi_slave.rst`) |
| DATA_READY in | **1** | from STM32 PB9 |
| UART1 to the STM32 | TX **6** → STM32 PC11, RX **7** ← PC10 | GPIO matrix |
| STM32 NRST / BOOT0 | **4** / **5** (J30.4 / J30.5) | swapped by the owner at layout (2026-12-14); both pins are non-strapping, no pull at reset and drive low for ≈ 60 µs at ESP32 power-up (datasheet v2.2 Tables 2-1, 2-2), so the STM32 is reset whenever the ESP32 powers up. NRST driven open-drain in firmware; the link signals sit on J30 pins 4–7, above the card tracks |
| Card signals (parallel to the STM32, high-Z unless owned) | SPI_SCLK **8**, SPI_MOSI **48**, SPI_MISO **3**, CS0_N **21**, CS1_N **47**, I2C_SCL **42**, I2C_SDA **15**, GPIO0 **39**, GPIO1 **18**, GPIO2 **40**, GPIO3 **17**, GPIO4 **41**, GPIO5 **16**, PGOOD **2**; PRSNT_N not connected (GPIO46 free, owner 2026-12-13). Order chosen for a crossing-free fan-out (owner 2026-12-13): the array outputs alternate J30 pin / J30 gap → J31 pin down the column (J30 8–13, J31 5–9 and 16–18), all through the GPIO matrix (card SPI ≤ 10 MHz) | Strapping pins (ESP32-S3 datasheet v2.2 §3): GPIO3 selects the JTAG source only with EFUSE_STRAP_JTAG_SEL burnt, so MISO there is harmless; GPIO15/16 (32 kHz crystal pins) are plain GPIO here. Download mode needs GPIO0 = 0 **and GPIO46 = 0** (Table 3-3); PRSNT_N's 100k pull-up would hold GPIO46 high without a card, so PRSNT_N was a DNP 220 R (R229) to GPIO46 (owner 2026-12-10); on 2026-12-13 the owner removed R229 and the ESP_PRSNT net, because its card side is the top of the array column while GPIO46 sits low on J30 and the track would cross the whole fan-out: the ESP learns card presence from the STM32. GPIO0 stays free (boot button) |

**Shared card signals:** each card net goes through 220 Ω to the STM32 pin and through another 220 Ω to the ESP32 pin. If both drive
against each other, the current stays ≈ 7.5 mA. Firmware gives each pin one owner; both MCUs are high-Z after reset, so the card's own
pulls hold its safe states (MEZZ §4).
The 29 fitted series resistors are eight 4 × 220 Ω arrays (owner 2026-12-13; UNI OHM 4D03WGJ0221T5E, Comet 5665, 3.2 × 1.6 mm, pitch 0.8, R1 1–8 … R4 4–5): RN1–RN4 on the STM32 side, RN5–RN8 on the ESP32 side, card side on pins 5–8; ESP32 side in J20 pin order from unit A, STM32 side reversed (unit D first, owner 2026-12-13, so the arrays match the turned header when placed with pin 1 up); spare units RN4A, RN8C, RN8D carry no-connect flags; R229 (ESP side of PRSNT_N, DNP) was removed (owner 2026-12-13). 220 Ω rather than 100 Ω (owner kept it 2026-12-13): with both MCUs fighting on all 15 lines 220 Ω keeps the total near the STM32 100 mA ΣIIO limit (DS12288 Table 15) and each pin near the 8 mA of Table 55; 100 Ω roughly doubles both. Footprint `radar:R_Array_Concave_4x0603_HandSolder` (generated by `gen_lib.py`): stock `R_Array_Concave_4x0603` pads 0.9 × 0.4 at ±0.85 mm lengthened 0.3 mm outward to 1.2 × 0.4 at ±1.0 mm.

## 5. Card connector and reference
- RMI socket CVILUX PN2X20 (2×20, 2.54 mm, 8.5 mm body): **11 mm stack** with the card on four M3 standoffs (MEZZ §1, §1a). The board
  extends under the whole card so all four holes land on it.
- REF: IO14M100.0 (`IO140100.000M03.3EB`: 3.3 V CMOS, E = 50 ppm, B = −20…+70 °C; IO 14 datasheet: 5.0 × 3.2 mm, **1 E/D, 2 GND,
  3 OUT, 4 VDD**, up to 30 mA at 80–156 MHz) → 100 nF → 100 Ω → REF_P; REF_N → 100 Ω → 100 nF → GND. That gives ≈ 1.1 Vpp
  differential across the card's 100 Ω (inside the LMX2491's 0.5–2.8 Vpp, p. 5). No external REF input (owner 2026-12-12): the DNP U.FL + 0 Ω option is removed; the LO card has its own
  REF connector and the RF cards need none.
- **XO supply +3V3_XO** (owner 2026-12-10; moved from +3V3_A to the digital **+3V3** by the owner, mid-December 2026): FB2 BLM21PG300SN1D
  (owned) from +3V3, 10 µF 1206 + 100 nF at the pin, so the XO's 100 MHz supply current (up to 30 mA, IO 14 datasheet) stays off the
  +3V3_A regulator that feeds VDDA/VREF+ and the PGAs. XO_EN 10k pull-down (§3).
- Footprint: KiCad `Oscillator_SMD_EuroQuartz_XO53-4Pin_5.0x3.2mm_HandSoldering` (pads 2.68 × 2.80 mm pitch, 1.54 × 1.8 mm) covers
  the IO 14 terminals (recommended land 2.54 × 2.20 mm pitch, 1.6 × 1.4 mm); same pin numbering and rotation sense.
- IF/AUX: no SMAs (owner 2026-12-08). Test points per channel at the PGA output and V_BIAS.

## 6. LEDs, test points, mechanics
- LEDs (0805, owned): +5V, +3V3, card 6V5 on, card 12V on, STM32 status (PC4).
- Test points: 12V_PROT, 8V, 6V5_REG, card 6V5, card 12V, +5V, +3V3, +3V3A, V_BIAS, the two PGA outputs; GND pads.
- **Arrangement (owner 2026-12-08):** the board lies completely under the card, with all four card holes (MEZZ §1a: M3 at 3.5 mm from
  each corner of 95 × 65 mm) on 11 mm standoffs. The DevKit sits next to the RMI socket, outside the card outline; taller parts and
  blocks (bucks with inductors, electrolytics, barrel jack, terminal block) also outside. STM32, front end, current sense, REF and the
  rail switches under the card, close to the socket.
- Agent's proposal for that, to settle at layout: card area 95 × 65 mm, then past the header edge a strip with the DevKit lying
  parallel to the header (DevKit 62.74 mm board plus the USB connectors, Espressif drawing, so it spans the 65 mm width, antenna end overhanging one long edge, USB
  end at the other), then the power strip with the input at the far short edge. Board ≈ 145 × 65 mm (≈ 140-150 depending on the
  strip widths). The bucks then sit farthest from the card's IF pins and the STM32 analog pins.
- Height under the card: 11 mm stack minus the card's own bottom-side parts (check on the LO/RF layouts). The SRI0704 inductors
  (4.5 mm) would fit, but they stay outside for noise.
- DevKit header rows: **22.86 mm (900 mil) centre-to-centre** (Espressif dimension drawing; the board is 25.40 mm wide). The owner's
  ≈ 26 mm was the outer width. Separate 1×22 socket footprints: J30 (DevKit J1), J31 (J3, 22.86 mm from J30, Espressif) and J32 (J3,
  25.40 mm from J30, AliExpress clones); one of J31/J32 fitted.
- Two layers (owner 2026-12-08): solid GND on the bottom, analog ground under the front end.
- **Board 150 × 70 mm** (owner 2026-12-11), from the left: card area (x = 0…95, y = 2.5…67.5, card turned 180° so its header edge faces
  right; J20 pin 1 at the bottom), DevKit sockets J30/J31/J32 at x = 103.14 / 126.0 / 128.54 (DevKit centred in the height; J32 placed by the owner), power strip x ≈ 128…150 with the input at the right short edge;
  extra M3 standoffs H5/H6 at the right corners (board-only).
  Order card → ESP32 → power (agent's recommendation, owner's decision): the ~20 card and QSPI/UART signals stay short and do not cross the
  bucks, which sit farthest from the IF and STM32 analog pins. DevKit centred (owner): its antenna (~7 mm, estimate) then lies ~3.4 mm over the board and ~3.6 mm beyond
  the top edge; keep copper clear under it at layout. Initial PCB from `hw/tools/gen_pcb_mini.py`; hand-owned from then on.

## 7. Open
Resolved 2026-12-10 (rev 0.3): datasheets (IO 14, DevKit schematic and dimensions, AN2606, RM0440); inductor footprints (SRI0704
land pattern L 7.8 / G 4.8 / H 2.2 mm vs KiCad `L_7.3x7.3_H4.5` 7.9 / 4.9 / 2.2; SPI0705 has no land pattern in its datasheet,
terminal gap D 4.9 mm = the KiCad pad gap); DevKit rows 22.86 mm.
Hand-soldering inductor footprint `radar:L_7.3x7.3_H4.5_HandSolder` (owner 2026-12-11; generated by `gen_lib.py`): pads 2.0 × 2.5 mm (stock 1.5 × 2.2),
gap 4.7 mm (stock 4.9), span 8.7 mm, stock 3D model; for L1–L3, swapped in by the owner.
1. Bench: TPS54231 loop (load step; Co(eff) is an estimate); IO14 E/D polarity; AUX settling (unbuffered).
2. Layout (owner): placement and routing on the initial board (§6).
