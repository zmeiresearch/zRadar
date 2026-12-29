// zRadar bench page (design/UI_PLAN.md U1): state from radard's WebSocket, commands as POST /api/<group>/<cmd>.
// Panels follow the capability list in the hello message, so a device with fewer commands shows fewer buttons.
// SPDX-License-Identifier: Apache-2.0

import { Heatmap, LineChart, unpack } from "./plots.js";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const hex = (v, n = 3) => "0x" + Number(v ?? 0).toString(16).toUpperCase().padStart(n, "0");

let info = null, cmds = {}, state = null, lastState = 0, prevWords = null, ws = null;

// GPIO names per board type (MEZZ_INTERFACE.md §4, radarhost/slot.py PROFILES)
const PIN_NAMES = {
  1: ["TRIG", "MOD (ramp flag)", "TX_MUTE (1 = muted)", "LOCK", "GAIN_EN", "CE (LMX2491)"],
  2: ["spare", "spare", "spare", "spare", "MODE (1 = sensitive)", "LNA_EN"],
};
const SLOT_ROLE = { 1: "RF1", 2: "RF2", 3: "LO" };      // bench plan (gw/radar_gw/soc.py)

// --- status indicators: icon + label, colour only as a second channel --------------------------------------------
const IND = { good: "✓", warn: "⚠", crit: "✕", off: "○" };
function ind(level, label) { return `<span class="st st-${level}">${IND[level]} ${esc(label)}</span>`; }
const yes = (v, good = "yes", bad = "no", badLevel = "crit") => (v ? ind("good", good) : ind(badLevel, bad));

function dl(rows) {
  return rows.filter(Boolean).map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join("");
}

// --- commands ------------------------------------------------------------------------------------------------------
async function run(name, args = {}, btn = null) {
  const c = cmds[name];
  if (!c) return;
  if (c.confirm && !confirm(`${name}\n${c.doc}\n\nArguments: ${JSON.stringify(args)}\n\nSend?`)) return;
  const [group, verb] = name.split(".");
  btn?.classList.add("busy");
  try {
    const r = await fetch(`api/${group}/${verb}`, { method: "POST", headers: { "Content-Type": "application/json" },
                                                    body: JSON.stringify(args) });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || JSON.stringify(d.detail || d));
    return d.result;
  } catch (e) {
    alert(`${name} failed:\n${e.message}`);
  } finally {
    btn?.classList.remove("busy");
  }
}

function bindStatic() {
  document.querySelectorAll("[data-cmd]").forEach((b) => b.addEventListener("click", () => run(b.dataset.cmd, {}, b)));
  document.querySelectorAll("[data-led]").forEach((b) =>
    b.addEventListener("click", () => run("board.leds", { [b.dataset.led]: !state?.board?.[b.dataset.led] }, b)));
  $("sync-tps").onclick = (e) => run("clock.sync", { tps: !state?.clocks?.tps_running }, e.target);
  $("sync-6v5").onclick = (e) => run("clock.sync", { v6v5: !state?.clocks?.v6v5_running }, e.target);
  $("ad-reset").onclick = (e) => run("clock.ad9508_reset", { recover: $("ad-recover").checked }, e.target);
  const afeArgs = () => ({ channels: $("afe-ch").value.split(",").map((x) => parseInt(x, 10)).filter((x) => x >= 1 && x <= 8),
                           gain: parseInt($("afe-gain").value, 10) });
  $("afe-bringup").onclick = (e) => run("afe.bringup", afeArgs(), e.target);
  $("afe-setup").onclick = (e) => run("afe.setup", afeArgs(), e.target);
  $("afe-pdn-on").onclick = (e) => run("afe.power_down", { on: true }, e.target);
  $("afe-pdn-off").onclick = (e) => run("afe.power_down", { on: false }, e.target);
  $("theme").onclick = () => {
    const dark = matchMedia("(prefers-color-scheme: dark)").matches;
    const cur = document.documentElement.dataset.theme || (dark ? "dark" : "light");
    document.documentElement.dataset.theme = cur === "dark" ? "light" : "dark";
    localStorage.setItem("theme", document.documentElement.dataset.theme);
    [rdMap, prof, rawT, rawF].forEach((c) => c.draw());          // canvas colours are read at draw time
  };
  const t = localStorage.getItem("theme");
  if (t) document.documentElement.dataset.theme = t;
}

function applyCapabilities() {
  // hide buttons for commands this device does not offer
  document.querySelectorAll("[data-cmd]").forEach((b) => (b.hidden = !cmds[b.dataset.cmd]));
  const need = { "sync-tps": "clock.sync", "sync-6v5": "clock.sync", "ad-reset": "clock.ad9508_reset",
                 "afe-bringup": "afe.bringup", "afe-setup": "afe.setup", "afe-pdn-on": "afe.power_down",
                 "afe-pdn-off": "afe.power_down" };
  for (const [id, c] of Object.entries(need)) $(id).hidden = !cmds[c];
  document.querySelectorAll("[data-led]").forEach((b) => (b.hidden = !cmds["board.leds"]));
  $("p-run").hidden = !cmds["run.start"];
  $("p-raw").hidden = !cmds["capture.raw"];
  buildRawChannels();
  buildSlots();
  buildConsole();
  refreshRecordings();
}

// --- panels --------------------------------------------------------------------------------------------------------
function renderCarrier(s) {
  const b = info?.board || {}, st = s.board || {};
  $("carrier").innerHTML = dl([
    ["link", yes(s.link?.ok, "OK", "lost")],
    ["PG_ALL", yes(st.pg_all, "all rails good", "a rail is down")],
    ["gateware", `<code>${esc(b.git_hash)}</code>${b.dirty ? " " + ind("warn", "dirty") : ""}`],
    ["build", `<span class="small">${esc(b.ident)}</span>`],
    ["address", `${esc(b.ip ?? "?")} · <code>${esc(b.mac ?? "?")}</code>`],
    ["uptime", fmtUptime(st.uptime_s)],
    ["button", `${st.button ? ind("warn", "pressed") : ind("off", "released")} · ${st.button_presses ?? 0} presses`],
  ]);
  document.querySelectorAll("[data-led]").forEach((btn) => btn.classList.toggle("on", !!st[btn.dataset.led]));
}

function renderClocks(s) {
  const c = s.clocks || {};
  const f = c.ref_freq_hz, ppm = f ? ((f - 100e6) / 100e6) * 1e6 : null;
  $("clocks").innerHTML = dl([
    ["ref (AD9508)", c.ad9508_resetting ? ind("warn", "in reset") : `${yes(c.ref_locked, "locked", "unlocked")} ${yes(c.ref_active, "active", "stopped")}`],
    ["ref frequency", f ? `${(f / 1e6).toFixed(6)} MHz <span class="muted">(${ppm >= 0 ? "+" : ""}${ppm.toFixed(1)} ppm)</span>` : ind("crit", "no clock")],
    ["ref losses", `${c.ref_losses ?? "?"} ${c.ref_lost ? ind("warn", "loss latched") : ""}`],
    ["buck sync TPS", `${c.tps_running ? ind("good", "2.000 MHz") : ind("off", "off")} · duty ${c.duty_tps ?? "?"} %`],
    ["buck sync 6V5", `${c.v6v5_running ? ind("good", "2.000 MHz") : ind("off", "off")} · duty ${c.duty_6v5 ?? "?"} % · phase ${c.phase_6v5 ?? "?"} %`],
  ]);
  $("sync-tps").classList.toggle("on", !!c.tps_running);
  $("sync-6v5").classList.toggle("on", !!c.v6v5_running);
}

function renderAfe(s) {
  const a = s.afe || {}, l = a.lanes || {}, cfg = l.cfg ?? 0;
  let rate = "";
  if (prevWords && l.words != null) {
    const dt = (s.time - prevWords.t), dw = (l.words - prevWords.w + 2 ** 32) % 2 ** 32;
    if (dt > 0.2) rate = `${(dw / dt / 1e6).toFixed(1)} M vectors/s`;
  }
  if (l.words != null) prevWords = { t: s.time, w: l.words };
  $("afe").innerHTML = dl([
    ["set-up", a.config ? `channels ${esc(a.config.channels.join(","))} · COARSE_GAIN ${a.config.gain} (${a.config.gain - 5} dB)` : ind("off", "not set up by radard")],
    ["LVDS", `${yes(l.aligned, "aligned", "not aligned", "warn")} · FCLK <code>${hex(l.fclk)}</code>`],
    ["deserializer", `offset ${cfg & 15} · swap ${cfg >> 4 & 1} · ${cfg >> 5 & 1 ? "LSB" : "MSB"} first · pattern check ${l.pattern ? "on" : "off"}`],
    ["sample vectors", rate || `${l.words ?? "?"}`],
  ]);
  const errs = l.errors || [], words = l.word || [];
  const on = new Set(a.config?.channels || []);
  $("lanes").innerHTML = "<tr><th>ch</th>" + [...Array(8)].map((_, i) => `<th>${i + 1}${on.has(i + 1) ? "●" : ""}</th>`).join("") + "</tr>"
    + "<tr><th>word</th>" + words.map((w) => `<td><code>${hex(w)}</code></td>`).join("") + "</tr>"
    + "<tr><th>errors</th>" + errs.map((e) => `<td>${!l.pattern ? `<span class="st-off" title="pattern checker off: count not current">${e}</span>`
                                                       : e ? ind("crit", e) : ind("good", "0")}</td>`).join("") + "</tr>";
}

function renderRun(s) {
  const t = s.timing || {}, a = s.adc || {}, r = s.run || {};
  const flag = (v, name) => (v ? ind("crit", name) : ind("good", `no ${name}`));
  const mode = r.mode === "live" ? ind("good", "live") : r.mode === "replay" ? ind("good", `replay ${r.settings?.replay ?? ""}`)
             : ind("off", "stopped");
  const since = r.mode && r.since ? ` since ${new Date(r.since * 1000).toLocaleTimeString()}` : "";
  const set = r.settings ? ` · ${esc(r.settings.config)} · AFE ${esc(r.settings.channels.join(","))} · gain ${r.settings.gain}` +
              (r.mode === "live" ? ` · → ${esc(r.settings.dst)}:${r.settings.udp_port}` : "") : "";
  $("run").innerHTML = dl([
    ["run", mode + since + (r.mode ? set : "")],
    r.error && ["last error", ind("crit", r.error)],
    ["chirp grid", `${t.running ? ind("good", "running") : ind("off", "stopped")} · frame ${t.frame ?? "?"} · chirp ${t.chirp ?? "?"}`],
    ["decimator", `${flag(a.overrun, "overrun")} ${flag(a.saturated, "saturation")} ${flag(a.drop, "drop")}`],
    ["board stream", `${a.udp_packets ?? "?"} packets sent · desync ${a.udp_desync ? ind("warn", a.udp_desync) : ind("good", "0")}`],
  ]);
  const as = r.assembler || {}, bad = (v, lvl = "crit") => (v ? ind(lvl, v) : ind("good", "0"));
  const cells = r.settings ? [
    ["frames/s", r.frames_per_s ?? "–"], ["packets/s", r.packets_per_s ?? "–"], ["≈ MB/s", r.mbyte_per_s ?? "–"],
    ["processed / skipped", `${r.frames_processed} / ${r.frames_skipped ? ind("warn", r.frames_skipped) : 0}`],
    ["processing ms (mean / max)", r.proc_ms_mean != null ? `${r.proc_ms_mean} / ${r.proc_ms_max} <span class="muted">of ${r.frame_period_ms}</span>` : "–"],
    ["ref-loss recoveries", r.recoveries ? ind("warn", r.recoveries) : "0"],
    ["packets lost", bad(as.lost)], ["incomplete frames", bad(as.incomplete)], ["Tx mismatch", bad(as.tx_mismatch)],
    ["late / restarts", `${as.late ?? 0} / ${as.restarts ?? 0}`], ["foreign / out of range", `${as.foreign ?? 0} / ${as.out_of_range ?? 0}`],
    ["socket-buffer drops", r.rcvbuf_errors == null ? "–" : bad(r.rcvbuf_errors)],
  ] : [];
  let html = "";
  for (let i = 0; i < cells.length; i += 3)
    html += "<tr>" + cells.slice(i, i + 3).map(([k, v]) => `<td>${esc(k)}</td><td>${v}</td>`).join("") + "</tr>";
  $("run-stats").innerHTML = html;
  const rec = r.recording;
  $("rec-info").innerHTML = rec ? ind("warn", `recording ${rec.frames} / ${rec.max_frames} frames → ${rec.file.split("/").pop()}`)
                                : r.saving?.length ? ind("warn", `saving ${esc(r.saving.map((f) => f.split("/").pop()).join(", "))} …`)
                                : r.saved?.length ? `last saved: ${esc(r.saved[r.saved.length - 1].split("/").pop())}` : "";
  const live = r.mode === "live", busy = !!r.mode;
  $("r-start").disabled = busy; $("r-stop").disabled = !live;
  $("rec-start").disabled = !live || !!rec; $("rec-stop").disabled = !rec;
  $("rp-start").disabled = busy || !$("rp-name").value; $("rp-stop").disabled = r.mode !== "replay";
  const nSaved = r.saved?.length || 0;                                  // saving runs in the background
  if (nSaved !== lastSaved) refreshRecordings();
  lastSaved = nSaved;
  renderDetections(r);
}

let lastSaved = 0;

function renderDetections(r) {
  const lf = r.last;
  if (!lf || lf.number < 0) { $("det-head").textContent = ""; $("det").innerHTML = `<tr><td colspan="6" class="muted">no frame yet</td></tr>`; return; }
  $("det-head").innerHTML = `frame ${lf.number} · ${lf.ok ? "complete" : ind("warn", `${lf.missing} chirps missing`)} · ` +
                            `${lf.detections.length} detections · ${lf.age_s} s ago`;
  $("det").innerHTML = lf.detections.length ? lf.detections.map((d) =>
    `<tr><td>${d.range_m.toFixed(1)}</td><td>${d.velocity_mps >= 0 ? "+" : ""}${d.velocity_mps.toFixed(2)}</td><td>${d.az_deg.toFixed(1)}</td>
     <td>${d.el_deg == null ? "–" : d.el_deg.toFixed(1)}</td><td>${d.snr_db.toFixed(1)}</td><td>${d.snr_nci_db.toFixed(1)}</td></tr>`).join("")
    : `<tr><td colspan="6" class="muted">none</td></tr>`;
}

async function refreshRecordings() {
  if (!cmds["record.list"]) return;
  const list = (await run("record.list")) || [];
  const sel = $("rp-name"), cur = sel.value;
  sel.innerHTML = list.length ? list.map((x) => `<option value="${esc(x.name)}">${esc(x.name)} (${x.mbyte} MB, ${esc(x.saved)})</option>`).join("")
                              : `<option value="">no recordings</option>`;
  if (list.some((x) => x.name === cur)) sel.value = cur;
}

function bindRun() {
  const num = (id) => parseInt($(id).value, 10);
  $("r-start").onclick = (e) => {
    const ch = $("r-ch").value.trim();
    run("run.start", { dst: $("r-dst").value.trim() || null, udp_port: num("r-port"), config: $("r-config").value,
                       channels: ch ? ch.split(",").map((x) => parseInt(x, 10)) : null, gain: num("r-gain"),
                       keep_afe: $("r-keep").checked, process: $("r-proc").checked }, e.target);
  };
  $("r-stop").onclick = (e) => run("run.stop", {}, e.target);
  $("rec-start").onclick = (e) => run("record.start", { name: $("rec-name").value.trim() || null, max_frames: num("rec-max") }, e.target);
  $("rec-stop").onclick = async (e) => { await run("record.stop", {}, e.target); refreshRecordings(); };
  $("rp-refresh").onclick = refreshRecordings;
  $("rp-start").onclick = (e) => run("replay.start", { name: $("rp-name").value, speed: parseFloat($("rp-speed").value),
                                                       loop: $("rp-loop").checked }, e.target);
  $("rp-stop").onclick = (e) => run("replay.stop", {}, e.target);
}

function buildSlots() {
  const box = $("slots");
  box.innerHTML = "";
  for (const n of info?.slots || []) {
    const sec = document.createElement("section");
    sec.className = "card";
    sec.id = `slot-${n}`;
    sec.innerHTML = `<h2>Slot ${n} · J${n} <span class="muted">(${SLOT_ROLE[n] || "?"} on the bench)</span></h2>
      <dl class="sd"></dl><table class="gpio"></table>
      <div class="actions">
        <button data-a="slot.identify">Identify</button>
        <button data-a="slot.profile">Load profile</button>
        <button data-a="slot.release">Release</button>
        <button data-a="slot.reset" class="danger">Reset card</button>
        <label class="lo-only"><input type="checkbox" class="reprog"> reprogram LMX</label>
        <button data-a="lo.start" class="lo-only">LO start</button>
      </div>`;
    sec.querySelectorAll("[data-a]").forEach((b) => {
      b.hidden = !cmds[b.dataset.a];
      b.onclick = () => {
        const args = { slot: n };
        if (b.dataset.a === "slot.reset") args.reprogram = sec.querySelector(".reprog").checked;
        run(b.dataset.a, args, b);
      };
    });
    box.appendChild(sec);
  }
}

function renderSlots(s) {
  for (const [n, d] of Object.entries(s.slots || {})) {
    const sec = $(`slot-${n}`);
    if (!sec) continue;
    const id = d.id, type = id?.type, isLo = type === 1;
    sec.classList.toggle("slot-empty", !d.present);
    sec.querySelectorAll("[data-a]").forEach((b) => (b.disabled = !d.present && b.dataset.a !== "slot.release"));
    sec.querySelectorAll(".lo-only").forEach((e) => (e.style.display = isLo ? "" : "none"));
    let card = ind("off", "—");
    if (id?.error) card = ind("warn", id.error);
    else if (id) card = `<b>${esc(id.name)}</b> rev ${id.rev} · serial ${id.serial}`;
    sec.querySelector(".sd").innerHTML = dl([
      ["card", d.present ? ind("good", "present") : ind("off", "empty")],
      d.present && ["PGOOD", yes(d.pgood, "rails good", "rail down")],
      d.present && ["ID EEPROM", card],
      d.present && ["temperature", d.temp_c != null ? `${d.temp_c.toFixed(1)} °C` : ind("off", "no TMP117")],
      ["profile", d.profile ? `${esc(PIN_NAMES[d.profile] ? (d.profile === 1 ? "LO" : "RF") : hex(d.profile, 2))} loaded` : ind("off", "none (pins high-Z)")],
    ]);
    const names = PIN_NAMES[d.profile] || PIN_NAMES[type] || [];
    const g = sec.querySelector(".gpio");
    if (!d.present && !d.gpio_oe) { g.innerHTML = ""; continue; }
    g.innerHTML = "<tr><th>GPIO</th><th>dir</th><th>out</th><th>in</th><th></th></tr>" + [...Array(6)].map((_, i) => {
      const oe = d.gpio_oe >> i & 1, out = d.gpio_out >> i & 1, inp = d.gpio_in >> i & 1;
      const src = (d.gpio_src || [])[i] || "reg";
      const btn = oe && src === "reg" && cmds["slot.gpio"] ? `<button class="small" data-pin="${i}" data-v="${out ? 0 : 1}">${out ? "set 0" : "set 1"}</button>` : "";
      return `<tr><td>${i} <span class="muted small">${esc(names[i] || "")}</span></td><td>${oe ? (src === "reg" ? "out" : `out ← ${esc(src)}`) : "in"}</td>
              <td>${oe && src === "reg" ? out : "·"}</td><td>${inp}</td><td>${btn}</td></tr>`;
    }).join("");
    g.querySelectorAll("button[data-pin]").forEach((b) =>
      (b.onclick = () => run("slot.gpio", { slot: Number(n), pin: Number(b.dataset.pin), value: b.dataset.v === "1" }, b)));
  }
}

function render(s) {
  state = s;
  lastState = Date.now();
  $("linkerr").hidden = !!s.link?.ok;
  $("linkerr").textContent = s.link?.ok ? "" : `Board link error: ${s.link?.error}`;
  renderCarrier(s);
  if (s.link?.ok) { renderClocks(s); renderAfe(s); renderSlots(s); }
  renderRun(s);                                    // replay works without the board link
}

// --- event log -----------------------------------------------------------------------------------------------------
function addEvent(ev, fresh = true) {
  const tr = document.createElement("tr");
  if (fresh) tr.className = "new";
  const t = new Date(ev.time * 1000).toLocaleTimeString();
  const res = ev.ok ? (ev.result == null ? ind("good", "ok") : `${ind("good", "ok")} <code>${esc(JSON.stringify(ev.result))}</code>`)
                    : ind("crit", ev.error);
  tr.innerHTML = `<td>${t}</td><td>${esc(ev.client)}</td><td><code>${esc(ev.cmd)}</code></td>
    <td><code>${esc(JSON.stringify(ev.args))}</code></td><td class="res" title="${esc(JSON.stringify(ev.result ?? ev.error))}">${res}</td><td>${ev.ms}</td>`;
  const body = $("log");
  body.insertBefore(tr, body.firstChild);
  while (body.children.length > 200) body.removeChild(body.lastChild);
}

// --- console: a form for any command, generated from its JSON schema ----------------------------------------------
function buildConsole() {
  const sel = $("c-name");
  sel.innerHTML = Object.keys(cmds).map((n) => `<option>${esc(n)}</option>`).join("");
  sel.onchange = buildForm;
  $("c-send").onclick = async (e) => {
    const name = sel.value, args = {};
    for (const el of $("c-form").querySelectorAll("[data-k]")) {
      const v = el.value.trim();
      if (v === "") continue;
      const k = el.dataset.k, ty = el.dataset.t;
      args[k] = ty === "boolean" ? v === "true" : ty === "integer" ? parseInt(v, v.toLowerCase().startsWith("0x") ? 16 : 10)
              : ty === "array" ? v.split(",").map((x) => parseInt(x, 10)) : v;
    }
    const r = await run(name, args, e.target);
    $("c-out").textContent = JSON.stringify(r, null, 2) ?? "ok";
  };
  buildForm();
}

function propType(p) {
  if (p.type) return p.type;
  const t = (p.anyOf || []).find((x) => x.type && x.type !== "null");
  return t ? t.type : "string";
}

function buildForm() {
  const c = cmds[$("c-name").value];
  $("c-doc").textContent = c ? c.doc + (c.confirm ? " (asks for confirmation)" : "") : "";
  const props = c?.args?.properties || {}, req = new Set(c?.args?.required || []);
  $("c-form").innerHTML = Object.entries(props).map(([k, p]) => {
    const ty = propType(p), def = p.default == null ? "" : Array.isArray(p.default) ? p.default.join(",") : String(p.default);
    const field = ty === "boolean"
      ? `<select data-k="${k}" data-t="boolean"><option value="">${req.has(k) ? "choose" : "unchanged"}</option>
           <option ${def === "true" ? "selected" : ""}>true</option><option ${def === "false" ? "selected" : ""}>false</option></select>`
      : `<input data-k="${k}" data-t="${ty}" value="${esc(def)}" size="${ty === "string" ? 20 : 8}">`;
    return `<label title="${esc(p.description || "")}">${esc(k)}${req.has(k) ? " *" : ""}${field}</label>`;
  }).join("") || '<span class="muted">no arguments</span>';
}

// --- connection ----------------------------------------------------------------------------------------------------
function fmtUptime(s) {
  if (s == null) return "?";
  const d = Math.floor(s / 86400), h = Math.floor(s / 3600) % 24, m = Math.floor(s / 60) % 60;
  return (d ? `${d} d ` : "") + `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

// --- plots (U3) ----------------------------------------------------------------------------------------------------
const rdMap = new Heatmap($("rd-canvas"), { xlabel: "range (m)", ylabel: "velocity (m/s)", empty: "no frame yet: start a live run or a replay" });
const prof = new LineChart($("prof-canvas"), { xlabel: "range (m)", ylabel: "dB", empty: "no frame yet",
                                              xfmt: (v) => `${v.toFixed(1)} m`, yfmt: (v) => `${v.toFixed(1)} dB` });
const rawT = new LineChart($("raw-time"), { xlabel: "time (µs)", ylabel: "codes", empty: "no capture yet", lineWidth: 1.2,
                                            xfmt: (v) => `${v.toFixed(2)} µs`, yfmt: (v) => v.toFixed(0) });
const rawF = new LineChart($("raw-spec"), { xlabel: "frequency (MHz)", ylabel: "dBFS", empty: "no capture yet", lineWidth: 1.2,
                                            xfmt: (v) => `${v.toFixed(3)} MHz`, yfmt: (v) => `${v.toFixed(1)} dBFS` });
let lastRaw = null;

function subscribe() {
  if (ws?.readyState === 1) ws.send(JSON.stringify({ t: "sub", rd_hz: $("rd-on").checked ? Number($("rd-hz").value) : 0, raw: true }));
}

function onPlot(buf) {
  const [h, a] = unpack(buf);
  if (h.kind === "rd") {
    const [rows, cols] = h.parts.find((p) => p.name === "rd").shape;
    rdMap.set({ img: a.rd, shape: [rows, cols], range: h.range_m, vel: h.velocity_mps, lo: h.db_lo, hi: h.db_hi, dets: h.dets });
    const dr = (h.range_m[1] - h.range_m[0]) / (cols - 1);
    prof.set([{ name: "peak", color: "--c1", y: a.profile }], h.range_m[0], dr);
    $("rd-head").textContent = `${h.source} · frame ${h.frame} · ${h.dets.length} detections`;
  } else if (h.kind === "raw") {
    lastRaw = [h, a];
    drawRaw();
    const cells = h.summary.map((r) => [`ch ${r.ch}`, `DC ${r.dc} · rms ${r.rms} · ` +
      (r.peak_hz == null ? "constant (powered down?)" : `peak ${(r.peak_hz / 1e6).toFixed(3)} MHz @ ${r.peak_dbfs} dBFS`)]);
    let html = "";
    for (let i = 0; i < cells.length; i += 2) html += "<tr>" + cells.slice(i, i + 2).map(([k, v]) => `<td>${k}</td><td>${v}</td>`).join("") + "</tr>";
    $("raw-sum").innerHTML = html;
    $("raw-head").textContent = `${new Date(h.time * 1000).toLocaleTimeString()}${h.ext_trigger ? " · chirp-triggered" : ""}` +
      (h.afe ? ` · AFE channels ${h.afe.channels.join(",")} at COARSE_GAIN ${h.afe.gain}` : "");
  }
}

function rawChannels() { return [...document.querySelectorAll("#raw-ch input:checked")].map((e) => Number(e.value)); }

function buildRawChannels() {
  const on = new Set(state?.afe?.config?.channels || [7, 5]);
  $("raw-ch").innerHTML = "channels " + [1, 2, 3, 4, 5, 6, 7, 8].map((k) =>
    `<label><input type="checkbox" value="${k}" ${on.has(k) ? "checked" : ""}><span class="sw" style="background:var(--c${k})"></span>${k}</label>`).join("");
  $("raw-ch").querySelectorAll("input").forEach((e) => (e.onchange = drawRaw));
}

function drawRaw() {
  if (!lastRaw) return;
  const [h, a] = lastRaw, n = 4096, nf = 2049, chans = rawChannels();
  const series = (arr, len) => chans.map((k) => ({ name: `ch ${k}`, color: `--c${k}`, y: arr.subarray((k - 1) * len, k * len) }));
  rawT.set(series(a.samples, n), 0, 1e6 / h.fs_hz);
  rawF.set(series(a.spectrum, nf), 0, h.fs_hz / 2 / (nf - 1) / 1e6, [-120, 0]);
}

function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${location.pathname.replace(/[^/]*$/, "")}ws`);
  ws.binaryType = "arraybuffer";
  ws.onopen = () => { $("conn").outerHTML = `<span id="conn">${ind("good", "connected")}</span>`; subscribe(); };
  ws.onclose = () => {
    $("conn").outerHTML = `<span id="conn">${ind("crit", "disconnected, retrying")}</span>`;
    setTimeout(connect, 2000);
  };
  ws.onmessage = (m) => {
    if (m.data instanceof ArrayBuffer) { onPlot(m.data); return; }
    const d = JSON.parse(m.data);
    if (d.t === "hello") {
      info = d.info;
      cmds = Object.fromEntries(info.commands.map((c) => [c.name, c]));
      $("kind").textContent = `${info.kind} · ${info.transport}`;
      $("sim").hidden = !/simulated/i.test(info.transport);
      applyCapabilities();
      $("log").innerHTML = "";
      (d.events || []).forEach((e) => addEvent(e, false));
    } else if (d.t === "state") render(d.state);
    else if (d.t === "event") addEvent(d);
  };
}

setInterval(() => {
  if (!lastState) return;
  const age = (Date.now() - lastState) / 1000;
  $("age").innerHTML = age > 3 ? ind("warn", `state ${age.toFixed(0)} s old`) : `updated ${new Date(lastState).toLocaleTimeString()}`;
}, 500);

bindStatic();
bindRun();
$("rd-on").onchange = subscribe;
$("rd-hz").onchange = subscribe;
$("raw-cap").onclick = (e) => run("capture.raw", { ext_trigger: $("raw-ext").checked }, e.target);   // the plot arrives by broadcast
connect();
