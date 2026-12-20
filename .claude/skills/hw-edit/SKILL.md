---
name: hw-edit
description: Make a small edit to a hand-owned KiCad schematic or project file (after the hand-off of a board to the user) without clobbering the user's work. Use whenever a change must touch a .kicad_sch/.kicad_pro/.kicad_dru that the user also edits in KiCad.
---

KiCad keeps the sheet in memory: an edit made while it is open is lost on the next save or never seen. So:

1. `python3 -I hw/tools/kicad_open.py` and ask the user to confirm KiCad is closed on that project (lock files may be stale; ask, do not assume). Alternatively work on a git branch/worktree and hand the user a commit to merge.
2. `git status` first; if the user has uncommitted changes in the file, ask them to commit before editing so nothing is lost.
3. Make the smallest possible text edit (S-expression): keep existing UUIDs and references, never renumber, add parts with new unique UUIDs (`kicad_gen.uid`) and unused references; keep `(uuid ...)` of existing items untouched. Prefer net-name changes in `.kicad_pro`/`.kicad_dru` over moving symbols.
4. Run `hw-check`; compare the netlist with the previous one to prove only the intended nets changed.
5. Commit (message says what changed and that the PCB needs Update from Schematic, F8) and tell the user to reopen the project and press F8. Never touch `.kicad_pcb` placement.
Library changes (`hw/lib/radar.*`) are still generated: use `add-vendor-part`/`hw-regen`, not hand edits.
