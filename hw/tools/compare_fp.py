"""Compare vendor (SamacSys) KiCad footprints and symbols with ours: pad positions/sizes and pin names. Read-only."""
import re, glob, os, sys
HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def pads_vendor(path):
    t = open(path, encoding="utf8").read(); out = {}
    for m in re.finditer(r'\(pad (\S+) smd (\w+) \(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\) \(size ([-\d.]+) ([-\d.]+)\)', t):
        n, shp, x, y, rot, w, h = m.groups(); w, h = float(w), float(h)
        if rot and abs(float(rot)) % 180 == 90: w, h = h, w
        out[n] = (float(x), float(y), w, h)
    return out
def pads_ours(path):
    t = open(path, encoding="utf8").read(); out = {}
    for m in re.finditer(r'\(pad "([^"]+)" smd \w+\s+\(at ([-\d.]+) ([-\d.]+)\)\s+\(size ([-\d.]+) ([-\d.]+)\)', t):
        n, x, y, w, h = m.groups(); out[n] = (float(x), float(y), float(w), float(h))
    return out
def names_vendor(path):
    t = open(path, encoding="utf8").read(); out = {}
    for m in re.finditer(r'\(pin \w+ line \(at [^)]*\) \(length [\d.]+\)\s*\(name "([^"]*)"[^)]*\)\s*\)?\s*\(number "([^"]+)"', t):
        out[m.group(2)] = m.group(1)
    return out
if __name__ == "__main__":
    pairs = [("BFCN-5750", "BFCN5750.kicad_mod", "MCL_FV1206-4"), ("LFCN-6000", "LFCN6000.kicad_mod", "MCL_FV1206_LFCN"),
             ("HSWA2-63DR", "HSWA263DR.kicad_mod", "MCL_DG983-3_QFN-20-1EP_4x4mm"), ("JSW2-63DR", "JSW263DR.kicad_mod", "MCL_MT1818_QFN-12-1EP_2x2mm"),
             ("PMA3-83LN", "QFN51P300X300X89-13N.kicad_mod", "MCL_DQ1225_QFN-12-1EP_3x3mm")]
    for d, v, o in pairs:
        pv = pads_vendor(glob.glob(f"{HW}/../private/hw/lib/downloads/{d}/*/KiCad/{v}")[0]); po = pads_ours(f"{HW}/lib/radar.pretty/{o}.kicad_mod")
        print(f"=== {d}: vendor {len(pv)} pads, ours {len(po)} pads ({o})")
        for n in sorted(set(pv) | set(po), key=lambda s: (len(s), s)):
            a, b = pv.get(n), po.get(n)
            if a and b:
                dx = max(abs(a[0] - b[0]), abs(a[1] - b[1])); dz = max(abs(a[2] - b[2]), abs(a[3] - b[3]))
                flag = "" if dx < 0.06 and dz < 0.06 else "  <== DIFF"
                print(f"  pad {n:>2}: vendor ({a[0]:+.3f},{a[1]:+.3f}) {a[2]:.2f}x{a[3]:.2f} | ours ({b[0]:+.3f},{b[1]:+.3f}) {b[2]:.2f}x{b[3]:.2f}{flag}")
            else:
                print(f"  pad {n:>2}: only in {'vendor' if a else 'ours'}: {a or b}")
