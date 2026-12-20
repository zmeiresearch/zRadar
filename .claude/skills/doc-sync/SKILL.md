---
name: doc-sync
description: Keep the design documents, hw README, shopping lists and memory consistent after a design decision or datasheet finding. Use after the user confirms a decision or a datasheet check changes a value.
---

For each decision or finding:
1. Edit the owning document: board design input (`design/CARRIER_/LO_/RF_DESIGN_INPUT.md`, with a short rev entry that gives the reason), `MEZZ_INTERFACE.md` for RMI changes, `BOARDS.md`/`TESTBENCH.md`/`PROCESSING.md` for architecture and test statements, `design/SHIELD_CANS.md` for cans. Search for other mentions with `grep -rn` and fix them (docs repeat numbers).
2. If a part or quantity changed, edit `shopping.py` and regenerate: `python3 shopping.py` (writes `SHOPPING_EU.md`, `SHOPPING_MC.md`); report the new totals.
3. If the schematic/library changed: update `hw/README.md` (generated sheets, expected ERC, library status) and run `hw-check`.
4. Update the auto-memory `radar-project-status.md` (one dense paragraph of status; move resolved items out of "open") and `MEMORY.md` only if a new file was added.
5. Show the user a short list of what changed. Keep prose concise; mark unverified facts.
