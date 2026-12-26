# Carrier bring-up plan (first power-up, board 1)

Draft 2026-11-11, updated 2026-12-05 for the ordered boards (rev 0.4.42; the silk ID still reads rev 0.4.39) (agent, for the owner's review). Values from `CARRIER_DESIGN_INPUT.md` (§3, §3a, §4, §5, §10) and the schematic netlist; currents marked "est." are estimates, not measurements. Equipment: current-limited bench supply, DMM, oscilloscope, HackRF One, calipers or feeler gauges; a function generator helps in step 7.

Each step: do it, record the numbers in the table at the end, stop on a failure. The cards (J1–J3) stay unplugged until step 8.

## −1. i9 on Colorlight's own board (before it touches the carrier)
- Power the i9 on the Colorlight carrier bought with it (2026-12-03): check it boots its factory image and, if the Colorlight board has a JTAG/USB path, that `openFPGALoader --detect` reports the LFE5U-45F.
- The board bought is the **Colorlight i5 development board** (schematic `datasheets/ecp5/colorlight/i5-i9-extboard.pdf`): JTAG and UART through its STM32F103 (DAPLink, CMSIS-DAP), no Ethernet jacks; the module's MDI pairs only reach the 30-pin header P1.
- **Optional Ethernet test (G2, PHY index, 40 MB/s stream) with the spare RJMG201K21120FR wired to P1.** **Colorlight numbers P1 around the connector** (1–15 along one row, 30–16 back along the other, so their pin 30 sits beside pin 1), **not in the usual odd/even zigzag**. Standard numbering below (pin 1 = square pad, at the HDMI end; odd pins in the row with pin 1), Colorlight's numbers in brackets. Cross-checked against kazkojima/colorlight-i5-tips `i5ether` (its J1 mates face to face: their row r = row 16 − r here, all 16 signals land on matching pairs). ETH1 = SODIMM 15–35 odd = the carrier's J20 PHY, so the PHY index found here holds for the carrier.

  | Magjack | Signal | P1 standard (Colorlight) |
  |---|---|---|
  | P2 / P3 TD1+/− | ETH1 pair 1 P/N | 7 / 5 (4 / 3) |
  | P4 / P5 TD2+/− | ETH1 pair 2 P/N | 1 / 3 (1 / 2) |
  | P7 / P8 TD3+/− | ETH1 pair 3 P/N | 8 / 6 (27 / 28) |
  | P9 / P10 TD4+/− | ETH1 pair 4 P/N | 2 / 4 (30 / 29) |
  | P1 GND | GND | 9 or 10 (5, 26) |
  | P6 TCT | 100 nF to GND only (as the carrier) | — |

  Other P1 pins (standard): GND 9, 10, 16, 27, 28; 3V3 11, 12, 29, 30; 5 V 15; NC 13, 14, 17, 18; ETH2 pair 1 P/N 19/21, pair 2 25/23, pair 3 20/22, pair 4 26/24. Before soldering, check 5 V on pin 15 and 3V3 on 11/12. Pairs twisted and short (< 5 cm); if 1000BASE-T does not link, force 100 Mb/s (register access works, the 40 MB/s stream does not).
- **Results (2026-12-18, owner + agent):** `openFPGALoader -c cmsisdap --detect` sees the LFE5U-45F; **bank VCCIO 3.3 V** (DMM on P5 std 30 = FPGA UART TX J17, idle high), the carrier's assumption holds; G0 over the DAPLink UART (`--ext-uart serial`, `info`, 256/256 scratch writes); **Ethernet: LiteX PHY index 1 = ETH1 = SODIMM 15–35 = carrier J20**, needs `tx_delay=0` (fixed in `soc.py`); Etherbone `info`/`link` OK; stream through a router to a Mac on Wi-Fi: 0 lost up to 20 MB/s, 30 of ~180 000 lost at 40 MB/s, 48 MB/s received at `--rate 0` (the Wi-Fi limit). **Wired (Mac on a USB 1000BASE-T adapter, same router): 40 MB/s for 10 s, 0 lost of 366 000; board maximum = line rate** (sent-packet counter over 5 s: 112 000 pkt/s = 114.9 MB/s payload at 256 words, 81 300 pkt/s = 117.7 MB/s at 362 words; the Mac's NIC received all of the 362-word packets but only ~87 000 pkt/s of the 256-word ones, a host packet-rate limit). Above ~40 MB/s `stream-test`'s Python receiver falls behind, so it under-reports; measure the maximum from `udp_packets` instead. LEDs: both blink with traffic (owner). **1 h soak at 40 MB/s (2026-12-18):** board sent 105 389 231 packets, Mac NIC received them all (count incl. other traffic 105 473 746) with **0 input (CRC) errors and 0 payload errors**; the Python receiver lost 2826 in three bursts (min 7, 12, 31) after the NIC, consistent with socket-buffer overflow on the Mac (the counter `netstat -s -p udp` "dropped due to full socket buffers" was not snapshotted at the start, so not proven). **Boot from flash:** factory flash backed up (SHA-256 fd090a1a…6141c9; the owner deleted the backup afterwards: not needed, Colorlight's image at 0x400000 is untouched), our bitstream written at offset 0 (after a separate `--unprotect-flash`, `gw/README.md`), verified; after a module power cycle it boots, answers ping/Etherbone and streams 40 MB/s with 0 lost, no JTAG.
- ~~**Measure the bank VCCIO**~~ done: 3.3 V (results above); the carrier's level shifting and pull-ups hold.

## 0. Before power
- Snap off JLC's 5 mm V-cut rails before fitting the magjack and the cards.
- **J62 pogo height:** with the i9 latched in J10 (unpowered), measure the gap between the carrier surface and the module's JTAG pads (J27/J30/J31/J32). Harwin P70-1010045R works at 3.7–4.2 mm compressed (free 5.0 mm); the 3.7–4.0 mm estimate is UNVERIFIED. Solder J62 only if the gap fits; otherwise choose another height from the Harwin table. Take the module out again for steps 1–3.
- Visual inspection under magnification: U81 (LM53603 HTSSOP: check the leads sit on their pads and the exposed pad is soldered; footprint corrected in rev 0.4.41, the pins no longer reach the exposed-pad opening), U96 (AFE5801 QFN-64), U95 (AD9508), U84–U86 (TPS62913 QFN), J10 (SODIMM, 0.6 mm pitch), U60 (FT2232HL).
- Owner-fitted parts in place (`hw/A-smp_owner_parts.csv`, carrier columns; `hw/radar_carrier/jlc.toml` excludes them from JLC): Y95 CCHD-950 XO, J20 magjack, U93 TPS25921A (or the bypass R805, never both: without U93 there is no over-voltage protection, so set the supply OVP to 15.5 V), orange LEDs D60/D502, C817–C820 22 µF/25 V, C840 / C850 47 µF 1210, C73 3.3 µF, C816 120 pF C0G, R811 3.3 Ω, R813/R847 18.2 kΩ, R819/R854 22.1 kΩ, R872 47.5 kΩ, electrolytics C13/C23/C33, C800/C882, C883, sockets J1–J3, barrel jack J80 and/or terminal J81, SW501 (a button from the owner's stock). Check the 1 % resistor values twice: they set the buck output voltages and the eFuse limits.
- Resistance to GND with the DMM (no part should read near 0 Ω): 12V_RAW, 12V_PROT, +6V5, B5_OUT/+5V0, B3_OUT/+3V8, B2_OUT/+2V4, +3V3_AON, +3V3_D, +3V3_A, +3V3_CLK, +1V8_A, +1V8_D, +12V (slot side of R816). Readings on the LDO outputs settle slowly (capacitors charging); a short reads < 1 Ω immediately.
- i9 module **not** in the socket.

## 1. 12 V input and eFuse (no i9)
- Supply 12.0 V, current limit 0.3 A. Ramp up slowly from 0 V.
- Expect: 12V_PROT appears at about 9 V (U93 UVLO 9.0 V); slow ramp, ~5.6 ms (C_SS 2.2 nF).
- Optional OVP check: raise to 15.5 V with the limit still at 0.3 A; 12V_PROT should drop out between 14.9 and 15.7 V. Do not exceed 16 V (TPS62913 17 V recommended, MCP1703 16 V operating).
- Input current without the i9: est. 0.1–0.2 A (AFE and clocks run with no FPGA; slots unloaded).

## 2. Rails (no i9)
DMM at the output capacitors; links R845 (5V0), R849 (3V8), R853 (2V4) are the per-buck current-sense points (lift one end and bridge with the ammeter to measure).

| Rail | Source | Expected | Notes |
|---|---|---|---|
| +3V3_AON | U83 MCP1703 (12V_PROT) | 3.30 V | Pull-ups for the buck SYNC nets |
| +6V5 | U81 LM53603 | 6.5 V | Unloaded until the cards are fitted |
| +5V0 | U84 TPS62913 | 4.99 V | Unloaded without the i9 except 3V3_D |
| +3V8 | U85 TPS62913 | 3.79 V | |
| +2V4 | U86 TPS62913 | 2.40 V | |
| +3V3_D | U92 MCP1703 (5V0) | 3.30 V | FT2232H, logic |
| +3V3_A | U89 TPS7A94 | 3.3 V | AFE AVDD3 |
| +3V3_CLK | U87 TPS7A94 | 3.3 V | AD9508; XO through FB950 |
| +1V8_A | U90 TPS7A94 | 1.8 V | AFE AVDD18 |
| +1V8_D | U91 TPS7A94 | 1.8 V | AFE DVDD18 |
| +12V (slots) | 12V_PROT through R816 | ≈ supply | |

- PG_ALL high → green LED D501 on.
- Switching frequencies (scope on each SW node, no FPGA so no SYNC): LM53603 free-runs at ~2.1 MHz (LM_SYNC held low by R814/R818); the three TPS62913 run on their internal 2.2 MHz (BUCK_SYNC held high by R841/R817).
- Ripple at each buck's second-stage output and at the LDO outputs (scope, 20 MHz BW limit, short ground spring).
- Start-up order on the scope (12V_PROT, +6V5, +3V3_AON, +5V0, +3V3_CLK): matches §3 "12 V → eFuse → LM53603 → 3V3_AON → TPS62913s → LDOs".
- Currents: 3V8 link (R849) carries AVDD3 + AD9508 + XO + LDO ground currents; 2V4 link (R853) carries AVDD18 + DVDD18 + ground currents. These give the open AFE 3.3 V / 1.8 V split (design input §12). The AFE is powered (PDN held low by R1017) but not reset or configured, so these are not yet the operating currents.

## 3. Clocks (no i9)
- AD9508 RESET is held high by R964 (no FPGA), so the outputs should run ~20 ms after power-up.
- 100 MHz at the U.FL REF OUT P/N (J96/J97; AD9508 OUT3, 100 Ω R963 across the pair): scope each leg (LVDS, ~350 mV swing around ~1.2 V).
- 25 MHz at the AFE clock termination R961 (OUT1) and at R962's position for SYSCLK25 (OUT2, R962 DNP: the i9's internal termination does the job, so without the module the pair is unterminated).
- 100 MHz REF on J3 pins 27/28 (OUT0; unterminated without the LO card).
- Optional: HackRF One on a U.FL leg (through an attenuator) for a coarse look at the 100 MHz and its harmonics; the HackRF's own reference limits any phase-noise reading.

## 4. i9 module, JTAG and Ethernet
- Power off, insert the i9 (latches), supply limit 0.8 A. Expected input current with the i9: est. 0.4–0.5 A (i9 ≈ 0.65 A at 5 V through an ~85–90 % buck, UNVERIFIED).
- +5V0 under load; module LEDs/boot from its own flash (factory image) if present.
- JTAG through the FT2232H (USB-C J60, pogo landing J62 to the module's J27/J30/J31/J32 pads; J61 Digilent header as the alternative): `openFPGALoader --detect` should report the LFE5U-45F.
- Confirm the bank VCCIO measured in step −1 on the carrier: logic high on an FPGA output, e.g. LED_USR0/1 driven high by a test bitstream.
- **G0 gateware** (`gw/README.md`): `gw/build.py --build --load`, then `python -m radarhost --port <FT2232H channel B> info` (magic, git hash), `link` (256 scratch writes), `leds 1 1`, `status` (button, PG_ALL). Module LED blinks at 1 Hz.
- **With the factory image (or any bitstream that leaves pin J19 unused) the AD9508 outputs are probably static:** AD9508 SYNC has only its internal 24 kΩ pull-up (datasheet pin 20, VIH 2.0 V), the unconfigured ECP5 pin pulls down with 30–150 µA (reads high only below ~54 µA). Expected, not a fault: the G0 bitstream releases SYNC (PULLMODE=NONE) and the clocks resume; check 25/100 MHz again after loading it.
- **EN/SYNC margin during configuration (UNVERIFIED, check here):** R817 10 kΩ pull-up against the same 30–150 µA pull-down leaves 3.3 V − 10 kΩ × I at the 74LVC1G07 input: 2.55 V at 75 µA, but 1.8 V at 150 µA, below its VIH of 2.0 V (VCC 3–3.6 V, from memory: datasheet not in `datasheets/`, UNVERIFIED), which would pull EN/SYNC low and shut the bucks that feed the i9 (≥ 10 µs low) while it configures. Scope U88 input and BUCK_SYNC during power-up with the i9 fitted: input ≥ 2.0 V and no buck restart. If it fails: R817 → 3.3 kΩ (2.8 V at 150 µA).
- Ethernet: link LEDs on J20 with a cable to a switch or straight to the PC (PC on 192.168.1.x, board 192.168.1.50). G2 gateware: `radarhost --ip 192.168.1.50 info` (Etherbone; PHY index 1, the build default, drives J20: measured in step −1). Then `radarhost --ip 192.168.1.50 stream-test --dst <PC IP> --rate 40`: 0 lost, 0 payload errors at 40 MB/s (one face, `PROCESSING.md` §2); also try `--rate 0` for the maximum. Record the PHY index and the rates.

## 5. Gateware basics: buck SYNC and AD9508 reset
- Bitstream that generates 2.000 MHz (ECP5 PLL from SYSCLK25) on SYNC_TPS (pin 57) and SYNC_6V5 (pin 59): G1 gateware (`gw/radar_gw/clocking.py`). After loading, the sync is off (bucks on their own clocks): `radarhost clocks` must show `ref_locked`, `ref_active` and `ref_freq_hz` ≈ 100 000 000 (SYSCLK25 × 4 measured against the module oscillator, both ±tens of ppm); then `radarhost sync --tps 1 --v6v5 1`. Duty and phase are set in % (2 % steps; duty clamped 30–70 % TPS, 20–80 % LM53603; LM53603 edge 50 % = 180° after the TPS edge by default).
- Scope the SW nodes: all four bucks now at 2.000 MHz.
- **EN/SYNC duty at the farthest TPS62913** (45–55 % required; 1 kΩ pull-up R841 against ~30 pF est.): trim with `radarhost sync --duty-tps N` (no rebuild).
- AD9508 RESET pulse from the FPGA (pin 151, R400): `radarhost ad9508-reset 10` (timed from the i9's own oscillator, because SYSCLK25 stops for ≥ 20 ms). Scope SYNC_TPS meanwhile: it must go **high (idle) within ~1 µs** of SYSCLK25 stopping and resume the 2.000 MHz by itself once the clock returns (`clocks` again). Check that all AD9508 outputs return.

## 6. AFE5801 (SPI and LVDS)
- One command does the sequence below up to the lane report: `radarhost --ip 192.168.1.50 afe bringup --channels 1,8 --gain 13` (stops with the failing step named); `afe lanes` shows the receiver state afterwards.
- RESET pulse (positive, pin 57), then SPI at ≤ 5 MHz: write and read back a register (SDOUT through the SN74LV1T34/32 translator). G3 gateware + `host/radarhost/afe5801.py`: `AFE5801(regs).reset()`, `.write()` / `.read()` (readout via 0[1]), `.setup(coarse_gain=13)`.
- Register settings (`CARRIER_DESIGN_INPUT.md` §5): `LOW_FREQUENCY_NOISE_SUPPRESSION` 1[11] = 1 (owner, 2026-12-04), `FILTER_BW` 7[3:2] = 7.5 MHz, `STATIC_PGA` with COARSE_GAIN for +8 dB (sensitive) / +26 dB (robust); `INTERNAL_AC_COUPLING` 7[1] = 1 (DC-coupled; owner, 2026-12-26, step 7).
- LVDS patterns (register 2[15:13]: sync, deskew, ramp): lock the 6× DDR lanes with FCLK as the word boundary; check every lane with the ramp pattern. `host/radarhost/adc.py align()` searches offset / Q0-Q1 swap / bit order until `adc_deser_fclk` = 0xFC0 and all ramp error counters stay 0; if none works, step the per-lane delays (`adc_phy_delay`) and repeat. Record the settings. **Measured on board 1 (2026-12-25): LSB first, no Q0/Q1 swap; the word offset changes with every bitstream load, so run the alignment after each load.** **LSB first is the only mode (owner, 2026-12-26):** SLOS591D rev D's revision history deletes the MSB_FIRST register rows and description, and TI confirmed on E2E (thread 337218) that the AFE5801 does not support MSB-first output (Figure 1 still shows both).
- Power down the unused channels (registers 1 and 2) and measure the 2V4 and 3V8 currents again (operating currents, design input §12).
- SELF_TEST DC levels (7[8:7], SLOS591D p. 20: 01 = 100 mV, 11 = 150 mV) on the active channels. **Board 1 (2026-12-26): the order is reversed: 01 reads ≈160 mV, 11 ≈110 mV (input-referred at the nominal gain); 00 and 10 are off; register 7 reads back as written.**

## 7. Analog path with test tones
- Tone into U.FL TEST1 (ch1) or TEST8 (ch8): 20 kHz–1.5 MHz, well below 2 Vpp at the input. The HackRF transmits only from 1 MHz up (and its level is poorly defined), so a function generator is better here.
- Check frequency, level vs COARSE_GAIN steps (−5 dB + value), the 9.6 kHz coupling high-pass (3.3 nF, sweep below 20 kHz), noise floor with the input terminated, and the 2.000 MHz buck residue (should sit at zero Doppler once SYNC runs).
- **`INTERNAL_AC_COUPLING` decision (owner, 2026-12-04):** sweep 1 kHz–2 MHz into a test input with 7[1] = 1 (DC-coupled VGA) and 7[1] = 0 (AC-coupled). The difference is the AFE's internal high-pass, whose corner SLOS591D does not give (the transient model assumes 10 kHz, UNVERIFIED: put the measured corner into `TransientConfig.f_internal_hz`). Agent's lean: 1, unless the low-frequency noise is worse. **Decided 2026-12-26 (owner): 7[1] = 1, DC-coupled** (measured without a generator, see the step 7 table: with 0 the internal coupling rings at ~33 kHz and is noisier at 60 kHz–1.5 MHz); `afe5801.setup()` sets it.
- Tone into the J1/J2 IF pins (IF1_P/N at J1/J2 pins 31/32) to check the slot path to AFE ch7/ch5.
- G4 gateware: raw capture `adc.capture(regs)` (8 × 4096 samples, use Etherbone) for the tone checks; decimated stream with `udp_ctrl` bit 1 and `adc_ctrl` start.
- **Decimator check on hardware (the multipliers' internal-register mapping is UNVERIFIED in simulation, yosys ships no model):** take a raw capture with `adc_ctrl` start issued at the capture start, decimate it on the host with `sim/radarsim/fixedpoint.fir_decimate_fixed`, and compare sample by sample with the gateware's decimated stream: must be identical.

## 8. Cards
- One card at a time, LO first (J3): 6V5 and 12 V current against `LO_DESIGN_INPUT.md` §3.10 (0.27 / 0.32 A on 6V5), then the RF cards (`RF_DESIGN_INPUT.md` §4.8).
- 100 MHz REF on the LO card's OSCin; continue with the LO card's own bring-up.
- G5 gateware: `Slot(regs, 3).read_id()` (EEPROM layout v1 is a proposal, write it once with `write_id`), `load_profile(0x01)` (GPIO0 trigger, GPIO2 Tx mute from the timing, CE/gain off), `temperature()` (TMP117). `LMX2491(slot).start()`: POWERDOWN = 2, program with the ramp off, CE high, wait for lock (GPIO3), enable the ramp. Then `Board.chirp_timing()`: GPIO1 (ramp flag) must rise with every trigger and stay high 160 µs (scope GPIO0/GPIO1/Vtune). The Tx gain stage (GPIO4) stays off until the Tx output is terminated.
- RF cards are rev 0.3.9 (C201 4.7 nF, IF high-pass 29 kHz).

## 9. First leakage capture (LO + one RF card, chirping)
- TX OUT into a 50 Ω load first, then into the Tx antenna (EIRP ≤ 25 mW); Rx antenna on the RF card. GPIO2 mutes the Tx over the retrace and dwell (built behaviour).
- Capture raw ADC samples (before decimation) over whole chirps (`adc_cap_ctrl` = 3: the capture starts with the next chirp; `adc.capture(regs, ext_trigger=True)`), in both RF-card modes, and look at the **window start (12 µs)**: sim example 05 predicts ≤ −7.9 dBFS in sensitive mode at 50 dB isolation, worst leakage phase. Above about −3 dBFS, fall back to the options in `AFE_SELECTION.md` (carrier coupling 1 nF, Tx on through the retrace).
- From the same capture: the leakage beat frequency (→ leakage delay) and level (→ Tx/Rx isolation), and the mixer DC step with the Tx muted vs on (UNVERIFIED in the model).

## 10. Live operation (G6)
- With the LO chirping and the RF card(s) on J1/J2: `radarhost --ip … run --dst <PC IP> --frames 100`. Expect every
  frame `ok`, assembler `lost 0`, `tx_mismatch 0`, and board `udp_desync 0`, `drop False`.
- Then a known target: a corner reflector or a drone at a measured distance. The range reported should match it; record
  a few frames with `--record` for offline analysis in `sim/`.
- Bench channel order (AFE 7 = J1, AFE 5 = J2) and the sign of the azimuth: check with a target off boresight, then fix
  `--channels` or the calibration (`processing.cal_array`).

## Record
| Step | Quantity | Expected | Measured |
|---|---|---|---|
| −1 | i9 bank VCCIO (Colorlight board) | 3.3 V (assumed) | 3.3 V (DMM, 2026-12-18) |
| 0 | Module gap at J62 | 3.7–4.2 mm (P70-1010045R range) | ≈ 2.5 mm at the J62 end (owner, 2026-12-23): below the P70-1010045R working range; J62 soldered anyway, the module sits at a slight angle (≈ 3.5 mm at the far end); JTAG works |
| 1 | 12 V current, no i9 | est. 0.1–0.2 A | ≈ 120 mA at 12.0 V (board 1, 2026-12-23) |
| 1 | UVLO / OVP threshold | 9.0 V / 14.9–15.7 V | UVLO not recorded / OVP off at ≈ 15.4 V, back on at ≈ 15.1 V (2026-12-23) |
| 2 | Each rail voltage | table above | nominal (DMM): +2V4, +3V8, +5V0, +3V3_AON, +6V5, +3V3_A, +1V8_A, +1V8_D, +3V3_D, +3V3_CLK, +12V (slots); D501 on (2026-12-23) |
| 2 | 3V8 / 2V4 link current, no i9 | | |
| 2 | Buck free-run frequencies | 2.1 / 2.2 MHz | U81 ≈ 2.14 MHz, U85 ≈ 2.19 MHz; U84/U86 not yet. Ripple "minimal" on a hand-held scope; precise ripple and start-up order still to do (2026-12-23) |
| 3 | 100 / 25 MHz present | yes | SYSCLK25 (AD9508 OUT2) present: FPGA ref PLL locked, `ref_freq_hz` 99 999 200 (−8 ppm vs the module oscillator; 2026-12-23); OUT0/OUT1/OUT3 not checked directly |
| 4 | 12 V current with i9 | est. 0.4–0.5 A | not recorded. **Start-up deadlock with the module fitted** (board 1, 2026-12-23): bucks held off (U88.2 ≈ 1 V via the unpowered FPGA's bank-3 clamp, U88.4 0 V); bench fix: U88 VCC moved from +3V3_AON to +3V3_D (owner rework), all rails then nominal |
| 4 | i9 bank VCCIO | 3.3 V (assumed) | |
| 4 | LiteX PHY index of J20; stream at 40 MB/s / max | 0 or 1; 0 lost | PHY 1 (as measured in step −1); JTAG IDCODE 0x41112043 through J62, UART `link` 0/256, Etherbone `link` 0/256; over Wi-Fi 10 MB/s 0 lost, 20 MB/s 1 lost of 151 036 (2026-12-23); **wired to balha (1 Gbit/s, 2026-12-25): 20/30/35 MB/s 0 lost, 0 payload errors; 40 MB/s: NIC received every packet (no NIC drops), the Python receiver lost ≈ 10 % to socket-buffer overflow (host limit, not the link)** |
| 4 | U88 input during configuration (EN/SYNC margin) | ≥ 2.0 V, no buck restart | |
| 5 | `clk_ref_freq`; SYNC_TPS back to high after SYSCLK25 stops | 100 MHz; ≤ ~1 µs | `ref_freq_hz` 99 999 200, ref PLL locked (2026-12-25); sync and SYNC_TPS timing not yet (needs the scope) |
| 5 | AD9508 reset recovery (no scope, buck sync off) | clocks return, board keeps running | **Measured (2026-12-26):** 10 µs RESET pulse: `ref` lost within 0.25 ms, back and locked after 33.8 ms (datasheet: outputs stop ≈ 20 ms; plus ECP5 PLL lock), no reboot (uptime continuous), Etherbone and AFE SPI registers kept. **LVDS alignment lost** (FCLK 0xF03, all lanes in error): `align()` (all lanes on) and `setup()` again restore it (offset 10 → 2). Chirp timing restarts by itself at frame 0 (host assembler drops the new frames as late until restarted). **A reset during a stream leaves the streamer's chirp metadata one entry ahead of the data: every later run labels chirp k's data with chirp k−1's frame / chirp / Tx until the bitstream is reloaded** (orphaned words of the cut chirp were discarded, its metadata entry was not). **Fixed the same day** (owner's OK): the streamer drops one metadata entry per chirp start swallowed inside a chirp, and flushes both FIFOs while disabled; board 1 SRAM build: after a mid-stream reset every later run starts at frame 0 chirp 0 correctly labelled, decimator check 0 mismatches. SYNC_TPS behaviour during the reset still needs the scope |
| 5 | EN/SYNC duty at the farthest TPS62913 | 45–55 % | |
| 6 | AFE RESET, SPI, LVDS lanes | read-back OK; FCLK aligned; ramp on all 8 lanes | **Pass (2026-12-25, gateware with the receiver fix):** SPI read-back 0x1A5C OK; 25.0 M vectors/s; **bit order LSB first, swap 0**, aligned FCLK word 0x03F (0xFC0 bit-reversed); word offset differs per bitstream load (found by `align()` every time); ramp on all 8 lanes 0 errors over 10 s (250 M vectors per lane); `afe bringup --channels 1,8 --gain 13` passes on 5 loads; active ch1/ch8 idle words 0x009 / 0xFFB (open inputs). First try failed: per-lane capture counters out of step after every load (fixed in `afe.py`, one central counter with per-lane registered copies) and `align()` expecting 0xFC0 in LSB-first mode (fixed in `adc.py`) |
| 6 | 3V8 / 2V4 current, AFE configured (2 ch) | | |
| 6 | SELF_TEST DC levels, all 8 channels, COARSE_GAIN 5/9/13/17 | 100 mV (01), 150 mV (11) | **Done (2026-12-26):** step vs self-test off, input-referred at −5 dB + value: 01 155–167 mV, 11 105–114 mV, ratio 0.673–0.680 (2/3 = 0.667) on every channel and gain: the two codes are the other way round from SLOS591D (UNVERIFIED whether the datasheet or the part; register read-back matches the write, 10 = off as specified). Both levels ~0.6 dB above nominal (gain or level tolerance; cannot be separated without an external source). Channel spread 0.4 dB p-p, same at every gain (ch4/ch6 highest). Gain steps 3.87–4.03 dB per 4 codes (4 dB nominal). Off-state mean = the ADC offset with LFNS on, +9 to −5 LSB, stable |
| 7 | Decimator on hardware: raw capture decimated on the host vs the gateware stream | identical | **Pass (2026-12-26):** 8 single-chirp runs (4 × AFE ramp over the full 12-bit range incl. output saturation, 4 × noise, all 8 channels), 446 outputs × 8 ch each, 0 mismatches; first sample 299 or 300 samples after the chirp start (fixed within a run). First try: all outputs 0 (MULT18X18D SOURCEA/SOURCEB left open, fixed) and in one chirp a stale previous-run output forwarded first (run gating on the raw start, fixed with the decimator's `run_start`) |
| 7 | ADC noise baseline, no mezzanines, all 8 channels, 8 × 4096 raw samples per setting | ADC floor ~0.7 LSB rms | **Recorded (2026-12-26):** rms after removing DC and the fS/2 tone: +8 dB 0.69–0.78 LSB, +26 dB 1.07–1.58 LSB; 20 kHz–1.5 MHz: +8 dB 0.38–0.49 LSB (−71 dBFS), +26 dB 0.64–1.09 LSB (−67…−63 dBFS); ch1/ch8 lower at +26 dB (0.65 vs ~1.0 LSB; these two carry the U.FL test inputs, a different input network: likely the cause, not checked). Strongest component an fS/2 tone (12.500 MHz) of 0.2–21.6 LSB peak per channel, fixed sign pattern, gain-independent: the ADC offset chopped up by `LOW_FREQUENCY_NOISE_SUPPRESSION` (A/B: with 1[11] = 0 it falls to 0.01 LSB and a DC offset of −15…+16 LSB appears). The 128-tap symmetric FIR (type II) has an exact zero at fS/2, so it never reaches the stream. LFNS gains ~1 dB in band at +8 dB, nothing at +26 dB. No buck lines above −76 dBFS. Data and scripts: bench host, not in the repo |
| 7 | Gain step, HPF corner | −5 dB + value; 9.6 kHz | gain steps: see SELF_TEST row (internal source, 0…+12 dB); absolute gain and the HPF corner need a generator |
| 7 | AFE internal HPF corner (7[1] = 0) | not in SLOS591D (10 kHz assumed) | **Measured (2026-12-26), no generator:** SELF_TEST switched off (≈ 110 mV step) with the raw capture armed in the same instant. With 7[1] = 0 the response **rings**: damped 33 kHz (31.6–33.6) on all 8 channels, ζ ≈ 0.24, envelope τ ≈ 20 µs, i.e. the internal AC coupling acts like a second-order offset-servo loop (f_n ≈ 34 kHz, ≈ 8 m of beat frequency), not a first-order RC (assumption: linear, poles taken from a mode-switch transient). With 7[1] = 1 a clean step. Noise A/B, all 8 channels: DC coupling is lower at 60–300 kHz (+8 dB: 0.09 vs 0.28 LSB; +26 dB: 0.33 vs 0.70) and at 0.3–1.5 MHz at +26 dB (0.61 vs 0.76), slightly higher at 10–60 kHz (+26 dB: 0.20 vs 0.13; ch1/ch8 0.65 vs 0.27); offset with DC coupling up to ±60 LSB at +26 dB (±15 at +8 dB). Bonus: on ch1/ch8 (U.FL test-input network) the step settles with τ = 16.4–17.3 µs = the carrier's 3.3 nF into the AFE's 5 kΩ (16.5 µs, 9.6 kHz) |
| 9 | Raw level at the window start, sensitive / robust | ≤ −7.9 dBFS (50 dB isolation) | |
| 9 | Leakage beat frequency / level → isolation | 0.6–2 kHz / 50 dB assumed | |
| 10 | Live frames without cards (`run --no-process`, AFE 7/5 at +8 dB, open inputs) | every frame ok, lost 0 | **Partly (2026-12-26):** bench grid (256 × 200 µs, 35.7 MB/s payload): 31 % of the packets lost, all in balha's socket buffer (`UdpRcvbufErrors` = assembler lost; received + dropped = sent): the Python receiver is too slow, board side clean. Same grid at 300 µs (≈ 25 MB/s), 5 min: 3906 frames, 0 desync / out of range / late / Tx mismatch, 0.5 % packets lost (again all `UdpRcvbufErrors`, mostly in the first minutes, 3722 frames complete); decimated means and noise match the raw captures (ch5 +4.9, ch7 −5.0 LSB, 0.41 LSB rms). **Receiver fixed the same day** (owner's option A: zero-copy sample unpack, struct header parse, counter instead of `got.all()`, assembler moved into the receiver thread so only finished frames cross the queue; `feed` 21.4 → 8.4 µs per packet): bench grid 10 min, 18.0 M packets, **0 lost, 11 720 / 11 720 frames complete**, 81 % of one balha core; with live processing 60 s: 0 lost, 0 skipped, 28 ms mean / 42 ms max per frame (51.2 ms period). Open inputs: a few CFAR detections, all at 14.6 m (≈ 61 kHz beat), varying velocity. **Explained 2026-12-26: not a tone.** 14.6 m is range bin 10, the first cell the CFAR tests (2 guard + 8 training); `run` did not configure the AFE and processed AFE 7/5 in whatever state the previous test script had left (now `run` sets them up, `--gain`, `--keep-afe`). With AFE 7/5 set up: 120 frames at +8 and +26 dB, no detection at bin 10; 60 s live run 1172 frames, 0 lost, 119 scattered single-cell false alarms (≈ 12 dB, 0.10 per frame), none at bin 10. Raw spectra: no line near 61 kHz on AFE 2–7; AFE 1/8 (the U.FL TEST inputs, 5 kΩ / 3.3 nF) show a free-running ≈ 20 kHz line with harmonics (≈ 0.35 LSB rms at +26 dB, ≈ 9 µV at the input), unchanged with the stream on or off, with half-size packets and at a 300 µs grid: pickup on the open high-impedance inputs, not the board. NCI noise rises toward range bin 0 with DC coupling (+10 dB at bin 0, +1 dB at bin 10, +8 dB gain). **Decimator `overrun` flag (read True with nothing lost) fixed:** it latched on the normal one-cycle wait behind the jitter FIFO and cleared only at a run start; now it is FIFO overflow (a lost sample), cleared by `adc_clear` (test `gw/tests/test_jitter_feed.py`; board 1 SRAM build: decimator check 0 mismatches, overrun False through a 60 s live run). **Record/replay:** `run --record` (1172 frames, 183 MB per minute compressed) replayed offline through radarsim reproduces the live detections exactly; recordings now carry their AFE channels, gain, preset, chirp period and bitstream hash. Overnight soak 2026-12-26 21:00, 9 h (log on balha) |
