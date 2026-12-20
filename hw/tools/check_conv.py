#!/usr/bin/env python3 -I
"""Check the schematic conventions of hw/README.md §Conventions that ERC cannot see:
  1. capacitor case from value: <= 470 nF 0402, (470 nF, 3.3 uF] 0603, > 3.3 uF at least 0805 (1206/1210 when the rating is
     significant: >= 25 V and >= 4.7 uF, or >= 35 V);
  2. hierarchical labels: typed (never passive), type consistent with the pins on the net (looking through series R/ferrite), root sheet pin
     type = label type, and on the root sheet every net has exactly one driver (output) or a bidirectional/passive partner: two outputs, or only
     inputs, are flagged (this catches a TX wired to a TX when the two sheets name the same wire from their own side).
Usage: check_conv.py [--fix] [project ...]   (default: all projects). --fix rewrites capacitor footprints to the rule (hw-edit rules: KiCad closed,\ncommitted tree). Exit status 1 when a finding remains."""
import os, re, sys, shutil, subprocess, tempfile
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_gen as g

HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import capcase

def symbols(path):
    tree = g.parse(g.tokenize(open(path, encoding="utf-8").read()))[0]
    for n in tree:
        if isinstance(n, list) and n and n[0] == "symbol":
            props = {p[1]: p[2] for p in n if isinstance(p, list) and p and p[0] == "property"}
            lib = next((p[1] for p in n if isinstance(p, list) and p and p[0] == "lib_id"), "")
            dnp = any(isinstance(p, list) and p[:2] == ["dnp", "yes"] for p in n)
            yield lib, props, dnp

def check_caps(proj):
    out = []
    d = os.path.join(HW, proj)
    for f in sorted(os.listdir(d)):
        if not f.endswith(".kicad_sch"): continue
        for lib, props, dnp in symbols(os.path.join(d, f)):
            if lib != "Device:C": continue            # polarised parts and composite symbols are judged by hand
            ref, val, fp = props.get("Reference", "?"), props.get("Value", ""), props.get("Footprint", "")
            if capcase.parse(val) is None: out.append(f"{proj}/{f} {ref} value {val!r} not parsable"); continue
            v = capcase.violation(val, fp)
            if v and not capcase.exempt(proj, ref, val, fp): out.append(f"{proj}/{f} {ref} {val} is {v}")
    return out

def fix_caps(proj):
    """--fix: rewrite the Footprint property of the offending capacitors in place (text edit, UUIDs untouched). KiCad must be closed."""
    d = os.path.join(HW, proj)
    for f in sorted(os.listdir(d)):
        if not f.endswith(".kicad_sch"): continue
        path = os.path.join(d, f); text = open(path, encoding="utf-8").read(); n = 0
        for lib, props, dnp in symbols(path):
            ref, val, fp = props.get("Reference", "?"), props.get("Value", ""), props.get("Footprint", "")
            if lib != "Device:C" or not capcase.violation(val, fp) or capcase.exempt(proj, ref, val, fp): continue
            new = capcase.default_fp(val)
            text, k = re.subn(r'(\(property "Reference" "%s"(?:(?!\(symbol)[\s\S])*?\(property "Footprint" ")%s"' % (re.escape(ref), re.escape(fp)),
                              lambda m: m.group(1) + new + '"', text, count=1)
            n += k; print(f"fixed {proj}/{f} {ref} {val}: {fp.split(':')[1]} -> {new.split(':')[1]}" if k else f"NOT FIXED {proj}/{f} {ref}")
        if n: open(path, "w", encoding="utf-8").write(text)

OUT_T, IN_T = {"output", "power_out", "open_collector", "open_emitter"}, {"input", "power_in"}

def sheet_labels(path):
    tree = g.parse(g.tokenize(open(path, encoding="utf-8").read()))[0]
    return [(n[1], next(x[1] for x in n if isinstance(x, list) and x[0] == "shape")) for n in tree if isinstance(n, list) and n and n[0] == "hierarchical_label"]

def sheet_nets(proj, sheet):
    """netlist of one sheet on its own (hierarchical labels become plain nets named /LABEL): net -> [(ref, pin function, pin type)]"""
    kicad = __import__("kicad_env").cli()
    with tempfile.TemporaryDirectory() as tmp:
        d = os.path.join(tmp, proj); os.makedirs(d)
        for f in os.listdir(os.path.join(HW, proj)):
            if f.endswith("-table"): shutil.copy(os.path.join(HW, proj, f), d)
        shutil.copy(os.path.join(HW, proj, sheet + ".kicad_sch"), os.path.join(d, "x.kicad_sch"))
        # a Windows kicad-cli.exe called from WSL needs Windows paths
        P = (lambda q: subprocess.check_output(["wslpath", "-w", q], text=True).strip()) if kicad.endswith(".exe") else (lambda q: q)
        subprocess.run([kicad, "sch", "export", "netlist", "--format", "kicadxml", "-o", P(os.path.join(tmp, "x.xml")), P(os.path.join(d, "x.kicad_sch"))], capture_output=True)
        root = ET.parse(os.path.join(tmp, "x.xml")).getroot()
    return {n.get("name"): [(x.get("ref"), x.get("pinfunction") or x.get("pin"), x.get("pintype")) for x in n] for n in root.find("nets")}

def check_labels(proj):
    out, d = [], os.path.join(HW, proj)
    sheets = sorted(f[:-10] for f in os.listdir(d) if f.endswith(".kicad_sch") and f[:-10] != proj)
    shapes = {}
    for sh in sheets:
        labs = sheet_labels(os.path.join(d, sh + ".kicad_sch"))
        if not labs: continue
        shapes[sh] = dict(labs); nets = sheet_nets(proj, sh)
        byref = {}
        for nm, nodes in nets.items():
            for nd in nodes: byref.setdefault(nd[0], []).append(nm)
        for name, shape in labs:
            nodes = list(nets.get("/" + name, []))
            for ref, _, typ in list(nodes):                       # look through one series resistor / ferrite
                if re.match(r"^(R|FB)\d+$", ref):
                    for onm in byref[ref]:                        # not through a pull-up/down: a rail is not a driver
                        if onm != "/" + name and not re.match(r"^/?(\+|GND$)", onm): nodes += [x for x in nets[onm] if x[0] != ref]
            types = {t for _, _, t in nodes}
            if shape == "passive": out.append(f"{proj}/{sh}: label {name} is passive: type it input/output/bidirectional from the sheet's side")
            elif shape == "input" and types & OUT_T: out.append(f"{proj}/{sh}: label {name} is input but the net has a driver {sorted(types & OUT_T)}")
            elif shape == "output" and types and types <= IN_T | {"passive"} and not types & {"bidirectional", "tri_state"} and not types & OUT_T and types & IN_T:
                out.append(f"{proj}/{sh}: label {name} is output but the net only has input pins")
    # root sheet
    root = g.parse(g.tokenize(open(os.path.join(d, proj + ".kicad_sch"), encoding="utf-8").read()))[0]
    par, lab, pins = {}, [], []
    def find(a):
        par.setdefault(a, a)
        while par[a] != a: par[a] = par[par[a]]; a = par[a]
        return a
    def xy(n): return tuple(round(float(v), 2) for v in next(x for x in n if isinstance(x, list) and x[0] == "at")[1:3])
    for n in root:
        if not (isinstance(n, list) and n): continue
        if n[0] == "wire":
            pts = [tuple(round(float(v), 2) for v in x[1:3]) for x in next(y for y in n if isinstance(y, list) and y[0] == "pts") if isinstance(x, list)]
            find(pts[0]); [par.__setitem__(find(q), find(pts[0])) for q in pts[1:]]
        elif n[0] == "label": lab.append((n[1], xy(n)))
        elif n[0] == "sheet":
            props = {x[1]: x[2] for x in n if isinstance(x, list) and x[0] == "property"}
            for x in n:
                if isinstance(x, list) and x[0] == "pin": pins.append((props["Sheetname"], props["Sheetfile"][:-10], x[1], x[2], xy(x)))
    for nm, at in lab: par[find(at)] = find(at)
    groups = {}
    for sn, sf, pn, pt, at in pins:
        if "{" in pn: continue                                  # group buses: members are mixed
        if shapes.get(sf, {}).get(pn, pt) != pt: out.append(f"{proj}: root pin {sn}.{pn} is {pt}, the label in {sf} is {shapes[sf][pn]}")
        groups.setdefault(find(at), []).append((sn, pn, pt))
    names = {}
    for nm, at in lab: names.setdefault(nm, set()).add(find(at))
    merged = {}                                                 # labels of the same name join their wire groups
    for nm, roots in names.items():
        r0 = sorted(roots)[0]
        for r in roots: merged.setdefault(r0, set()).add(r)
    for r0, rs in merged.items():
        members = [m for r in rs for m in groups.get(r, [])]
        outs = [m for m in members if m[2] == "output"]
        label = next((nm for nm, roots in names.items() if r0 in roots), "?")
        desc = ", ".join(f"{a}.{b}:{c}" for a, b, c in members)
        if len(outs) > 1: out.append(f"{proj}: root net {label} has {len(outs)} drivers: {desc}")
        elif members and not outs and not any(m[2] in ("bidirectional", "passive") for m in members): out.append(f"{proj}: root net {label} has no driver: {desc}")
    return out

def main():
    args = [a for a in sys.argv[1:] if a != "--fix"]
    projs = args or ["radar_carrier", "radar_lo", "radar_rf"]
    if "--fix" in sys.argv:
        for p in projs: fix_caps(p)
    bad = [x for p in projs for x in check_caps(p)] + [x for p in projs if p == "radar_carrier" for x in check_labels(p)]
    print("\n".join(bad) if bad else "capacitor cases and hierarchical labels OK")
    sys.exit(1 if bad else 0)

if __name__ == "__main__": main()
