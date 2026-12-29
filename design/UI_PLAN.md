# User interfaces: plan (draft 2026-12-27)

Three interfaces, one host service. Decisions are marked with who made them; everything else is a proposal for the owner.

| Interface | User | Content | State |
|---|---|---|---|
| Development/test CLI | agent, owner | `radarhost` commands, bring-up scripts, `host/tools/` | exists (`gw/README.md`) |
| **Bench UI** | owner at the bench | status (clocks, ref losses, LVDS lanes, card IDs, temperatures, stream rate/loss), commands (card reset, AD9508 reset, AFE set-up, run/record), live plots | this plan, phases U0–U4 |
| Operator UI | radar operator | radar display (PPI), tracks, later a map overlay | outline only (owner, 2026-12-27), phase U5 |

## Decisions (owner, 2026-12-27)
- **One host service `radard`** owns the hardware. The bench and operator UIs are clients of it.
- **Bench UI = a web page in the browser**, served by `radard`.
- **One service for both the carrier and the mini-carrier**, ideally. A (nearly) identical page served by the mini-carrier's ESP32 for
  standalone use is welcome. If that proves hard, its scope can shrink, or it can be dropped: the regular bench software comes first.
- **Network: open on the LAN, no authentication.** The service binds to all interfaces. Bench LAN only: never forward its port to the internet.
- **Front end: plain JS, no build step** (option A in §4).
- **Server library: FastAPI** under uvicorn (§2).
- **Operator UI:** this plan gives only the outline and prerequisites. Details are settled once bench data exists.

## 1. Why a service
Today each `radarhost` command opens the board itself, which works for one user at a time. With a dashboard, a radar display and a
script running together, three things must exist exactly once:
- the UDP stream receiver: one destination port, a dedicated thread, a large socket buffer; the 2026-12-27 soak showed how easily it is
  starved;
- the ref-loss recovery and LVDS re-align;
- the Etherbone/UARTbone link, which is serialised anyway.

`radard` holds these three and offers state, commands and data to any number of clients. This is the classic radar split between the
processor and the displays.

```
 carrier (Etherbone, UDP stream) ──┐                      ┌── browser: bench page   (mbp14, balha, phone)
                                   ├── radard (bench host)┼── browser: operator page
 mini-carrier (ESP32: TCP/serial) ─┘   radarhost + radarsim└── radarhost CLI (--via URL)
 mini-carrier standalone: ESP32 serves the same page subset itself (Wi-Fi), no PC
```

## 2. radard
- **Location (owner, 2026-12-27):** `host/radarhost/server/` (same package, same `.venv`), started with `python -m radarhost serve [--port 8080]`.
- **Server library: FastAPI** under uvicorn (owner, 2026-12-27; aiohttp was the alternative). Each command is a typed route, so
  arguments are checked and `/docs` gives an interactive console from U0 on. The OpenAPI schema documents the HTTP commands; WebSocket
  messages are described by hand. FastAPI has no client: the mini-carrier link uses the `websockets` package. Versions pinned. The UDP
  receiver and `process_frame` keep their own threads (as today); the asyncio loop only polls state and talks to clients.
- **Devices:** a carrier adapter (the existing `Board`, `Slot`, `afe5801`, `lmx2491`, `frames`) and later a mini-carrier adapter
  (`MINI_CARRIER_OPTIONS.md` §3: the `slot.py` base class plus a mini-carrier transport). Each adapter publishes a **capability list**
  (slots, commands, plots), and the page draws only what a device offers. That is what lets the ESP32 serve the same page with a
  smaller set.
- **State:** one tree, for example `carrier.clocks.ref_losses`, `carrier.afe.lanes[3].errors`, `carrier.slots[2].id`,
  `carrier.slots[2].temp_c`, `stream.mbyte_per_s`, `stream.lost`, `run.frames_processed`. Slow CSRs are polled at 1–2 Hz, and clients
  get the changed values. Values come from the existing `Board.status()/clocks()/adc_status()/timing_status()`, `Slot.status()/read_id()/
  temperature()` and the receiver statistics.
- **Commands:** named, with JSON arguments. The result or error goes back to the caller and into a shared event log that every client
  sees, for example `slot.reset {slot: 2}`, `clock.ad9508_reset`, `afe.setup {channels, gain}`, `run.start/stop`,
  `record.start {file}`. Each command has one implementation, which the CLI and both pages call.
- **"Reset card N"** on the current carrier is a soft reset: release the slot, enables (GPIO4/5) off, reload the profile, reprogram
  (e.g. LMX2491), check lock. The carrier cannot switch a slot's supplies (undecided for the next revision, `CARRIER_DESIGN_INPUT.md`
  §4). The mini-carrier can, so there `card.power_cycle` exists as an extra capability.
- **One owner rule:** while `radard` runs, it is the only program that talks to the board. The CLI gets `--via http://host:8080` and
  sends the same commands to the service. Direct mode stays for bring-up scripts when no service is running. `radard` holds a lock
  file, and the direct CLI warns if the lock is present.
- **Data to the page:** binary WebSocket messages for plots, decimated for display at about 5 Hz (frames arrive about every 51 ms with
  256 chirps × 200 µs):
  - range-Doppler map 446 × 256 as uint8 dB, about 114 kB per update;
  - raw capture 8 × 4096 as int16;
  - spectra.
  Detections are sent as JSON.

## 3. Wire protocol (shared by radard and the ESP32)
- `GET /api/info` gives the device kind, firmware/gateware version and capability list. `GET /api/state` gives the full tree.
  `POST /api/<group>/<command>` (e.g. `/api/slot/reset`) takes typed JSON arguments, listed in the OpenAPI schema (`/openapi.json`, `/docs`).
- `GET /ws` is a WebSocket carrying JSON `{"t":"state", ...}`, `{"t":"event", ...}`, `{"t":"cmd", ...}` / `{"t":"reply", ...}`,
  plus binary frames with a small header (kind, shape, dtype).
- **The ESP32 implements the same protocol**, so `radard` reaches the mini-carrier as a client of the ESP32's WebSocket (over Wi-Fi,
  or the same JSON lines over USB serial). The mini-carrier then needs a single protocol. Two command levels:
  - **low level** (`spi`, `gpio.set`, `gpio.get`, `i2c.read/write`): used by `radard`'s drivers (`LMX2491` runs unchanged on top);
  - **high level** (`card.power {on}`, rails V/I, `card.id`, `card.temp`, `capture.if`): used by the standalone page.
- Written down as a protocol document (`host/README.md` or `MEZZ_INTERFACE.md` appendix) before the ESP32 firmware starts.

## 4. Bench page
- **Panels**, drawn from the capability list:
  - carrier: version, IP/MAC, PG_ALL, buck sync, clocks/ref losses, LVDS lanes, AFE channels and gain;
  - slots: present, ID (type/rev/serial from the EEPROM), PGOOD, temperature, profile, enables, LMX lock;
  - stream: MB/s, packets, loss, socket-buffer errors;
  - run: frames processed/skipped, detections table;
  - the event log.
- **Order (owner, 2026-12-29):** hardware first (carrier, clocks, AFE), then the three slots on one row, then processing (run, detections, plots, log, console).
- **Commands:** buttons next to the value they affect. Destructive ones (AD9508 reset, card reset) ask for confirmation.
- **Plots:** raw capture viewer (bring-up step 9: window start, leakage beat and level), spectrum per channel, range-Doppler heatmap,
  detection list. These are candidate 1 in `GATEWARE_HOST_PLAN.md` ("after G6").
- **Front end: A, plain JS (owner, 2026-12-27).** The shared-page goal means a static page (HTML/JS files) that talks only to the JSON/WebSocket API.
  Server-rendered UIs (NiceGUI, Streamlit, HTMX fragments) would tie the page to Python and rule out the ESP32 copy.

  | Option | For | Against |
  |---|---|---|
  | **A. Plain JS, no build** (ES modules, uPlot for line plots, canvas for the heatmap) | Nothing to install; edit and reload; files go into the ESP32 flash (LittleFS, N16R8 = 16 MB) as they are; about 100 kB in total | State and DOM updates written by hand; gets untidy above a dozen panels; no type checking (JSDoc helps) |
  | B. Svelte + Vite (build step) | Components and reactive state; a small compiled bundle the ESP32 can still serve | Node/npm on the development machines, npm dependencies, a build step before each ESP32 image |

  Agent's recommendation: **A**. The page is a dashboard with a few plots, and A follows "working software with minimal effort". The
  API stays the same, so moving to B later only touches the page. Vendored third-party files (uPlot, MIT) go into `NOTICE` and the
  publish rules.
- **Location (owner, 2026-12-27):** `host/web/` (static files). The ESP32 firmware build copies the same files into its file-system image.

## 5. Mini-carrier
- First the regular path: the `radard` mini-carrier adapter with the low-level commands, so the existing drivers and profiles run
  unchanged.
- Standalone page on the ESP32 (scope can shrink, owner): power on/off, rail V/I, card ID/temperature, GPIO toggles, an IF capture trace.
  Card programming that lives in Python (LMX2491 ramp images, profiles) is **not** ported to the ESP32 unless that turns out to be cheap.
  Standalone, an LO card can be powered and inspected but not swept.
- The firmware has not started yet (`MINI_CARRIER_OPTIONS.md` §8a: pioarduino on the ESP32, STM32Cube HAL/LL on the STM32).

## 6. Operator UI (outline)
- **Prerequisite: a tracker.** `radarsim` stops at CFAR detections. Proposal: written in `sim/` first, like every other stage (golden
  reference, simulated scenes with known tracks). Detections become cartesian points, then go through gating, association and
  M-of-N initiation, then an α-β or Kalman filter per track.
- **Display, step 1:** PPI / B-scope page on the same web stack: coverage sector (180° per face), range rings (design range 172 m at
  Pd 0.5), detections, tracks with history and velocity vector, alarm zones. Usable on the bench with detections only, before the
  tracker exists.
- **Step 2: map overlay** (Leaflet or MapLibre). Radar site position and boresight heading entered by hand first, GPS/compass later.
  OpenStreetMap tiles are fine for light use, under OSM's tile-usage policy. For field use, pre-downloaded tiles or a local tile server
  are needed.
- **Step 3 (optional): track output** for other systems: JSON over UDP/WebSocket first. A standard format (e.g. ASTERIX; the right
  category for small drones is UNVERIFIED) only if a consumer needs it.

## 7. Phases
| Phase | Content | Needs |
|---|---|---|
| U0 | `radard` skeleton: carrier adapter, state tree and polling, commands, `/api` + `/ws`, lock file; CLI `--via` | carrier board 1 |
| U1 | bench page: status panels, commands, event log | U0 |
| U2 | stream in `radard`: run/record/replay controls, rate/loss, detections table | U1 |
| U3 | plots: raw capture, spectrum, range-Doppler | U2 |
| U4 | mini-carrier: protocol document, ESP32 firmware, `radard` adapter, standalone page subset | mini-carrier assembled |
| U5 | operator: PPI from detections, tracker in `sim/`, tracks on the PPI, map overlay | LO/RF cards on the bench |

## Status
- **U0 done on the simulator (2026-12-27, balha; board 1 off):** `radarhost ... serve` (FastAPI, port 8180 because 8080 is taken
  on balha), state tree, 20 commands, `/api`, `/docs`, `/ws`, lock file, CLI `--via`; simulated carrier `--sim`
  (`radarhost/simboard.py`). API and messages in `host/README.md`. Tests: `host/tests/test_server.py`. **Not yet run on
  hardware.**
- **U1 done on the simulator (2026-12-27):** bench page `host/web/` (plain JS, no third-party files): carrier, clocks, AFE/LVDS
  lanes, chirps/stream counters, one card per slot (ID, temperature, profile, GPIO with source; buttons only on register-driven
  outputs), event log, and a command console that builds a form for any command from its JSON schema. Status shown as icon +
  label (colour second), light/dark theme, disruptive commands ask first. Panels and buttons follow the capability list.
- **U2 done on the simulator (2026-12-27):** `radarhost/runner.py` (live run with ref-loss recovery, recording, replay) shared
  by `radarhost run`, the new `radarhost replay FILE` and radard (`run.*`, `record.*`, `replay.*`); page: run panel (live /
  record / replay controls, rates, loss counters, socket-buffer drops, processing time) and detection table. The simulated
  board streams real UDP frames (radarsim scene) so the chain is testable end to end. **Not yet run on hardware.**
- **U3 done on the simulator (2026-12-27):** binary plot messages on the WebSocket with a per-client subscription and rate
  (the owner's browser reaches balha over a VPN); page: range-Doppler map (sequential blue ramp, selected per theme, colour
  bar, detection rings, hover with range / velocity / dB), range profile, raw capture (`capture.raw`: time traces and dBFS
  spectra per channel, summary; the simulated board returns noise, DC, an fS/2 line and beat tones). Canvas only, no
  third-party files. **Not yet run on hardware.**
- **First run on board 1 (2026-12-29, balha, gateware 489af39, no cards fitted):** radard over Etherbone; state, link test
  (0/256), AFE bring-up from the API (offset 4, LSB first, swap 0, 0 lane errors, 0.12 s), raw capture (0.14 s; active AFE
  7/5 show the recorded fS/2 line at −40/−45 dBFS = 20/12 LSB peak, inside the 0.2–21.6 LSB of `CARRIER_BRINGUP.md` step 7),
  live run through radard 35 s (702 frames, 19.9 frames/s, 36 MB/s, 0 lost, 0 socket-buffer drops, processing 24 ms mean),
  page with live range-Doppler and capture, lock-file warning in the CLI. Then AD9508 reset with recovery (ref back in 30 ms,
  re-aligned, AFE set up again), buck sync on/off, and a 100-frame recording replayed through radard and the CLI; recordings
  are now saved in a background thread (the compressed save takes about 5 s and had stalled the receive loop). Not yet
  exercised on hardware: slot commands (no cards).

## 8. Open points (owner)
None for U0–U3.
