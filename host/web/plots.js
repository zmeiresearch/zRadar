// Canvas plots for the bench page (U3): line charts with crosshair tooltip, range-Doppler heatmap with hover and detection
// rings. No libraries. Colours from the CSS variables (light/dark selected, not flipped). SPDX-License-Identifier: Apache-2.0

const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function niceTicks(lo, hi, n = 6) {
  const span = hi - lo || 1, raw = span / n, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9 * span; v += step) out.push(+v.toFixed(10));
  return out;
}

function fmt(v) {
  const a = Math.abs(v);
  if (a >= 1e6) return (v / 1e6).toFixed(a >= 1e7 ? 0 : 1) + "M";
  if (a >= 1e3) return (v / 1e3).toFixed(a >= 1e4 ? 0 : 1) + "k";
  return Number.isInteger(v) ? String(v) : v.toFixed(Math.abs(v) < 1 ? 2 : 1);
}

// A plot area: canvas sized to its box (device pixels), margins, data->pixel transforms, recessive grid and axis labels.
class Frame {
  constructor(canvas, opts) {
    this.c = canvas; this.o = opts;
    this.m = { l: 52, r: opts.right ?? 12, t: opts.top ?? 10, b: 34 };
    this.tip = document.createElement("div");
    this.tip.className = "tip";
    this.tip.hidden = true;
    canvas.parentElement.appendChild(this.tip);
  }
  size() {
    const dpr = window.devicePixelRatio || 1, w = this.c.clientWidth, h = this.c.clientHeight;
    if (this.c.width !== Math.round(w * dpr) || this.c.height !== Math.round(h * dpr)) {
      this.c.width = Math.round(w * dpr); this.c.height = Math.round(h * dpr);
    }
    const g = this.c.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.w = w; this.h = h;
    this.pw = w - this.m.l - this.m.r; this.ph = h - this.m.t - this.m.b;
    return g;
  }
  setRange(x0, x1, y0, y1) { Object.assign(this, { x0, x1, y0, y1 }); }
  X(v) { return this.m.l + ((v - this.x0) / (this.x1 - this.x0)) * this.pw; }
  Y(v) { return this.m.t + (1 - (v - this.y0) / (this.y1 - this.y0)) * this.ph; }
  invX(px) { return this.x0 + ((px - this.m.l) / this.pw) * (this.x1 - this.x0); }
  invY(py) { return this.y0 + (1 - (py - this.m.t) / this.ph) * (this.y1 - this.y0); }
  axes(g, grid = true) {
    g.font = "11px system-ui, sans-serif";
    g.lineWidth = 1;
    const ink = css("--text-2"), line = css("--line");
    g.fillStyle = ink; g.strokeStyle = line;
    g.textAlign = "center"; g.textBaseline = "top";
    for (const v of niceTicks(this.x0, this.x1, Math.max(3, Math.floor(this.pw / 80)))) {
      const x = this.X(v);
      if (grid) { g.beginPath(); g.moveTo(x, this.m.t); g.lineTo(x, this.m.t + this.ph); g.stroke(); }
      g.fillText(fmt(v), x, this.m.t + this.ph + 4);
    }
    g.textAlign = "right"; g.textBaseline = "middle";
    for (const v of niceTicks(this.y0, this.y1, Math.max(3, Math.floor(this.ph / 40)))) {
      const y = this.Y(v);
      if (grid) { g.beginPath(); g.moveTo(this.m.l, y); g.lineTo(this.m.l + this.pw, y); g.stroke(); }
      g.fillText(fmt(v), this.m.l - 5, y);
    }
    g.textAlign = "center"; g.textBaseline = "bottom";
    g.fillText(this.o.xlabel || "", this.m.l + this.pw / 2, this.h - 1);
    g.save(); g.translate(11, this.m.t + this.ph / 2); g.rotate(-Math.PI / 2); g.textBaseline = "middle";
    g.fillText(this.o.ylabel || "", 0, 0); g.restore();
  }
  showTip(px, py, html) {
    this.tip.innerHTML = html;
    this.tip.hidden = false;
    const left = px + 14 + this.tip.offsetWidth > this.w ? px - 14 - this.tip.offsetWidth : px + 14;
    this.tip.style.left = `${left}px`; this.tip.style.top = `${Math.max(0, py - 10)}px`;
  }
}

// series: [{name, color (CSS var name), y: typed array}], x: {x0, dx} (uniform) ; ylim: [lo, hi] or null (auto)
export class LineChart extends Frame {
  constructor(canvas, opts) {
    super(canvas, opts);
    this.series = []; this.hover = null;
    canvas.addEventListener("mousemove", (e) => { this.hover = e.offsetX; this.draw(); });
    canvas.addEventListener("mouseleave", () => { this.hover = null; this.tip.hidden = true; this.draw(); });
    new ResizeObserver(() => this.draw()).observe(canvas);
  }
  set(series, x0, dx, ylim = null) { this.series = series; this.x0d = x0; this.dx = dx; this.ylim = ylim; this.draw(); }
  draw() {
    const g = this.size();
    g.clearRect(0, 0, this.w, this.h);
    const s = this.series.filter((v) => v.y && v.y.length);
    if (!s.length) { g.fillStyle = css("--text-2"); g.font = "12px system-ui"; g.fillText(this.o.empty || "no data", this.m.l + 8, this.m.t + 16); return; }
    const n = s[0].y.length;
    let lo = Infinity, hi = -Infinity;
    if (this.ylim) [lo, hi] = this.ylim;
    else for (const v of s) for (let i = 0; i < v.y.length; i++) { const y = v.y[i]; if (y < lo) lo = y; if (y > hi) hi = y; }
    if (!(hi > lo)) { lo -= 1; hi += 1; }
    const pad = this.ylim ? 0 : (hi - lo) * 0.05;
    this.setRange(this.x0d, this.x0d + this.dx * (n - 1), lo - pad, hi + pad);
    this.axes(g);
    g.save();
    g.beginPath(); g.rect(this.m.l, this.m.t, this.pw, this.ph); g.clip();
    g.lineWidth = this.o.lineWidth ?? 1.5; g.lineJoin = "round";
    const step = Math.max(1, Math.floor(n / (this.pw * 2)));          // decimate to ~2 points per pixel (min/max kept)
    for (const v of s) {
      g.strokeStyle = css(v.color);
      g.beginPath();
      for (let i = 0; i < n; i += step) {
        let a = v.y[i], b = v.y[i];
        for (let k = 1; k < step && i + k < n; k++) { a = Math.min(a, v.y[i + k]); b = Math.max(b, v.y[i + k]); }
        const x = this.X(this.x0d + this.dx * i);
        if (i === 0) g.moveTo(x, this.Y(a)); else g.lineTo(x, this.Y(a));
        if (b !== a) g.lineTo(x, this.Y(b));
      }
      g.stroke();
    }
    g.restore();
    if (this.hover != null && this.hover >= this.m.l && this.hover <= this.m.l + this.pw) {
      const i = Math.max(0, Math.min(n - 1, Math.round((this.invX(this.hover) - this.x0d) / this.dx)));
      const x = this.X(this.x0d + this.dx * i);
      g.strokeStyle = css("--text-2"); g.lineWidth = 1;
      g.beginPath(); g.moveTo(x, this.m.t); g.lineTo(x, this.m.t + this.ph); g.stroke();
      for (const v of s) {                                            // >= 8 px marker with a surface ring
        g.beginPath(); g.arc(x, this.Y(v.y[i]), 4, 0, 2 * Math.PI);
        g.fillStyle = css(v.color); g.fill(); g.lineWidth = 2; g.strokeStyle = css("--surface"); g.stroke();
      }
      const xv = this.x0d + this.dx * i;
      this.showTip(x, this.m.t, `<b>${this.o.xfmt ? this.o.xfmt(xv) : fmt(xv)}</b>` + s.map((v) =>
        `<div><span class="sw" style="background:var(${v.color})"></span>${v.name}: ${this.o.yfmt ? this.o.yfmt(v.y[i]) : v.y[i].toFixed(1)}</div>`).join(""));
    }
  }
}

// Sequential ramp (one hue, near-surface -> dark blue in light mode; near-surface -> light blue in dark mode)
const RAMP_LIGHT = ["#f4f9ff", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];
const RAMP_DARK = ["#1c1f24", "#0e3d7e", "#1757ac", "#2370cd", "#338ced", "#6aabf1", "#9dc8f7", "#cce3fd"];

function hexRgb(h) { return [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)); }

export function rampLUT(dark) {
  const stops = (dark ? RAMP_DARK : RAMP_LIGHT).map(hexRgb), lut = new Uint8ClampedArray(256 * 4);
  for (let i = 0; i < 256; i++) {
    const t = (i / 255) * (stops.length - 1), k = Math.min(stops.length - 2, Math.floor(t)), f = t - k;
    for (let c = 0; c < 3; c++) lut[4 * i + c] = stops[k][c] + (stops[k + 1][c] - stops[k][c]) * f;
    lut[4 * i + 3] = 255;
  }
  return lut;
}

export const isDark = () => document.documentElement.dataset.theme === "dark" ||
  (!document.documentElement.dataset.theme && matchMedia("(prefers-color-scheme: dark)").matches);

// Range-Doppler map: x = range (columns), y = velocity (rows); img uint8 (rows, cols); value = lo + img/255 * (hi - lo) dB
export class Heatmap extends Frame {
  constructor(canvas, opts) {
    super(canvas, { ...opts, right: 64, top: 20 });
    this.d = null; this.hover = null;
    canvas.addEventListener("mousemove", (e) => { this.hover = [e.offsetX, e.offsetY]; this.draw(); });
    canvas.addEventListener("mouseleave", () => { this.hover = null; this.tip.hidden = true; this.draw(); });
    new ResizeObserver(() => this.draw()).observe(canvas);
  }
  set(d) { this.d = d; this.draw(); }
  draw() {
    const g = this.size();
    g.clearRect(0, 0, this.w, this.h);
    const d = this.d;
    if (!d) { g.fillStyle = css("--text-2"); g.font = "12px system-ui"; g.fillText(this.o.empty || "no data", this.m.l + 8, this.m.t + 16); return; }
    const [rows, cols] = d.shape, [r0, r1] = d.range, [v0, v1] = d.vel;
    const dr = (r1 - r0) / (cols - 1), dv = (v1 - v0) / (rows - 1);
    this.setRange(r0 - dr / 2, r1 + dr / 2, v0 - dv / 2, v1 + dv / 2);
    // image: row 0 = lowest velocity, drawn at the bottom
    const lut = rampLUT(isDark()), im = new ImageData(cols, rows);
    for (let r = 0; r < rows; r++) {
      const src = r * cols, dst = (rows - 1 - r) * cols;
      for (let c = 0; c < cols; c++) im.data.set(lut.subarray(4 * d.img[src + c], 4 * d.img[src + c] + 4), 4 * (dst + c));
    }
    const off = new OffscreenCanvas(cols, rows);
    off.getContext("2d").putImageData(im, 0, 0);
    g.imageSmoothingEnabled = false;
    g.drawImage(off, this.m.l, this.m.t, this.pw, this.ph);
    this.axes(g, false);
    // colour bar
    const bx = this.m.l + this.pw + 14, bw = 10;
    for (let i = 0; i < this.ph; i++) {
      const k = Math.round(255 * (1 - i / this.ph));
      g.fillStyle = `rgb(${lut[4 * k]},${lut[4 * k + 1]},${lut[4 * k + 2]})`;
      g.fillRect(bx, this.m.t + i, bw, 1);
    }
    g.fillStyle = css("--text-2"); g.textAlign = "left"; g.textBaseline = "middle"; g.font = "11px system-ui";
    for (const v of niceTicks(d.lo, d.hi, 5)) {
      const y = this.m.t + (1 - (v - d.lo) / (d.hi - d.lo)) * this.ph;
      g.fillText(fmt(v), bx + bw + 4, y);
    }
    g.textBaseline = "bottom"; g.fillText("dB", bx, this.m.t - 4);
    // detection rings: 2 px ink ring with a 2 px surface ring under it
    for (const [db, rb] of d.dets) {
      const x = this.X(r0 + rb * dr), y = this.Y(v0 + db * dv);
      g.beginPath(); g.arc(x, y, 7, 0, 2 * Math.PI);
      g.lineWidth = 4; g.strokeStyle = css("--surface"); g.stroke();
      g.lineWidth = 2; g.strokeStyle = css("--text"); g.stroke();
    }
    if (this.hover) {
      const [px, py] = this.hover;
      if (px >= this.m.l && px <= this.m.l + this.pw && py >= this.m.t && py <= this.m.t + this.ph) {
        const c = Math.round((this.invX(px) - r0) / dr), r = Math.round((this.invY(py) - v0) / dv);
        if (c >= 0 && c < cols && r >= 0 && r < rows) {
          const db = d.lo + (d.img[r * cols + c] / 255) * (d.hi - d.lo);
          const det = d.dets.find(([dbin, rbin]) => dbin === r && rbin === c);
          this.showTip(px, py, `<b>${(r0 + c * dr).toFixed(1)} m · ${(v0 + r * dv).toFixed(2)} m/s</b><div>${db.toFixed(1)} dB` +
            `${d.img[r * cols + c] === 0 ? " (or below)" : ""}</div>${det ? `<div>detection, SNR ${det[4].toFixed(1)} dB</div>` : ""}`);
        }
      } else this.tip.hidden = true;
    }
  }
}

// binary plot message: uint32 header length, JSON header, 8-byte aligned arrays (radarhost/server/plots.py)
export function unpack(buf) {
  const n = new DataView(buf).getUint32(0, true);
  const hdr = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
  const T = { u1: Uint8Array, i2: Int16Array, f4: Float32Array };
  const arr = {};
  for (const p of hdr.parts) arr[p.name] = new T[p.dtype](buf, p.offset, p.shape.reduce((a, b) => a * b, 1));
  return [hdr, arr];
}
