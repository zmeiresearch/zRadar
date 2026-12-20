"""Generate mezz.drawio: carrier + mezzanine architecture and RMI v1 connector pinout."""
from xml.sax.saxutils import escape
cells = []
def region(id, label, x, y, w, h, color):
    cells.append(f'<mxCell id="{id}" value="{escape(label)}" style="rounded=1;whiteSpace=wrap;html=1;fillColor={color};strokeColor=#999999;dashed=1;verticalAlign=top;align=left;spacingLeft=8;fontStyle=1;arcSize=3;" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
def box(id, label, x, y, w=130, h=60, fill="#ffffff", stroke="#333333", extra=""):
    cells.append(f'<mxCell id="{id}" value="{escape(label)}" style="rounded=1;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};fontSize=11;{extra}" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
COL = {"pwr": "#dc2626", "gnd": "#6b7280", "dig": "#1d4ed8", "clk": "#7e22ce", "ana": "#15803d", "rf": "#000000", "lo": "#d97706"}
FILL = {"pwr": "#fee2e2", "gnd": "#e5e7eb", "dig": "#dbeafe", "clk": "#ede9fe", "ana": "#dcfce7"}
n = [0]
def edge(s, t, label="", kind="dig", dashed=False, extra="", w=2, points=()):
    n[0] += 1
    st = f"edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;strokeColor={COL[kind]};strokeWidth={w};fontSize=10;fontColor={COL[kind]};labelBackgroundColor=#ffffff;endArrow=block;endFill=1;"
    if dashed: st += "dashed=1;"
    pts = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points)
    geo = f'<mxGeometry relative="1" as="geometry"><Array as="points">{pts}</Array></mxGeometry>' if points else '<mxGeometry relative="1" as="geometry"/>'
    cells.append(f'<mxCell id="e{n[0]}" value="{escape(label)}" style="{st}{extra}" edge="1" parent="1" source="{s}" target="{t}">{geo}</mxCell>')

# ---------------- pinout grid ----------------
pins = [("6V5","pwr"),("6V5","pwr"),("6V5","pwr"),("12V","pwr"),("GND","gnd"),("GND","gnd"),("GND","gnd"),("GND","gnd"),
        ("SPI_SCLK","dig"),("SPI_MOSI","dig"),("SPI_MISO","dig"),("GND","gnd"),("SPI_CS0_N","dig"),("SPI_CS1_N","dig"),
        ("GPIO0","dig"),("GPIO1","dig"),("GPIO2","dig"),("GPIO3","dig"),("GPIO4","dig"),("GPIO5","dig"),("I2C_SCL","dig"),("I2C_SDA","dig"),
        ("PGOOD","dig"),("PRSNT_N","dig"),("GND","gnd"),("GND","gnd"),("REF_P","clk"),("REF_N","clk"),("GND","gnd"),("GND","gnd"),
        ("IF1_P","ana"),("IF1_N","ana"),("GND","gnd"),("GND","gnd"),("IF2_P","ana"),("IF2_N","ana"),("GND","gnd"),("GND","gnd"),("AUX_P","ana"),("AUX_N","ana")]
region("rpin", "RMI connector — 2×20, 2.54 mm (carrier socket / mezzanine header)", 20, 20, 360, 780, "#ffffff")
x0, y0, w, h = 40, 60, 160, 34
for i, (sig, g) in enumerate(pins):
    pin = i + 1
    col, row = (pin + 1) % 2, i // 2
    box(f"p{pin}", f"<b>{pin}</b>  {sig}", x0 + col*(w+10), y0 + row*h, w, h-4, FILL[g], COL[g], "align=left;spacingLeft=6;")
leg = ("<b>Groups</b><br><font color='#dc2626'>■ power</font> &nbsp;<font color='#6b7280'>■ GND (13)</font><br>"
       "<font color='#1d4ed8'>■ 3.3 V digital</font> &nbsp;<font color='#7e22ce'>■ clock (100 MHz LVDS REF)</font><br>"
       "<font color='#15803d'>■ analog IF (diff pairs across rows)</font><br>"
       "GPIO0–5: function per board type (EEPROM ID);<br>safe states via mezzanine pulls (Tx muted, stages off)")
cells.append(f'<mxCell id="leg" value="{escape(leg)}" style="text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;fontSize=11;strokeColor=#999999;fillColor=#ffffff;spacing=6;" vertex="1" parent="1"><mxGeometry x="40" y="{y0+20*h+10}" width="330" height="95" as="geometry"/></mxCell>')

# ---------------- architecture ----------------
region("rrf1", "RF1 card, 1-ch (4L FR4, 95 × 65) — slot J1", 430, 20, 450, 250, "#f0fdf4")
region("rrf2", "RF2 card, 1-ch (identical) — slot J2", 900, 20, 450, 250, "#f0fdf4")
region("rlo", "LO card (4L FR4, 95 × 65) — slot J3", 1370, 20, 560, 250, "#fff7ed")
region("rcar", "Digitiser carrier (4L FR4, 220 × 100) on aluminium baseplate", 430, 330, 1500, 470, "#eff6ff")

# LO card
box("lo_ldo", "<b>LDOs</b> (linear only)<br>6.0 / 5.0 / 3.3 / 3.0 V<br>~10 V op-amp rail", 1390, 60, 130, 70, FILL["pwr"], COL["pwr"])
box("lo_pll", "<b>LMX2491</b> + loop filter<br>→ <b>V940ME03</b> VCO → W0", 1540, 60, 170, 60)
box("lo_t", "<b>Tx arm</b>: PMA3-T → tap<br>→ mute (HSWA2) → LPF → Tx", 1730, 55, 190, 50)
box("lo_l", "<b>LO arm</b>: PMA3-L → W2<br>→ LO1 / LO2 (edge SMA, ≈ +12 dBm)", 1730, 115, 190, 50)
box("lo_ee", "ID EEPROM", 1540, 150, 105, 40, FILL["dig"], COL["dig"])
box("lo_j", "<b>J1 header</b> (bottom side, short edge) → slot J3", 1390, 215, 530, 40, "#f3f4f6", "#333333")
box("txant", "<b>Tx SMA</b> → LPDA", 1780, 0, 140, 30, "#fef9c3")
# RF cards (identical)
for k, x0 in ((1, 450), (2, 920)):
    box(f"rf{k}_ldo", "<b>LDOs</b> (linear only)<br>5.0 / 3.3 / 10 V", x0, 60, 110, 60, FILL["pwr"], COL["pwr"])
    box(f"rf{k}_ch", "PMA3 → [PMA3|bypass]<br>→ <b>MCA1-80LH+</b>", x0 + 130, 55, 190, 50)
    box(f"rf{k}_lo", f"<b>LO IN</b><br>(edge SMA, LO{k})", x0 + 340, 55, 100, 45)
    box(f"rf{k}_if", "<b>IF</b>: OPA1611 → IF_P / IF_N (ref)", x0 + 130, 165, 190, 40, FILL["ana"], COL["ana"])
    box(f"rf{k}_ee", "ID + cal<br>EEPROM", x0 + 340, 150, 90, 45, FILL["dig"], COL["dig"])
    box(f"rf{k}_j", f"<b>J1 header</b> (bottom side, short edge) → slot J{k}", x0, 215, 430, 40, "#f3f4f6", "#333333")
    box(f"rxant{k}", f"<b>Rx SMA</b> ← L-com {k}", x0 + 130, 0, 190, 30, "#fef9c3")

# Carrier
box("c_j1", "<b>J1 socket</b> (RF1)", 450, 350, 430, 36, "#f3f4f6", "#333333")
box("c_j2", "<b>J2 socket</b> (RF2)", 920, 350, 430, 36, "#f3f4f6", "#333333")
box("c_j3", "<b>J3 socket</b> (LO, REF)", 1390, 350, 530, 36, "#f3f4f6", "#333333")
box("c_pwr", "<b>Power</b>: 12 V in → SYNC'd buck (forced PWM)<br>→ LC → 6V5 / 12V per slot (ferrite + 10 µF)<br>+ carrier LDOs (AFE, clocks, i9 5 V)", 450, 450, 300, 80, FILL["pwr"], COL["pwr"])
box("c_clk", "<b>XO 100 MHz → AD9508</b> (strapped)<br>25 MHz ADC clk · 100 MHz LVDS REF", 780, 450, 230, 60, FILL["clk"], COL["clk"])
box("c_rx", "<b>IF inputs</b> (C0G, ~9.6 kHz)<br>J1/J2 IF1 → AFE ch7/ch5", 1100, 450, 190, 60, FILL["ana"], COL["ana"])
box("c_afe", "<b>AFE5801</b><br>8 ch, 12-bit, 25 MS/s", 1330, 450, 140, 60, "#bfdbfe")
box("c_fpga", "<b>Colorlight i9</b> (ECP5)<br>per slot: SPI · GPIO0–5 (board profile)<br>I²C · PGOOD · PRSNT (3 slots)", 1100, 620, 330, 80, "#bfdbfe")
box("c_rj", "RJ45 GbE → PC", 1500, 640, 150, 40, "#dbeafe")
box("base", "<b>Aluminium baseplate</b> — common GND; carrier standoffs 5–8 mm, mezzanine standoffs 11 mm at the header end (GND-bonded), far corners on baseplate standoffs (carrier + 12.6 mm)", 430, 815, 1500, 30, "#d1d5db", "#6b7280")

# connector links (mezz header <-> carrier socket)
edge("c_j1", "rf1_j", "RMI (stack ~11 mm)", "gnd", extra="endArrow=none;startArrow=none;", w=4)
edge("c_j3", "lo_j", "RMI (stack ~11 mm)", "gnd", extra="endArrow=none;startArrow=none;", w=4)
edge("c_j2", "rf2_j", "RMI (stack ~11 mm)", "gnd", extra="endArrow=none;startArrow=none;", w=4)
# power
edge("c_pwr", "c_j1", "6V5 + 12V (per slot)", "pwr", extra="exitX=0.3;exitY=0;entryX=0.1;entryY=1;")
edge("c_pwr", "c_j2", "", "pwr", extra="exitX=0.9;exitY=0;entryX=0.1;entryY=1;")
edge("c_pwr", "c_j3", "", "pwr", extra="exitX=0.6;exitY=1;entryX=0.3;entryY=1;", points=((690, 560), (1549, 560)))
edge("lo_j", "lo_ldo", "", "pwr", extra="exitX=0.02;exitY=0;entryX=0.2;entryY=1;")
edge("rf1_j", "rf1_ldo", "", "pwr", extra="exitX=0.05;exitY=0;entryX=0.5;entryY=1;")
edge("rf2_j", "rf2_ldo", "", "pwr", extra="exitX=0.05;exitY=0;entryX=0.5;entryY=1;")
# control
edge("c_fpga", "c_j3", "", "dig", extra="exitX=0.2;exitY=0;entryX=0.5;entryY=1;", points=((1166, 590), (1655, 590)))
edge("lo_j", "lo_pll", "", "dig", extra="exitX=0.35;exitY=0;entryX=0.5;entryY=1;")
edge("rf1_j", "rf1_ch", "GPIO4 mode / GPIO5 EN", "dig", extra="exitX=0.3;exitY=0;entryX=0;entryY=0.5;")
edge("rf2_j", "rf2_ch", "GPIO4 mode / GPIO5 EN", "dig", extra="exitX=0.3;exitY=0;entryX=0;entryY=0.5;")
# analog IF
edge("rf1_if", "rf1_j", "IF1", "ana", extra="exitX=0.3;exitY=1;entryX=0.62;entryY=0;")
edge("rf2_if", "rf2_j", "IF1", "ana", extra="exitX=0.3;exitY=1;entryX=0.62;entryY=0;")
edge("rf1_ch", "rf1_if", "", "ana", extra="exitX=0.9;exitY=1;entryX=0.9;entryY=0;")
edge("rf2_ch", "rf2_if", "", "ana", extra="exitX=0.9;exitY=1;entryX=0.9;entryY=0;")
edge("c_j1", "c_rx", "IF1 pair → ch7", "ana", extra="exitX=0.9;exitY=1;entryX=0.25;entryY=0;")
edge("c_j2", "c_rx", "IF1 pair → ch5", "ana", extra="exitX=0.6;exitY=1;entryX=0.75;entryY=0;")
edge("c_rx", "c_afe", "", "ana")
edge("c_afe", "c_fpga", "LVDS ×10 (bank 2)", "dig", extra="exitX=0.5;exitY=1;entryX=0.9;entryY=0;")
edge("c_fpga", "c_rj", "", "dig")
edge("c_clk", "c_afe", "25 MHz", "clk", extra="exitX=0.5;exitY=1;entryX=0.3;entryY=1;")
# coax
edge("c_clk", "c_j3", "", "clk", dashed=True, extra="exitX=0.2;exitY=0;entryX=0.05;entryY=1;", points=((826, 400), (1417, 400)))   # 100 MHz LVDS REF, J3 only (socket label, title)
edge("lo_l", "rf1_lo", "", "lo", dashed=True, extra="exitX=0.3;exitY=0;entryX=0.5;entryY=0;", points=((1787, 40), (840, 40)))
edge("lo_l", "rf2_lo", "", "lo", dashed=True, extra="exitX=0.7;exitY=0;entryX=0.5;entryY=0;", points=((1863, 48), (1310, 48)))
edge("lo_pll", "lo_t", "", "rf", extra="exitX=1;exitY=0.3;entryX=0;entryY=0.5;")
edge("lo_pll", "lo_l", "", "lo", extra="exitX=1;exitY=0.8;entryX=0;entryY=0.5;")
edge("lo_t", "txant", "", "rf", dashed=True, extra="exitX=0.5;exitY=0;entryX=0.5;entryY=1;")
edge("rxant1", "rf1_ch", "", "rf", dashed=True)
edge("rxant2", "rf2_ch", "", "rf", dashed=True)
edge("rf1_lo", "rf1_ch", "", "lo", extra="exitX=0;exitY=0.5;entryX=1;entryY=0.5;")
edge("rf2_lo", "rf2_ch", "", "lo", extra="exitX=0;exitY=0.5;entryX=1;entryY=0.5;")

title = "<b>Bench architecture — carrier + mezzanines (RMI)</b><br>3 slots: J1 RF1 | J2 RF2 | J3 LO (REF on J3 only) · LO1/LO2 = SMA cables (dashed orange; LO1 to RF1 is the longer one) · see BOARDS.md, MEZZ_INTERFACE.md"
cells.append(f'<mxCell id="title" value="{escape(title)}" style="text;html=1;align=left;fontSize=14;" vertex="1" parent="1"><mxGeometry x="450" y="730" width="560" height="40" as="geometry"/></mxCell>')

xml = ('<mxfile host="drawio"><diagram id="mezz" name="Mezzanine architecture"><mxGraphModel dx="1600" dy="1000" grid="1" gridSize="10" guides="1" '
       'tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1960" pageHeight="880" math="0" shadow="0"><root>'
       '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) + '</root></mxGraphModel></diagram></mxfile>')
open(__file__.replace("gen_mezz.py", "mezz.drawio"), "w").write(xml)
print("cells:", len(cells))
