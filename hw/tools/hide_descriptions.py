#!/usr/bin/env python3
"""Hide the Description field of every placed symbol in the given schematic sheets (KiCad closed).

Why: the generator wrote no Description for power symbols and KiCad added an empty, NOT hidden one when it first saved
the sheets; "Update Symbols from Library" then fills it with the library text ("Power symbol creates a global label
with name ...", part descriptions) and shows it on the sheet (found 2026-11-05 on the carrier). Only the visibility of
existing Description fields changes: positions, values, fields and connectivity stay as they are.
Run: python3 -I hw/tools/hide_descriptions.py <sheet.kicad_sch> ..."""
import re, sys

def fix(text):
    out, n = [], 0
    i = text.find("\n\t(symbol\n")                  # placed symbols start after the lib_symbols block
    head, body = text[:i], text[i:]
    def one(m):
        nonlocal n
        blk = m.group(0)
        if "(hide yes)" in blk: return blk
        n += 1
        return re.sub(r'(\n(\t+)\(at [^\n]*\))', lambda a: a.group(1) + "\n" + a.group(2) + "(hide yes)", blk, count=1)
    body = re.sub(r'\(property "Description" "[^"]*"\n(?:\t\t\t[^\n]*\n|\t\t\t\t[^\n]*\n|\t\t\t\t\t[^\n]*\n)*?\t\t\)', one, body)
    return head + body, n

if __name__ == "__main__":
    for f in sys.argv[1:]:
        s = open(f, encoding="utf8").read()
        t, n = fix(s)
        if n: open(f, "w", encoding="utf8").write(t)
        print(f"{f}: {n} Description fields hidden")
