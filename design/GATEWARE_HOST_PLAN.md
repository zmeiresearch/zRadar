# Carrier gateware and host software: plan (2026-12-05)

One gateware and one host package serve both bring-up and operation. **Modes are runtime register settings, not separate builds**
(`PROCESSING.md` §4: always keep a raw-capture mode). A separate build only if resources ever force one.

## Decisions (owner, 2026-12-05)
- **Control from the PC** over Etherbone (UDP) and UARTbone (FT2232H channel B, works before Ethernet does). No soft CPU and no firmware;
  a CPU can be added later if a standalone boot (EEPROM profile load without a PC) is wanted. Safety does not depend on the FPGA
  (mezzanine pulls, LO Tx interlock, `MEZZ_INTERFACE.md` §4c/§4d).
- **LiteX/Migen throughout**, Verilog only for primitives or existing cores.
- **Layout:** `gw/` (gateware, LiteX target for the carrier), `host/` (Python package, imports `sim/radarsim` for processing); the packet
  format and register conventions in one shared document (`gw/README.md`, to be written with G2).
- **Toolchain:** Yosys, Project Trellis, openFPGALoader, Verilator from Homebrew; **OSS CAD Suite 2026-12-05 in `~/opt/oss-cad-suite`,
  not on PATH** (nextpnr-ecp5 is not in Homebrew; build scripts find it through `$OSS_CAD_SUITE`, default `~/opt/oss-cad-suite`).
  LiteX packages pinned in `gw/requirements.txt`, installed into `.venv`. Smoke test 2026-12-05: the stock litex-boards
  `colorlight_i5 --board i9 --revision 7.2 --cpu-type None --with-etherbone` builds (22 % LUT); nextpnr reports the RGMII RX domain
  at 58 MHz against 125 MHz (stock target, to be understood in G2).

## Architecture
- **Two clock domains.** Control (CSRs, SPI, I²C, buck SYNC, AD9508 reset) runs from the i9's own 25 MHz oscillator, because SYSCLK25
  stops for ≥ 20 ms during the AD9508 reset (`CARRIER_BRINGUP.md` §5). Capture, decimation and chirp timing run in the ADC domain
  (AFE DCLK/FCLK, from the AD9508), so the chirps stay locked to the sample clock (coherent Doppler). Crossings only through CSRs and FIFOs.
- **Gateware blocks** (each reused unchanged in operation):

| Block | Bring-up step | Operation |
|---|---|---|
| ID/version, LED_USR0/1, BTN_RESET_N, PG_ALL | 4 | same |
| 2.000 MHz SYNC_TPS / SYNC_6V5 with duty trim; AD9508 RESET pulse | 5 | same |
| SPI masters (AFE ≤ 5 MHz, one per slot), I²C per slot, per-slot GPIO with direction + source mux, high-Z until the PC loads a board profile | 6, 8 | same |
| LVDS RX: GDDRX1 centred, per-lane DELAYF, word alignment on FCLK, pattern checker with error counters (PC sweeps the delays) | 6 | alignment at start-up |
| Raw capture (25 MS/s, chirp-triggered) into EBR, later SDRAM (8 MB ≈ 80 ms of 2 ch) | 7, 9 | debugging, recording |
| ÷8 decimator, bit-exact against `sim/radarsim/fixedpoint.fir_decimate_fixed` (D16 `inside`) | 7 | main data path |
| Chirp/frame timing: LMX2491 TRIG (GPIO0), Tx mute (GPIO2), 12 µs ADC window, counters, Tx index | 9 | same |
| UDP streamer, one packet format with a source field (raw / decimated / test counter) | link test at 40 MB/s | same |
| Later build options: range FFT, then Doppler + CFAR (`PROCESSING.md` §4 steps 1–2) | — | raw mode stays |

- **Host package `host/`:** CSR access from the build's `csr.csv` (single source of the register map); drivers `afe5801`, `lmx2491`,
  `tmp117`, mezzanine EEPROM with board profiles (0x01 LO, 0x02 RF); UDP receiver (Python with large socket buffers first, C only if
  40 MB/s needs it), recorder (samples + metadata), replay into `radarsim.process_frame` (the live pipeline is the same code);
  bring-up scripts `host/bringup/stepN_*.py` that print expected vs measured for the `CARRIER_BRINGUP.md` record table.
- **Verification:** each datapath block simulated in Verilator against `sim/radarsim/vectors.py` exports before it goes to hardware.

## Phases
| Phase | Content | Hardware needed |
|---|---|---|
| G0 | carrier LiteX target (platform pins from `I9_SODIMM_ASSIGN.md`), UARTbone, ID, LEDs; host skeleton with CSR access | Colorlight's own i9 board (step −1) or the carrier |
| G1 | buck SYNC + AD9508 reset (step 5) | carrier |
| G2 | Etherbone + UDP streamer with a test-counter source; host receiver, throughput/loss at 40 MB/s; shared packet/register doc | Colorlight's board already |
| G3 | AFE SPI/RESET/PDN, LVDS RX + pattern checker, delay scan (step 6) | carrier |
| G4 | raw capture, decimator (step 7); host tone/spectrum scripts | carrier + function generator |
| G5 | slot SPI/I²C/GPIO profiles, LMX2491 ramp program, chirp timing, leakage capture vs sim example 05 (steps 8–9) | carrier + LO + RF card |
| G6 | continuous decimated streaming with frame headers into `radarsim` (operation) | full bench |

G0–G2 and the datapath simulations can be done before the carrier arrives.

**After G6: candidates, not decided (agent's suggestions 2026-12-06, owner to choose).** The suggested order is 1 now, 2 after
the first bench data, and 3–4 after bring-up.
1. Bench tools (host only): replay of `run --record` files through `radarsim`, live range-Doppler / detection display,
   raw-capture viewer for bring-up step 9 (window start, leakage beat and level).
   **Taken up in `design/UI_PLAN.md`** (2026-12-27: host service `radard` + browser bench page, phases U2–U3).
2. Channel calibration (host): gain/phase per channel from a known target or test tone, stored in the EEPROM calibration
   area (`MEZZ_INTERFACE.md` §3a bytes 16–255, format to decide), applied through `processing.cal_array`.
3. Standalone operation (gateware): a small soft CPU reads the EEPROMs, loads the profiles and sets up LO and AFE at power-up
   (revisits "no soft CPU for now").
4. Range FFT, then Doppler FFT in the FPGA (data-rate reduction for two faces, 16 channels; the simulator's fixed-point
   stages are the golden reference). Large, and only after the decimated path is validated on the bench.
5. Only if needed: 62.5 MHz gearbox in the Ethernet transmit path (timing), i9 variant as a mini-carrier controller.

## Status
- **G0–G5 written and simulated (2026-12-05/06), not yet on hardware.** G5: chirp/frame timing in `ref` (`timing.py`), three slots with SPI / I²C / GPIO source mux (`slots.py`), chirp-structured stream; host `slot.py` (profiles, EEPROM layout v1 per `MEZZ_INTERFACE.md` §3a, TMP117), `lmx2491.py` (ramp register image from SNAS711A), `Board.chirp_timing()`. Bitstream 57 % LUT, all domains 5/5 seeds (Ethernet +6.0 … +12.4 %). G0: platform from the netlist, UARTbone, `hk_`.
  G1: 2.000 MHz buck sync from SYSCLK25, fail-safe idle levels, AD9508 reset. G2: Etherbone + UDP streamer (format v1).
  G3: AFE SPI/RESET/PDN (`afe.py`), LVDS receiver (DELAYF + IDDRX1F, 24-bit window handed to `ref`, offset/swap/bit order/
  inversion and pattern checker in `ref`). G4: raw capture 8 × 4096 (`capture.py`), /8 decimator bit-exact with the
  simulator (`decimator.py`, 32 multipliers), decimated stream (source 2).
- Host: `radarhost` with UARTbone/Etherbone, Board (G0–G2), `afe5801.py`, `adc.py` (alignment search, capture readout,
  sample unpacking), `stream.py`.
- Tests (no hardware): 31 gateware/host tests incl. SoC over UARTbone, buck sync, streamer vs host parser, LiteEth patch
  equivalence, receiver alignment with an AFE serializer model, decimator bit-exact, capture readback.
- Carrier bitstream with G0–G4: 53 % LUT, 47 % MULT18X18D, 35 % EBR; all domains meet timing on 5/5 seeds except Ethernet,
  which depends on placement (seed retry in `build.py`). Ethernet timing study in `gw/README.md`.
- **Resolved on the i5 board (2026-12-18):** LiteX PHY index of J20 = 1 (with `tx_delay=0`); extension-board UART pins = `serial` (J17/H18).
- **Resolved on the i5 board (2026-12-18), throughput:** 40 MB/s with 0 lost to a wired PC; streamer reaches GbE line rate (117.7 MB/s payload at 362 words).
- **Open (bench):** AFE bit order; MULT18X18D
  register mapping (decimator compared with the host on a raw capture, CARRIER_BRINGUP step 7); LMX2491 settings (CPG,
  modulator order, dither) and the ramp on the LO card.
- **G6 written and tested without hardware (2026-12-06):** host-only. `frames.py` (receiver thread, frame assembler, hand-over to
  `radarsim.process_frame`), `Board.decimated_stream()`, CLI `run`; bring-up step 10. All G0–G6 phases are now waiting for hardware.
