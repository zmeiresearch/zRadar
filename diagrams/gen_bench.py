"""Generate bench.drawio (5.8 GHz FMCW test bench block diagram)."""
from xml.sax.saxutils import escape
cells = []
def region(id, label, x, y, w, h, color):
    cells.append(f'<mxCell id="{id}" value="{escape(label)}" style="rounded=1;whiteSpace=wrap;html=1;fillColor={color};strokeColor=#999999;dashed=1;verticalAlign=top;align=left;spacingLeft=8;fontStyle=1;arcSize=3;" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
def box(id, label, x, y, w=130, h=60, fill="#ffffff", stroke="#333333", extra=""):
    cells.append(f'<mxCell id="{id}" value="{escape(label)}" style="rounded=1;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};fontSize=11;{extra}" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
EDGE = {"rf": "#000000", "lo": "#d97706", "if": "#15803d", "dig": "#1d4ed8", "clk": "#7e22ce", "air": "#6b7280"}
n = [0]
def edge(s, t, label="", kind="rf", dashed=False, extra="", points=()):
    n[0] += 1
    st = f"edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;strokeColor={EDGE[kind]};strokeWidth=2;fontSize=10;fontColor={EDGE[kind]};labelBackgroundColor=#ffffff;endArrow=block;endFill=1;"
    if dashed: st += "dashed=1;"
    pts = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points)
    geo = f'<mxGeometry relative="1" as="geometry"><Array as="points">{pts}</Array></mxGeometry>' if points else '<mxGeometry relative="1" as="geometry"/>'
    cells.append(f'<mxCell id="e{n[0]}" value="{escape(label)}" style="{st}{extra}" edge="1" parent="1" source="{s}" target="{t}">{geo}</mxCell>')

# ---------- regions ----------
region("rLO", "LO board (own design, 95 × 65 mm)", 20, 20, 1180, 310, "#fff7ed")
region("rRX1", "RF1 card (own design, 95 × 65 mm)", 20, 350, 760, 160, "#f0fdf4")
region("rRX2", "RF2 card (identical)", 20, 530, 760, 170, "#f0fdf4")
region("rDIG", "Digitiser carrier board (own design, 3 RMI slots)", 800, 380, 690, 420, "#eff6ff")
region("rTEST", "Test equipment & targets", 20, 830, 1470, 130, "#f5f5f5")

# ---------- LO board (flows right → left) ----------
box("pll", "<b>PLL</b> LMX2491 + loop filter<br>(passive / OPA210 active)<br>100 MHz / 160 µs chirp", 1010, 60, 180, 80, "#ffedd5")
box("vco", "<b>VCO</b> HMC431LP4E<br>(alt. V940ME03-LF)<br>~+2 dBm, 3 dB pad", 840, 70)
box("w0", "<b>Wilkinson W0</b><br>(printed)<br>→ ~−4.5 dBm per arm", 680, 70)
box("pmat", "<b>PMA3-T</b> (6 V)<br>Tx arm → ~+16 dBm", 520, 70)
box("cpl", "<b>PLL tap</b><br>270–330 Ω (≈ −17 dB)", 360, 70)
box("pad1", "PAT1220 pad", 360, 250, 130, 40)
box("attTx", "<b>Tx pad + mute + LPF</b><br>HSWA2 (RF2) · LFCN-6000+<br>→ ~+7 dBm", 200, 70)
box("txant", "<b>Tx antenna</b> (linear)<br>HT5 LPDA 6–9 dBi<br>→ 14 dBm EIRP", 30, 55, 150, 90, "#fef9c3")
box("pmal", "<b>PMA3-L</b> (6 V)<br>LO arm → ~+16 dBm", 680, 190)
box("w2", "<b>Wilkinson W2</b><br>(printed, equal arms)<br>LO1 / LO2 ≈ +12 dBm", 520, 190, 140, 60)
edge("pll", "vco", "Vtune", "lo")
edge("vco", "w0", "", "lo")
edge("w0", "pmat", "", "lo")
edge("w0", "pmal", "", "lo", extra="exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
edge("pmat", "cpl", "+16 dBm", "lo")
edge("cpl", "attTx", "", "rf")
edge("cpl", "pad1", "tap", "lo", extra="exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
edge("pad1", "pll", "RFin", "lo", extra="exitX=0.5;exitY=1;entryX=0.5;entryY=1;", points=((425, 310), (1100, 310)))
edge("pmal", "w2", "", "lo")
edge("attTx", "txant", "", "rf")

# ---------- target ----------
box("tgt", "<b>Targets</b><br>corner reflectors<br>5/10/20 cm (0.01/0.16/2.5 m²)<br>drones", 30, 175, 210, 120, "#fee2e2", extra="shape=cloud;")
edge("txant", "tgt", "radiated", "air", dashed=True)

# ---------- RF cards ----------
for i, y in ((1, 400), (2, 590)):
    box(f"rxant{i}", f"<b>Rx antenna {i}</b><br>L-com HG5811P 11 dBi", 40, y, 130, 60, "#fef9c3")
    box(f"lna{i}", "<b>LNA</b> PMA3-83LN+<br>21 dB, NF ~1.6 dB", 190, y, 120, 60)
    box(f"lnb{i}", "<b>JSW2 ─ PMA3 #2</b><br>─ JSW2 (runtime<br>bypass)", 325, y, 100, 60, "#ffffff", "#333333")
    box(f"mix{i}", "<b>Mixer</b> MCA1-60LH+<br>(passive, level 10)", 440, y, 140, 60)
    box(f"ifs{i}", "<b>IF preamp</b>: OPA1611<br>→ ground-sensed pair", 600, y, 160, 60)
    edge("tgt", f"rxant{i}", "echo", "air", dashed=True, extra="exitX=0;exitY=0.5;entryX=0;entryY=0.5;")
    edge(f"rxant{i}", f"lna{i}", "", "rf")
    edge(f"lna{i}", f"lnb{i}", "", "rf")
    edge(f"lnb{i}", f"mix{i}", "", "rf")
    edge(f"mix{i}", f"ifs{i}", "", "if")
edge("w2", "mix1", "LO1 (U.FL, ~+12 dBm)", "lo", extra="exitX=0.25;exitY=1;entryX=0.5;entryY=0;")
edge("w2", "mix2", "LO2 (U.FL, equal cable)", "lo", extra="exitX=0.15;exitY=1;entryX=0.5;entryY=1;", points=((541, 337), (10, 337), (10, 715), (510, 715)))

# ---------- digitiser ----------
for i, y in ((1, 420), (2, 580)):
    box(f"cpl{i}", f"<b>IF input ch{i}</b><br>C0G coupling (~9.6 kHz)<br>IF_P / IF_N → INP / INM", 830, y, 140, 60, "#dbeafe")
    edge(f"ifs{i}", f"cpl{i}", "IF (5 kHz–1.6 MHz)", "if")
box("afe", "<b>AFE5801</b><br>8 ch (2 used)<br>VGA −5…+31 dB (SPI)<br>12-bit ADC @ 25 MS/s<br>+8 dB sens. / +26 dB robust", 1020, 420, 170, 180, "#bfdbfe")
box("fpga", "<b>Colorlight i9</b><br>ECP5 LFE5U-45F<br>(SODIMM-200)<br>LVDS deser · ÷8 decim.<br>UDP streamer · SPI · trigger", 1300, 420, 170, 180, "#bfdbfe")
box("xo", "<b>100 MHz XO</b><br>CCHD-950", 830, 720, 140, 50, "#ede9fe")
box("clk", "<b>AD9508</b> (pin-strapped)<br>÷1 → 100 MHz LVDS · ÷4 → 25 MHz", 1020, 720, 170, 50, "#ede9fe")
box("rj45", "RJ45 GbE<br>(1 i9 + 1 port per face)", 1300, 720, 170, 50, "#dbeafe")
for i in (1, 2): edge(f"cpl{i}", "afe", f"INP{i}", "if")
edge("afe", "fpga", "LVDS ×10<br>350 Mb/s", "dig", extra="exitX=1;exitY=0.3;entryX=0;entryY=0.3;")
edge("fpga", "afe", "SPI", "dig", extra="exitX=0;exitY=0.85;entryX=1;entryY=0.85;")
edge("xo", "clk", "", "clk")
edge("clk", "afe", "25 MHz ADC clk", "clk", extra="exitX=0.5;exitY=0;entryX=0.5;entryY=1;")
edge("clk", "pll", "100 MHz REFin", "clk", extra="exitX=1;exitY=0.25;entryX=1;entryY=0.5;", points=((1205, 732), (1205, 100)))
edge("fpga", "rj45", "", "dig")
edge("pll", "fpga", "MUXOUT: ramp trigger", "dig", extra="exitX=0.75;exitY=1;entryX=0.5;entryY=0;")
edge("fpga", "pll", "SPI", "dig", extra="exitX=0.85;exitY=0;entryX=1;entryY=0.25;")

# ---------- PC ----------
box("pc", "<b>PC</b><br>Python: range FFT · Doppler FFT<br>DBF / phase comparison · CFAR<br>micro-Doppler · logging", 1530, 460, 180, 110, "#e5e7eb")
edge("rj45", "pc", "UDP / GbE<br>2 ch × 3.125 MS/s ≈ 12.5 MB/s", "dig", extra="exitX=1;exitY=0.5;entryX=0.5;entryY=1;")

# ---------- test equipment ----------
box("vna", "<b>LiteVNA 64</b><br>antenna S11, Tx→Rx isolation,<br>block gains, antenna gain", 40, 870, 220, 70, "#ffffff")
box("sa", "<b>tinySA Ultra+ ZS-407</b><br>EIRP, spurs, chirp,<br>phase-noise estimate", 290, 870, 220, 70, "#ffffff")
box("hrf", "<b>HackRF One ×2</b><br>site survey (hackrf_sweep),<br>CW beacon for angle cal", 540, 870, 220, 70, "#ffffff")
box("dly", "<b>10 m HF240 delay line</b> + <b>Kuhne LNA</b><br>linearity, phase noise;<br>reference LNA in front of an RF card", 790, 870, 220, 70, "#ffffff")
box("scope", "<b>Oscilloscope</b><br>Vtune ramp, IF signals,<br>bring-up captures", 1040, 870, 220, 70, "#ffffff")

# ---------- legend ----------
leg = ("<b>Legend</b><br><font color='#000000'>━ RF</font> &nbsp; <font color='#d97706'>━ LO</font> &nbsp; "
       "<font color='#15803d'>━ IF / analog</font><br><font color='#1d4ed8'>━ digital / LVDS</font> &nbsp; "
       "<font color='#7e22ce'>━ clock</font><br><font color='#6b7280'>┅ radiated</font> &nbsp; ┅ optional<br>"
       "Levels are nominal planning values")
cells.append(f'<mxCell id="legend" value="{escape(leg)}" style="text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;fontSize=11;strokeColor=#999999;fillColor=#ffffff;spacing=6;" vertex="1" parent="1"><mxGeometry x="1530" y="40" width="200" height="110" as="geometry"/></mxCell>')
title = "<b>5.8 GHz FMCW test bench — 1 Tx / 2 Rx</b><br>variant B, 1-channel RF cards · see TESTBENCH.md, BOARDS.md"
cells.append(f'<mxCell id="title" value="{escape(title)}" style="text;html=1;align=left;fontSize=14;" vertex="1" parent="1"><mxGeometry x="1530" y="170" width="220" height="50" as="geometry"/></mxCell>')

xml = ('<mxfile host="drawio"><diagram id="bench" name="Test bench"><mxGraphModel dx="1600" dy="1000" grid="1" gridSize="10" guides="1" '
       'tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1754" pageHeight="1000" math="0" shadow="0"><root>'
       '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) + '</root></mxGraphModel></diagram></mxfile>')
open(__file__.replace("gen_bench.py", "bench.drawio"), "w").write(xml)
print("cells:", len(cells))
