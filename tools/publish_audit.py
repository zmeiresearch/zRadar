#!/usr/bin/env python3
"""Classify every tracked file for the public release: PUBLIC, PRIVATE (never published), REWORK (must change before it
can be published) or REVIEW (owner reads and decides). Path rules + content scans; the rules are meant to become the
allow/deny list of the publishing step. Writes PUBLISH_INVENTORY.md. Run: python3 -I tools/publish_audit.py [--list CLASS | --check [--staged]]
--check (public repo: pre-commit hook and CI) exits 1 if any file that would be committed is not PUBLIC; --staged checks the
index instead of the working tree. Extra literal deny strings (private machine names and the like, which must not appear
in this public file) are read from private/publish_deny.txt when that file exists, one per line."""
import os, re, subprocess, collections, fnmatch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Footprints in hw/lib/radar.pretty that are verbatim copies of vendor files: none since 2026-12-18 (four redrawn from the manufacturers'
# drawings, two unused ones deleted). Keep the list as a guard: a name added here is kept out of the public tree and flagged in any board.
VENDOR_FP = []

# (glob, class, reason): first match wins
PATH_RULES = [
    ("datasheets/INDEX.md", "PUBLIC", "official vendor links, no vendor content"),
    ("datasheets/ecp5/colorlight/*.md", "PUBLIC", "Apache-2.0 (wuxx/Colorlight-FPGA-Projects): keep with attribution + licence note"),
    ("hw/lib/downloads/trellis/*", "PUBLIC", "Project Trellis database, CC0-1.0 (YosysHQ/prjtrellis-db): add attribution"),
    ("datasheets/ComponentLibs/*", "PRIVATE", "vendor CAD library zips (SamacSys / Ultra Librarian): no redistribution"),
    ("datasheets/*", "PRIVATE", "vendor datasheet / drawing (copyright): replace with a link index"),
    ("hw/lib/downloads/*", "PRIVATE", "extracted vendor CAD libraries: no redistribution"),
    ("hw/lib/3d/*", "PRIVATE", "vendor STEP models: no redistribution (PCBs keep the path; the 3D view shows a gap)"),
    *[(f"hw/lib/radar.pretty/{n}.kicad_mod", "PRIVATE", "verbatim vendor footprint copy (unused): delete at the next gen_lib.py run") for n in VENDOR_FP],
    ("blog/*", "PRIVATE", "blog posts are published only in the separate zmeiresearch.com repo (owner, 2026-12-19)"),
    ("hw/A-smp_owner_parts.csv", "PRIVATE", "owner's purchases: order dates, amounts, sources"),
    ("publish_deny.txt", "PRIVATE", "deny list of private names for --check (lives only in zRadar-private)"),
]

# Content scans on text files: (class, reason, regex)
VFP = "|".join(re.escape(n) for n in VENDOR_FP) or "(?!)"
CONTENT_RULES = [
    ("REWORK", "embeds a vendor footprint copy", re.compile(rf'\(footprint "radar:({VFP})"')),
    ("REWORK", "e-mail address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]*[a-z]{2,}")),
    ("REWORK", "local user path", re.compile(r"/Users/\w|/home/\w|C:[\\/]+Users", re.I)),
    # Purchase records: private by default, published case by case with the owner's OK (CLAUDE.md, owner 2026-12-26); addresses never.
    ("REWORK", "phone number or postal address", re.compile(r"\+\d{2,3}[ -]?\d{2,4}[ -]?\d{3,}|ship(ping)? to:|bill to:", re.I)),
]
_deny = os.path.join(ROOT, "private", "publish_deny.txt")
if os.path.exists(_deny):
    words = [w.strip() for w in open(_deny, encoding="utf8") if w.strip() and not w.startswith("#")]
    if words:
        CONTENT_RULES.append(("REWORK", "private name (private/publish_deny.txt)", re.compile("|".join(map(re.escape, words)), re.I)))
RANK = {"PUBLIC": 0, "REVIEW": 1, "REWORK": 2, "PRIVATE": 3}
BINARY = re.compile(r"\.(pdf|zip|stp|step|png|jpg|jpeg|gif|wrl|xlsx|docx)$", re.I)


def classify(path, text=None):
    cls, reasons = "PUBLIC", []
    for g, c, why in PATH_RULES:
        if fnmatch.fnmatch(path, g):
            cls, reasons = c, [why]
            break
    if cls == "PRIVATE" or BINARY.search(path) or path in ("tools/publish_audit.py", "PUBLISH_INVENTORY.md"):   # the patterns and the hits they produce
        return cls, reasons, {}
    if text is None:
        try:
            text = open(os.path.join(ROOT, path), encoding="utf8", errors="replace").read()
        except OSError:
            return cls, reasons, {}
    hits = {}
    for c, why, rx in CONTENT_RULES:
        found = sorted(set(m.group(0) for m in rx.finditer(text)))
        if c == "REWORK" and why == "e-mail address":
            found = [f for f in found if not re.search(r"noreply@anthropic\.com|^git@github\.com$|@[\d.]+$", f)]
        if found:
            hits[why] = found
            reasons.append(why)
            if RANK[c] > RANK[cls]:
                cls = c
    return cls, reasons, hits


def main():
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "--list":   # print the paths of one class (e.g. PUBLIC for the copy step), write nothing
        files = [f for f in subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, text=True, check=True).stdout.split("\0") if f]
        print("\n".join(f for f in files if classify(f)[0] == sys.argv[2]))
        return
    if sys.argv[1:2] == ["--check"]:
        git = lambda *a: subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True, check=True).stdout
        if "--staged" in sys.argv:
            files = [f for f in git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split("\0") if f]
            read = lambda f: subprocess.run(["git", "-C", ROOT, "show", f":{f}"], capture_output=True).stdout.decode("utf8", "replace")
        else:
            files = [f for f in git("ls-files", "-co", "--exclude-standard", "-z").split("\0") if f and os.path.isfile(os.path.join(ROOT, f))]
            read = lambda f: None
        bad = []
        for f in files:
            if f.startswith("private/"):
                bad.append((f, "PRIVATE", ["file from the private checkout"], {}))
                continue
            c, reasons, hits = classify(f, None if BINARY.search(f) else read(f))
            if c != "PUBLIC":
                bad.append((f, c, reasons, hits))
        for f, c, reasons, hits in bad:
            print(f"{c}: {f}: " + ("; ".join(f"{k}: {', '.join(v[:3])}" for k, v in hits.items()) or "; ".join(reasons)))
        print(f"publish check: {len(files)} files, {len(bad)} not publishable")
        sys.exit(1 if bad else 0)
    files = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, text=True, check=True).stdout.split("\0")
    files = [f for f in files if f]
    rows = [(f, *classify(f)) for f in files]
    size = lambda f: os.path.getsize(os.path.join(ROOT, f)) if os.path.exists(os.path.join(ROOT, f)) else 0
    by = collections.defaultdict(list)
    for r in rows:
        by[r[1]].append(r)

    out = ["# Public release: file inventory", "",
           "Generated by `tools/publish_audit.py` (do not edit by hand; change the rules in the script and rerun). "
           "Classes: **PUBLIC** publish as is; **PRIVATE** never published; **REWORK** must change first; **REVIEW** owner decides.", "",
           "| Class | Files | Size |", "|---|---:|---:|"]
    for c in ("PUBLIC", "REVIEW", "REWORK", "PRIVATE"):
        out.append(f"| {c} | {len(by[c])} | {sum(size(r[0]) for r in by[c]) / 1e6:.1f} MB |")
    out.append("")

    for c in ("REWORK", "REVIEW"):
        out += [f"## {c}", ""]
        for f, _, reasons, hits in sorted(by[c]):
            detail = "; ".join(f"{k}: {', '.join(v[:6])}{' ...' if len(v) > 6 else ''}" for k, v in hits.items()) or "; ".join(reasons)
            out.append(f"- `{f}`: {detail}")
        out.append("")

    out += ["## PRIVATE (grouped by reason)", ""]
    groups = collections.defaultdict(list)
    for f, _, reasons, _ in by["PRIVATE"]:
        groups[reasons[0]].append(f)
    for why, fs in groups.items():
        top = collections.Counter("/".join(os.path.dirname(f).split("/")[:3]) + "/" for f in fs)
        out.append(f"- {why} ({len(fs)} files, {sum(map(size, fs)) / 1e6:.1f} MB): " + ", ".join(f"`{d}` ({n})" for d, n in sorted(top.items())))
    out.append("")

    out += ["## PUBLIC (by top-level directory)", ""]
    top = collections.Counter(f.split("/")[0] if "/" in f else "(root)" for f, *_ in by["PUBLIC"])
    out.append(", ".join(f"`{d}` {n}" for d, n in sorted(top.items())))
    out.append("")
    open(os.path.join(ROOT, "PUBLISH_INVENTORY.md"), "w", encoding="utf8").write("\n".join(out))
    for c in ("PUBLIC", "REVIEW", "REWORK", "PRIVATE"):
        print(f"{c:8} {len(by[c]):5}")


if __name__ == "__main__":
    main()
