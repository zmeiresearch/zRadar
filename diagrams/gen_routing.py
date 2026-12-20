"""Generate routing_A.drawio / routing_C.drawio: AFE LVDS pin options A and C with the J1/J2 control routing variants
(2 x 2 panels per option: rows J1 variant, columns J2 variant). Base blocks from gen_carrier.py (mm, origin top-left).
Schematic only: routes show topology (layer, order, landing zone on the SODIMM rows), not track geometry.
SODIMM rows (J10, from the PCB): even pins x 141.6, y = 153.25 - 0.3 (n - 42); odd pins x 149.8, y = 153.55 - 0.3 (n - 41)."""
from xml.sax.saxutils import escape
from gen_carrier import BLOCKS, HOLES, W, H, FILL, STROKE

Y0 = 72  # crop: the slot cards above this are not drawn
S, GAP, TOP = 5, 40, 150
PW, PH = W * S, (H - Y0) * S
EVEN_X, ODD_X, MID_X = 141.6, 149.8, 145.7
def ye(n): return 153.25 - 0.3 * (n - 42)
def yo(n): return 153.55 - 0.3 * (n - 41)
COL = {"lvds": "#dc2626", "j1": "#ea580c", "j2": "#2563eb", "j3": "#0d9488", "if": "#16a34a", "clk": "#9333ea",
       "sys": "#db2777", "misc": "#6b7280", "ctl": "#a16207"}
WIDTH = {"lvds": 5, "clk": 1.5}

class Page:
    def __init__(self): self.cells, self.n = [], 0
    def id(self): self.n += 1; return f"c{self.n}"
    def rect(self, x, y, w, h, style, val=""):
        self.cells.append(f'<mxCell id="{self.id()}" value="{escape(val)}" style="{style}" vertex="1" parent="1"><mxGeometry x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" as="geometry"/></mxCell>')
    def text(self, x, y, w, h, val, size=9, color="#111111", bold=False, align="left"):
        st = f"text;html=1;whiteSpace=wrap;align={align};verticalAlign=top;fontSize={size};fontColor={color};" + ("fontStyle=1;" if bold else "")
        self.rect(x, y, w, h, st, val)
    def line(self, pts, color, width=2.5, dashed=False):
        (x0, y0), (x1, y1), mid = pts[0], pts[-1], pts[1:-1]
        st = f"endArrow=none;html=1;rounded=0;strokeColor={color};strokeWidth={width};" + ("dashed=1;dashPattern=4 3;" if dashed else "")
        arr = "".join(f'<mxPoint x="{x:.1f}" y="{y:.1f}"/>' for x, y in mid)
        self.cells.append(f'<mxCell id="{self.id()}" style="{st}" edge="1" parent="1"><mxGeometry relative="1" as="geometry">'
                          f'<mxPoint x="{x0:.1f}" y="{y0:.1f}" as="sourcePoint"/><mxPoint x="{x1:.1f}" y="{y1:.1f}" as="targetPoint"/>'
                          + (f'<Array as="points">{arr}</Array>' if mid else "") + '</mxGeometry></mxCell>')

class Panel:
    """One board drawing at (ox, oy) on the page, 3 px/mm."""
    def __init__(self, page, ox, oy): self.p, self.ox, self.oy = page, ox, oy
    def P(self, x, y): return (self.ox + x * S, self.oy + (y - Y0) * S)
    def base(self, title, status, ok):
        p = self.p
        p.text(self.ox, self.oy - 40, PW, 20, title, 15, bold=True)
        p.text(self.ox, self.oy - 20, PW, 18, status, 13, "#15803d" if ok == "ok" else ("#b45309" if ok == "warn" else "#b91c1c"), bold=True)
        p.rect(self.ox, self.oy, PW, PH, "rounded=0;html=1;fillColor=#ffffff;strokeColor=#111111;strokeWidth=2;")
        for x0, y0, x1, y1, _, short, k in BLOCKS:
            if y1 <= Y0: continue
            y0 = max(y0, Y0)
            dash = "dashed=1;" if k == "card" else ""
            x, y = self.P(x0, y0)
            p.rect(x, y, (x1 - x0) * S, (y1 - y0) * S,
                   f"rounded=0;html=1;whiteSpace=wrap;fillColor={FILL[k]};strokeColor={STROKE[k]};{dash}opacity=40;textOpacity=60;fontSize=10;verticalAlign={'top' if k == 'card' else 'middle'};", short)
        for x, y in HOLES:
            if y < Y0: continue
            cx, cy = self.P(x, y)
            p.rect(cx - 4, cy - 4, 8, 8, "ellipse;html=1;fillColor=#d1d5db;strokeColor=#6b7280;")
        for xr, lab in ((EVEN_X, "even"), (ODD_X, "odd")):
            p.line([self.P(xr, 105.8), self.P(xr, 153.6)], "#111111", 1.5)
        x, y = self.P(EVEN_X - 7, 154); p.text(x, y, 40, 14, "even", 9)
        x, y = self.P(ODD_X + 1, 154); p.text(x, y, 40, 14, "odd", 9)
    def route(self, grp, pts, dashed=False, width=None):
        self.p.line([self.P(x, y) for x, y in pts], COL[grp], width or WIDTH.get(grp, 2.5), dashed)
    def land(self, grp, x, y0, y1, label="", dashed=False, side="r", ly=None):
        """Landing zone on a SODIMM row: a bracket from y0 to y1 at x, with a label."""
        dx = {"e": -1.2, "o": 1.2, "m": 0}[side[0]] if side in "eom" else 0
        self.p.line([self.P(x + dx, y0), self.P(x + dx, y1)], COL[grp], 4, dashed)
        if label:
            lx, lyy = self.P(x + (dx + 2 if side != "e" else -42), (min(y0, y1) - 1) if ly is None else ly)
            self.p.text(lx, lyy, 40 * S, 30, label, 9, COL[grp], align="left" if side != "e" else "right")
    def vias(self, x, y0, y1, n=3):
        for i in range(n):
            cx, cy = self.P(x, y0 + (y1 - y0) * (i + 0.5) / n)
            self.p.rect(cx - 3, cy - 3, 6, 6, "ellipse;html=1;fillColor=#111111;strokeColor=#111111;")
    def via(self, x, y):
        cx, cy = self.P(x, y); self.p.rect(cx - 3, cy - 3, 6, 6, "ellipse;html=1;fillColor=#111111;strokeColor=#111111;")
    def cross(self, x, y, note=""):
        cx, cy = self.P(x, y)
        self.p.text(cx - 10, cy - 15, 20, 24, "✕", 20, "#b91c1c", bold=True, align="center")
        if note: self.p.text(cx + 10, cy - 4, 200, 24, note, 9, "#b91c1c", bold=True)
    def note(self, x, y, txt, w=60, color="#111111"):
        lx, ly = self.P(x, y); self.p.text(lx, ly, w * S, 40, txt, 9, color)

def common(pn, opt):
    """Routes that are the same in every panel of an option: IF, CLKIN candidates, right-hand side."""
    # IF: J1 straight down; J2/J3 up from the AFE and over the J2/J3 sockets (owner's plan 2026-10-24)
    pn.route("if", [(51.5, 91), (58, 108), (65, 121.5)])
    pn.route("if", [(71, 121.5), (71, 82.6), (126.5, 82.6), (126.5, 85)])
    pn.route("if", [(72.5, 121.5), (72.5, 81.2), (201.5, 81.2), (201.5, 85)])
    pn.note(74, 76.5, "J2/J3 IF over the sockets", 50, COL["if"])
    # AFE clock candidates (undecided): over the top with the IF, or B.Cu under the socket and the LVDS
    pn.route("clk", [(195, 104), (213.5, 98), (213.5, 80.4), (75, 80.4), (63, 96), (60.5, 112), (61.5, 124), (64, 126)])
    pn.via(59.6, 106); pn.via(60.6, 113)
    pn.note(17, 100, "CLKIN-top: hops J1 IF", 26, COL["clk"])
    pn.route("clk", [(193, 114), (175, 146), (100, 147), (57, 141), (58, 128), (64, 126.2)], dashed=True)
    pn.note(84, 147.6, "CLKIN-under (B.Cu, L3 GND)", 40, COL["clk"])
    # right-hand side on the odd row, outer side, F.Cu: J3 from the top, then SYSCLK25, UART, Ethernet LEDs
    if opt == "A":
        pn.route("j3", [(180, 91), (172, 104), (156, 121), (151, 125)]); pn.land("j3", ODD_X, yo(149), yo(121), "J3 odd 121-149", side="o")
        pn.route("sys", [(190, 115), (165, 132), (151, 139.7)]); pn.land("sys", ODD_X, yo(89), yo(85), "SYSCLK25 85/89 (PCLKT2_0)", side="o")
    else:
        pn.route("j3", [(180, 91), (172, 104), (156, 122), (151, 126)]); pn.land("j3", ODD_X, yo(149), yo(117), "J3 odd 117-149", side="o")
        pn.route("sys", [(188, 111), (160, 118.5), (151, 119.9)]); pn.land("sys", ODD_X, yo(155), yo(151), "SYSCLK25 151/155", side="o", ly=yo(155) - 3.5)
        pn.cross(158, 116.5, "J3 crosses SYSCLK25: 2 vias")
    pn.route("misc", [(188, 141), (160, 143), (151, 143.5)])
    pn.route("misc", [(175, 160), (160, 152), (151, 148)])
    pn.land("misc", ODD_X, yo(83), yo(57), "UART, ETH LEDs odd 57-83", side="o", ly=yo(57) - 1)

def lvds(pn, opt):
    if opt == "A":
        pn.route("lvds", [(69, 132.5), (69, 137), (108, 137), (136, 131.5), (139.5, 131.5)])
        pn.land("lvds", EVEN_X, ye(150), ye(80), "LVDS even 80-150", side="e")
        pn.route("lvds", [(70.5, 133.5), (74, 135.5)], dashed=True, width=2.5); pn.via(70.5, 133.5); pn.via(74, 135.5)
        pn.note(75, 132.6, "D4 hop", 12, COL["lvds"])
        pn.note(78, 138.2, "LVDS F.Cu, DCLK 132/134 (PCLKT7_1)", 40, COL["lvds"])
        # AFE control above D1: 3 even pins on F.Cu, 3 odd through vias
        pn.route("ctl", [(74, 125), (104, 118.5), (139.5, 119.6)]); pn.land("ctl", EVEN_X, ye(156), ye(152), side="e")
        pn.note(100, 113.6, "AFE ctrl even 152-156 + odd 151-155", 34, COL["ctl"])
    else:
        pn.route("lvds", [(68, 132.5), (68, 137.5), (136, 137.5), (139.5, 137)])
        pn.land("lvds", EVEN_X, ye(112), ye(80), "5 pairs even 80-112", side="e")
        pn.route("lvds", [(71.5, 133), (71.5, 141.5), (140, 141.5), (MID_X, 136)], dashed=True)
        pn.via(71.5, 133); pn.vias(MID_X, yo(115), yo(85), 4)
        pn.land("lvds", MID_X, yo(115), yo(85), dashed=True, side="m")
        pn.note(78, 142.2, "5 pairs B.Cu incl. DCLK -> odd 85-115", 40, COL["lvds"])
        pn.route("ctl", [(74, 126), (104, 127), (139.5, 130.2)]); pn.land("ctl", EVEN_X, ye(124), ye(114), side="e")
        pn.note(96, 128.2, "AFE ctrl even 114-124", 24, COL["ctl"])

def j1(pn, opt, var):
    if var == "F":
        pn.route("j1", [(30, 98), (40, 108), (49, 133), (60, 148.5), (139.5, 148.5)])
        pn.land("j1", EVEN_X, ye(78), ye(54), side="e")
        pn.vias(MID_X, yo(83), yo(57), 3)
        pn.note(96, 149.3, "J1 F.Cu: even 54-78 + ~6 odd via", 40, COL["j1"])
    else:
        pn.via(30, 98.5)
        pn.route("j1", [(30, 98.5), (36, 104.5), (130, 104.5), (134.5, 110), (134.5, 147), (139.5, 148.5)], dashed=True)
        pn.land("j1", EVEN_X, ye(78), ye(54), dashed=True, side="e"); pn.vias(MID_X, yo(83), yo(57), 3)
        pn.note(38, 105.4, "J1 B.Cu above the AFE (30 vias)", 34, COL["j1"])
        pn.cross(134.5, 146.6, "crosses CLKIN-under")
        if opt == "C": pn.cross(134.5, 141.5, "crosses B.Cu LVDS")

def j2(pn, opt, var):
    if var == "F":
        pn.route("j2", [(104, 98), (124, 100), (137, 114), (139.5, 123)])
        if opt == "A":
            pn.land("j2", EVEN_X, ye(156), ye(152), side="e"); pn.cross(137, 116, "only 3 even pins above the LVDS")
        else:
            pn.land("j2", EVEN_X, ye(156), ye(126), side="e"); pn.note(110, 95.2, "J2 F.Cu even 126-156", 30, COL["j2"])
    else:
        pn.via(104, 98.5)
        pn.route("j2", [(104, 98.5), (110, 101.5), (128, 101.5), (138.5, 112), (MID_X, 122)], dashed=True)
        if opt == "A":
            pn.vias(MID_X, 122, 140, 5); pn.land("j2", MID_X, 122, 140, dashed=True, side="m")
            pn.note(104, 95.2, "J2 B.Cu (30 vias): odd 117/119, bank-2 odd, even pins between LVDS pairs", 46, COL["j2"])
        else:
            pn.vias(MID_X, ye(156), ye(126), 4); pn.land("j2", MID_X, ye(156), ye(126), dashed=True, side="m")
            pn.note(104, 95.2, "J2 B.Cu: lands on even 126-156 anyway: 30 vias, no gain", 46, COL["j2"])

PANELS = {
    "A": {("F", "F"): ("✗ J2 has no even pins above the LVDS (only 152-156)", "bad"),
          ("F", "B"): ("✓ Recommended: J1 F.Cu, J2 B.Cu; works with either CLKIN path", "ok"),
          ("B", "F"): ("✗ as J2-F above", "bad"),
          ("B", "B"): ("~ Works only with CLKIN-top (J1 B.Cu crosses CLKIN-under)", "warn")},
    "C": {("F", "F"): ("✓ J1 F.Cu, J2 F.Cu: fewest control vias; 5 LVDS pairs on B.Cu", "ok"),
          ("F", "B"): ("~ Works, but J2 B.Cu gains nothing now the IF goes over the top", "warn"),
          ("B", "F"): ("✗ J1 B.Cu crosses the B.Cu LVDS pairs (and CLKIN-under)", "bad"),
          ("B", "B"): ("✗ as J1-B, and J2-B gains nothing", "bad")},
}
HEAD = {
    "A": "<b>Option A</b>: AFE LVDS on even pins 80-150, all on F.Cu, DCLK on 132/134 (PCLKT7_1); D4 hops DCLK on B.Cu (4 vias). "
         "Lanes span banks 2, 6, 7 (1x gearing, primary clock). SYSCLK25 moves to 85/89 (PCLKT2_0). Pins at 114 and up: 30 needed, 30 available.",
    "C": "<b>Option C</b>: all AFE LVDS in bank 2: 5 pairs F.Cu on even 80-112, 5 pairs (incl. DCLK 85/89) on B.Cu to odd 85-115 through vias between the rows (20 vias, "
         "L3 GND under them). One bank, one side (2x gearing stays possible). Even 114-156 free for the AFE control and J2.",
}
LEGEND = ("Solid = F.Cu, dashed = B.Cu, ● = via, ✕ = conflict. Colours: <font color='#dc2626'>LVDS</font>, <font color='#ea580c'>J1 ctrl</font>, "
          "<font color='#2563eb'>J2 ctrl</font>, <font color='#0d9488'>J3 ctrl</font>, <font color='#16a34a'>IF</font>, <font color='#9333ea'>AFE CLKIN (both candidates)</font>, "
          "<font color='#db2777'>SYSCLK25</font>, <font color='#a16207'>AFE ctrl</font>, <font color='#6b7280'>UART / ETH LEDs</font>. "
          "Rows: J1 F.Cu below the AFE / J1 B.Cu above the AFE. Columns: J2 F.Cu to even pins above the AFE lanes / J2 B.Cu to the via strip between the rows. "
          "Board cropped to y 72-180 mm (slot cards above not drawn). Topology only (order, layer, landing zone on the SODIMM rows); the pin map follows the decision.")

def build(opt):
    pg = Page()
    tw = 2 * PW + 3 * GAP
    pg.text(GAP, 10, tw - 2 * GAP, 60, HEAD[opt], 15)
    pg.text(GAP, 62, tw - 2 * GAP, 60, LEGEND, 13)
    for r, v1 in enumerate("FB"):
        for c, v2 in enumerate("FB"):
            ox, oy = GAP + c * (PW + GAP), TOP + r * (PH + GAP + 40)
            pn = Panel(pg, ox, oy)
            status, ok = PANELS[opt][(v1, v2)]
            pn.base(f"{opt}: J1-{'F.Cu below AFE' if v1 == 'F' else 'B.Cu above AFE'} / J2-{'F.Cu even above' if v2 == 'F' else 'B.Cu via strip'}", status, ok)
            common(pn, opt); lvds(pn, opt); j1(pn, opt, v1); j2(pn, opt, v2)
    h = TOP + 2 * (PH + GAP + 40)
    xml = (f'<mxfile host="drawio"><diagram id="routing{opt}" name="Option {opt}"><mxGraphModel dx="1400" dy="1300" grid="0" gridSize="10" guides="1" tooltips="1" connect="0" arrows="0" fold="1" page="1" pageScale="1" pageWidth="{tw}" pageHeight="{h}" math="0" shadow="0"><root>'
           '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(pg.cells) + '</root></mxGraphModel></diagram></mxfile>')
    open(__file__.replace("gen_routing.py", f"routing_{opt}.drawio"), "w").write(xml)
    print(opt, "cells:", len(pg.cells))

if __name__ == "__main__":
    build("A"); build("C")
