# Processing Budget — FPGA and PC pipeline

Basis: 8 Rx channels per face (2 faces = 16), 2 Tx in TDM (16 virtual channels per face), 100 MHz chirp (160 µs active, 200 µs period), 256 chirps per 51.2 ms frame (~20 frames/s), AFE at 25 MS/s, 12 bit (AFE5801).

## 1. FPGA: Lattice LFE5U-45F-6 (Colorlight i9)

| Resource | Available | Notes |
|---|---|---|
| LUT4 | 44 k | |
| 18×18 multipliers | 72 | ~11 GMAC/s peak at 150 MHz |
| Block RAM (EBR) | 108 × 18 kbit = 1944 kbit | **Usually the tightest resource** |
| Distributed RAM | 351 kbit | |
| PLL / DLL | 4 / 4 | |
| Clocks (-6) | primary tree ≤ 303 MHz, edge clock ≤ 350 MHz | Fabric designs typically close at 100–150 MHz with nextpnr |
| On module | 8 MB SDRAM (32-bit), 2× GbE PHY, 8 MB flash | SDRAM can buffer frames (~1.6 MB per face per frame) |

### Tasks and estimated utilisation

| Block | LUT | MULT18 | EBR | Notes |
|---|---|---|---|---|
| LVDS RX + gearbox (per AFE: 8 lanes + FCLK + DCLK) | ~1.5 k | 0 | 2 | IDDRX2, DELAYF deskew, test-pattern alignment |
| Decimation 25 → 3.125 MS/s (÷8), 8 ch | ~3 k | 4–8 | 4 | CIC + compensation FIR, time-multiplexed |
| Chirp timing, SPI (AFE, PLL), timestamps, CSRs | ~1 k | 0 | 1 | |
| Soft CPU (VexRiscv, control only) | ~3 k | 0–4 | 8 | Optional; could be a state machine |
| LiteEth MAC + UDP streamer | ~4–5 k | 0 | 8–10 | RGMII |
| Packet FIFO (smooths Ethernet hiccups) | ~0.5 k | 0 | 16–29 | Or buffer in SDRAM |
| **One face, streaming only** | **~13 k (30 %)** | **≤ 12 (17 %)** | **~45 (42 %)** | |
| Optional range FFT (1024-pt streaming, 8 ch interleaved at 25 MS/s total) | +6–8 k | +16–24 | +30 | Halves the data, not needed initially |
| **Two faces on one i9, streaming only** | **~20 k (45 %)** | **~15 (21 %)** | **~70 (65 %)** | Fits |
| Two faces + FPGA range FFT | ~34 k | ~60 | ~130 ❌ | EBR overflow, so frame buffers must go to SDRAM, or use a second i9 |

**Decided: one Colorlight i9 (45F) per face** (bench: one; phase 1: two, sharing the 100 MHz reference and chirp trigger). **Verdict:** the 45F has ample capacity for the planned role (capture, decimate, stream), even for both faces at once. FFTs in the FPGA are an optimisation, not a requirement.

## 2. Data rates to the PC (16-bit samples, active ramp only)

| Option | Per channel | 8 ch (one face) | 16 ch (system) | Fits |
|---|---|---|---|---|
| ÷5 → 5 MS/s (Nyquist 600 m) | 8 MB/s | 64 MB/s | 128 MB/s | 2 GbE ports |
| **÷8 → 3.125 MS/s (Nyquist 375 m)** | **5 MB/s** | **40 MB/s** | **80 MB/s** | **1 GbE port** |
| FPGA range FFT, keep 0–300 m (200 complex bins) | 4 MB/s | 32 MB/s | 64 MB/s | 1 port |

**Decided: ÷8.** The 300 m beat (1.25 MHz) still leaves margin under the 1.56 MHz Nyquist. The decimation FIR needs ≥ 60 dB stopband above ~1.9 MHz so that strong clutter beyond 375 m doesn't alias into the 0–300 m range. **Alignment (owner, 2026-12-03, D16 in `sim/README.md`): the decimator uses no raw sample before the 12 µs ADC-window start** (PLL settling, `design/LO_DESIGN_INPUT.md` §3.2), so the filter's own length shortens the window: with one 128-tap FIR 446 outputs per chirp, 142.7 µs effective, 1.68 m (1.62 m if the filter reached back to 6.92 µs).

## 3. PC pipeline (per face, per frame)

| Stage | Cost | GFLOP/s per face |
|---|---|---|
| Range FFT (8 ch × 256 chirps × 1024-pt real) | 52 MFLOP | 1.0 |
| Static clutter removal (zero-Doppler notch / MTI) | negligible | — |
| Doppler FFT (16 virtual ch × 200 bins × 128-pt) | 14 MFLOP | 0.3 |
| Non-coherent channel sum + 2-D CA-CFAR (25.6 k cells) | ~1 MFLOP | < 0.1 |
| DBF / angle estimation, **detected cells only** (64 beams) | ~2 MFLOP | < 0.1 |
| *(DBF on every cell, for imaging/display)* | *210 MFLOP* | *4.1* |
| Tracking (Kalman + association, tens of detections) | negligible | — |
| Micro-Doppler classification per track (spectrogram + small classifier) | small | < 0.5 |

- **Total for both faces:** ~3 GFLOP/s with detect-then-beamform, ~11 GFLOP/s if DBF runs on all cells.
- **Memory:** a few frames of buffers, ~10–50 MB.
- **Latency target:** 1–2 frames (~100 ms).
- **Option after bring-up (owner, 2026-12-05): coherent detection.** Beamform every cell (coherent across the 8 Rx, non-coherent across the 2 Tx), then CFAR per beam, instead of CFAR on the non-coherent channel sum. No hardware change (common LO and sampling clock). Estimate (Albersheim, not simulated): the non-coherent sum of 16 channels costs ~3 dB at Pd 0.5 / Pfa 10⁻⁶, net gain after straddle, window and extra-cell losses ~1–2 dB; the larger benefit is spatial rejection of clutter and interference before the threshold. Costs: per-channel phase calibration becomes critical for detection, ~4× larger cube for CFAR (FPGA step 2 would no longer fit one 45F per face).

**Hardware:** any modern x86 mini-PC or desktop handles this on the CPU with NumPy/SciPy (vectorised; Numba/C++ for hot loops). No GPU is needed. A Raspberry Pi 5-class SBC is borderline for both faces, OK for the bench.

**Watch out for UDP ingest at 40–80 MB/s:** in Python, use large socket buffers and batched receives, or a small C/Rust receiver writing into a ring buffer. **Measured 2026-12-18 (MacBook, loopback replay of chirp-structured packets, `radarhost run` path):** one face (30 000 pkt/s at 320 words) 0 lost, `process_frame` 9.9 ms mean / 16 ms max per 51.2 ms frame (random data, no targets); two faces in one process (60 000 pkt/s) 0 packets lost but 74 of 586 frames skipped by the processing: one process per face. 1 h soak over the network at 40 MB/s: the Mac's socket dropped 2826 of 105 M packets in three bursts (NIC got all, 0 CRC errors), so a C/Rust receiver remains the fix if bursts matter.

## 4. Future evolution: what to move into the FPGA

| Step | FPGA adds | Output to host | Rate (per face) | Extra resources (per face) | Worth it? |
|---|---|---|---|---|---|
| 0 (now) | LVDS, ÷8 decimation, UDP | Raw decimated samples | 40 MB/s | — | Max flexibility while the algorithms evolve |
| 1 | Window + **range FFT** (keep 0–300 m) + leakage/static-background subtraction | Range profiles (complex) | 32 MB/s | +6–8 k LUT, +16–24 mult, +30 EBR | ✅ Standard and stable. Modest bandwidth gain; removes the PC's largest FFT load |
| 2 | **Corner turn in SDRAM + Doppler FFT + channel sum + 2-D CFAR** | Detection list + 16-ch complex snapshot per detection + small ROI windows around tracks (for micro-Doppler) | **~0.1–1 MB/s** | +LiteDRAM (~4 k LUT), +~10 mult, +~20 EBR → ~30 k LUT / ~45 mult / ~90 EBR per face | ✅ **The big win:** ~50–100× less data, so a Pi-class embedded host or a wireless link suffices. Do it once CFAR/clutter handling is tuned on the PC |
| 3 | Angle estimation on detections | Detections with az/el | ~0.1 MB/s | small (or soft CPU) | ⚪ Easy, but trivial on the host anyway |
| — | DBF on every cell (imaging) | Beam-space cube | large | ~20 mult | ❌ Only needed for display; use FFT-based beamforming on the host |
| — | Tracking, classification | — | — | — | ❌ Branchy, iterative code. Keep it on a CPU (PC or an SBC next to the FPGA) |

### Sizing for step 2
- **One face fits a 45F** (~70 % LUT, ~60 % mult, ~85 % EBR; tight but OK).
- **Two faces don't fit one 45F.** Options: one Colorlight i9 per face (~€40 each, simplest), or an ECP5-85F board (84 k LUT, 156 mult, 208 EBR; e.g. ButterStick-class or own board).

### Design notes
- **Fixed-point dynamic range:** the 12-bit ADC plus ~27 dB range-FFT gain plus ~21 dB Doppler-FFT gain exceeds 18-bit words. Use block-floating-point or per-stage scaling, with ≥ 24-bit accumulators. Clutter sets the peak level, targets sit near the noise floor.
- **Always keep a raw-capture mode** (step 0 stream selectable at runtime) for debugging, recording and algorithm development.
- **Prototype on the PC first:** the Python simulator/bench code is the golden reference. Port a stage only after its parameters are settled, and verify the FPGA output bit-accurately against the Python model. → `sim/`

### FPGA upgrade options (if step 2 is wanted for both faces)
| Option | Resources | Toolchain | Notes |
|---|---|---|---|
| **2× Colorlight i9 (one per face)** | 2 × 44 k LUT / 72 mult / 108 EBR | Open (Yosys/nextpnr) | ~€80 total. Natural per-face split, one GbE each, same firmware. Share the 100 MHz reference and the chirp trigger |
| Own board with ECP5 in CABGA381 | 45F → **85F: 84 k LUT / 156 mult / 208 EBR** | Open | **The 45F and 85F are drop-in compatible in CABGA381** (all 203 user balls map to the same bank/PIO; checked in the Trellis DB). Lay out once, populate either |
| ButterStick r1.0 (LFE5UM5G-85F-8) | 85F + DDR3 + GbE + 2× SYZYGY (10 pairs = 1 AFE each) | Open | Best fit technically; sold out, but open hardware |
| Lattice CertusPro-NX (e.g. LFCPNX-100) | ~96 k LC, ~7 Mbit RAM, LVDS ~1.5 Gb/s | Radiant (open Oxide support immature) | Fixes the RAM bottleneck, but loses the mature open toolchain |
| Gowin GW5A (e.g. Sipeed Tang Mega 138K) / Efinix Titanium / Cyclone V SoC (DE10-Nano) | 60–140 k LUT class; some with hard CPU | Vendor tools | Good value, but a new toolchain and boards not designed around LVDS ADC capture |
