#!/usr/bin/env python3
"""Summarise hw/_out/<project>/erc.json (run tools/check.sh first). Prints counts per project and every error or
non-label violation; exit status 1 if an error count differs from the baseline below (update it deliberately).
Run: python3 -I hw/tools/erc_summary.py"""
import json, collections, os, sys
HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# expected ERC errors (generated scaffold): RF card power pins wait for its power sheet (LO power sheet generated 2026-11-05)
BASELINE = {"radar_lo": 0, "radar_rf": 0, "radar_carrier": 0, "radar_minicarrier": 0}   # carrier: 6 lib_symbol_mismatch warnings after the unstacking (2026-11-05) until the owner updates the symbols
bad = 0
for p, exp in BASELINE.items():
    f = f"{HW}/_out/{p}/erc.json"
    if not os.path.exists(f):
        print(f"{p}: no erc.json (run hw/tools/check.sh)"); bad += 1; continue
    d = json.load(open(f))
    cnt = collections.Counter((v["severity"], v["type"]) for s in d["sheets"] for v in s["violations"])
    errs = sum(n for (sev, _), n in cnt.items() if sev == "error")
    flag = "" if errs == exp else f"   <-- expected {exp} errors"
    bad += errs != exp
    print(f"{p}: {errs} errors, {sum(n for (sev, _), n in cnt.items() if sev == 'warning')} warnings {dict(cnt)}{flag}")
    for s in d["sheets"]:
        for v in s["violations"]:
            if v["severity"] == "error" or v["type"] != "isolated_pin_label":
                print("   ", s["path"], v["severity"], v["type"], "|", "; ".join(i["description"] for i in v["items"])[:160])
sys.exit(1 if bad else 0)
