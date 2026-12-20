# Mini-carrier: bench tester for one mezzanine card

Status: **design input decided in large part (owner, 2026-12-06), architecture open** (§5: agent's recommendation, owner to decide).
The owner's brief and decisions are in §0; the open choices are in §9. Values are from the design inputs,
local datasheets and Espressif's GitHub documentation (quoted); anything else is marked UNVERIFIED (all prices from memory).

## 0. Purpose and owner's design input (2026-12-06)
- **Test one mezzanine card in isolation.** Single slot. It is not meant to recreate the radar. LO + RF tests together are possible with two
  mini-carriers (LO card on one, RF card on the other, SMA cable LO → RF).
- **Both mezzanine supplies (6V5, 12V) switched independently, with current measurement.**
- **Provide the card's clock** (100 MHz REF for the LO card) and **control and/or sample every mezzanine digital signal.**
- **Read both mezzanine IF/analog outputs with sufficient accuracy and sample rate.**
- **Controller: ESP32-S3-DevKitC-1, variant N16R8** (owner has many), **control and data over Wi-Fi or serial**. Owner's throughput
  estimate is 15–20 Mbit/s, which matches Espressif's figures (below). Use it unless there is a compelling argument against.
- **Analog capture:** IF1 + IF2 simultaneously; AUX by jumper onto the second channel, or directly if the ADC has a spare channel.
  **≥ 2 MS/s, ≥ 12 bit** (14 OK, 16 fine).
- **Rail measurement:** the same or another ADC, **≥ 10 kHz** per quantity; the rails' dynamic range must be covered.
- **Analog and real-time front end: STM32G4 class** (owner, 2026-12-07; integrated amplifiers and native differential inputs wanted; I2S rejected as fiddly and too fast at ≈ 32 MHz).
- **Power input: 12 V** (6V5 made on the board).
- **Clock: a cheap off-the-shelf 100 MHz oscillator** (no AD9508, no CCHD-950); no jitter or noise measurements with this board.
- **Simple and cheap; no FPGA if possible.**

**Owner's decisions 2026-12-07** (answers to the open points; details in the sections below):
- **Partition:** the STM32 does the high-speed analog capture. **Card logic signals go to both the STM32 and the ESP32**; one drives,
  the other is high-Z and/or reads.
- **Prototype:** NUCLEO-G431KB first (2–3 days via Comet/Farnell); the G474RE takes about 2 weeks.
- **Gain ×8 to start.**
- **4 MS/s**, decimation and/or compression in the STM32 before the ESP32.
- **Separate low-noise analog supply, nothing exotic.**
- **6V5 adjustable.**
- **12 V input:** barrel jack + terminal block, input filter as on the carrier, simple 3V3 and 5V regulators.
- **Firmware: PlatformIO / pioarduino** (owner's environment; open to others); "working software with minimal effort".
- **Reuse** hardware and software blocks where it makes sense, without bending the design for it.
- **KiCad project `hw/radar_minicarrier`, same workflow as the other boards.**
- **Cost:** low, but not stingy.
- **Hand assembly by the owner (2026-12-07):** passives 0805 (0603 tolerable, 0402 no); LQFP 0.5 mm is fine (STM32 in LQFP100 OK);
  no QFN/DFN-style parts. **Parts from Comet (store.comet.bg) wherever possible**; the first order must reach Comet's 40 EUR (ex VAT)
  free-shipping threshold. Firmware tools: the installed PlatformIO (on PATH).
- **Priority now: the parts list.** The quad-SPI test waits.

No compelling argument against the ESP32-S3 was found (§2). It cannot run one SPI transaction per ADC sample (§5), so an STM32G4
does the sampling and the ESP32 is the network bridge. Its Wi-Fi transmitter must be off for noise-floor tests (serial control then).

## 1. What a card needs from the RMI header

| Item | LO card (type 0x01) | RF card, 1-ch (type 0x02) | Source |
|---|---|---|---|
| 6V5 (pins 1–3) | 0.27 typ / 0.32 max A (budget 0.45 A); ≥ ≈ 6.3 V (6.0 V TPS7A47 + dropout, TPS7A47 p. 6) | 0.07 robust / 0.13 sensitive A; ≥ ≈ 5.3 V | LO §3.10, RF §4.8 |
| 12V (pin 4) | only with the DNP active loop-filter option (~5 mA) | ≤ 20 mA (OPA1611 via 10 V LDO); RMI allows 10.8–15 V | MEZZ §5, RF §4.8 |
| SPI (9–13) | CS0 = LMX2491, 24-bit frames, readback on MISO; ≤ 10 MHz | unused | MEZZ §3, `lmx2491.py` |
| GPIO0–5 (15–20) | 0 TRIG out (1 µs / 200 µs), 1 ramp flag in, 2 TX_MUTE out (pull-up = muted), 3 LOCK in, 4 gain EN, 5 CE | 4 mode, 5 LNA bias; 0–3 spare | MEZZ §4, `slot.py` |
| I²C (21/22) | EEPROM 0x50 (`MEZZ_INTERFACE.md` §3a) + TMP117 0x48; pull-ups on the carrier side | same | MEZZ §3 |
| PGOOD / PRSNT_N (23/24) | open drain / GND on the card; pull-ups on the carrier side | same | MEZZ §3 |
| REF (27/28) | 100 MHz differential; 100 Ω + 100 nF per leg on the card into OSCin; 0.5 … 2.8 Vpp differential, ≥ 3 V/ns recommended (LMX2491 p. 5) | unused | LO §3.1 |
| IF1 / IF2 / AUX (31/32, 35/36, 39/40) | NC | IF1: IF_P signal, IF_N = Vref_mid, **both ≈ 5 V DC**, ≤ ~1 Vpp, 29 kHz HPF … 4.8 MHz RC LPF, 49.9 Ω each; noise ≈ 260 nV/√Hz sensitive, 25–30 robust. IF2 NC (future 2-ch card), AUX NC (DNP link to stage 1) | RF §4.5, rev 0.3.9 |
| RF side (SMA, not RMI) | TX OUT, LO1, LO2: terminate | LO IN needs ≈ +10 dBm at 5.8 GHz | LO §1, RF §4.6 |

Beat scale (100 MHz / 160 µs, `sim/radarsim/config.py`): **≈ 4.17 kHz per metre.** HPF 29 kHz ≈ 7 m; the system band to 1.6 MHz ≈ 384 m.
A 10 m coax delay line ≈ 32 kHz (velocity factor 0.66 assumed).

## 2. Controller: ESP32-S3-DevKitC-1 (decided), facts that shape the board
- **Variant N16R8** (owner): ESP32-S3-WROOM-1, 16 MB flash, **8 MB octal PSRAM** (esp-dev-kits `ordering-info.inc`), so GPIO35–37
  are not free.
- **Header GPIO** (DevKitC-1 v1.1 user guide, J1/J3 tables): 36 GPIOs on the headers. Not free:
  - GPIO35–37 on octal-PSRAM modules (user guide note);
  - GPIO43/44 (UART0, the USB-UART port);
  - GPIO19/20 (native USB D−/D+) if native USB is used;
  - GPIO38 drives the RGB LED.

  Strapping pins GPIO0/3/45/46 can only be used with care; GPIO45 sets the flash voltage at boot, so avoid it (UNVERIFIED for the
  module's flash voltage). **About 25 clean GPIOs**, about 28 with GPIO0/3/46 as inputs.
- **Peripherals** (ESP-IDF `soc_caps.h`, esp32s3):
  - 3 SPI controllers, octal SPI supported;
  - 2 I²C;
  - I2S with TDM;
  - LCD_CAM camera interface;
  - PCNT and MCPWM;
  - USB-OTG;
  - PSRAM reachable by DMA;
  - internal ADC 12-bit, not used for the IF.
- **Wi-Fi throughput** (ESP-IDF `wifi-performance-and-power-save.rst`, ESP32-S3 table): "air in lab" TCP 20 / UDP 30 Mbit/s each
  way; shield box TCP 73–83, UDP 88–98 Mbit/s. **Plan with ≈ 15–20 Mbit/s sustained** (the owner's estimate).
- **SPI master** (ESP-IDF `spi_master.rst`): up to 80 MHz on the IO_MUX pins, 40 MHz through the GPIO matrix (owner has run
  20 MHz). **Each transaction costs about 9–11 µs (polling) or 24–26 µs (interrupt) of driver time**, and setting up DMA about
  2 µs. Long DMA transactions are efficient, but one transaction per sample is limited to roughly 100 kS/s.
- **Serial:** the USB-UART port (bridge chip, a few Mbaud, UNVERIFIED) or native USB full speed (12 Mbit/s line rate, less in
  practice, UNVERIFIED). Use it for control and for noise-floor runs with Wi-Fi off; bulk data goes over Wi-Fi.
- **Wi-Fi is a 2.4 GHz transmitter** a few cm from a card with broadband PMA3 amplifiers: switch it off for sensitive-mode noise
  measurements, and keep the DevKit's antenna end away from the card (board outline, §8).

## 3. Digital signals: control and sampling
All 15 RMI digital signals go to the STM32G474 directly (§5, option S2):
- SPI 5 (SCLK, MOSI, MISO, CS0, CS1), on a hardware SPI;
- I²C 2, on hardware I²C controller 0, a bus of its own for the card;
- GPIO0–5;
- PGOOD and PRSNT_N.

That is 15 of the ≈ 25 clean pins.
- **Series 33 Ω on the outputs** (as the carrier, MEZZ §5). **All card pins high-Z until the card's rails are on and PGOOD is
  high.** A powered ESP32 would otherwise back-feed the unpowered card through its I/O (up to ~20 mA per pin through 33 + 100 Ω).
  The carrier-side pull-ups (I²C, PGOOD, PRSNT_N) go to a 3.3 V that is switched with the card.
- **Timing outputs:** TRIG (1 µs / 200 µs) and TX_MUTE from one STM32 timer, which also triggers the ADCs, so the relative timing is
  exact. The STM32 runs from its own crystal, not the 100 MHz REF, so TRIG starts asynchronously to the LMX2491's fPD. That is ≤ 10 ns
  start jitter, harmless here.
- **Sampling the digital signals:**
  - the state of every pin on request;
  - edge timestamps from STM32 timer input capture (ramp-flag width, LOCK glitches; 170 MHz timer clock ≈ 6 ns);
- **Host:** split `host/radarhost/slot.py` into a base class (EEPROM, TMP117, profiles) plus a mini-carrier transport (command protocol
  over TCP or serial, through the ESP32 to the STM32). `LMX2491` needs only `spi`, `set_gpio` and `status()["gpio_in"]` and runs unchanged.

## 4. Power: 12 V in, two switched and measured card rails
- **12 V input** (decided) → input protection (eFuse/TVS) → three branches:
  - **card 12V:** 12 V through a switch/eFuse to RMI pin 4;
  - **card 6V5:** a buck to ≈ 7.3–7.5 V, then a low-noise LDO to 6.5 V. The TPS7A47 (local datasheet, the cards' own LDO family)
    dissipates ≈ (7.4 − 6.5) × 0.45 ≈ 0.4 W. A plain 12 → 6.5 V LDO would burn ≈ 2.5 W. The buck could be the carrier's LM53603
    family (local datasheet `lm53602.pdf`). Optionally 6V5 is adjustable (≈ 6.0–7.0 V by jumper or resistor) to probe the cards'
    LDO headroom (≥ 6.3 V for the LO card);
  - **board:** 5 V for the DevKit's 5V pin (its own LDO makes 3.3 V) plus the analog rails.
- **Per card rail:** switch/eFuse with current limit and enable (TPS25921A: 4.5–18 V, limit 0.4–1.6 A, local datasheet p. 1; its
  0.4 A minimum is coarse for the 12V rail, so a lower-current switch is possible there) + a **shunt and current-sense amplifier**
  + a voltage divider.

**Rail measurement: ≥ 10 kHz per quantity, wide dynamic range.** Two card rails, **five channels**:

| Channel | Range to cover | Proposal | Resolution with 12 bit |
|---|---|---|---|
| 6V5 current, low range | ≈ 1 mA … 100 mA (card idle, LO CE off ≈ 5 mA) | 50 mΩ shunt, high-gain amplifier | ≈ 25 µA |
| 6V5 current, high range | … 0.45 A (LO budget), inrush up to the eFuse limit (≤ 1.6 A) | same shunt, low gain, 0–2 A | ≈ 0.5 mA |
| 12V current | 0 … 20 mA (RF card), 50 mA full scale | 1 Ω shunt, one gain | ≈ 12 µA |
| 6V5 voltage | 0–8 V | divider | ≈ 2 mV |
| 12V voltage | 0–15 V | divider | ≈ 4 mV |

Software uses the low range unless it is saturated. The shunt amplifiers could be the STM32G474's own PGAs if enough op-amps
remain after the IF channels (§5), otherwise external current-sense amplifiers (not chosen). I²C monitors of the INA226 class are too
slow (≈ 3.5 kHz, UNVERIFIED). The five channels go to the STM32's third to fifth ADC (§5).

## 5. Capture architecture (the main open choice)
**Owner (2026-12-06): keep the board simple and cheap, no FPGA if possible; no jitter or noise-floor measurements with this board.**

**Target (owner):**
- IF1 + IF2 sampled simultaneously, AUX by jumper or as a third channel;
- ≥ 2 MS/s, ≥ 12 bit;
- the 5 rail channels at ≥ 10 kHz (§4).

Front end per channel: AC coupling (both IF legs sit at ≈ 5 V), difference IF_P − IF_N, gain ×1/×10, anti-alias below fs/2. Each
channel also gets an SMA scope output.

**Data rate:** 2 ch × 2 MS/s × 16-bit words = 64 Mbit/s, against 15–20 Mbit/s over Wi-Fi. So:
- **burst mode:** full rate into the 8 MB PSRAM (≈ 1 s ≈ 5000 chirps, then ≈ 3.5 s transfer);
- **streaming mode:** decimated or chirp-window-only, within the link.

**Why the ESP32-S3 cannot simply read an ADC:** a SAR ADC needs one convert/chip-select frame per sample. Driven as SPI transactions,
that costs ≈ 9–11 µs each (ESP-IDF `spi_master.rst`), ≈ 100 kS/s at most, whatever the SPI clock. The capture must run without
per-sample CPU work, with something that produces a continuous frame clock and DMA behind it.

ESP32-S3 peripherals that do that (ESP-IDF docs):
- **I2S:** master or slave, DMA, TDM. "PCM short" format, in which **WS is a pulse one BCLK long** (`i2s.rst`); clock from the
  160 MHz PLL. **Maximum BCLK not in the IDF docs (TRM, UNVERIFIED).**
- **SPI slave:** DMA, also into PSRAM, **SCLK ≤ 60 MHz** (`spi_slave.rst`).
- **Camera interface (LCD_CAM DVP):** 8- or 16-bit parallel input on an external PCLK, **8-bit PCLK below 80 MHz recommended**
  (`camera_driver.rst`).

| Option | How | Parts | Can | Cannot / risk |
|---|---|---|---|---|
| S1. I2S as the ADC sequencer | I2S master in PCM-short format: BCLK → ADC SCLK, WS pulse → CNV, data → I2S in | ADC(s) + front end | No second programmable part | **Not chosen (owner): I2S has been fiddly in practice and ≈ 32 MHz BCLK is pushing it** |
| **S2. STM32G4 as the analog and real-time front end (owner's choice 2026-12-07)** | See below | One STM32G474 (+ passives) | Native differential ADCs, on-chip PGAs, all channels in one chip | A second firmware (C) |
| S3. Parallel ADC into the camera interface | ADC clock = PCLK | Parallel ADC(s) | Gap-free | Pins; not chosen |
| C. Small FPGA (iCE40) | FPGA clocks the ADCs, drives and samples the card | FPGA + ADCs | Everything, coherent | Dropped (owner: not simple/cheap enough) |

### S2 in detail: STM32G474 (datasheet DS12288 Rev 6, `datasheets/stm32g474.pdf`)
- **ADCs:** 5 × 12-bit SAR, **4 MS/s** at full resolution, **single-ended and differential inputs** (§3.18). Differential, at 4 MS/s:
  ENOB 10.8–10.9 bits, SNR 67–69 dB (Table 68). Hardware oversampling gives up to 16 bit at lower rates. The input range is
  0 … VREF+ (≤ 3.6 V), set by an external reference pin or the internal VREFBUF (2.048 / 2.5 / 2.9 V).
  **Note: 12-bit resolution but about 11 effective bits**, which meets the owner's ≥ 12-bit minimum in resolution only.
- **Op-amps:** 6, rail-to-rail, **GBW 13 MHz typ (7 min), slew 6.5 V/µs typ** (Table 80). **PGA** gains 2/4/8/16/32/64 or
  −1 … −63 with internal resistors, gain error ≤ ±1–2 % (Table 80), all terminals accessible (§3.22). Bandwidth ≈ GBW / noise gain:
  ×8 ≈ 1.6 MHz, ×16 ≈ 0.8 MHz. Full swing (3 Vpp) becomes slew-limited above ≈ 0.7 MHz (arithmetic). Fine for bench IF tests.
- **Also on chip:** DMA, timers incl. a high-resolution timer, comparators, DACs (a DAC can supply the mid-scale bias), Quad-SPI
  master, 4–48 MHz crystal oscillator, 170 MHz core. Packages from LQFP48.

**Proposed partition:**
- **STM32G474 = everything real-time.** Card SPI, I²C and GPIO0–5; TRIG and TX_MUTE from one timer, with **the same timer
  triggering the ADC conversions, so samples are locked to the chirps** within the STM32; IF capture; rail capture; rail enables and
  gain switches.
- **ESP32-S3 = network bridge.** Wi-Fi/serial to the PC, a command channel and the data stream to/from the STM32, PSRAM for bursts.
  It can also update the STM32 firmware through the STM32's ROM bootloader (BOOT0, NRST, UART), so no ST-Link is needed in use.

**Channel plan (sketch, to verify against the pin-out tables):**
- IF1 → ADC1, IF2 → ADC2, sampled together on one timer trigger. AUX → ADC3 directly (a spare channel exists, so no jumper is
  needed).
- Rail channels on ADC4/ADC5 at ≥ 10 kHz.
- **Front end per IF pair:** AC coupling of both legs (they sit at ≈ 5 V) and re-bias to VREF/2 (DAC or divider). Then either:
  - **×1:** straight into an ADC differential input pair, needing a buffer per leg because of the SAR's sampling kickback at 4 MS/s;
  - **gain:** two on-chip PGAs of equal gain, one per leg, into the ADC differential pair. Their gain matching (±1–2 %) limits
    common-mode rejection to ≈ 35–40 dB, adequate because IF_N is the card's quiet reference node.

  Which op-amp outputs reach which ADC pins, and whether 2 IF pairs × 2 PGAs + AUX + rail amplifiers fit the 6 op-amps, needs
  checking in the reference manual and pin-out. External amplifiers fill any gap.
- **Anti-alias:** RC at the ADC inputs plus the card's own 4.8 MHz RC LPF. At 4 MS/s, aliasing from 2–4.8 MHz is only partly
  suppressed; acceptable for the bench, or sample at 4 MS/s and decimate in the STM32 or on the PC.

**STM32 → ESP32 link (the main item to prototype):**
- Rates: IF1 + IF2 at 2 MS/s × 12 bit packed = 48 Mbit/s; at 4 MS/s 96 Mbit/s; plus AUX.
- The ESP32-S3 SPI slave takes ≤ 60 MHz with DMA, also into PSRAM (ESP-IDF `spi_slave.rst`; `spi_slave_hd` supports long segmented
  DMA transfers). One STM32 SPI lane at ≈ 40 MHz (UNVERIFIED STM32 limit) carries 2 ch × 2 MS/s × 12 bit (48 Mbit/s) only
  marginally.
- **Quad SPI works on paper and is the recommended link (agent, 2026-12-07):**
  - The ESP32-S3 SPI slave HD mode has a flash-like frame: 8-bit command, 8-bit address, 8 dummy bits, then data (ESP Serial
    Slave Link, `spi_slave_hd_protocol.md`). It supports DOUT/DIO/QOUT/QIO/QPI. QIO = command on 1 line, address and data on 4 lines,
    4 dummy cycles. Write DMA in QIO = command 0xA3, then `WR_DONE` (0x07) after each segment. Long segmented DMA transfers go
    straight into PSRAM.
  - The STM32G474 QUADSPI is a flash master whose instruction, address, alternate, dummy and data phases are each programmable in
    length and line count (single/dual/quad, SDR/DDR) (DS12288 §3.38). Clock up to 50 MHz at 15 pF (Table 108). It can generate
    exactly that frame in indirect write mode.
  - ESP32-S3 slave SCLK ≤ 60 MHz (`spi_slave.rst`) → **≈ 40 MHz × 4 lines = 160 Mbit/s raw**: covers IF1 + IF2 + AUX at 2 MS/s
    × 16 bit (96 Mbit/s), or IF1 + IF2 at 4 MS/s × 16 bit (128 Mbit/s) with little margin.
  - Pins: CLK, CS, IO0–3 (6) + a data-ready line.
  - Caveats: the slave's DMA into PSRAM shares the PSRAM bus bandwidth, and data is lost if it is exceeded (`spi_slave_hd.rst`); the
    slave HD driver's per-segment overhead and the STM32 QUADSPI pins in LQFP64 are still to check (UNVERIFIED).
- Fallbacks: two plain SPI lanes in parallel; bursts limited by the STM32's 128 KB SRAM (≈ 16 ms ≈ 80 chirps at 2 ch × 2 MS/s ×
  16 bit); decimation in the STM32.
- **Prototype on a Nucleo-G474RE (or a cheap G474 board) + a DevKitC-1 before the PCB.**

**Agent's recommendation within S2:** STM32G474 in LQFP64 (enough I/O for the card, 3 IF pairs, 5 rail channels, the ESP32 link and
SWD; count to be checked), the partition above, and the link as quad SPI (STM32 QUADSPI master → ESP32 SPI slave HD in QIO mode). Fall back to two SPI lanes or STM32-SRAM
bursts if the prototype shows the ESP32 slave cannot keep up.

## 6. Clock source and REF drive
**Owner (2026-12-06): a cheap off-the-shelf 100 MHz oscillator; the CCHD-950 (≈ €20) is too expensive; no jitter or noise
measurements with this board.**

- **A generic 100 MHz 3.3 V CMOS crystal oscillator** (3225 or 5032 package, ±25–50 ppm, any brand; typically well under €1,
  UNVERIFIED) → passive pseudo-differential network to REF (100 nF + 100 Ω per leg, REF_N leg to GND): ≈ 1.1 Vpp differential at
  OSCin, inside 0.5–2.8 Vpp (LMX2491 p. 5).
- Its slower edges (vs the 3 V/ns recommendation) and its higher jitter only raise the LO's noise floor, which this board does not
  measure.
- ±50 ppm is ±290 kHz at 5.8 GHz, harmless against the 25 MHz margins to the ISM band edges.
- Nothing else needs this clock: TRIG and the ADC run from the STM32's crystal (4–48 MHz input, so it cannot take the 100 MHz). Capture
  is locked to the chirps but not to REF, which is accepted (no Doppler or jitter work on this board).
- Plus a DNP SMA input for an external reference, and an oscillator enable from the firmware.

## 7. Pin budget (option S2)
- **ESP32-S3:**
  - link to the STM32: quad SPI slave (CLK, CS, IO0–3) 6 pins;
  - data-ready / handshake: 1–2;
  - STM32 BOOT0, NRST, UART for firmware updates: 4;
  - spare GPIO.

  That is ≈ 11–12 of ≈ 25 clean pins.
- **STM32G474 (LQFP64, I/O count to check in the pin-out):**
  - card digital, all direct: SPI 5, I²C 2, GPIO0–5, PGOOD, PRSNT_N: 15;
  - analog: IF1 ± 2, IF2 ± 2, AUX ± 2, plus PGA feedback/output pins as needed, rail channels 5;
  - ESP32 link (QUADSPI) 6 + handshake;
  - rail enables 2, gain switches;
  - oscillator enable 1;
  - SWD 2, crystal 2.

  No I²C expander is needed: every card pin is sampled directly, with timer-capture timestamps on the timing pins.

## 8. Not covered
- Full-rate 8-channel AFE capture.
- The carrier's buck-sync spur environment.
- Two RF cards at once.
- RF measurements: gain, match, Tx power, phase noise.
- An RF card's IF chain needs ≈ +10 dBm LO at 5.8 GHz: from an LO card on a second mini-carrier (the HackRF's output there is too
  low, UNVERIFIED).

## 8a. Consequences of the 2026-12-07 decisions (agent)
**Shared logic signals (STM32 + ESP32 on every card pin).**
- Each card net reaches both MCUs through its own series resistor (≈ 100–330 Ω, value at schematic time; the card has its own 100 Ω
  series). A firmware mistake where both drive then costs only a few mA, not a short.
- Ownership per pin is set by a command, and only one side enables its output; the other leaves its pin as an input and can read
  it.
- Default after reset: both high-Z, so the card pulls hold.

**STM32 family (owner asked which series):** G4 is the right one: the only mainstream STM32 series with 4 MS/s ADCs with native
differential inputs, PGA op-amps, a filter accelerator (FMAC, for the decimation FIR) and, on the larger parts, QUADSPI. Variants
(from ST's CMSIS device headers, `cmsis-device-g4`):

| Part | ADCs | Op-amps | QUADSPI | Fit |
|---|---|---|---|---|
| G431 / G441 | 2 | 3 | no | **Prototype:** IF1 + IF2 simultaneous, PGA ×8, FMAC decimation, single-lane SPI to the ESP32 (enough for decimated data). Not for the final board (no QUADSPI, no ADC for AUX/rails) |
| G491 / G4A1 | 3 | 4 | yes | Final board possible (NUCLEO-G491RE in stock): ADC1 = IF1, ADC2 = IF2 (continuous 4 MS/s); **ADC3 runs an interleaved scan AUX, rail 1, AUX, rail 2, … AUX, rail 5 → AUX at 2 MS/s evenly spaced, each rail channel at 400 kS/s** (averaged down in the STM32). The 4 op-amps are the PGAs of the two IF pairs; AUX unamplified (on the RF card AUX is DNP). Has QUADSPI, so a NUCLEO-G491RE also prototypes the real quad link |
| **G473 / G474** | 5 | 6 | yes | **Final board, recommended (chips available, owner 2026-12-07):** AUX on its own ADC at 4 MS/s with its own PGAs: IF1, IF2, AUX on ADC1–3, rails on ADC4/5. G473 = G474 without the high-resolution timer (not needed) |

Other series, briefly: the F3 is the older generation of the same idea; the L4 has fewer analog extras; the H7 has 16-bit ADCs but
is much more complex and costly. Not recommended here.

**Prototype plan (owner, 2026-12-07: the purpose is the quad-SPI throughput):**
- **Two DevKitC-1:** one as QIO master (standing in for the STM32 QUADSPI), one as SPI slave HD writing into PSRAM with Wi-Fi active.
  This tests the actual risk, the ESP32 side. No purchase needed.
- Optional: a NUCLEO-G491RE as the real master (same QUADSPI peripheral as the G473/G474; the G431KB has none) and an early look at the
  ADC/PGA with a test tone. G473/G474 Nucleos are hard to get; the chips are available.

**Gain ×8 → ×16 is a register write, not a component change:** the G4 PGA's gain resistors are internal (×2 … ×64, DS12288 Table 80).
With external amplifiers it would be a resistor change.

**4 MS/s + processing in the STM32:** the STM32 can low-pass and decimate with its FMAC (e.g. /2 → 2 MS/s or /4 → 1 MS/s, also
gaining resolution) and pack or losslessly compress before sending. At the full 4 MS/s, IF1 + IF2 raw is 128 Mbit/s (quad link
limit); decimated /2 it is 64 Mbit/s.

**Power, 12 V input (owner's brief + agent's numbers):**
- Input as on the carrier (`CARRIER_DESIGN_INPUT.md` rev 0.4.4/0.4.5): barrel jack + terminal block → SMBJ15A TVS + 100 µF/35 V bulk →
  TPS25921A eFuse (OVP 15.3 V, ILIM set for the board). The card's 12V gets the carrier's per-slot LC filter (ferrite + 10 µH + 10 µF
  ‖ 47 µF).
- **Loads (UNVERIFIED estimates):** DevKitC-1 ≈ 0.15–0.25 A average from 5 V, peaks ≈ 0.5 A during Wi-Fi transmit (its own LDO makes
  3.3 V, so its whole current flows from 5 V); STM32 + front end + XO ≈ 0.1 A at 3.3 V.
- **A 78xx-style 5 V regulator straight from 12 V dissipates too much:** (12 − 5) × 0.3 A ≈ 2.1 W average, ≈ 3.5 W peak, about 130 °C
  rise in SOT-223 (≈ 60 °C/W).
- **Proposal: one buck 12 V → ≈ 7.5 V** (the LM53603 family as on the carrier, or a simpler buck) feeding:
  - the TPS7A47 for the adjustable 6V5 (≈ 6.0–7.0 V; dropout ≤ 0.45 V, TPS7A47 p. 6);
  - a 5 V linear regulator for the DevKit, (7.5 − 5) × 0.3 A ≈ 0.75 W (DPAK/SOT-223 with copper);
  - then 3.3 V from 5 V: a simple LDO for the digital side (e.g. the carrier's MCP1703A, ≈ 0.17 W) and a separate low-noise LDO for
    VDDA/VREF+ and the front end.

  Only one switcher on the board, and the card's 6V5 still passes a low-noise LDO.
- **Card rails:** 6V5 after the TPS7A47 through a TPS25921A (enable, limit) and the 50 mΩ shunt. Card 12V through a switch and the 1 Ω
  shunt. A lower-current switch is fine for the card 12V; the TPS25921A's 0.4 A minimum limit is coarse there.
- **Adjustable 6V5:** set by the STM32 (a DAC output into the TPS7A47 feedback node through a resistor, or a digital potentiometer;
  agent to work out with the TPS7A47 datasheet) or by a trimmer. The firmware route allows headroom sweeps.

**Firmware environment (agent's proposal, owner prefers PlatformIO/pioarduino):**
- **ESP32-S3:** pioarduino (Arduino core on ESP-IDF) in PlatformIO. Arduino for Wi-Fi/TCP/serial; ESP-IDF drivers (`spi_slave_hd`,
  PSRAM allocation) called directly where the Arduino API stops.
- **STM32G4:** PlatformIO `ststm32` with the STM32Cube HAL/LL framework (ADC dual mode, DMA, OPAMP, FMAC, QUADSPI are all there).
  STM32duino adds little for this.
- Installs: PlatformIO Core from Homebrew (formula `platformio`, 6.2.0 stable, checked 2026-12-07); everything else is fetched by PlatformIO into its own folder,
  pinned in `platformio.ini`. Asked per tool before installing.
- Agent writes both firmwares and the host transport.

## 9. Open points for the owner
1. **Final STM32:** G473 (recommended; chips available) or G474/G491; chip stock at the assembler matters, not the Nucleo's. Package LQFP64 (pin count to check against §7 with the shared logic signals).
2. **6V5 adjustment:** firmware-set (DAC into the TPS7A47 feedback, sweeps possible) or a trimmer.
3. **Buck for the 7.5 V rail:** LM53603 family as on the carrier (known part, 3 A) or a simpler/cheaper buck.
4. **Firmware frameworks** as proposed in §8a (pioarduino + ESP-IDF calls; PlatformIO + STM32Cube HAL/LL), and permission to install
   PlatformIO Core from Homebrew.
5. **Next step:** a `design/MINI_CARRIER_DESIGN_INPUT.md` (the decided design, as for the other boards) with parts chosen and
   datasheets fetched, then the generator for `hw/radar_minicarrier`. In parallel: prototype firmware for the NUCLEO-G431KB and the
   two-DevKit quad-SPI test once the boards are there.

Datasheets / documents still needed:
- the STM32G4 reference manual RM0440 (op-amp ↔ ADC routing, ADC dual mode, SPI limits);
- the ESP32-S3 technical reference manual (SPI slave quad mode, PSRAM DMA throughput);
- the DevKitC-1 v1.1 schematic;
- current-sense amplifiers if the PGAs run out.

Already local: `stm32g474.pdf` (DS12288 Rev 6, added 2026-12-07), `lmx2491.pdf`, `tps25921a.pdf`, `tps7a47.pdf`, `lm53602.pdf`.
