# Mezzanine Interface (RMI v1) — carrier ↔ LO / RF mezzanines

Status: **draft v0.3** (2026-10-12; v0.2: pins 15–20 generic GPIO0–5; v0.3: common 95 × 65 mm outline, header on the short edge, 1-channel RF cards, three bench slots; **v0.3.1, 2026-10-23, owner: SPI pins rearranged (9/10 = CS0_N/CS1_N, 11 = MISO, 12 = MOSI, 13 = SCLK, GND moved from 12 to 14) so SCLK runs on an inner track of the slot bundle and the two chip selects on the outer ones; the LO and RF card headers must follow**). Diagram: `diagrams/mezz.drawio` (PNG `diagrams/mezz.png`, generator `diagrams/gen_mezz.py`). One common connector and pinout for all mezzanine slots (LO, RF), so phase-1 RF boards (1- or 2-channel cards) reuse the same interface.

## 1. Connector
| Item | Value |
|---|---|
| Type | 2×20, 2.54 mm pitch. Carrier: female socket. Mezzanine (bottom side): male pin header |
| Parts (decided) | **Standard 2.54 mm dual-row 2×20: female socket on the carrier (body ~8.5 mm tall), male pin header on the mezzanine bottom (plastic body ~2.5 mm, pins pointing down).** Samtec SSW-120/TSW-120 or generic equivalents (Mouser/LCSC); verify the exact socket body height and pin length against the datasheets |
| Stack height (decided) | **11 mm board-to-board** (≈ socket body 8.5 mm + header body 2.5 mm, full pin insertion), carried by **M3 standoffs of 11 mm** (an 11 mm part may need a custom length; fall back to 10 mm + 1 mm washer, the pin engagement tolerates ±0.5 mm) |
| Current | ~3 A/pin; 3 pins of 6V5 + 4 dedicated GND returns |
| Keying | Geometric: the header sits on one **short** edge, so a card turned through 180° has its header at the far end, away from the socket, and the standoff holes do not line up. Silkscreen pin-1 marks on both boards |
| Mechanics | Standoffs carry the load; the connector carries signals only. **Near (header-end) holes: through the carrier, metal standoffs, GND-bonded. Far holes: straight to the base plate** on standoffs of (carrier standoff + 1.6 mm + 11 mm), e.g. the same parts plus a 1.6 mm spacer, because the carrier ends 15 mm past the header (carrier rev 0.4.33). Far-hole bonding to the aluminium plate or nylon-isolated: open |

## 1a. Mezzanine outline (common to all cards)
| Item | Value |
|---|---|
| Outline | **95 × 65 mm** (long axis = 95 mm). Fixed for the LO and 1-channel RF cards; every card is within JLCPCB's 100 × 100 mm price tier |
| Header | 2×20 on the **short (65 mm) edge**, centred on it (50.8 mm body; ~7 mm left at each end), pin-1 end per the silkscreen. Exact distance from the edge: fix at layout (≈ 7.5 mm to the pin centreline) |
| Mounting holes | 4 × M3 at **3.5 mm from both edges** of each corner, i.e. (3.5, 3.5), (91.5, 3.5), (3.5, 61.5), (91.5, 61.5). Same pattern on every card. On the carrier only the two header-end holes; the far pair lands on the base plate (carrier rev 0.4.33). Standoff 11 mm |
| Tight spot | The two holes at the header end: a ~6 mm standoff pad reaches ~6.5 mm along the edge, the header body starts at ~7.1 mm, so the margin is < 1 mm. Check the pad/standoff diameter and keep-outs at layout; nothing else goes in these corners |
| RF connectors | Antenna/Tx SMAs on the **opposite short edge** (the cards overhang the carrier by 80 mm, carrier rev 0.4.33). LO links (LO board ↔ RF cards) use **edge-launch SMAs (Cinch 142-0701-801) on the same far short edge** and SMA cables outside the card stack (owner, 2026-11-16, LO rev 0.3.14 / RF rev 0.3.3: the vertical jacks of 2026-11-05 simulated at S11 −1.7 dB at 5.8 GHz, the top-fed pin being an open stub; before that U.FL at the long edges, which crowded the 10 mm gap) |
| Slot pitch on the carrier | 65 mm card width + 10 mm gap (no connectors in the gap) |
| Variants | A 2-channel RF card keeps the 65 mm width, header and hole pattern and is stretched along the long axis (~125 mm). A future LO distribution board (8-channel face) follows the same rule |

## 2. Pinout
Odd pins = row A, even pins = row B. Differential pairs sit across rows on adjacent pins (e.g. 31/32). Power at one end, analog at the other, digital in the middle, separated by GND rows.

| Pin | Signal | Pin | Signal | Group |
|---|---|---|---|---|
| 1 | 6V5 | 2 | 6V5 | Power |
| 3 | 6V5 | 4 | 12V | Power |
| 5 | GND | 6 | GND | Power return |
| 7 | GND | 8 | GND | Power return |
| 9 | SPI_CS0_N | 10 | SPI_CS1_N | Digital (3.3 V) |
| 11 | SPI_MISO | 12 | SPI_MOSI | Digital |
| 13 | SPI_SCLK | 14 | GND | Digital |
| 15 | GPIO0 | 16 | GPIO1 | Digital, generic (board-defined) |
| 17 | GPIO2 | 18 | GPIO3 | Digital, generic (board-defined) |
| 19 | GPIO4 | 20 | GPIO5 | Digital, generic (board-defined) |
| 21 | I2C_SCL | 22 | I2C_SDA | Digital (ID/cal EEPROM) |
| 23 | PGOOD | 24 | PRSNT_N | Digital |
| 25 | GND | 26 | GND | Guard |
| 27 | REF_P | 28 | REF_N | Clock (**100 MHz LVDS reference**) |
| 29 | GND | 30 | GND | Guard |
| 31 | IF1_P | 32 | IF1_N | Analog IF |
| 33 | GND | 34 | GND | Guard |
| 35 | IF2_P | 36 | IF2_N | Analog IF |
| 37 | GND | 38 | GND | Guard |
| 39 | AUX_P | 40 | AUX_N | Analog spare |

GND pins: 13. The 100 MHz REF is LVDS on pins 27/28 (primary); a coax fallback (2× U.FL from the carrier's REF OUT to the LO board) bypasses the connector for debugging.

## 3. Signal definitions
| Signal | Dir. (carrier view) | Level / type | Default (unpowered/unconfigured FPGA) | Notes |
|---|---|---|---|---|
| 6V5 | out | ~6.5 V, ≤ 1.5 A per slot | — | Pre-regulated (SYNC'd buck + LC) on the carrier; mezzanines post-regulate with LDOs only |
| 12V | out | 12 V, ≤ 100 mA per slot | — | Op-amp rails (loop filter, IF stages) |
| SPI_* | out/in | 3.3 V LVCMOS, ≤ 10 MHz | CS high (4.7 kΩ pull-ups on the mezzanine, §4d) | Separate SPI bus per slot (dedicated FPGA pins, see 4a). 33 Ω series at the drivers |
| SPI_CS0_N / CS1_N | out | 3.3 V | high | Two devices per slot |
| GPIO0–5 | per board | 3.3 V LVCMOS, bidirectional on the FPGA side | **FPGA: high-Z (input) until the board ID is read from the EEPROM.** Safe state set by pull-ups/downs **on the mezzanine** | Function defined per board type (see 4). Mezzanine outputs have 100 Ω series (limits contention if misconfigured); carrier side 33 Ω |
| I2C_SCL/SDA | out/io | 3.3 V, pull-ups on the carrier | — | 24C02-class EEPROM on each mezzanine: board ID, revision, serial, calibration (channel gain/phase offsets) |
| PGOOD | in | open-drain, pull-up on the carrier | — | All mezzanine LDOs in regulation |
| PRSNT_N | in | tied to GND on the mezzanine, pull-up on the carrier | — | Slot occupancy |
| REF_P/N | out | **LVDS 100 MHz** (AD9508 OUT1), guarded by GND pins 25/26/29/30 | — | **Primary reference path to the LO board:** differential, 100 Ω termination + AC coupling at the LO board (LMX2491 OSCin differential, `OSC_DIFFR = 0`: that bit selects the differential R counter, not the input mode; LO design input rev 0.3.4). Off the carrier, a single-ended reference goes into the LO board's REF_ALT_P U.FL (LO rev 0.3.6) |
| IF1/IF2 _P/N | in | **Ground-sensed pseudo-differential:** _P = signal, _N = the mezzanine's IF reference node (Vref_mid), both via matched 49.9 Ω; 5 kHz–1.6 MHz; ≤ ~1 Vpp; DC ≈ Vref_mid (removed by AC coupling on the carrier) | — | **Carrier:** IF_P/IF_N go through coupling caps straight into the AFE5801 differential input (ground-sensed). Plain-SE option: IF_N link not fitted, INM AC-grounded |
| AUX_P/N | in | Analog spare | — | RF board: NC by default (DNP 0 Ω to the IF stage-1 outputs for monitoring) |

## 3a. ID EEPROM layout v1 (owner decision 2026-12-06)
24C02 at I²C 0x50, little-endian. Read and written by `host/radarhost/slot.py` (`id_image`, `parse_id`).

| Bytes | Content |
|---|---|
| 0–3 | magic `RMI1` |
| 4 | board type (0x01 LO, 0x02 RF 1-channel; §4) |
| 5 | board revision |
| 6–7 | spare (written 0) |
| 8–11 | serial number (u32) |
| 12–15 | CRC-32 of bytes 0–11 (IEEE 802.3 / zlib polynomial) |
| 16–255 | calibration (format later) |

## 4. Per-slot usage
| Pin(s) | LO mezzanine (board type 0x01) | RF mezzanine, 1-channel (board type 0x02; a 2-channel card would be 0x03) |
|---|---|---|
| 6V5 | TPS7A47 → 6.0 V (PMA3), 5.0 V (Vcp, switch) and 5.1 V (VCO, V940ME03-LF); 3.3 V (LMX2491) from the 5.0 V rail (the TPS7A94/TPS7A20 cannot take 6.5 V) | TPS7A47 → 5.0 V (PMA3s); 3.3 V from the 5.0 V rail |
| 12V | OPA210 loop-filter op-amp option (via LDO to ~10 V) | OPA1611 IF stage rail (via LDO to ~10 V) |
| SPI CS0 | LMX2491 | — (spare) |
| SPI CS1 | — (spare, e.g. digital step attenuator) | — (spare) |
| GPIO0 | TRIG → LMX2491 ramp trigger (TRIG1/MOD), out | — (spare) |
| GPIO1 | Ramp flag ← LMX2491 MOD pin, in (readback goes via MUXout → SPI_MISO) | — (spare) |
| GPIO2 | TX_MUTE → Tx switch via the local interlock, out; **pull-up on the board = muted** | — (spare) |
| GPIO3 | LOCK ← LMX2491 TRIG2 (digital lock detect), in | — (spare) |
| GPIO4 | EN gain stage (PMA3; also gated by the local interlock), out; pull-down = off | **Mode: high = sensitive (LNA2 in), low/pull-down = robust (LNA2 bypassed + off)** |
| GPIO5 | LMX2491 CE, out; pull-down = off | EN LNA bias (all PMA3), out; pull-down = off |
| I2C | ID EEPROM + TMP117 (0x48, LO rev 0.3.15) | ID + per-channel/per-mode calibration EEPROM (+ TMP117, 0x48) |
| IF1/IF2 | NC | Channel IF on **IF1**; IF2 not connected (used by a future 2-channel card) |
| AUX | NC | NC (DNP 0 Ω to the IF stage-1 outputs) |

## 4a. FPGA connection: dedicated per slot (bench)
- **Every 3.3 V digital pin of each slot goes to its own FPGA pin. Nothing is bused between slots.** That's 15 signals per slot (SCLK, MOSI, MISO, CS0_N, CS1_N, GPIO0–5, SCL, SDA, PGOOD, PRSNT_N), so 45 for the three bench slots, on non-LVDS i9 pins. The i9 exposes 106 FPGA balls on the SODIMM; the AFE takes ~26 (10 LVDS pairs + SPI/control).
- Why: the slots are interchangeable with identical meaning per pin, there are no shared-bus stubs or contention, the EEPROMs on identical boards need no address straps, and per-slot timing stays independent.
- **Bench: three slots** (J1 = RF1, J2 = RF2, J3 = LO, numbered left to right since 2026-10-22) = 45 signals, ~87 FPGA pins in total (see the carrier design input §7).
- **Phase 1** (1 LO + up to 4 RF slots = 75 signals) gets tight. Share there without changing the connector: SPI SCLK/MOSI/MISO bused with per-slot CS; I²C via a mux on the carrier (e.g. TCA9548A, one channel per slot); PGOOD wired-OR (open-drain); GPIOs stay per slot. Per-slot only: CS, GPIO0–5, PRSNT_N.

## 4b. What the enables (GPIO4/5) are for
Software-controlled stage enables, default **off** (pull-downs):
- **Bring-up:** power stages one at a time (bias currents, oscillation checks).
- **Diagnostics:** e.g. LNA off → measure the noise contribution of the following stages; mixer off → LO/IF leakage and DC-offset paths; LO gain stage off → isolate VCO-only behaviour.
- **Safety and power:** keep the RF chain dark until the FPGA has configured the PLL. Idle power saving.
- Mapping: see the per-board table in §4 (GPIO4/5).
- If not wanted, a 0 Ω/jumper "always on" option on each mezzanine makes them optional.

## 4c. No mezzanine-to-mezzanine control (star topology via the FPGA)
- All cross-board relations are timing-referenced to the FPGA, which owns the 25 MHz/chirp timing. Routing through the carrier adds ns–tens of ns, which is irrelevant against 200 µs chirps. There's no direct mezzanine ↔ mezzanine signal.
- An RF card needs no ramp, lock or mute information: flyback samples are discarded by the FPGA, and the LNAs/passive mixers tolerate a missing LO.
- **The one hardwired relation is local to the LO board:** a **Tx interlock**, Tx unmuted only if (GPIO2/TX_MUTE deasserted by the FPGA) AND (PLL locked) AND (rails good). An unlocked HMC431 free-runs anywhere in 5.5–6.1 GHz, outside the ISM band, so this must work without the FPGA. Make the LOCK term jumper/0 Ω selectable in case lock detect chatters during fast ramps.
- If a future feature ever needs cross-board coupling (e.g. a calibration-tone switch on the RF board synchronised to the ramp), it goes through the FPGA using the existing per-slot pins (CS1 / spare GPIOs).

## 4d. Generic GPIO convention
- Pins 15–20 are **GPIO0–5**: the connector defines only the electrical level (3.3 V LVCMOS). **Each board type defines the function, direction and safe state**, documented in §4 and identified by the **board type byte in the mezzanine EEPROM**.
- **Gateware:** each slot GPIO has a direction register and an output-source mux (CPU register / ramp-trigger generator / mute logic / …) and is readable as an input. Firmware reads the EEPROM at boot and loads the board profile; **all GPIOs stay high-Z until then**.
- **Safety doesn't depend on the FPGA:** safe states come from pulls on the mezzanine (Tx muted, stages off), plus the LO board's local Tx interlock.
- **Pull strength (owner, 2026-11-05):** mezzanine pull-ups are **4.7 kΩ** (GPIO2 on the LO card, SPI_CS0_N/CS1_N on every card), pull-downs 100 kΩ. During configuration the ECP5 holds its user I/Os low with an internal pull-down of 30–150 µA (Family Data Sheet, see carrier rev 0.4.34) and the carrier has no pulls of its own: a 100 kΩ pull-up would settle at ≈ 0.3 V (an unmute / chip-select request); 4.7 kΩ gives ≥ 2.6 V against 150 µA (VIH 2.0 V) and costs the FPGA 0.7 mA when it drives low. Pull-downs agree with the FPGA's own pull-down. Gateware: set `PULLMODE=NONE` on the slot pins so the internal pull-down does not fight the pull-ups after configuration either.
- **Contention protection:** 100 Ω series on mezzanine outputs, 33 Ω on the carrier, so a misconfigured direction can't damage either side.
- Dedicated, non-generic pins: power/GND, SPI (SCLK/MOSI/MISO/CS0/CS1), I²C (ID EEPROM), PGOOD, PRSNT_N, REF, IF/AUX.

## 5. Rules
- Logic is 3.3 V on both sides. Mezzanines make their own 3.3 V from 6V5 (no 3.3 V on the connector, which keeps the carrier's digital rail noise off the RF boards).
- Safe defaults (set by mezzanine pulls): Tx muted, stages disabled, CS deasserted, so the mezzanines are silent without a configured FPGA.
- Carrier per slot: series 33 Ω on outputs, ESD diodes optional, ferrite + 10 µF on 6V5 at the socket; on 12V a ferrite + 10 µH + 10 µF + 47 µF damping electrolytic (the 12V pin is only filtered adapter voltage, 10.8–15 V expected: the mezzanine regulates it itself).
- Mezzanine: bulk + ceramic decoupling at the connector, LDOs close to their loads, GND pins via short vias to L2/L4.
- IF routing on both boards: differential, symmetric, away from digital, GND guard; the carrier's diff→SE receiver sits within a few cm of the AFE input.

## 6. Open points
- [x] Stack height 11 mm, standard 2.54 mm socket + header (decided). Remaining: exact part numbers + a mechanical drawing, and the M3 11 mm standoff source.
- [x] Mezzanine outline 95 × 65 mm, header on the short edge, 4 M3 holes 3.5 mm from the corners (§1a, decided 2026-10-12). Remaining: header distance from the edge, standoff pad size at the header-end corners, LO-link SMA cable lengths and plug style.
- [x] RF board IF: OPA1611 drives a ground-sensed pair (IF_P signal, IF_N reference); the carrier's AFE5801 receives it directly as a differential input (carrier design input rev 0.3).
- [ ] FPGA pin allocation for 3 slots (15 dedicated signals each, see 4a) on the i9 (non-LVDS banks).
