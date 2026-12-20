#!/usr/bin/env python3
"""Start the RF card PCB from the finished LO card board (owner's choice, 2026-11-18): same outline, stack-up,
board setup, M3 holes, RMI header J1, GND pours, edge cut-back rule areas and the logo / QR code; all other
footprints, tracks, vias, LO-only zones and LO silkscreen removed. The kept footprints are relinked to the RF
schematic symbols (UUID paths), so Update PCB from Schematic (F8) pulls in the remaining RF parts.
Rules: the LO card's board settings and netclass definitions (owner-tuned) with netclass patterns classified from
the RF netlist (gen_pcb_mezz.classify), and the LO .kicad_dru with the RF via-in-pad exemptions and edge launches.

Run once, KiCad closed, with KiCad's Python:
    "$(python3 -I hw/tools/kicad_env.py python)" hw/tools/pcb_from_lo.py          # refuses to overwrite an existing board
    "$(python3 -I hw/tools/kicad_env.py python)" hw/tools/pcb_from_lo.py --rules  # rules only, after schematic changes
(Not gen_pcb_mezz.py --rules on radar_rf: that resets the rules to the carrier defaults instead of the LO-tuned ones.)
"""
import os, re, sys, json
sys.argv = [sys.argv[0], "radar_rf"] + sys.argv[1:]
import pcbnew
import gen_pcb_mezz as gm

HW = gm.HW
LO = os.path.join(HW, "radar_lo")
LO_ONLY_ZONES = {"TOP_6V5_U19", "In2_3V3_PLL", "In2_5V0_PLL"}     # VCO LDO and PLL islands: no RF counterpart
KEEP = {"H1", "H2", "H3", "H4", "J1", "LOGO1", "QR1"}
BOARD_ID = "RADAR_RF rev 0.3.5 20261118_01"

def main():
    if os.path.exists(gm.PCB) and "--force" not in sys.argv:
        raise SystemExit(f"{gm.PCB} exists: the board is hand-owned, refusing to overwrite")
    comps, nets = gm.read_netlist()
    by_ref = {c["ref"]: c for c in comps}
    rf_nets = {n for n, _ in nets}
    b = pcbnew.LoadBoard(os.path.join(LO, "radar_lo.kicad_pcb"))
    gone = list(b.GetTracks())                         # removed items stay referenced until the save: freeing their SWIG wrappers corrupts the board
    for t in gone: b.Remove(t)
    for ref in [f.GetReference() for f in b.GetFootprints()]:     # by reference: SWIG wrappers of a list go stale after a Remove
        fp = b.FindFootprintByReference(ref)
        if ref not in KEEP: gone.append(fp); b.Remove(fp); continue
        if ref in by_ref:                                    # relink to the RF symbol
            c = by_ref[ref]
            fp.SetPath(pcbnew.KIID_PATH(c["path"]))
            fp.SetSheetname(c["sheet"]); fp.SetSheetfile(c["sheet"] + ".kicad_sch")
    for z in list(b.Zones()):
        if not z.GetIsRuleArea() and (z.GetNetname() not in rf_nets or z.GetZoneName() in LO_ONLY_ZONES): gone.append(z); b.Remove(z)
    for z in b.Zones(): z.UnFill()                     # the LO fills follow the LO tracks: refill after F8 and placement
    for d in list(b.GetDrawings()):
        if d.GetLayerName() == "Edge.Cuts": continue
        if isinstance(d, pcbnew.PCB_TEXT) and d.GetText().startswith("RADAR_LO rev"): d.SetText(BOARD_ID); continue
        gone.append(d); b.Remove(d)
    tb = b.GetTitleBlock(); tb.SetTitle("radar_rf (from the LO board)"); tb.SetRevision("0.1"); b.SetTitleBlock(tb)
    b.Save(gm.PCB)
    gm.log("board:", gm.PCB, "kept", sorted(fp.GetReference() for fp in b.GetFootprints()), "zones", len(list(b.Zones())))
    write_rules(comps, nets)

def via_exempt(comps, nets):
    """as gen_pcb_mezz.via_exempt, but from the library footprints (the new board has no RF parts yet)"""
    gnd = {(r, p) for n, nodes in nets if n == "GND" for r, p, _ in nodes}
    out = set()
    for c in comps:
        ref = c["ref"]
        if not (ref.startswith(("U", "FL")) or ref in gm.EDGE_REFS["radar_rf"]) or ":" not in c["fp"]: continue
        fp = gm.load_fp(*c["fp"].split(":", 1))
        for p in fp.Pads():
            if p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD or (ref, p.GetNumber()) not in gnd: continue
            s = p.GetSize(pcbnew.F_Cu)
            if pcbnew.ToMM(s.x) * pcbnew.ToMM(s.y) >= 2.0 or "MCL_FV1206" in c["fp"]: out.add((ref, p.GetNumber()))
    return sorted(out)

def write_rules(comps, nets):
    lo = json.load(open(os.path.join(LO, "radar_lo.kicad_pro")))
    p = json.load(open(gm.PRO))
    p.setdefault("board", {})["design_settings"] = lo["board"]["design_settings"]
    ns = p.setdefault("net_settings", {})
    ns["classes"] = lo["net_settings"]["classes"]
    cls = gm.classify(comps, nets)
    ns["netclass_patterns"] = [{"netclass": c, "pattern": n} for n, c in sorted(cls.items(), key=lambda kv: (kv[1], kv[0]))]
    ns["netclass_assignments"] = None
    with open(gm.PRO, "w") as f: json.dump(p, f, indent=2, ensure_ascii=False); f.write("\n")
    dru = open(os.path.join(LO, "radar_lo.kicad_dru")).read()
    ex = " || ".join(f"(B.memberOfFootprint('{r}') && B.Pad_Number == '{n}')" for r, n in via_exempt(comps, nets))
    dru, n1 = re.subn(r"""(B\.existsOnLayer\('B\.Cu'\)\) && !\().*?(\)"\)\))""", lambda m: m.group(1) + ex + m.group(2), dru, flags=re.S)
    edge = " || ".join(f"A.Reference == '{r}'" for r in gm.EDGE_REFS["radar_rf"])
    dru, n2 = re.subn(r'(\(rule "Edge launch at the board edge"\n  \(constraint edge_clearance \(min 0mm\)\)\n  \(condition ")[^"]*(")', lambda m: m.group(1) + edge + m.group(2), dru)
    assert n1 == 1 and n2 == 1, (n1, n2)
    open(gm.DRU, "w").write(dru)
    for c in sorted(set(cls.values())): gm.log(f"{c}: {sorted(n for n, v in cls.items() if v == c)}")

if __name__ == "__main__":
    if "--rules" in sys.argv: write_rules(*gm.read_netlist())        # after schematic changes: netclass patterns and DRU only, board untouched
    else: main()
