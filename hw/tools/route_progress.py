#!/usr/bin/env python3
"""Routing completion of a KiCad board: connections still to route (ratsnest) against all required ones.
Usage: route_progress.py [board.kicad_pcb]   (run with KiCad's Python: $(python3 -I hw/tools/kicad_env.py python))
Total = per net, (pads + via/track islands joined so far) is not needed: a net with n pads needs n-1 connections, so
total = sum(n_pads - 1) over nets with 2+ pads; unrouted = what KiCad's connectivity engine still lists as unconnected."""
import sys, collections, pcbnew
b = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else "hw/radar_carrier/radar_carrier.kicad_pcb")
pads = collections.Counter(p.GetNetname() for p in b.GetPads() if p.GetNetname())
total = sum(n - 1 for n in pads.values() if n > 1)
conn = b.GetConnectivity(); conn.RecalculateRatsnest()
open_ = conn.GetUnconnectedCount(True)
print(f"connections {total}, unrouted {open_}, routed {total - open_} = {100 * (total - open_) / total:.1f} %")
