---
name: hw-regen
description: Safely regenerate the KiCad libraries and generated schematic sheets (gen_lib.py, gen_projects.py and friends). Use when a generator or library definition changed; refuses unsafe cases (KiCad open, hand-edited sheets).
---

Regeneration overwrites `.kicad_sch` files and `hw/lib/radar.*`; anything edited in KiCad by hand is lost, and counter-based references shift if parts move, which orphans PCB footprints.

Before running:
1. `python3 -I hw/tools/kicad_open.py`. If a lock file exists, ask the user whether KiCad is closed (stale locks happen); never proceed on a guess.
2. `git status --short hw` must be clean or contain only the intended generator changes. Ask the user to commit or confirm if a `.kicad_sch` shows as modified that the generator did not touch (hand edits).
3. If a PCB exists for the project (`hw/<project>/*.kicad_pcb`), do not regenerate its schematic sheets: use `hw-edit` instead.

Run in this order: `python3 -I hw/tools/gen_sodimm_assign.py` (only if the pin assignment changed), `python3 hw/tools/gen_lib.py`, `python3 hw/tools/gen_projects.py`.

After: run the `hw-check` skill, `git diff --stat`, and tell the user which sheets changed. Do not commit unless asked.
