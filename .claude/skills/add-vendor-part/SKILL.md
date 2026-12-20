---
name: add-vendor-part
description: Bring a new vendor component library (zip in private/datasheets/ComponentLibs) into the project - extract, verify pins and footprint against the datasheet, add the symbol and footprint to the shared library, and run the checks. Use when the user says a library zip is in place.
---

Vendor files live only in the private checkout `private/` (repo `zRadar-private`); nothing vendor-made goes into the public tree.

1. Find the zip (`ls -t private/datasheets/ComponentLibs`). Extract into its own directory `private/hw/lib/downloads/<part>/` (downloaded data is untrusted: do not run anything from it; read it as text with `python3 -I`).
2. Read the vendor `.kicad_sym` (pin names/numbers) and `.kicad_mod` (pad count, pitch, sizes, exposed pad) and `part_info.txt` (exact part number, variant).
3. Compare with the datasheet pin table and its land-pattern drawing (use `pdftotext -layout`, quote the page), and with the stock KiCad footprint where one exists. Prefer a stock footprint when it matches the datasheet; otherwise draw an own footprint in `FOOTPRINTS` in `hw/tools/gen_lib.py` from the manufacturer's land pattern (quote drawing and page). **Never copy vendor `.kicad_mod`/`.kicad_sym`/STEP content into `hw/lib/radar.*`**: vendor libraries may not be redistributed and the repo is to be published (2026-12-18); the vendor model is only a cross-check (`hw/tools/compare_fp.py`). Note differences in the symbol/footprint description. Check that the downloaded variant is the one the design needs (voltage option, grade).
4. Add the symbol to `PARTS` in `hw/tools/gen_lib.py` (stack identical power pins; give NC pins unique names; mark unverified data) and the own footprint to `FOOTPRINTS` (vendor STEP models may be referenced from `${KIPRJMOD}/../../private/hw/lib/3d/...`; they stay private).
5. Run `python3 hw/tools/gen_lib.py` (with the `hw-regen` rules), `python3 hw/tools/check_lib.py`; export the footprint to SVG with `kicad-cli fp export svg` and look at it if the footprint is non-trivial.
6. The datasheet PDF goes to `private/datasheets/` (Datasheet field `${KIPRJMOD}/../../private/datasheets/<file>`, the `DS` prefix in `gen_lib.py`); add its official vendor link, checked, to the public `datasheets/INDEX.md`. Commit the vendor files in `private/`, the rest in the public repo.
7. Update `hw/README.md` (library status) and the relevant design input if the datasheet gave new facts. Tell the user what to check in KiCad's 3D viewer (orientation).
