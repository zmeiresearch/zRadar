#!/usr/bin/env python3
"""Report which KiCad projects look open (lock files). Lock files can be stale: when one exists, ask the user.
Exit status 1 when a lock file exists, so `kicad_open.py && gen_projects.py` stops (2026-11-05: a chained
regeneration ran while the LO project was open in KiCad, because this script used to exit 0).
Run: python3 -I hw/tools/kicad_open.py"""
import glob, os, sys
HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
found = sorted(set(glob.glob(f"{HW}/*/~*.lck") + glob.glob(f"{HW}/*/*.lck")))
if not found:
    print("no KiCad lock files: projects appear closed")
else:
    for f in found: print("lock file:", os.path.relpath(f, HW))
    print("-> a project may be open (or the lock is stale): ask the user before editing its files")
    sys.exit(1)
