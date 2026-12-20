#!/usr/bin/env python3
"""Create the INITIAL carrier PCB (hw/radar_carrier/radar_carrier.kicad_pcb) and its design rules.

Run with a Python that has pcbnew (KiCad's own on macOS):
    "$(python3 -I hw/tools/kicad_env.py python)" hw/tools/gen_pcb.py

What it does (once; the board is hand-owned from then on, the script refuses to overwrite it):
  * 4-layer JLCPCB stack-up (JLC04161H-7628, 1.6 mm), 220 x 165 mm outline, 12 + 3 M3 holes (GND, plated),
    slot outlines and no-track rule areas under the three RMI cards (CARRIER_DESIGN_INPUT.md 9a),
  * footprints and nets from the schematic netlist (same result as Update PCB from Schematic: the footprint
    paths are the symbol UUID paths, so F8 matches them and does not duplicate), anchor parts at their floorplan
    zone, everything else parked in a grid to the right of the board,
  * GND zones on F.Cu / In1.Cu / B.Cu (In2.Cu is left for the split power pours),
  * design rules in radar_carrier.kicad_pro (board constraints, netclasses, patterns) and radar_carrier.kicad_dru.
Capability numbers are JLCPCB's published 4-layer limits as remembered: UNVERIFIED, see design/CARRIER_DESIGN_INPUT.md
section 9b; check them against jlcpcb.com/capabilities/pcb-capabilities before ordering.
"""
import json, os, re, subprocess, sys
import xml.etree.ElementTree as ET
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import kicad_env

PROJ = os.path.join(HW, "radar_carrier")
PCB = os.path.join(PROJ, "radar_carrier.kicad_pcb")
PRO = os.path.join(PROJ, "radar_carrier.kicad_pro")
DRU = os.path.join(PROJ, "radar_carrier.kicad_dru")
NETLIST = os.path.join(HW, "_out", "radar_carrier", "radar_carrier.xml")
SHARE = kicad_env.share()

BW, BH = 220.0, 165.0          # board outline, mm
OX, OY = 50.0, 50.0            # board top-left on the KiCad page, mm
MM = pcbnew.FromMM

def V(x, y): return pcbnew.VECTOR2I(MM(OX + x), MM(OY + y))

# ---------------------------------------------------------------- JLCPCB 4-layer numbers (UNVERIFIED, see docstring)
STACK = [  # (name, type, thickness mm, material, epsilon_r)
    ("F.Cu", "copper", 0.035, None, None),
    ("dielectric 1", "prepreg", 0.2104, "7628", 4.4),
    ("In1.Cu", "copper", 0.0152, None, None),
    ("dielectric 2", "core", 1.065, "FR4", 4.6),
    ("In2.Cu", "copper", 0.0152, None, None),
    ("dielectric 3", "prepreg", 0.2104, "7628", 4.4),
    ("B.Cu", "copper", 0.035, None, None),
]
RULES = {  # board-level minimums written to .kicad_pro board.design_settings.rules
    "min_clearance": 0.1, "min_track_width": 0.1, "min_copper_edge_clearance": 0.3,
    "min_hole_clearance": 0.25, "min_hole_to_hole": 0.5,
    "min_through_hole_diameter": 0.2, "min_via_diameter": 0.5, "min_via_annular_width": 0.1,
    "min_microvia_diameter": 0.2, "min_microvia_drill": 0.1,
    "min_silk_clearance": 0.1, "min_text_height": 0.8, "min_text_thickness": 0.1,
    "solder_mask_to_copper_clearance": 0.0, "min_connection": 0.0, "min_resolved_spokes": 2,
}

# netclass: (priority, track, clearance, via dia, via drill, diff width, diff gap, patterns)
# Patterns are KiCad wildcards (* ?) on the net name with its sheet path; SW nets are added from the netlist.
NETCLASSES = {
    "Power_Main": (1, 0.8, 0.15, 0.8, 0.4, 0.0, 0.0,
                   ["/power/12V_RAW", "/power/12V_PROT", "/power/6V5_OUT", "+6V5", "+5V0", "/power/B?_VIN"]),
    "SW": (2, 0.8, 0.15, 0.6, 0.3, 0.0, 0.0, []),
    "Power": (3, 0.4, 0.15, 0.8, 0.4, 0.0, 0.0,
              ["+12V", "+3V3_*", "+1V8_*", "/power/+3V8", "/power/+2V4", "/power/B?_OUT", "/power/B?_VO",
               "/slot_J?/SLOT_*", "/afe/AFE_AVDD*", "/afe/AFE_DVDD18"]),
    "Diff_100": (4, 0.2, 0.15, 0.6, 0.3, 0.18, 0.15,
                 ["/AFE.D?_?", "/AFE.DCLK_?", "/AFE.FCLK_?", "/SYSCLK25_?", "/AFE_CLKIN_?", "/clocks/AFE_CLK_?",
                  "/J1_REF_?", "/clocks/REFOUT_?", "/ETH?.D?_?"]),
    "USB_90": (5, 0.3, 0.15, 0.6, 0.3, 0.3, 0.2, ["/usb/USB_D?"]),
    "IF_Diff": (6, 0.2, 0.15, 0.6, 0.3, 0.2, 0.15,
                ["/J?.IF?_?", "/afe/AFE_IN??", "/afe/TEST?_S"]),
    "Clock_SE": (7, 0.2, 0.15, 0.6, 0.3, 0.0, 0.0, ["/clocks/REF_CLK", "/clocks/REF_CLKB_AC", "Net-(Y95-OUT)"]),
}

DRU_TEXT = """(version 1)
# Carrier custom rules, JLCPCB 4-layer. Board minimums and netclasses are in radar_carrier.kicad_pro.
# Impedance numbers are estimates (Hammerstad, 7628 prepreg 0.2104 mm, er 4.4): confirm with the JLCPCB impedance tool.

# Differential pairs: 100 ohm (LVDS, clocks, MDI), 0.18 mm width / 0.15 mm gap on L1 over L2 (JLCPCB calculator; 0.22 / 0.20 by hand where there is room).
# CARRIER_DESIGN_INPUT.md: intra-pair skew <= 5 ps (about 0.8 mm of FR4 microstrip); pair-to-pair +-100 ps (about 16 mm) is a layout-time length match.
# IF pairs: baseband < 12.5 MHz, 5 mm (about 30 ps, 0.14 deg at 12.5 MHz) is negligible (owner, 2026-11-04).
# within_diff_pairs: without it KiCad compares every net matching the rule with the longest one of the whole class.
(rule "Diff_100 intra-pair skew"
  (constraint skew (max 0.7mm) (within_diff_pairs))
  (condition "A.NetClass == 'Diff_100' && A.inDiffPair('*')"))
(rule "IF intra-pair skew"
  (constraint skew (max 5mm) (within_diff_pairs))
  (condition "A.NetClass == 'IF_Diff' && A.inDiffPair('*')"))
(rule "USB intra-pair skew"
  (constraint skew (max 0.5mm) (within_diff_pairs))
  (condition "A.NetClass == 'USB_90' && A.inDiffPair('*')"))

# Keep the pairs coupled
# Diff_100 uncoupled 5 mm (owner, 2026-11-05): QFN and SODIMM pad fan-outs alone take ~2.9 mm, a layer hop ~1.7 mm more;
# AFE LVDS edges 0.1-0.4 ns, the pieces (0.8-2.1 mm, 5-13 ps) stay below ~1/6 of the fastest edge.
(rule "Diff pairs coupled"
  (constraint diff_pair_uncoupled (max 3mm))
  (condition "A.NetClass == 'IF_Diff' || A.NetClass == 'USB_90'"))
(rule "Diff_100 coupled"
  (constraint diff_pair_uncoupled (max 5mm))
  (condition "A.NetClass == 'Diff_100'"))
# Pairs ending at connectors (owner, 2026-11-04, rev 0.4.38): the 2-row pin pitch forces skew and uncoupled fan-out.
# J3_REF (RMI) and REFOUT (U.FL) skew 3 mm / uncoupled 6 mm; ETH (magjack + SODIMM) skew 3 mm / uncoupled 10 mm;
# IF at the RMI sockets uncoupled 10 mm (skew stays 5 mm). Later rules override the class rules above.
(rule "Connector pairs skew"
  (constraint skew (max 3mm) (within_diff_pairs))
  (condition "A.NetName == '/J*_REF_*' || A.NetName == '/clocks/REFOUT_*' || A.NetName == '/ETH*'"))
(rule "Connector pairs uncoupled REF"
  (constraint diff_pair_uncoupled (max 6mm))
  (condition "A.NetName == '/J*_REF_*' || A.NetName == '/clocks/REFOUT_*'"))
(rule "Connector pairs uncoupled ETH IF"
  (constraint diff_pair_uncoupled (max 10mm))
  (condition "A.NetName == '/ETH*' || A.NetName == '/J?.IF*'"))

# Analog IF pairs, reference clock and switch nodes: extra air gap (tracks only; pads of fine-pitch packages keep 0.15 mm)
(rule "IF pair clearance"
  (constraint clearance (min 0.3mm))
  (condition "A.Type == 'Track' && A.NetClass == 'IF_Diff' && B.NetClass != 'IF_Diff' && B.Type != 'Pad'"))
(rule "Clock clearance"
  (constraint clearance (min 0.3mm))
  (condition "A.Type == 'Track' && A.NetClass == 'Clock_SE' && B.NetClass != 'Clock_SE' && B.Type != 'Pad'"))
(rule "Switch node clearance"
  (constraint clearance (min 0.21mm))
  (condition "A.Type == 'Track' && A.hasNetclass('SW') && B.NetClass != 'SW' && B.Type != 'Pad'"))

# JLCPCB does not fill vias: no via in or near an SMD pad (solder wicks away), via hole >= 0.25 mm from pad copper, any net.
# Clearance constraints skip same-net items, physical_hole_clearance does not. Exempt: exposed pads (thermal vias), listed by ref + pad.
# existsOnLayer skips the paste-only apertures of the AFE footprint. Tested 2026-10-17 by deliberate violations (owner decision).
(rule "No via in or near SMD pads"
  (constraint physical_hole_clearance (min 0.25mm))
  (condition "A.Type == 'Via' && B.Type == 'Pad' && B.Pad_Type == 'SMD' && (B.existsOnLayer('F.Cu') || B.existsOnLayer('B.Cu')) && !((B.memberOfFootprint('U81') && B.Pad_Number == '17') || (B.memberOfFootprint('U87') && B.Pad_Number == '11') || (B.memberOfFootprint('U89') && B.Pad_Number == '11') || (B.memberOfFootprint('U90') && B.Pad_Number == '11') || (B.memberOfFootprint('U91') && B.Pad_Number == '11') || (B.memberOfFootprint('U95') && B.Pad_Number == '25') || (B.memberOfFootprint('U96') && B.Pad_Number == '65'))"))

# Plated through-hole pads (connectors, standoffs): JLCPCB wants annular ring >= 0.15 mm on component holes
(rule "PTH pad annular ring"
  (constraint annular_width (min 0.15mm))
  (condition "A.Type == 'Pad'"))

# The M3 standoff holes at the header end of each slot sit 0.35 mm inside the socket courtyard by design (MEZZ_INTERFACE.md 1a, tight spot);
# only their courtyards touch, the 6 mm pads clear the socket. Allow up to 0.6 mm of overlap for the 12 slot holes against J1..J3 only.
(rule "Standoff vs socket courtyard"
  (constraint courtyard_clearance (min -0.6mm))
  (condition "(@HOLES@) && (B.Reference == 'J1' || B.Reference == 'J2' || B.Reference == 'J3')"))

# USB-C shell hole of the stock GCT footprint is 0.19 mm from its own GND pads (footprint geometry, not a layout choice)
(rule "J60 NPTH vs own pads"
  (constraint hole_clearance (min 0.15mm))
  (condition "A.Reference == 'J60'"))

# Slow digital copper next to the board edge: keep the pours 0.5 mm back, tracks 0.3 mm (the global minimum)
(rule "Zone edge setback"
  (constraint edge_clearance (min 0.5mm))
  (condition "A.Type == 'Zone'"))

# Keep the pour away from the 100 ohm pairs so they stay non-coplanar (JLCPCB calculator, non-coplanar 100 ohm: 0.18/0.15 mm; pads keep the class clearance)
(rule "Diff_100 pour clearance"
  (constraint clearance (min 0.6mm))
  (condition "A.Type == 'Zone' && B.Type == 'Track' && B.NetClass == 'Diff_100'"))
"""

# ---------------------------------------------------------------- floorplan anchors (CARRIER_DESIGN_INPUT.md 9a), board mm
SLOT_X0 = {"J2": 2.5, "J1": 77.5, "J3": 152.5}
ANCHORS = {  # ref: (cx, cy, rot, edge)   edge: None | 'L' | 'R' | 'B' (part flush with that board edge, cx/cy are along-edge)
    "J2": (35, 87.5, 90, None), "J1": (110, 87.5, 90, None), "J3": (185, 87.5, 90, None),
    "U96": (110, 115, 0, None), "J98": (91, 115, 0, None), "J99": (91, 123, 0, None),
    "U89": (66, 108, 0, None), "U90": (74, 108, 0, None), "U91": (82, 108, 0, None),
    "U83": (68, 119, 0, None), "U92": (80, 119, 0, None),
    "Y95": (100, 136, 0, None), "U95": (118, 135, 0, None),
    "J96": (88, 0, 0, "B"), "J97": (112, 0, 0, "B"),
    "J80": (0, 128, 0, "L"), "J81": (0, 143, 0, "L"),
    "U93": (28, 136, 0, None), "D80": (28, 128, 0, None),
    "U81": (40, 135, 0, None), "L80": (40, 148, 0, None),
    "U84": (52, 133, 0, None), "L81": (52, 142, 0, None),
    "U85": (62, 133, 0, None), "L82": (62, 142, 0, None),
    "U86": (72, 133, 0, None), "L83": (72, 142, 0, None),
    "J20": (0, 109, 0, "R"),
    "J60": (205, 0, 0, "B"), "U60": (205, 147, 0, None),
}


def log(*a): print(*a, file=sys.stderr)


def read_netlist():
    subprocess.run([kicad_env.cli(), "sch", "export", "netlist", "--format", "kicadxml", "-o", NETLIST,
                    os.path.join(PROJ, "radar_carrier.kicad_sch")], check=True, capture_output=True)
    root = ET.parse(NETLIST).getroot()
    comps = []
    for c in root.find("components"):
        fp = c.find("footprint")
        sp = c.find("sheetpath")
        props = {p.get("name"): p.get("value") for p in c.findall("property")}
        fields = {f.get("name"): (f.text or "") for f in c.find("fields")} if c.find("fields") is not None else {}
        ds = c.find("datasheet")
        if ds is not None and ds.text: fields["Datasheet"] = ds.text
        comps.append(dict(ref=c.get("ref"), value=c.find("value").text or "", fp=fp.text if fp is not None else "",
                          path=(sp.get("tstamps") + c.find("tstamps").text), sheet=sp.get("names").strip("/") or "root",
                          props=props, fields=fields))
    nets = []
    for n in root.find("nets"):
        nm = n.get("name")
        if nm.startswith(("Net-(", "unconnected-(")): nm = nm.replace("/", "{slash}")   # KiCad's own escaping inside generated names
        nets.append((nm, [(x.get("ref"), x.get("pin"), x.get("pinfunction") or "", x.get("pintype") or "")
                                     for x in n.findall("node")]))
    return comps, nets


def load_fp(libnick, name):
    d = os.path.join(HW, "lib", "radar.pretty") if libnick == "radar" else os.path.join(SHARE, "footprints", libnick + ".pretty")
    fp = pcbnew.FootprintLoad(d, name)
    if fp is None: raise SystemExit(f"footprint not found: {libnick}:{name}")
    return fp


def bbox(fp):
    b = fp.GetBoundingBox(False)
    return b


def move_center(fp, cx, cy):
    c = bbox(fp).GetCenter()
    fp.Move(pcbnew.VECTOR2I(MM(OX + cx) - c.x, MM(OY + cy) - c.y))


def flush(fp, edge, along):
    """Put the footprint's bounding box against a board edge (inside), centred at `along` mm on that edge."""
    b = bbox(fp)
    x0, y0, x1, y1 = MM(OX), MM(OY), MM(OX + BW), MM(OY + BH)
    if edge == "L": dx, dy = x0 - b.GetLeft(), MM(OY + along) - b.GetCenter().y
    elif edge == "R": dx, dy = x1 - b.GetRight(), MM(OY + along) - b.GetCenter().y
    else: dx, dy = MM(OX + along) - b.GetCenter().x, y1 - b.GetBottom()
    fp.Move(pcbnew.VECTOR2I(dx, dy))


# Colorlight i9 module: published size 67.6 x 35.5 mm (i9+ specification V4.2.2, table "Physical Specifications", p. 5; the size
# "varies by manufacturing process"). The socket stays as drawn (rotation 0): the module extends toward +y from the socket origin,
# its finger edge at local y = 0 (hold-down pads MP1/MP2 at y = 6.275 sit under the module's corner holes, which are 6.2 mm from the
# finger edge on the spec photo) and it is centred on x. Face up, pin 1 at +x: the spec photo (fingers at the bottom, pin 1 left) is
# this view turned through 180 degrees.
I9_ORIGIN = (160.0, 126.5)      # socket origin, board mm: module x 126.2..193.8, y 126.5..162.0
I9_W, I9_H = 67.6, 35.5
# JTAG pads, ESTIMATED from a photo (CARRIER_DESIGN_INPUT.md section 12): 9.1 / 11.6 / 14.2 / 16.8 mm from the module's left edge
# (photo view), 2 mm from the far edge; order TDO, TDI, TMS, TCK. The module's own M3 hole: 22.6 mm from the left edge (published),
# about 15.7 mm from the far edge (photo, estimate).
I9_JTAG_FIRST = (9.1, I9_H - 2.0)    # (mm from left edge, mm from finger edge) of J62 pin 1 = TDO
I9_JTAG_PITCH = 2.54
I9_HOLE = (22.6, I9_H - 15.7)


def i9_module(b):
    ox, oy = I9_ORIGIN
    j10 = b.FindFootprintByReference("J10")
    j62 = b.FindFootprintByReference("J62")
    j10.SetPosition(V(ox, oy))
    # photo x measured from the left edge in the photo view = from +x edge here (turned through 180 degrees)
    px = lambda d: ox + I9_W / 2 - d
    j62.SetOrientationDegrees(270)           # pins run toward -x
    pad1 = [p for p in j62.Pads() if p.GetNumber() == "1"][0]
    t = V(px(I9_JTAG_FIRST[0]), oy + I9_JTAG_FIRST[1])
    j62.Move(pcbnew.VECTOR2I(t.x - pad1.GetPosition().x, t.y - pad1.GetPosition().y))
    x0, x1, y0, y1 = ox - I9_W / 2, ox + I9_W / 2, oy, oy + I9_H
    r = pcbnew.PCB_SHAPE(b); r.SetShape(pcbnew.SHAPE_T_RECT); r.SetStart(V(x0, y0)); r.SetEnd(V(x1, y1))
    r.SetLayer(pcbnew.Dwgs_User); r.SetWidth(MM(0.15)); b.Add(r)
    c = pcbnew.PCB_SHAPE(b); c.SetShape(pcbnew.SHAPE_T_CIRCLE); hx, hy = px(I9_HOLE[0]), oy + I9_HOLE[1]
    c.SetStart(V(hx, hy)); c.SetEnd(V(hx + 1.5, hy)); c.SetLayer(pcbnew.Dwgs_User); c.SetWidth(MM(0.15)); b.Add(c)
    for txt, (x, y) in (("i9 module 67.6 x 35.5 (published); no parts under it", (ox, y1 - 3)),
                        ("module M3 hole 22.6 from edge (published), position along the module ESTIMATED", (hx, hy + 3))):
        t_ = pcbnew.PCB_TEXT(b); t_.SetText(txt); t_.SetPosition(V(x, y)); t_.SetLayer(pcbnew.Dwgs_User)
        t_.SetTextSize(pcbnew.VECTOR2I(MM(1.2), MM(1.2))); b.Add(t_)
    # no-parts area (F.Cu): the module area behind the socket body, with a notch for the JTAG pogo landing J62
    xs = sorted(px(I9_JTAG_FIRST[0] + k * I9_JTAG_PITCH) for k in range(4))
    nx0, nx1, ny = xs[0] - 2.5, xs[-1] + 2.5, oy + I9_JTAG_FIRST[1] - 3.0
    y_s = oy + 11.9       # beyond the socket courtyard (local +11.725)
    z = pcbnew.ZONE(b); z.SetIsRuleArea(True); z.SetZoneName("i9_module_no_parts"); z.SetLayer(pcbnew.F_Cu)
    z.SetDoNotAllowFootprints(True); z.SetDoNotAllowTracks(False); z.SetDoNotAllowVias(False)
    z.SetDoNotAllowPads(False); z.SetDoNotAllowZoneFills(False)
    o = z.Outline(); o.NewOutline()
    for (x, y) in [(x0, y_s), (x1, y_s), (x1, y1), (nx1, y1), (nx1, ny), (nx0, ny), (nx0, y1), (x0, y1)]:
        o.Append(MM(OX + x), MM(OY + y))
    b.Add(z)


def build():
    comps, nets = read_netlist()
    b = pcbnew.BOARD()
    b.SetCopperLayerCount(4)
    tb = b.GetTitleBlock()
    tb.SetTitle("Digitiser carrier (initial PCB)")
    tb.SetRevision("0.1")
    tb.SetComment(1, "4-layer JLCPCB JLC04161H-7628, 1.6 mm; rules in radar_carrier.kicad_pro / .kicad_dru")
    ds = b.GetDesignSettings()
    ds.SetAuxOrigin(pcbnew.VECTOR2I(MM(OX), MM(OY)))
    ds.SetGridOrigin(pcbnew.VECTOR2I(MM(OX), MM(OY)))
    ds.m_SolderMaskExpansion = MM(0.05)   # JLCPCB default mask expansion; mask bridge minimum 0.1 mm
    ds.m_SolderMaskMinWidth = MM(0.1)

    # nets
    netinfo = {}
    for name, _ in nets:
        ni = pcbnew.NETINFO_ITEM(b, name)
        b.Add(ni)
        netinfo[name] = ni
    pin_net = {}
    for name, nodes in nets:
        for ref, pin, fn, ty in nodes: pin_net[(ref, pin)] = (name, fn, ty)

    # footprints
    fps = {}
    staged = []
    for c in comps:
        if not c["fp"]:
            log("NO FOOTPRINT:", c["ref"], c["value"]); continue
        lib, name = c["fp"].split(":", 1)
        fp = load_fp(lib, name)
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(c["ref"]); fp.SetValue(c["value"])
        fp.SetPath(pcbnew.KIID_PATH(c["path"]))
        fp.SetSheetname(c["sheet"]); fp.SetSheetfile(c["props"].get("Sheetfile", ""))
        if "dnp" in c["props"]: fp.SetDNP(True)
        fp.SetExcludedFromBOM(False)   # the schematic symbols are all in the BOM; stock test-point footprints come excluded
        for k, v in c["fields"].items():
            if k != "Footprint" and v:
                try: fp.GetField(k).SetText(v) if fp.HasField(k) else fp.SetField(k, v)
                except Exception as e: log("field", c["ref"], k, e)
        for pad in fp.Pads():
            hit = pin_net.get((c["ref"], pad.GetNumber()))
            if hit:
                pad.SetNet(netinfo[hit[0]]); pad.SetPinFunction(hit[1])
        b.Add(fp); fps[c["ref"]] = fp
        a = ANCHORS.get(c["ref"])
        if a:
            cx, cy, rot, edge = a
            if rot: fp.SetOrientationDegrees(rot)
            if edge: flush(fp, edge, cy if edge in "LR" else cx)
            else: move_center(fp, cx, cy)
        elif c["ref"] not in ("J10", "J62"):   # placed by i9_module()
            staged.append((c["sheet"], c["ref"], fp))
    missing = [r for r in ANCHORS if r not in fps]
    if missing: log("anchor refs not in netlist:", missing)

    # park everything else right of the board, one shelf per sheet group
    x_start, row_w, gap = OX + BW + 20, 190.0, 2.5
    x = y = rowh = 0.0
    cur = None
    for sheet, ref, fp in sorted(staged, key=lambda s: (s[0], s[1])):
        bb = fp.GetBoundingBox(True); w, h = pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())
        if sheet != cur or x + w > row_w:
            y += rowh + (6 if sheet != cur else gap); x = 0.0; rowh = 0.0; cur = sheet
        fp.Move(pcbnew.VECTOR2I(MM(x_start + x) - bb.GetLeft(), MM(OY + y) - bb.GetTop()))
        x += w + gap; rowh = max(rowh, h)

    i9_module(b)

    # outline
    def seg(p, q, layer, width):
        s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(p); s.SetEnd(q); s.SetLayer(layer); s.SetWidth(MM(width)); b.Add(s)
    corners = [V(0, 0), V(BW, 0), V(BW, BH), V(0, BH)]
    for i in range(4): seg(corners[i], corners[(i + 1) % 4], pcbnew.Edge_Cuts, 0.1)

    # M3 holes: 4 per slot at card corners + 3 baseplate-only (9a)
    pts = []
    for s, x0 in SLOT_X0.items():
        pts += [(x0 + 3.5, 3.5), (x0 + 61.5, 3.5), (x0 + 3.5, 91.5), (x0 + 61.5, 91.5)]
    pts += [(4, 161), (216, 161), (80, 150)]
    gnd = netinfo["GND"]
    for i, (x, y) in enumerate(pts, 1):
        h = load_fp("MountingHole", "MountingHole_3.2mm_M3_Pad")
        h.SetReference(f"H{i}"); h.SetValue("M3 standoff, GND"); h.SetPosition(V(x, y))
        h.SetBoardOnly(True); h.SetExcludedFromBOM(True); h.SetLocked(True)
        for p in h.Pads(): p.SetNet(gnd)
        b.Add(h)

    # slot outlines (documentation) + no-track rule areas under the cards, clear of the socket band
    for s, x0 in SLOT_X0.items():
        r = pcbnew.PCB_SHAPE(b); r.SetShape(pcbnew.SHAPE_T_RECT)
        r.SetStart(V(x0, 0)); r.SetEnd(V(x0 + 65, 95)); r.SetLayer(pcbnew.Dwgs_User); r.SetWidth(MM(0.15)); b.Add(r)
        t = pcbnew.PCB_TEXT(b); t.SetText(f"{s} card 95 x 65 (no tracks beyond the socket band)"); t.SetPosition(V(x0 + 32.5, 50))
        t.SetLayer(pcbnew.Dwgs_User); t.SetTextSize(pcbnew.VECTOR2I(MM(1.5), MM(1.5))); b.Add(t)
        z = pcbnew.ZONE(b); z.SetIsRuleArea(True); z.SetZoneName(f"{s}_no_tracks")
        z.SetLayerSet(pcbnew.LSET.AllCuMask())
        z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(False); z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False); z.SetDoNotAllowZoneFills(False)
        o = z.Outline(); o.NewOutline()
        for (x, y) in [(x0, 0), (x0 + 65, 0), (x0 + 65, 80), (x0, 80)]: o.Append(MM(OX + x), MM(OY + y))
        b.Add(z)

    # silk title
    t = pcbnew.PCB_TEXT(b); t.SetText("RADAR CARRIER rev 0.1  JLC 4L"); t.SetPosition(V(45, 163))
    t.SetLayer(pcbnew.F_SilkS); t.SetTextSize(pcbnew.VECTOR2I(MM(1.5), MM(1.5))); t.SetTextThickness(MM(0.2)); b.Add(t)

    # GND zones: L1, L2, L4 (L3 = hand-drawn power pours)
    for layer in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(b); z.SetLayer(layer); z.SetNet(gnd)
        z.SetLocalClearance(MM(0.2)); z.SetMinThickness(MM(0.15))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL); z.SetThermalReliefGap(MM(0.2)); z.SetThermalReliefSpokeWidth(MM(0.3))
        z.SetAssignedPriority(0)
        o = z.Outline(); o.NewOutline()
        for (x, y) in [(0.3, 0.3), (BW - 0.3, 0.3), (BW - 0.3, BH - 0.3), (0.3, BH - 0.3)]: o.Append(MM(OX + x), MM(OY + y))
        b.Add(z)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())

    pcbnew.SaveBoard(PCB, b)
    return nets


def add_stackup():
    """Write the JLC stack-up into the (setup) block (the python API has no clean way to set the layers)."""
    s = open(PCB).read()
    lines = ['    (stackup', '      (layer "F.SilkS" (type "Top Silk Screen"))', '      (layer "F.Paste" (type "Top Solder Paste"))',
             '      (layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))']
    for name, ty, th, mat, er in STACK:
        l = f'      (layer "{name}" (type "{ty}") (thickness {th})'
        if mat: l += f' (material "{mat}") (epsilon_r {er}) (loss_tangent 0.02)'
        lines.append(l + ')')
    lines += ['      (layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))', '      (layer "B.Paste" (type "Bottom Solder Paste"))',
              '      (layer "B.SilkS" (type "Bottom Silk Screen"))', '      (copper_finish "ENIG")', '      (dielectric_constraints no)', '    )']
    block = "\n".join(lines) + "\n"
    if "(stackup" in s: raise SystemExit("stackup already present")
    m = re.search(r'\n\t\(setup\n', s)
    if not m: raise SystemExit("no (setup block in the saved board")
    s = s[:m.end()] + block + s[m.end():]
    s = re.sub(r'\(paper "[^"]*"\)', '(paper "A2")', s)
    open(PCB, "w").write(s)


def write_project(nets):
    p = json.load(open(PRO))
    r = dict(RULES); r.update(max_error=0.005, use_height_for_length_calcs=True)
    ds = p["board"].setdefault("design_settings", {})
    ds.setdefault("defaults", {}).update({
        "board_outline_line_width": 0.1, "copper_line_width": 0.2, "copper_text_size_h": 1.5, "copper_text_size_v": 1.5,
        "copper_text_thickness": 0.3, "other_line_width": 0.1, "silk_line_width": 0.15, "silk_text_size_h": 1.0,
        "silk_text_size_v": 1.0, "silk_text_thickness": 0.15, "fab_line_width": 0.1, "fab_text_size_h": 0.8,
        "fab_text_size_v": 0.8, "fab_text_thickness": 0.1, "courtyard_line_width": 0.05})
    ds["rules"] = r
    ds["track_widths"] = [0.0, 0.1, 0.127, 0.15, 0.2, 0.3, 0.4, 0.6, 0.8, 1.0, 1.5, 2.0]
    ds["via_dimensions"] = [{"diameter": 0.0, "drill": 0.0}, {"diameter": 0.5, "drill": 0.3},
                            {"diameter": 0.6, "drill": 0.3}, {"diameter": 0.8, "drill": 0.4}]
    ds["diff_pair_dimensions"] = [{"gap": 0.0, "via_gap": 0.0, "width": 0.0}, {"gap": 0.15, "via_gap": 0.25, "width": 0.2},
                                  {"gap": 0.2, "via_gap": 0.25, "width": 0.3}, {"gap": 0.2, "via_gap": 0.25, "width": 0.2},
                                  {"gap": 0.15, "via_gap": 0.25, "width": 0.18}, {"gap": 0.2, "via_gap": 0.25, "width": 0.22}]
    ds["rule_severities"] = ds.get("rule_severities", {})
    ds["rule_severities"].update({"annular_width": "error", "clearance": "error", "copper_edge_clearance": "error",
                                  "hole_clearance": "error", "hole_to_hole": "error", "via_dangling": "warning",
                                  "silk_over_copper": "warning", "silk_overlap": "warning", "courtyards_overlap": "error",
                                  "solder_mask_bridge": "warning", "starved_thermal": "warning", "skew_out_of_range": "warning", "diff_pair_uncoupled_length_too_long": "warning"})
    ns = p["net_settings"]
    default = [c for c in ns["classes"] if c["name"] == "Default"][0]
    default.update(clearance=0.15, track_width=0.2, via_diameter=0.6, via_drill=0.3,
                   diff_pair_width=0.2, diff_pair_gap=0.15, diff_pair_via_gap=0.25)
    ns["classes"] = [default]
    sw = sorted({n for n, nodes in nets for (ref, pin, fn, ty) in nodes
                 if ref in ("U81", "U84", "U85", "U86") and fn.upper().startswith("SW")})
    pats = []
    for name, (prio, tw, cl, vd, vdr, dw, dg, patterns) in NETCLASSES.items():
        ns["classes"].append({
            "bus_width": 12, "clearance": cl, "diff_pair_gap": dg or 0.15, "diff_pair_via_gap": 0.25,
            "diff_pair_width": dw or 0.2, "line_style": 0, "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "name": name, "pcb_color": "rgba(0, 0, 0, 0.000)", "priority": prio, "schematic_color": "rgba(0, 0, 0, 0.000)",
            "track_width": tw, "tuning_profile": "", "via_diameter": vd, "via_drill": vdr, "wire_width": 6})
        for pat in patterns + (sw if name == "SW" else []): pats.append({"netclass": name, "pattern": pat})
    ns["netclass_patterns"] = pats
    with open(PRO, "w") as f:
        json.dump(p, f, indent=2, ensure_ascii=False); f.write("\n")
    open(DRU, "w").write(DRU_TEXT.replace("@HOLES@", " || ".join(f"A.Reference == 'H{i}'" for i in range(1, 13))))
    log("SW nets:", sw)


def patch_i9():
    """Apply the i9 module changes to the existing, hand-owned board (KiCad closed): moves J10/J62/J60/U60, adds outline and rule area."""
    b = pcbnew.LoadBoard(PCB)
    if any(z.GetZoneName() == "i9_module_no_parts" for z in b.Zones()): raise SystemExit("i9 module already present")
    i9_module(b)
    flush(b.FindFootprintByReference("J60"), "B", 205)
    move_center(b.FindFootprintByReference("U60"), 205, 147)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    pcbnew.SaveBoard(PCB, b)
    log("patched", PCB)


if __name__ == "__main__":
    if "--patch-i9" in sys.argv:
        patch_i9(); sys.exit(0)
    if os.path.exists(PCB) and "--force" not in sys.argv:
        raise SystemExit(f"{PCB} exists: the board is hand-owned, refusing to overwrite (--force to regenerate from scratch)")
    nets = build()
    add_stackup()
    write_project(nets)
    log("done:", PCB)
