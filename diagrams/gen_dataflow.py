"""Generate dataflow.drawio: measurement data path of the bench system with data rates and the links that carry them.

Rates are for the bench chirp grid (256 chirps x 200 us = 51.2 ms frames, 446 decimated outputs per chirp, all 8 AFE channels
streamed); measured values are from board 1 on 2026-12-26 (CARRIER_BRINGUP.md steps 4, 6, 7, 10).
Export: /Applications/draw.io.app/Contents/MacOS/draw.io -x -f png -s 1 -o dataflow.png dataflow.drawio
"""
from xml.sax.saxutils import escape

cells = []


def region(id, label, x, y, w, h, color):
    cells.append(f'<mxCell id="{id}" value="{escape(label)}" style="rounded=1;whiteSpace=wrap;html=1;fillColor={color};'
                 f'strokeColor=#999999;dashed=1;verticalAlign=top;align=left;spacingLeft=8;fontStyle=1;fontSize=13;arcSize=2;" '
                 f'vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')


def box(id, label, x, y, w=170, h=70, fill="#ffffff", stroke="#333333", extra=""):
    cells.append(f'<mxCell id="{id}" value="{escape(label)}" style="rounded=1;whiteSpace=wrap;html=1;fillColor={fill};'
                 f'strokeColor={stroke};fontSize=11;{extra}" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')


EDGE = {"data": ("#1d4ed8", 3), "ctl": ("#6b7280", 1.5), "clk": ("#7e22ce", 1.5), "an": ("#15803d", 2)}
n = [0]


def edge(s, t, label="", kind="data", dashed=False, extra="", points=()):
    n[0] += 1
    color, width = EDGE[kind]
    st = (f"edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;strokeColor={color};strokeWidth={width};fontSize=10;"
          f"fontColor={color};labelBackgroundColor=#ffffff;endArrow=block;endFill=1;")
    if dashed:
        st += "dashed=1;"
    pts = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points)
    geo = (f'<mxGeometry relative="1" as="geometry"><Array as="points">{pts}</Array></mxGeometry>' if points
           else '<mxGeometry relative="1" as="geometry"/>')
    cells.append(f'<mxCell id="e{n[0]}" value="{escape(label)}" style="{st}{extra}" edge="1" parent="1" source="{s}" '
                 f'target="{t}">{geo}</mxCell>')


DATA, FPGA, HOST = "#dbeafe", "#e0e7ff", "#dcfce7"

# ---------- regions ----------
region("rCAR", "Carrier board 1", 20, 20, 1180, 700, "#f8fafc")
region("rFPGA", "ECP5 LFE5U-45F (Colorlight i9)", 400, 60, 780, 640, "#eef2ff")
region("rHOST", "balha: bench host (Ryzen 3 3200G, Debian)", 1260, 230, 460, 600, "#f0fdf4")
region("rDEV", "mbp14: development", 1260, 20, 460, 180, "#fafaf9")
region("rNOTE", "Margins at the bench grid (measured / computed)", 20, 790, 1180, 190, "#fffbeb")

# ---------- carrier: analog and AFE ----------
box("in", "<b>IF inputs</b><br>RF cards J1/J2 (later)<br>U.FL test ch1/ch8", 40, 90, 140, 70, "#fef9c3")
box("afe", "<b>AFE5801</b><br>8 ch, 25 MS/s, 12 bit<br>VGA +8 / +26 dB, AAF 7.5 MHz<br>DC-coupled VGA", 40, 230, 180, 100, DATA)
box("clk", "<b>AD9508</b> + 100 MHz XO<br>clock fan-out", 40, 420, 180, 60, "#f3e8ff")
box("ft", "<b>FT2232H</b><br>ch A JTAG · ch B UART", 40, 540, 180, 60, "#f5f5f5")
box("phy", "<b>Broadcom PHY</b> (J20)<br>1000BASE-T", 240, 620, 140, 60, DATA)

# ---------- FPGA ----------
box("des", "<b>LVDS deserializer</b><br>dclk 150 MHz, aligned<br>to FCLK, LSB first", 440, 230, 170, 100, FPGA)
box("cap", "<b>Raw capture</b><br>4096 samples × 8 ch (64 KiB)<br>on request, read over Etherbone", 440, 90, 170, 80, "#f5f5f5")
box("dec", "<b>/8 FIR decimator</b><br>128 taps, ref 100 MHz<br>gated to the ADC window", 760, 230, 170, 100, FPGA)
box("str", "<b>UDP streamer</b><br>sys 40 MHz, 32 bit<br>(capacity 1.28 Gb/s)", 760, 420, 170, 80, FPGA)
box("txfe", "<b>TxFrontEnd</b><br>FIFO + serializer<br>8 bit @ 125 MHz", 760, 600, 170, 80, FPGA)
box("csr", "<b>CSR bus</b><br>Etherbone (UDP 1234) /<br>UARTbone", 440, 420, 170, 80, "#f5f5f5")
box("spi", "AFE SPI ≤ 5 MHz<br>slot SPI / I²C / GPIO<br>buck SYNC 2.000 MHz", 990, 420, 170, 80, "#f5f5f5")

# ---------- host ----------
box("nic", "<b>enp3s0</b> 1 GbE NIC", 1280, 270, 200, 50, HOST)
box("sock", "<b>Kernel socket buffer</b><br>8 MB (≈ 0.22 s at this rate)", 1280, 370, 200, 60, HOST)
box("rx", "<b>Receiver thread</b><br>recv + FrameAssembler<br>81 % of a core (mbp14: 21 %)", 1280, 480, 200, 80, HOST)
box("proc", "<b>Main thread</b><br>process_frame (radarsim)<br>uses 2 of 8 channels<br>28 ms / frame (mbp14: 10)", 1280, 610, 200, 90, HOST)
box("det", "<b>Detections</b><br>a few per frame", 1280, 750, 200, 50, HOST)
box("ctl", "<b>radarhost</b> control<br>Etherbone · UARTbone<br>openFPGALoader", 1520, 480, 180, 80, "#f5f5f5")
box("mbp", "<b>mbp14</b><br>gateware build, analysis<br>gw/bench.sh: rsync of host/sim/<br>csr.csv and bitstream (687 kB)", 1280, 70, 200, 90, "#f5f5f5")

# ---------- data path ----------
edge("in", "afe", "8 differential<br>inputs", "an", extra="exitX=0.5;exitY=1;entryX=0.4;entryY=0;")
edge("afe", "des", "8 LVDS lanes × 300 Mb/s<br>= 2.4 Gb/s<br>+ DCLK 150 MHz, FCLK 25 MHz")
edge("des", "dec", "2.4 Gb/s<br>8 × 12 bit × 25 MS/s")
edge("des", "cap", "same words", extra="exitX=0.5;exitY=0;entryX=0.5;entryY=1;")
edge("dec", "str", "8 × 16 bit × 3.125 MS/s,<br>446 of 625 outputs per chirp<br>= 285 Mb/s = 35.7 MB/s",
     extra="exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
edge("str", "txfe", "6 packets per chirp<br>(5 × 1280 B + 736 B)<br>30 000 packets/s",
     extra="exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
edge("txfe", "phy", "RGMII 4 bit DDR @ 125 MHz<br>(1 Gb/s)")
edge("phy", "nic", "<b>1000BASE-T (LAN)</b>: 307 Mb/s = 38.4 MB/s on the wire = 31 % of the link",
     extra="exitX=0.5;exitY=1;entryX=0;entryY=0.5;", points=((310, 745), (1230, 745), (1230, 295)))
edge("nic", "sock", "36.4 MB/s UDP payload", extra="exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
edge("sock", "rx", "", extra="exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
edge("rx", "proc", "frames 8 × 256 × 446 × int16<br>= 1.83 MB, 19.5/s = 35.7 MB/s",
     extra="exitX=0.5;exitY=1;entryX=0.5;entryY=0;")
edge("proc", "det", "bytes/s", extra="exitX=0.5;exitY=1;entryX=0.5;entryY=0;")

# ---------- control and clocks ----------
edge("mbp", "ctl", "ssh over LAN", "ctl", dashed=True,
     extra="exitX=1;exitY=0.5;entryX=0.5;entryY=0;", points=((1610, 115),))
edge("ctl", "nic", "Etherbone UDP 1234<br>RTT ≈ 0.18 ms", "ctl", dashed=True,
     extra="exitX=0.25;exitY=0;entryX=1;entryY=0.5;", points=((1565, 295),))
edge("ctl", "ft", "USB 2.0: JTAG (bitstream, flash), UART 115.2 kbaud", "ctl", dashed=True,
     extra="exitX=0.5;exitY=1;entryX=0;entryY=0.5;", points=((1610, 1000), (30, 1000), (30, 570)))
edge("ft", "csr", "UARTbone", "ctl", dashed=True, extra="exitX=1;exitY=0.5;entryX=0;entryY=0.75;")
edge("csr", "spi", "registers", "ctl", dashed=True, extra="exitX=0.5;exitY=1;entryX=0.5;entryY=1;",
     points=((525, 575), (1075, 575)))
edge("spi", "afe", "AFE SPI", "ctl", dashed=True, extra="exitX=0.5;exitY=0;entryX=0.85;entryY=0;",
     points=((1075, 45), (193, 45)))
edge("clk", "afe", "25 MHz", "clk", extra="exitX=0.5;exitY=0;entryX=0.5;entryY=1;")
edge("clk", "csr", "SYSCLK 25 MHz → FPGA PLLs", "clk", extra="exitX=1;exitY=0.5;entryX=0;entryY=0.25;")

# ---------- margins note ----------
note = ("<table style='font-size:11px;border-collapse:collapse' cellpadding='3'>"
        "<tr><td><b>Stage</b></td><td><b>Load</b></td><td><b>Limit</b></td><td><b>Margin</b></td></tr>"
        "<tr><td>AFE → FPGA LVDS</td><td>2.4 Gb/s (fixed)</td><td>timing closed</td><td>0 lane errors (board 1)</td></tr>"
        "<tr><td>FPGA streamer</td><td>285 Mb/s</td><td>1.28 Gb/s</td><td>4.5×</td></tr>"
        "<tr><td>Gigabit link</td><td>307 Mb/s</td><td>1000 Mb/s</td><td>3.3×</td></tr>"
        "<tr><td>balha receive + assembly</td><td>81 % of a core</td><td>100 %</td><td>1.2× (mbp14 ≈ 4×)</td></tr>"
        "<tr><td>balha processing</td><td>28 ms / frame</td><td>51.2 ms frame period</td><td>1.8× (mbp14 5×)</td></tr>"
        "</table>Bench grid: 256 chirps × 200 µs = 51.2 ms frames. All 8 AFE channels are streamed; the bench processes 2 "
        "(AFE 7, 5), so ~75 % of link, receiver CPU and frame memory carry powered-down channels.")
cells.append(f'<mxCell id="note" value="{escape(note)}" style="text;html=1;whiteSpace=wrap;align=left;verticalAlign=top;'
             f'fontSize=11;" vertex="1" parent="1"><mxGeometry x="40" y="820" width="1140" height="150" as="geometry"/></mxCell>')

# ---------- legend ----------
lx, ly = 1520, 610
cells.append(f'<mxCell id="lg" value="{escape("<b>Legend</b>")}" style="text;html=1;fontSize=11;" vertex="1" parent="1">'
             f'<mxGeometry x="{lx}" y="{ly}" width="180" height="20" as="geometry"/></mxCell>')
for i, (k, lab, dash) in enumerate((("data", "measurement data", False), ("an", "analog", False),
                                    ("ctl", "control / configuration", True), ("clk", "clock", False))):
    c, w = EDGE[k]
    y = ly + 30 + 26 * i
    cells.append(f'<mxCell id="lg{i}" value="{escape(lab)}" style="endArrow=block;endFill=1;html=1;strokeColor={c};'
                 f'strokeWidth={w};fontSize=10;fontColor={c};labelPosition=right;align=left;{"dashed=1;" if dash else ""}" '
                 f'edge="1" parent="1"><mxGeometry relative="1" as="geometry"><mxPoint x="{lx}" y="{y}" as="sourcePoint"/>'
                 f'<mxPoint x="{lx + 50}" y="{y}" as="targetPoint"/></mxGeometry></mxCell>')
    cells.append(f'<mxCell id="lgt{i}" value="{escape(lab)}" style="text;html=1;fontSize=10;fontColor={c};" vertex="1" '
                 f'parent="1"><mxGeometry x="{lx + 58}" y="{y - 10}" width="130" height="20" as="geometry"/></mxCell>')
    cells[-2] = cells[-2].replace(f'value="{escape(lab)}"', 'value=""')

xml = ('<mxfile host="drawio"><diagram id="dataflow" name="Data path and rates"><mxGraphModel dx="1600" dy="1000" grid="1" '
       'gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1760" '
       'pageHeight="1020" math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
       + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>")
open(__file__.replace("gen_dataflow.py", "dataflow.drawio"), "w").write(xml)
