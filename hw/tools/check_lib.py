"""Cross-check: every symbol pin number must exist as a pad in the assigned footprint and vice versa."""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import kicad_env
from gen_lib import PARTS, HW
STOCK = kicad_env.share() + "/footprints"
bad = 0
for p in PARTS:
    fp = p["fp"]
    if not fp: print(f"{p['name']:14s} no footprint assigned"); continue
    lib, name = fp.split(":")
    path = f"{HW}/lib/radar.pretty/{name}.kicad_mod" if lib == "radar" else f"{STOCK}/{lib}.pretty/{name}.kicad_mod"
    pads = set(re.findall(r'\(pad "([^"]+)"', open(path, encoding="utf8").read()))
    pads.discard("")
    pads -= set(re.findall(r'\(pad "([^"]+)" np_thru_hole', open(path, encoding='utf8').read()))
    pins = {str(x[0]) for x in p["pins"] if x[0] is not None}
    miss_in_fp, miss_in_sym = sorted(pins - pads, key=lambda v: (len(v), v)), sorted(pads - pins, key=lambda v: (len(v), v))
    ok = not miss_in_fp and not miss_in_sym
    bad += not ok
    print(f"{p['name']:14s} {fp:70s} {'OK' if ok else 'MISMATCH sym-only=%s fp-only=%s' % (miss_in_fp, miss_in_sym)}")
print("library check:", "OK" if not bad else f"{bad} mismatches")
