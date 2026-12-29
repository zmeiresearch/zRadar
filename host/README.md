# Host package `radarhost`

Python control of the carrier: register access (UARTbone, Etherbone), drivers (`afe5801`, `lmx2491`, `slot`), stream receiver and
frame assembly, the `radarhost` CLI and the bench service `radard`. Gateware side, register and packet formats, bench
procedures: `gw/README.md`. Plan: `design/GATEWARE_HOST_PLAN.md` (gateware + host), `design/UI_PLAN.md` (interfaces).

Install: `python3 -m venv .venv && .venv/bin/pip install -r host/requirements.txt -r sim/requirements.txt` (plus LiteX from
`gw/requirements.txt` for Etherbone). Tests: `.venv/bin/python -m pytest host/tests`.

## Board connection
One of `--port <tty>` (UARTbone), `--ip <addr>` (Etherbone), `--sim` (simulated carrier, `radarhost/simboard.py`: no
hardware; IDs, temperatures, AFE alignment, AD9508 reset and LMX lock behave plausibly) or `--via <url>` (through a running
radard). `--csr` selects the build's `csr.csv` (default `gw/build/carrier/csr.csv`; `--sim` uses its own copy,
`radarhost/data/sim_csr.csv`, from build 489af39: refresh it when the register map changes).

## radard (UI phase U0)
```
PYTHONPATH=host .venv/bin/python -m radarhost --ip 192.168.1.50 serve        # the board
PYTHONPATH=host .venv/bin/python -m radarhost --sim serve                    # simulator
PYTHONPATH=host .venv/bin/python -m radarhost --via http://balha:8180 afe bringup --channels 7,5
```
- Listens on all interfaces, port 8180 (`--listen`, `--http-port`; 8080 is taken on balha). **No authentication** (owner,
  2026-12-27): bench LAN only, never forward the port.
- **One owner:** while radard runs on real hardware it holds a lock file (`$RADARD_LOCK`, default `<tmp>/radard-<uid>.lock`).
  The direct CLI prints a warning when it finds one; use `--via`. `run --via` starts the run in radard and prints the newest
  frame once a second; `stream-test` does not go through radard.
- `http://<host>:8180/docs`: every command with its arguments, executable from the browser.

### API (shared with the mini-carrier's ESP32, `design/UI_PLAN.md` §3)
| Route | Content |
|---|---|
| `GET /api/info` | `kind` (`carrier`), `transport`, `board` (identity, IP/MAC), `slots`, `commands` (name, doc, `confirm`, JSON schema of the arguments) |
| `GET /api/state` | state tree, polled every second: `link`, `board`, `clocks`, `timing`, `adc`, `afe` (`config`, `lanes`), `slots.<n>` (`present`, `pgood`, `gpio_in/out/oe`, `gpio_src` per pin, `id`, `profile`, `temp_c`), `run` (`mode` live/replay/null, `settings`, rates, `assembler` counters, `rcvbuf_errors` since the start, processing ms, `recoveries`, `last` frame with up to 32 `detections`, `recording`, `saved`) |
| `GET /api/events` | last 200 commands: `seq`, `time`, `cmd`, `args`, `client`, `ok`, `result` / `error`, `ms` |
| `POST /api/<group>/<cmd>` | one route per command, JSON body; `{"ok": true, "result": ...}`; errors `{"ok": false, "error"}` with 409 (refused: act on the message), 422 (bad arguments), 503 (link timeout), 500 |
| `GET /ws` | WebSocket, JSON text frames, see below |

WebSocket messages, field `t` = type:
- server → client: `hello` (`info`, `events`) on connect, then `state` (`state`) every poll and right after any command,
  `event` (one event as in `/api/events`), `reply` (`id`, `ok`, `result` / `error`);
- client → server: `cmd` (`id` chosen by the client, `name` e.g. `slot.reset`, `args`); `sub` (`rd_hz` 0–10: range-Doppler
  rate for this client, 0 = none; `raw`: receive raw captures). Nothing binary is sent before a `sub`.
- server → client, binary frames (U3, `radarhost/server/plots.py`): uint32 LE header length, JSON header with `kind` and
  `parts` (name, dtype `u1`/`i2`/`f4`, shape, 8-byte aligned offset), then the arrays. `rd` (per processed frame, at most
  `rd_hz`): range-Doppler power as uint8 over `db_lo`…`db_hi` (median − 3 dB … peak), the range profile (peak over Doppler,
  dB), axes, detection cells. `raw` (after `capture.raw`, to every subscribed client): int16 8 × 4096 samples at 25 MS/s
  (sign-extended 12-bit codes), Hann spectra in dBFS (0 dBFS = full-scale sine, DC/Nyquist bins not doubled), per-channel
  `summary`.
- A client that reads too slowly loses old messages (queue of 64), never blocks the others.

Commands (U0): `board.leds`, `board.link_test`, `clock.sync`, `clock.ad9508_reset` (with `recover`: `adc.reset_clocks`),
`clock.clear_ref_lost`, `afe.bringup` / `setup` / `align` / `reset` / `power_down` / `read` / `write`, `slot.identify`,
`slot.profile` (board type from the EEPROM by default), `slot.release`, `capture.raw` (`ext_trigger`: start with the next chirp; over UARTbone it takes minutes), `slot.reset` (soft: release, profile reload; the
carrier cannot switch slot supplies; `reprogram` restarts an LO card's LMX2491), `slot.gpio`, `lo.start`, `reg.read`,
`reg.write`. Commands marked `confirm` are disruptive: the page asks first.

### Runs, recordings, replay (U2)
`run.start` (dst defaults to the local address on the route to the board; AFE set up unless `keep_afe`), `run.stop`,
`record.start` (`max_frames`, default 100: frames are held in memory, 1.83 MB each for the bench preset), `record.stop`,
`record.list`, `replay.start` (`speed` × the recorded rate, 0 = as fast as processing allows; `loop`), `replay.stop`. One live
run or replay at a time. Live run and replay share `radarhost/runner.py` with `radarhost run`, so the ref-loss recovery and the
recording format are the same; recordings go to `serve --rec-dir` (default `recordings/`, git-ignored) and replay offline
with `radarhost replay FILE`. With `--sim` the simulated board streams real UDP packets (drone loop 25–160 m, walker at
≈ 25 m, ≈ 2 frames/s).
