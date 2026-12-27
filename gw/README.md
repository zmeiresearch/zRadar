# Carrier gateware (LiteX/Migen)

Plan, phases and decisions: `design/GATEWARE_HOST_PLAN.md`. Host side: `host/radarhost` (same repository, imports the build's `csr.csv`). Host package, CLI connection options and the bench service radard: `host/README.md`.

## Set-up (once per machine)
- FPGA tools: OSS CAD Suite in `~/opt/oss-cad-suite` (or set `$OSS_CAD_SUITE`), deliberately not on PATH; `build.py` adds it for its
  own process. Yosys, prjtrellis, openFPGALoader and Verilator are also installed from Homebrew on mbp14.
- Python: `.venv/bin/pip install -r gw/requirements.txt` (pinned LiteX 2026.08 tags, migen commit, pyserial).

## Build, load, talk to it
```
.venv/bin/python -I gw/build.py                         # Verilog + csr.csv only (no FPGA tools)
.venv/bin/python -I gw/build.py --build                 # bitstream: gw/build/carrier/gateware/radar_gw.bit
.venv/bin/python -I gw/build.py --build --load          # + load into SRAM through the carrier's FT2232H (JTAG, channel A)
.venv/bin/python -I gw/build.py --variant extboard --ext-uart serial --build   # i9 on Colorlight's own board (step -1)
~/opt/oss-cad-suite/bin/openFPGALoader -c cmsisdap gw/build/extboard/gateware/radar_gw.bit   # load it through the i5 board's DAPLink
PYTHONPATH=host .venv/bin/python -m radarhost --port /dev/cu.usbmodemXXXX --csr gw/build/extboard/csr.csv info   # extboard: pass its csr.csv
```

**Boot from flash** (tested on the i5 board 2026-12-18; module flash W25Q64, 8 MB, shipped with all blocks write-protected, BP = 7):
```
openFPGALoader -c cmsisdap --dump-flash --file-size 8388608 backup.bin   # once: back up (5 min; keep it outside the repo)
openFPGALoader -c cmsisdap --unprotect-flash                              # ON ITS OWN: combined with -f it is skipped (see below)
openFPGALoader -c cmsisdap -f --verify gw/build/extboard/gateware/radar_gw.bit   # offset 0; always --verify
```
openFPGALoader v1.2.0 reads BP = 7 on this chip as "0x400000–0x7FFFFF protected", so with `-f` it skips the unprotect for a write at
offset 0, the erase/write are silently ignored and only `--verify` catches it. The factory flash leaves 0x000000–0x09FFFF empty
(Colorlight data from 0x0A0000, their bitstream at 0x400000), so our image at 0 does not overwrite theirs; erasing 0–0x4FFFF brings
the factory boot back. The carrier uses the same commands with `-c ft2232`.
PYTHONPATH=host .venv/bin/python -m radarhost --port /dev/tty.usbserial-XXXX1 info    # FT2232H channel B, 115200 baud
PYTHONPATH=host .venv/bin/python -m radarhost --ip 192.168.1.50 info                   # same over Etherbone (UDP 1234)
PYTHONPATH=host .venv/bin/python -m radarhost --ip 192.168.1.50 stream-test --dst <PC IP> --rate 40   # G2 link test
.venv/bin/python -m pytest -q gw/tests host/tests       # gateware simulation + host tests, no hardware
```

### Remote bench (`gw/bench.sh`; owner, 2026-12-25)
Build here, test through a Linux PC on the bench (default `balha`: carrier USB + wired 1 Gbit/s Ethernet to the board):
`gw/bench.sh setup` once, then `load` (sync + SRAM load over JTAG), `rh <radarhost args>` (`rh uart link`, `rh --ip
192.168.1.50 info`), `fetch <file>`, `sh`; options in the script header (`BENCH_HOST`, `BENCH_DIR`, `BENCH_VARIANT`, …).
Streams and recordings go to the bench PC (`--dst` = its address), not over Wi-Fi. Bench PC needs: OSS CAD Suite in
`~/opt/oss-cad-suite`, the user in `plugdev` (JTAG) and `dialout` (UART), inbound UDP 5000 from the board allowed. For radard (`host/README.md`): inbound TCP 8180 from the LAN (firewalld: `firewall-cmd --zone=public --add-port=8180/tcp`, once without and once with `--permanent`; `--permanent` alone only takes effect after a reload). One ssh
connection reused for all calls: `ControlMaster auto`, `ControlPath ~/.ssh/cm-%C`, `ControlPersist 10m` in the client's
`~/.ssh/config` (client side only). `stream-test`'s Python receiver tops out at ≈ 35 MB/s on balha (Ryzen 3 3200G): above
that, losses are socket-buffer overflows (`RcvbufErrors` in `/proc/net/snmp`), not the link; check the NIC's `rx_packets`.

## Pins
- `radar_gw/carrier_pins.py` is **generated from the carrier netlist** by `python3 -I gw/gen_pins.py` (after `hw-check`);
  `gw/tests/test_pins.py` fails when the schematic changed and the file was not regenerated. Never edit it by hand.
- Module-internal resources (25 MHz oscillator P3, module LED L2, SPI flash, SDRAM, RGMII PHYs) come from the pinned litex-boards
  `colorlight_i5` platform (i9 rev 7.2); its extension-board pins collide with carrier nets and are not used on the carrier.
- Rules every bitstream follows (`radar_gw/soc.py`, `radar_gw/platform.py`):
  - **SYNC_TPS is always driven** (high until G1's 2.000 MHz): low for ≥ 10 µs shuts down the bucks that power the i9 itself.
  - **AD9508_SYNC_N is released with PULLMODE=NONE**: only the AD9508's internal 24 kΩ pull-up holds it high (datasheet pin 20),
    the ECP5's default 30–150 µA pull-down would hold the clock outputs static.
  - Inputs with external pulls (PG_ALL, button, UART RX) and all slot pins use PULLMODE=NONE; outputs SLEWRATE=SLOW, DRIVE=4.
  - Pins a phase does not use stay unconfigured (the configuration-time state the mezzanine pulls are designed for).

## Clocks and timing
- `sys` 40 MHz from the module oscillator (always running): CSRs, UART, LiteEth (32-bit datapath, 160 MB/s capacity, GbE needs
  ≥ 31.25 MHz; 50 MHz failed timing inside LiteEth's ready chain). `ref` 100 MHz from SYSCLK25 (AD9508): buck sync, receiver
  words, decimator, capture. `dclk` 150 MHz (AFE DCLK): receiver front only. The Ethernet domain (125 MHz, transmit and
  receive: LiteEth's ECP5 RGMII PHY clocks both from the PHY's receive clock) was limited by LiteEth's transmit CDC
  (FIFO read pointer -> RAM address, with the 32->8 converter's `ready` in the path; 5.8 of 8 ns routing). **Since
  2026-12-25 the default build replaces that CDC and converter by `TxFrontEnd`** (`radar_gw/eth_timing.py`, owner's
  option 2: own async FIFO read at the current pointer + registered serializer; `--eth-tx stock` builds LiteEth's own).
  Seed sweep 2026-12-25 (seeds 1–8, same tree): Ethernet stock −6.8 … +0.3 % (fails 7/8), `fe` **+10.8 … +16.4 %
  (0/8)**; the block-RAM FIFO + skid buffers of 2026-12-06 ("option 4", removed) gave +10.4 … +16.3 % but made `ref`
  fail 5/7. Remaining build failures come from `ref` (100 MHz), 1/8 seeds with `fe` (decimator stage-2 control fan-out).
  `build.py` still reruns place-and-route with further seeds when timing fails and refuses (exit 1) if none passes; the
  bitstream is packed only for a passing seed (a failed build leaves no `.bit`). Each nextpnr run is killed after
  `--pnr-timeout` minutes (default 20, also `timing_sweep.py --timeout`): seed 7 of a 2026-12-24 sweep livelocked in the
  router (8 million rip-up iterations on the last 5 arcs). Never load a bitstream whose build printed FAIL.
- Sweep 2026-12-24 (seeds 1–8, 58 % LUT, after the `ref` fixes below, stock LiteEth): 7/8 seeds passed everything (`ref`
  worst −2.6 %, Ethernet −0.6 … +7.7 %); before them `ref` failed 3/8 (−6.1 %). `--eth-tx-pll` (RGMII transmit clock
  from a PLL, opt-in) gave no consistent gain in the 2026-12-06 study (`gw/timing_sweep.py`, 5 seeds; nextpnr defaults best).
- Gateware constructs that missed timing and their replacements (all in the code comments): 16-way priority capture ->
  registered select; Array ROMs -> block RAM; block RAM straight into a multiplier -> fabric register + the multiplier's
  own input/output registers (MULT18X18D instantiated; unused inputs left open, tied to 0 they broke routing); one shared
  capture enable across the die -> a local counter per lane (2026-12-25: out of step on hardware, now one central
  counter with a registered copy per lane); async FIFO for 1-in-32-cycle data -> held register + toggle.
  2026-12-24 (`ref` failed 3/8 seeds): receiver words straight into the pattern checker by the CSR bank and into the
  capture RAMs -> one pipeline register each; chirp end `t == period - 1` inline with the chirp/frame compares ->
  registered constants and an end flag one cycle early (`period` >= 3); one 4-bit select driving the decimator's
  8 x 34-bit 16:1 accumulator read -> two registered 4:1 stages with a select copy per channel (held as `j ^ ch` so
  yosys cannot merge the copies).

## Registers (G0, `hk_` block, API 1)
`hk_magic` 0x52414452 ("RADR"), `hk_api`, `hk_git_hash` / `hk_dirty` (source of the build), `hk_variant` (0 carrier, 1 extboard),
`hk_scratch` (link test), `hk_leds` (bit 0/1 LED_USR0/1, bit 2 module-LED override, bit 3 its value; else 1 Hz heartbeat),
`hk_status` (bit 0 button pressed, bit 1 PG_ALL), `hk_btn_presses`, `hk_uptime` (s). Bump `API_VERSION` in
`radar_gw/housekeeping.py` and `host/radarhost/board.py` together on an incompatible change.

## Registers (G1, `clk_` block)
`clk_ctrl` (bit 0 TPS62913 sync, bit 1 LM53603 sync; off after configuration), `clk_duty_tps` / `clk_duty_6v5` (%, 2 % steps,
clamped 30–70 / 20–80), `clk_phase_6v5` (%, LM53603 edge after the TPS edge, default 50), `clk_status` (ref locked, ref active,
TPS running, 6V5 running, AD9508 reset in progress, bit 5 **ref lost** since the last `clk_clear`: latched in sys when locked & active
fall, 2026-12-26), `clk_ref_losses` (count since configuration), `clk_ref_freq` (ref clock in Hz, 0.1 s gate on the module oscillator),
`clk_ad9508_reset` (write N = RESET low for N µs). SYNC_TPS falls back to high (and SYNC_6V5 to low) within ~1 µs when SYSCLK25 stops.
After a ref loss (AD9508 reset, +3V3_CLK dip, XO stop; outputs back after ≈ 34 ms on board 1) the LVDS receiver is misaligned
and the chirp grid restarts at frame 0: `adc.recover_clocks()` (stop, wait for the clock, re-align, AFE `setup()`, clear the
flag); `adc.reset_clocks()` for a deliberate reset; `radarhost run` checks the flag every second and recovers by itself, the
frame assembler takes frame 0 / chirp 0 / offset 0 after other frames as a new run (`restarts`).

## Board IP and MAC (`net_` block, `radar_gw/netcfg.py`; owner, 2026-12-24)
Build defaults `--eth-ip` (192.168.1.50) and `--eth-mac` (10:e2:d5:00:00:00, LiteX's default: give every board on one network
its own). At run time: `net_ip` / `net_mac` (staging), `net_apply` (write 1: both become active in the same cycle, so the
core never sees a half-written 48-bit MAC), `net_active_ip` / `net_active_mac`. Host:
```
PYTHONPATH=host .venv/bin/python -m radarhost --port /dev/tty.usbserial-XXXX1 net                  # show
PYTHONPATH=host .venv/bin/python -m radarhost --port /dev/tty.usbserial-XXXX1 net --set-ip 10.0.0.50 --set-mac 10:e2:d5:00:00:02
```
Over Etherbone it works too; the board then answers only on the new IP. Volatile: a bitstream reload returns to the build
defaults (flash-stored settings are a possible later step). An unreachable setting loses Etherbone, never UARTbone. No DHCP
(owner, 2026-12-24: LiteEth's client is minimal, needs lease renewal and a discovery path; not needed on a bench link).

## Registers (G2, `udp_` block) and packet format v1
`udp_ctrl` (bit 0 enable), `udp_dst_ip` (default 192.168.1.100), `udp_dst_port` / `udp_src_port` (5000), `udp_payload_words`
(1–362, default 320 = 1280 B; owner 2026-12-18: below the 362-word MTU limit, a multiple of 4), `udp_gap` (idle sys cycles between packets), `udp_packets` (sent). Board IP 192.168.1.50 (`--eth-ip`),
Etherbone on UDP 1234. **LiteX PHY index 1 (`--eth-phy`, the default) drives
SODIMM 15–35 = the carrier's J20** (measured on the i5 board, 2026-12-18). The RGMII PHY is built with `tx_delay=0` (as the
litex-boards target): the B50612D delays the TX clock itself, and LiteEth's default 2 ns on top stops all transmission.

Every packet: little-endian 32-bit words (LiteEth sends `data[7:0]` first), 6 header words, then the payload:

| Word | Content |
|---|---|
| 0 | magic 0x31524452 (bytes `R D R 1`) |
| 1 | version (7:0) = 1, source (15:8), header words (23:16) = 6, flags (31:24) |
| 2 | sequence number of this source (+1 per packet; a gap = lost packets) |
| 3 | frame number |
| 4 | chirp (15:0), vector offset of the payload within the chirp (31:16) = word offset / 4 |
| 5 | timestamp (sys cycles at packet start, wraps) |

Sources: 0 = test counter (payload continues a u32 counter across packets, so the host checks every word), 1 = raw ADC capture
and 2 = decimated (chirp records since G5, assembled into frames by `host/radarhost/frames.py`, G6). UDP payload ≤ 1472 bytes (no fragmentation at MTU 1500). The host parser is
`host/radarhost/stream.py`; `gw/tests/test_streamer.py` checks the gateware against it.

## G3: AFE control and LVDS receiver (`afe.py`, `adc_` / `afe_` blocks)
- `afe_spi_*` (LiteX SPIMaster, 24-bit frames, 5 MHz), `afe_ctrl` (bit 0 PDN), `afe_reset_us` (RESET pulse length).
  Host driver `host/radarhost/afe5801.py` (shadow registers, readout via 0[1], `setup()` = CARRIER_DESIGN_INPUT §5).
- Receiver: DELAYF + IDDRX1F per lane on DCLK (150 MHz, `dclk` domain, constrained), a 24-bit window handed to `ref`
  through a double buffer every sample; offset / Q0-Q1 swap / bit order / lane inversion and the pattern checker in `ref`.
  `adc_phy_delay` steps the per-lane delays; `adc_deser_cfg` (offset 3:0, swap 4, lsb_first 5, invert mask 17:9, default
  = D1, D2, D7), `adc_deser_pattern` (1 ramp, 2 constant `pattern_value`), `adc_deser_fclk` (0xFC0 when aligned MSB first, 0x03F LSB first),
  `adc_deser_wordN` / `errorsN`, `adc_deser_words_count`. Alignment search: `host/radarhost/adc.py align()`.
  Measured on board 1 (2026-12-25): the AFE5801 sends **LSB first**, no swap; `lsb_first` also reverses the FCLK lane,
  so the aligned FCLK word reads **0x03F** (0xFC0 with MSB first: `adc.fclk_expected`). The word offset is different after
  every bitstream load (the dclk phase counter starts anywhere): align after each load. All lanes capture together by
  construction (one central dclk counter + select, a registered copy per lane; no reliance on initial values).
- Step 6 from the command line: `radarhost --ip 192.168.1.50 afe bringup [--channels 1,8] [--gain 13]` (RESET, SPI
  write/read-back of register 5, receiver counting, ramp alignment on all 8 lanes, then `setup()` with the unused
  channels powered down, lane report); `afe lanes | read REG | write REG VALUE | reset | pdn 0/1` for single steps. One
  process per call: separate calls do not share the driver's shadow registers, so multi-register setups go through
  `bringup` or Python.

## G4: raw capture, decimator, decimated stream (`capture.py`, `decimator.py`, `adc_path.py`)
- Raw capture: 8 ch x 4096 samples (one chirp at 25 MS/s), memory region `rawcap` at 0x40000000 (pair k at word
  k * 4096, low half = even channel); `adc_cap_ctrl` (bit 0 arm, bit 1 wait for the external trigger, G5), `adc_cap_status`.
- Decimator: /8, 128 taps from the simulator, bit-exact with `fixedpoint.fir_decimate_fixed` (`gw/tests/test_decimator.py`;
  **on hardware too, 2026-12-26**: raw capture vs stream, 0 mismatches; MULT18X18D needs SOURCEA/SOURCEB tied to 0, left
  open the product was 0). Per-run gating (`adc_path.RunGate`) starts at the decimator's `run_start` (the run boundary in
  the output stream, 5 cycles after the new run's first sample reaches stage 2), forwards nothing before the first start;
  `adc_dbg_snap` / `adc_dbg_*` latch channel 0's multiplier inputs, product and accumulator 0 (diagnostics). The first
  sample of a run is one of two adjacent samples depending on the start phase within the 4-cycle sample period, fixed
  within a run (period a multiple of 4 cycles);
  polyphase accumulate form, 4 multipliers per channel at 100 MHz (32 MULT18X18D). `adc_ctrl` bit 0 start (next sample is
  n = 0; G5 drives it from the chirp timing), `adc_status` overrun (a sample lost: jitter FIFO full; the decimator's own valid-and-not-ready flag fired on normal
  jitter and read True on board 1 with nothing lost, replaced 2026-12-26) / saturated / drop (latched, `adc_clear`).
- Stream: `udp_ctrl` bit 1 = decimated source (header source 2, 4 words per 8-channel vector, header word 4 = vector
  index); `udp_level` = words waiting. Host: `adc.decimated_vectors()`.

## G5: chirp timing, slots, chirp-structured stream (`timing.py`, `slots.py`)
- `tim_` (ref domain, 10 ns steps, change only while stopped): `period` (20000 = 200 us), `trig_len` (1 us), `unmute_start`
  / `unmute_end` (0 / 160 us: Tx unmuted over the up-ramp), `win_start` (12 us: decimator start, D16), `chirps` (256 per
  frame), `frames` (0 = continuous), `ctrl` run (a cleared run stops at the end of the frame); status running / frame /
  chirp. Tx index = chirp parity. Raw capture armed with bit 1 (`adc_cap_ctrl` = 3) starts at the next chirp start.
- `slotN_` (J1 = RF1, J2 = RF2, J3 = LO): `spi_*` (24-bit, 5 MHz, `spi_cs` 1 = CS0, 2 = CS1), `i2c_w` / `i2c_r` (bit-bang),
  `gpio_oe` / `gpio_out` / `gpio_src` (3 bits per pin: 0 register, 1 trigger, 2 Tx mute, 3 Tx index, 4 window start) /
  `gpio_in`, `status` (pgood, present). All GPIOs are inputs until the host loads a profile, and are released whenever
  SYSCLK25 is missing (`clk_` ref locked and active), so the LO card's pull-up mutes the Tx.
- Stream: only the 446 decimator outputs of the window per chirp (`adc_n_out`, 0 = continuous); packets never cross a chirp
  (`udp_chirp_words` = 4 x 446); header frame / chirp / vector offset, flags bit 0 = Tx index; `udp_desync` counts
  chirp-structure errors.
- Host: `radarhost/slot.py` (profiles for board types 0x01 / 0x02, SPI, I2C, EEPROM layout v1 per `MEZZ_INTERFACE.md` §3a, TMP117),
  `radarhost/lmx2491.py` (register image from SNAS711A, start-up option A), `Board.chirp_timing()`.

## G6: operation, the live stream into `radarsim` (host only, no gateware change)
```
PYTHONPATH=host .venv/bin/python -m radarhost --ip 192.168.1.50 run --dst <PC IP> [--frames N] [--record f.npz] [--no-process] [--gain 13] [--keep-afe]
```
- Prerequisites: AFE set up and aligned (step 6), LO card running (step 8). `run` starts the decimated stream
  (`Board.decimated_stream`: source 2, `udp_chirp_words` = 4 × n_dec, `adc_n_out` = n_dec, 360-word packets = 5 per chirp)
  and the chirp timing from the `radarsim` preset (`--config bench`: 2 Rx, 1 Tx), and stops both at the end.
- `radarhost/frames.py`: a receiver thread (16 MiB socket buffer) feeds `FrameAssembler`. It places every packet by frame,
  chirp and vector offset into an (8, 256, 446) int16 cube. It hands the frame out when it is complete, or when the next
  frame starts (then with a mask of the missing chirps), and counts lost, late and out-of-range packets and Tx-flag errors.
- `to_radarsim` picks the AFE channels in array order (bench default AFE 7, 5 = J1, J2 IF1) and scales by 2^-15, the
  simulator's fixed-FIR scaling, so `process_frame` sees exactly what the simulator would produce.
- Per frame: one line with completeness and the strongest detections. At the end: assembler, processing-time and board
  (`adc_status`) counters. If the processing falls behind, the newest frame is processed and the others are counted as
  skipped. `--record` keeps the raw codes in memory (1.8 MB per frame) and saves them at the end, for short runs.
- Cost on mbp14: assembly about 10 ms and bench processing about 8 ms per frame (21 ms for 8 Rx × 2 Tx), against a 51.2 ms
  frame period.
- Load test without a board: `python3 host/tools/load_test.py [--speeds 1 2 4] [--seconds 20] [--process-only | --no-process]`
  sends bench-format packets over loopback at multiples of the bench chirp rate into the real receiver, assembler and
  (optionally) radarsim, and prints loss, processing time and the receiver's CPU share.
- Bench host: Linux caps the socket buffer at `net.core.rmem_max` (4 MB on balha, ≈ 100 ms of the bench stream). The 9 h
  soak (2026-12-27) lost packets only when a scheduled job (apt) stalled the receiver for longer; on a new bench host raise
  `rmem_max` (e.g. 32 MB) and keep scheduled jobs out of long runs.
- Tests: `gw/tests/test_streamer.py` (gateware packets equal the host's reference `packetize`, rebuilt by the assembler),
  `host/tests/test_g6_frames.py` (loss / late / Tx-flag handling; a simulated bench frame through packets and assembler
  gives the same detections as processing it directly).
