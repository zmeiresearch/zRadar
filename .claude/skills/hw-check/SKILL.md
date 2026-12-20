---
name: hw-check
description: Run the KiCad ERC/netlist/PDF export and the project consistency checks for the radar hardware and summarise the result against the expected baseline. Use after any change to the schematics, libraries or generators.
---

Run from the repository root (check that KiCad is not mid-edit with `python3 -I hw/tools/kicad_open.py`; lock files may be stale, read-only checks are still fine).

1. `sh hw/tools/check.sh` (about a minute; use a long timeout or run it in the background).
2. `python3 -I hw/tools/erc_summary.py`: prints errors per project and every non-label violation; exit 1 means an error count differs from the baseline in `erc_summary.py` (mezzanines 2 each, carrier 0).
3. `python3 -I hw/tools/check_conv.py` (capacitor cases, label types and root-net drivers; any finding is real, fix with the rule in `hw/README.md`), `python3 hw/tools/check_rmi.py` (RMI connector nets vs `MEZZ_INTERFACE.md`) and `python3 hw/tools/check_lib.py` (symbol pins vs footprint pads).
4. Report: counts, any unexpected error with its sheet/part, and whether it is new compared with the last commit. Do not silence an error by retyping pins unless the stock symbol is wrong (e.g. open-drain PG marked as output) and say so.

When a netlist question comes up, read `hw/_out/<project>/<project>.xml` instead of guessing.
