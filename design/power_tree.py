#!/usr/bin/env python3
"""Power trees of the carrier, the LO card and the RF card as SVG + PNG (design/*_POWER_TREE.*).

The trees are data below, transcribed from the schematics (carrier: netlist of the hand-owned power,
clocks and slot sheets; LO: generated power sheet; RF: design input 4.8, no sheet yet).
Currents are propagated from the loads to the input and printed under every rail:
  load      typ / max current (A) given in the data (datasheet where quoted, else design estimate)
  LDO       I_in = I_out + I_gnd(I_out)        (ground current per part, IGND below)
  switch    I_in = I_out
  buck      I_in = V_out * I_out / (eta * V_in) (eta ASSUMED, as in power_dissipation.py)
  filter    I_in = I_out
The carrier's slot loads are the 6V5 / 12V input currents of the LO card plus two RF cards.
typ = expected (RF cards in robust mode), max = budget (RF cards in sensitive mode).
Run: python3 -I design/power_tree.py   (PNG needs rsvg-convert; the SVG is always written)."""
import os, shutil, subprocess
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))

# ground (quiescent) current in A as a function of the output current, from the datasheets
IGND = {
    "TPS7A47": lambda i: (0.58 + (6.1 - 0.58) * i) * 1e-3,     # 0.58 mA at 0 A, 6.1 mA at 1 A (typ, electrical table)
    "TPS7A94": lambda i: (15 + (41 - 15) * i) * 1e-3,          # 15 mA at 0.1 mA, 41 mA at 1 A (typ, §6.5): linear between
    "MCP1703": lambda i: 2e-6,                                 # 2 uA typ (light load; vs load only as a graph)
    "TPS7A2033": lambda i: 0.1e-3,                              # ~100 uA class: UNVERIFIED, negligible
    "switch": lambda i: 0.0,                                    # TPS22918 load switch
}

# junction-to-ambient thermal resistance, K/W (same values as power_dissipation.py; TPS7A2033 UNVERIFIED)
THETA = {"TPS7A47": 32.5, "TPS7A94": 46.1, "MCP1703": 62.0, "TPS7A2033": 50.0, "LM53603": 42.5, "TPS62913": 87.7}

def N(kind, lines, rail=None, *children, v=None, part=None, eta=None, i=None, ext=None, dnp=False):
    """kind: inp prot buck filt ldo load; lines: box text (first line bold); rail: output net name;
    v: output voltage (rail); part: key of IGND for LDOs/switches; eta: (typ, max) for bucks;
    i: (typ, max) load current in A; ext: name of an external input current (slot loads from the card trees)."""
    return dict(kind=kind, lines=lines, rail=rail, children=list(children), v=v, part=part, eta=eta, i=i, ext=ext, dnp=dnp)

# ------------------------------------------------------------------ LO card (design input rev 0.3.9, hand-owned power sheet)
LO = N("inp", ["RMI J1", "6V5 pins 1-3, 12V pin 4"], None,
  N("filt", ["FB1 + 10 uF + 100 nF", "(rmi sheet)"], "+6V5",
    N("ldo", ["U10 TPS7A47 (ANY-OUT)", "LDO 6.0 V, EN = GAIN_EN", "link R100"], "+6V0",
      N("load", ["PMA3-T + PMA3-L (links R300/R310)", "2 x 77 mA typ, 94 max at 6 V", "(datasheet p. 2)"], i=(0.154, 0.188)),
      v=6.0, part="TPS7A47"),
    N("ldo", ["U11 TPS7A47 (ANY-OUT)", "LDO 5.0 V", "link R101"], "+5V0",
      N("load", ["LMX2491 Vcp 10-19 mA (Icp 1.6-3.1 mA),", "HSWA2 VDD 0.2 mA"], i=(0.015, 0.020)),
      N("ldo", ["U13 TPS7A94", "LDO 3.3 V, PG", "link R123"], "+3V3",
        N("load", ["LMX2491 Vcc 50 mA (fPD 100 MHz),", "EEPROM, gates, LEDs, 4.7k pull-ups"], i=(0.055, 0.060)),
        v=3.3, part="TPS7A94"),
      v=5.0, part="TPS7A47"),
    N("ldo", ["U19 TPS7A47 (ANY-OUT straps)", "LDO 5.1 V (3.1 V for HMC431)", "link R145"], "+V_VCO",
      N("filt", ["R223 4.7 ohm + C219 4.7 uF", "RC post-filter (pll sheet)"], "VCO_VCC",
        N("load", ["V940ME03-LF VCO", "26 mA typ, 32 max (datasheet)"], i=(0.026, 0.032)), v=4.97),
      v=5.1, part="TPS7A47"),
    v=6.5),
  N("filt", ["FB2 + 10 uF + 100 nF", "(rmi sheet)"], "+12V",
    N("ldo", ["U12 TPS7A47 (DNP)", "LDO 10 V", "link R102 (DNP)"], "+10V",
      N("load", ["OPA210 active loop-filter", "option only (DNP): 0 mA"], i=(0.0, 0.0)),
      v=10.0, part="TPS7A47", dnp=True),
    v=12.0),
  v=None)

# ------------------------------------------------------------------ RF card (design input 4.8; no power sheet yet)
RF = N("inp", ["RMI J1", "6V5 pins 1-3, 12V pin 4"], None,
  N("filt", ["FB1 + 10 uF + 100 nF", "(rmi sheet)"], "+6V5",
    N("ldo", ["TPS7A47", "LDO 5.0 V"], "5V_LNA",
      N("load", ["PMA3 #1 (always)", "60 mA at 5 V (datasheet p. 2)"], i=(0.060, 0.060)),
      N("ldo", ["TPS22918 load switch", "sensitive mode only"], "5V_LNA2",
        N("load", ["PMA3 #2: off (typ, robust mode),", "60 mA (max, sensitive mode)"], i=(0.0, 0.060)),
        v=5.0, part="switch"),
      N("ldo", ["TPS7A2033", "LDO 3.3 V (fixed)"], "+3V3",
        N("load", ["JSW2 switches (uA), EEPROM,", "logic, LEDs, 4.7k pull-ups"], i=(0.010, 0.010)),
        v=3.3, part="TPS7A2033"),
      v=5.0, part="TPS7A47"),
    v=6.5),
  N("filt", ["FB2 + 10 uF + 100 nF", "(rmi sheet)"], "+12V",
    N("ldo", ["TPS7A47", "LDO 10 V"], "+10V",
      N("load", ["OPA1611, Vref_mid"], i=(0.009, 0.010)),
      v=10.0, part="TPS7A47"),
    v=12.0),
  v=None)

# ------------------------------------------------------------------ carrier (rev 0.4.38)
CARRIER = N("inp", ["12 V in", "J80 / J81", "TVS D80, C800"], None,
  N("prot", ["U93 TPS25921A", "eFuse: OVP 15.3 V,", "ILIM 1.5 A (or link R805)"], "12V_PROT",
    N("buck", ["U81 LM53603", "buck 6.5 V, 3 A", "L80, FB80"], "+6V5",
      N("load", ["Slots J1-J3, 6V5 pins", "FB11/21/31 + 10 uF each", "= LO + 2 x RF card trees"], ext="6V5"),
      v=6.5, eta=(0.88, 0.86), part="LM53603"),
    N("ldo", ["U83 MCP1703 (SOT-223)", "LDO 3.3 V"], "+3V3_AON",
      N("load", ["Sync and LED buffers", "U82, U88, U500, EN/SYNC pull-up", "starts the bucks"], i=(0.008, 0.010)),
      v=3.3, part="MCP1703"),
    N("filt", ["R816 link", "+12V, then per slot:", "FB12/22/32 + 10 uH + 10 + 47 uF"], "SLOT_12V",
      N("load", ["Slots' 12V pins (<= 100 mA each)", "= LO + 2 x RF card trees", "(LO 10 V option DNP)"], ext="12V"),
      v=12.0),
    N("buck", ["L84 link, U84 TPS62913", "buck 5.0 V, 3 A", "L81, FB81, link R845"], "+5V0",
      N("load", ["i9 module (J10, 5 V pins)", "estimate 0.6 / 0.8 A"], i=(0.60, 0.80)),
      N("ldo", ["U92 MCP1703 (SOT-223)", "LDO 3.3 V"], "+3V3_D",
        N("load", ["FT2232H USB-JTAG, 93LC46B,", "SN74LV1T32, J61", "(FT2232H ~70 mA UNVERIFIED)"], i=(0.050, 0.085)),
        v=3.3, part="MCP1703"),
      v=5.0, eta=(0.90, 0.88), part="TPS62913"),
    N("buck", ["L85 link, U85 TPS62913", "buck 3.8 V, 3 A", "L82, FB82, link R849"], "+3V8",
      N("ldo", ["U89 TPS7A94", "LDO 3.3 V"], "+3V3_A",
        N("load", ["FB1001 -> AFE AVDD3"], i=(0.008, 0.010)),
        v=3.3, part="TPS7A94"),
      N("ldo", ["U87 TPS7A94", "LDO 3.3 V (clock)"], "+3V3_CLK",
        N("load", ["AD9508 (U95)", "clock chain 110-125 mA minus the XO"], i=(0.095, 0.100)),
        N("filt", ["FB950", "80R @ 100 MHz"], "+3V3_XO",
          N("load", ["XO Y95 CCHD-950", "15 mA typ, 25 max (datasheet)"], i=(0.015, 0.025)), v=3.3),
        v=3.3, part="TPS7A94"),
      v=3.8, eta=(0.85, 0.83), part="TPS62913"),
    N("buck", ["L86 link, U86 TPS62913", "buck 2.4 V, 3 A", "L83, FB83, link R853"], "+2V4",
      N("ldo", ["U90 TPS7A94", "LDO 1.8 V"], "+1V8_A",
        N("load", ["FB1002 -> AFE AVDD18"], i=(0.200, 0.244)),
        v=1.8, part="TPS7A94"),
      N("ldo", ["U91 TPS7A94", "LDO 1.8 V"], "+1V8_D",
        N("load", ["FB1004 -> AFE DVDD18 + FVDD"], i=(0.100, 0.160)),
        v=1.8, part="TPS7A94"),
      v=2.4, eta=(0.82, 0.80), part="TPS62913"),
    v=12.0),
  v=12.0)

def solve(n, k, vin, ext):
    """Input current of node n for case k (0 typ, 1 max); stores n['iout'][k]."""
    n.setdefault("iout", [0.0, 0.0]); n.setdefault("p", [None, None])
    if n["kind"] == "load":
        iout = ext[n["ext"]][k] if n["ext"] else n["i"][k]
        n["iout"][k] = iout
        return iout
    iout = sum(solve(ch, k, n["v"] if n["v"] else vin, ext) for ch in n["children"])
    n["iout"][k] = iout
    if n["dnp"]: return 0.0                             # not fitted: draws nothing
    if n["kind"] == "ldo":
        ig = IGND[n["part"]](iout)
        n["p"][k] = (vin - n["v"]) * iout + vin * ig      # same formula as power_dissipation.py (switch: Ron loss ignored)
        return iout + ig
    if n["kind"] == "buck":
        pout = n["v"] * iout
        n["p"][k] = pout * (1 / n["eta"][k] - 1)
        return pout / (n["eta"][k] * vin)
    return iout                                          # filter, link, eFuse, input

def card_inputs(tree):
    """6V5 and 12V input currents (typ, max) of a card tree, after solve()."""
    by = {ch["rail"]: ch["iout"] for ch in tree["children"]}
    return by["+6V5"], by["+12V"]

TREES = [
    ("LO_POWER_TREE", "LO card power tree (design input rev 0.3.9)", LO,
     "PGOOD (RMI pin 23) = PG of the 3.3 V TPS7A94; the TPS7A47s have no PG pin (+6V0, +V_VCO unmonitored). Every rail has a 0 ohm link with test points on both sides. 6V5 budget 0.45 A."),
    ("RF_POWER_TREE", "RF card power tree (design input 4.8, power sheet not drawn yet)", RF,
     "typ = robust mode (PMA3 #2 off), max = sensitive mode. OPEN: design input 4.8 assumes PG outputs for RMI PGOOD, but neither the TPS7A47 nor the fixed TPS7A2033 has a PG pin."),
    ("CARRIER_POWER_TREE", "Carrier power tree (rev 0.4.38: power, clocks and slot sheets)", CARRIER,
     "Connections from the carrier netlist. Slot loads = LO card + 2 RF cards from their trees. Buck efficiencies ASSUMED (88/90/85/82 % typ, 2 points lower max), loads mostly design estimates (UNVERIFIED). L84-L86: 0 ohm input links (2.2 uH option)."),
]

STYLE = """ text{font-family:Helvetica,Arial,sans-serif}
 .title{font-size:20px;font-weight:700;fill:#1a202c}
 .t1{font-size:13px;font-weight:700;fill:#1a202c}
 .t2{font-size:12px;fill:#2d3748}
 .rt{font-size:13px;font-weight:700;fill:#744210}
 .ri{font-size:11px;font-weight:700;fill:#9c4221}
 .note{font-size:11px;fill:#4a5568}
 .pl{font-size:11px;font-weight:700;fill:#2a4365}
 .inp{fill:#edf2f7;stroke:#718096;stroke-width:1.5}
 .prot{fill:#fed7d7;stroke:#c53030;stroke-width:1.5}
 .buck{fill:#bee3f8;stroke:#2b6cb0;stroke-width:1.5}
 .filt{fill:#e9d8fd;stroke:#6b46c1;stroke-width:1.5}
 .ldo{fill:#c6f6d5;stroke:#2f855a;stroke-width:1.5}
 .load{fill:#ffffff;stroke:#718096;stroke-width:1.2}
 .rail{fill:#feebc8;stroke:#c05621;stroke-width:1.5}
 .ar{fill:none;stroke:#4a5568;stroke-width:1.6}
 .ln{fill:none;stroke:#c05621;stroke-width:3}"""

BOX_W, LOAD_W, RAIL_GAP, BUS_GAP, ROW = 210, 270, 14, 26, 80
X0, Y0 = 20, 60

def fmt(i):
    """typ / max current, mA below 1 A."""
    t, m = i
    if m < 0.995: return f"{t * 1e3:.0f} / {m * 1e3:.0f} mA"
    return f"{t:.2f} / {m:.2f} A"

def ploss(n):
    """loss line of a regulator box: typ / max, plus the junction rise for parts with a theta."""
    t, m = n["p"]
    txt = f"loss {t * 1e3:.0f} / {m * 1e3:.0f} mW" if m < 0.995 else f"loss {t:.2f} / {m:.2f} W"
    th = THETA.get(n["part"])
    return txt + (f", dTj {t * th:.0f} / {m * th:.0f} K" if th else "")

def render(title, tree, note):
    rail_w = lambda r: max(16 + 8.2 * len(r), 104)
    depth_max = [0]; rows = [0]
    def walk(n, d):                                      # depth and leaf rows
        n["d"] = d; depth_max[0] = max(depth_max[0], d)
        lines = n["lines"] + ([n.get("label_i") or fmt(n["iout"])] if n["kind"] in ("load", "inp") else [])
        if n.get("p") and n["p"][0] is not None and not n["dnp"]: lines = lines + [ploss(n)]
        n["show"] = lines
        n["h"] = 18 + 15 * len(lines)
        if not n["children"]:
            n["y"] = Y0 + rows[0] * ROW + ROW / 2; rows[0] += 1
        else:
            for ch in n["children"]: walk(ch, d + 1)
            n["y"] = (n["children"][0]["y"] + n["children"][-1]["y"]) / 2
    walk(tree, 0)
    maxrail = {}
    def rails(n):
        if n["rail"]: maxrail[n["d"]] = max(maxrail.get(n["d"], 0), rail_w(n["rail"]))
        for ch in n["children"]: rails(ch)
    rails(tree)
    colx = [X0]
    for d in range(depth_max[0]):
        colx.append(colx[-1] + BOX_W + RAIL_GAP + maxrail.get(d, 0) + 2 * BUS_GAP)
    width = int(colx[-1] + LOAD_W + 30)
    height = int(Y0 + rows[0] * ROW + 20 + 44 + 16 * (len(note) // 150 + 1) + 16)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><rect width="{width}" height="{height}" fill="#ffffff"/>',
           f"<style>\n{STYLE}\n</style>",
           '<defs><marker id="h" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto"><path d="M0,0 L9,4.5 L0,9 z" fill="#4a5568"/></marker></defs>',
           f'<text x="20" y="30" class="title">{escape(title)}</text>']
    def box(x, y, w, n):
        h = n["h"]; top = y - h / 2
        out.append(f'<rect x="{x:.0f}" y="{top:.0f}" width="{w}" height="{h}" rx="6" class="{n["kind"]}"/>')
        for i, t in enumerate(n["show"]):
            last = i == len(n["show"]) - 1
            cls = "t1" if i == 0 else ("ri" if last and n["kind"] in ("load", "inp") else ("pl" if last and t.startswith("loss") else "t2"))
            out.append(f'<text x="{x + w / 2:.1f}" y="{top + 21 + 15 * i:.1f}" class="{cls}" text-anchor="middle">{escape(t)}</text>')
    def draw(n):
        x = colx[n["d"]]; w = LOAD_W if n["kind"] == "load" else BOX_W
        box(x, n["y"], w, n)
        if not n["children"]: return
        sx = x + w
        if n["rail"]:
            rw = rail_w(n["rail"]); rx = x + w + RAIL_GAP
            out.append(f'<path d="M{sx:.0f},{n["y"]:.0f} L{rx:.0f},{n["y"]:.0f}" class="ln"/>')
            out.append(f'<rect x="{rx:.0f}" y="{n["y"] - 14:.0f}" width="{rw:.0f}" height="28" rx="14" class="rail"/>')
            out.append(f'<text x="{rx + rw / 2:.1f}" y="{n["y"] + 5:.0f}" class="rt" text-anchor="middle">{escape(n["rail"])}</text>')
            out.append(f'<text x="{rx + rw / 2:.1f}" y="{n["y"] + 28:.0f}" class="ri" text-anchor="middle">{escape(fmt(n["iout"]))}</text>')
            sx = rx + rw
        bus = colx[n["d"] + 1] - BUS_GAP
        ys = [ch["y"] for ch in n["children"]]
        out.append(f'<path d="M{sx:.0f},{n["y"]:.0f} L{bus:.0f},{n["y"]:.0f}" class="ln"/>')
        if len(ys) > 1: out.append(f'<path d="M{bus:.0f},{min(ys):.0f} L{bus:.0f},{max(ys):.0f}" class="ln"/>')
        for ch in n["children"]:
            out.append(f'<path d="M{bus:.0f},{ch["y"]:.0f} L{colx[ch["d"]] - 3:.0f},{ch["y"]:.0f}" class="ar" marker-end="url(#h)"/>')
            draw(ch)
    draw(tree)
    ly = Y0 + rows[0] * ROW + 20
    for i, (k, t) in enumerate((("inp", "input"), ("prot", "protection"), ("buck", "buck converter"), ("filt", "filter / link"), ("ldo", "LDO / load switch"), ("load", "load"))):
        out.append(f'<rect x="{20 + 170 * i}" y="{ly}" width="18" height="14" class="{k}"/><text x="{44 + 170 * i}" y="{ly + 12}" class="note">{t}</text>')
    out.append(f'<rect x="{20 + 170 * 6}" y="{ly}" width="26" height="14" rx="7" class="rail"/><text x="{52 + 170 * 6}" y="{ly + 12}" class="note">rail (net), current typ / max; "loss" = regulator dissipation typ / max, dTj from theta-JA</text>')
    words, line, yy = note.split(), "", ly + 44
    for wd in words:                                     # wrap the footnote
        if len(line) + len(wd) > 150: out.append(f'<text x="20" y="{yy}" class="note">{escape(line)}</text>'); line, yy = "", yy + 16
        line = (line + " " + wd).strip()
    out.append(f'<text x="20" y="{yy}" class="note">{escape(line)}</text>')
    out.append("</svg>")
    return "\n".join(out)

if __name__ == "__main__":
    ext = {}
    for k in (0, 1):
        solve(LO, k, None, {}); solve(RF, k, None, {})
    (lo6, lo12), (rf6, rf12) = card_inputs(LO), card_inputs(RF)
    ext = {"6V5": tuple(lo6[k] + 2 * rf6[k] for k in (0, 1)), "12V": tuple(lo12[k] + 2 * rf12[k] for k in (0, 1))}
    for k in (0, 1): solve(CARRIER, k, 12.0, ext)
    for t, i6, i12 in ((LO, lo6, lo12), (RF, rf6, rf12)):                # card input box: both RMI supply pins
        t["label_i"] = f"6V5 {fmt(i6)}, 12V {fmt(i12)}"; t["iout"] = i6
    rsvg = shutil.which("rsvg-convert")
    for name, title, tree, note in TREES:
        svg = f"{HERE}/{name}.svg"
        open(svg, "w", encoding="utf8").write(render(title, tree, note))
        if rsvg: subprocess.run([rsvg, "-b", "white", "-o", f"{HERE}/{name}.png", svg], check=True)
        print(name, "svg" + (" + png" if rsvg else " (no rsvg-convert: PNG not updated)"), "| input", fmt(tree["iout"]))
