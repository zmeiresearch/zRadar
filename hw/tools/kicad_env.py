"""Locate the KiCad install for the generators and checks: KICAD_SHARE / KICAD_CLI override, else macOS, WSL (Windows KiCad 10) or Linux.
Shell use: `python3 -I kicad_env.py cli` / `share` prints the path."""
import os, sys

_SHARE = ["/Applications/KiCad/KiCad.app/Contents/SharedSupport", "/mnt/c/Program Files/KiCad/10.0/share/kicad",
          "/usr/share/kicad", "/usr/local/share/kicad"]
_CLI = ["/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli", "/mnt/c/Program Files/KiCad/10.0/bin/kicad-cli.exe",
        "/usr/bin/kicad-cli", "/usr/local/bin/kicad-cli"]

def _find(env, cands, probe):
    v = os.environ.get(env)
    if v: return v
    for c in cands:
        if os.path.exists(os.path.join(c, probe) if probe else c): return c
    raise SystemExit(f"KiCad not found: set {env} (tried {', '.join(cands)})")

_PY = ["/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3",
       "/usr/bin/python3"]

def python(): return _find("KICAD_PYTHON", _PY, "")   # a Python that can `import pcbnew` (macOS: KiCad's own; Linux: the system one)

def share(): return _find("KICAD_SHARE", _SHARE, "footprints")
def cli(): return _find("KICAD_CLI", _CLI, "")

if __name__ == "__main__":
    print({"share": share, "cli": cli, "python": python}[sys.argv[1]]())
