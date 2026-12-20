"""Minimal KiCad 10 schematic writer used to scaffold the radar projects.

Places stock-library symbols (embedded from the KiCad install), puts a global label on every pin end that needs a
net (a label anchored on a pin end connects it, so no wires are needed), adds notes and hierarchical sheet symbols.
Rotations 0 and 90 only. Output is deterministic (uuid5) so regenerated files diff cleanly.
"""
import re, uuid, os, math
from collections import defaultdict
import busdefs

import kicad_env
KICAD_SHARE = kicad_env.share()          # KICAD_SHARE overrides; auto-detects macOS / WSL / Linux
NS = uuid.UUID("6f5e1d0c-0c52-4c7e-9d3a-2f4c1b7a9e10")
def uid(*parts): return str(uuid.uuid5(NS, "/".join(map(str, parts))))

# ---- net classification (see finalize_project): global = power rails / global clocks shared by several sheets,
# hierarchical = every other cross-sheet connection, local = everything inside one sheet
POWER_RE = re.compile(r"^\+\d+V\d*(_[A-Z]+)?$")        # +6V5, +12V, +3V3_D, +1V8_A ...
GLOBAL_EXTRA = set()                                        # add global clock net names here if ever needed
OUT_TYPES = {"output", "power_out", "open_collector", "open_emitter"}
IN_TYPES = {"input", "power_in"}
STUB = 5.08
DEBUG_BUS = bool(os.environ.get("BUS_DEBUG"))
NET_RENAME = {}                  # legacy net name -> bus member name (set by gen_projects from busdefs.RENAME)
PAPERS = [("A3", (420, 297)), ("A2", (594, 420)), ("A1", (841, 594)), ("A0", (1189, 841))]
def hier_shape(types):
    t = set(types)
    if t & {"bidirectional", "tri_state"}: return "bidirectional"
    if t & OUT_TYPES: return "output"
    if t & IN_TYPES: return "input"
    return "passive"


class Str(str): pass

def tokenize(t):
    i, n, out = 0, len(t), []
    while i < n:
        c = t[i]
        if c in " \t\r\n": i += 1
        elif c in "()": out.append(c); i += 1
        elif c == '"':
            j = i + 1; buf = []
            while t[j] != '"':
                if t[j] == "\\": buf.append(t[j:j + 2]); j += 2
                else: buf.append(t[j]); j += 1
            out.append(Str("".join(buf))); i = j + 1
        else:
            j = i
            while j < n and t[j] not in " \t\r\n()": j += 1
            out.append(t[i:j]); i = j
    return out

def parse(tokens):
    stack, cur = [], []
    for tk in tokens:
        if tk == "(" and not isinstance(tk, Str): stack.append(cur); cur = []
        elif tk == ")" and not isinstance(tk, Str):
            done = cur; cur = stack.pop(); cur.append(done)
        else: cur.append(tk)
    return cur

def dump(node, depth=0):
    if isinstance(node, Str): return '"%s"' % node
    if isinstance(node, str): return node
    inner = [dump(x, depth + 1) for x in node]
    if all(not isinstance(x, list) for x in node):
        return "(" + " ".join(inner) + ")"
    head = [inner[0]] if not isinstance(node[0], list) else []
    pad = "\t" * (depth + 1)
    body = [x for x in (inner[1:] if head else inner)]
    return "(" + (head[0] if head else "") + "".join("\n" + pad + b for b in body) + "\n" + "\t" * depth + ")"

_libcache = {}
def lib_tree(lib):
    if lib not in _libcache:
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "radar.kicad_sym") if lib == "radar" else f"{KICAD_SHARE}/symbols/{lib}.kicad_sym"
        _libcache[lib] = parse(tokenize(open(p, encoding="utf8").read()))[0]
    return _libcache[lib]

def find_symbol(lib, name):
    for n in lib_tree(lib):
        if isinstance(n, list) and n and n[0] == "symbol" and n[1] == name: return n
    raise KeyError(f"{lib}:{name}")

def symbol_pins(sym):
    pins = {}
    def walk(n):
        if isinstance(n, list):
            if n and n[0] == "pin":
                at = next(x for x in n if isinstance(x, list) and x and x[0] == "at")
                num = next(x for x in n if isinstance(x, list) and x and x[0] == "number")[1]
                pins[str(num)] = (float(at[1]), float(at[2]), float(at[3]))
            else:
                for x in n: walk(x)
    walk(sym)
    return pins

def pin_info(sym):
    """{pin number: (x, y, angle, electrical type, length)} of a (possibly retyped) symbol tree."""
    info = {}
    def walk(n):
        if isinstance(n, list):
            if n and n[0] == "pin" and len(n) > 2:
                at = next(x for x in n if isinstance(x, list) and x and x[0] == "at")
                num = next(x for x in n if isinstance(x, list) and x and x[0] == "number")[1]
                ln = next((float(x[1]) for x in n if isinstance(x, list) and x and x[0] == "length"), 2.54)
                info[str(num)] = (float(at[1]), float(at[2]), float(at[3]), str(n[1]), ln)
            else:
                for x in n: walk(x)
    walk(sym)
    return info

def flatten(lib, name):
    sym = find_symbol(lib, name)
    ext = next((x for x in sym if isinstance(x, list) and x and x[0] == "extends"), None)
    if not ext: return sym
    base = flatten(lib, ext[1])
    bname = base[1]
    out = [sym[0], sym[1]]
    out += [x for x in sym[2:] if isinstance(x, list) and x and x[0] == "property"]
    have = {x[1] for x in out if isinstance(x, list) and x and x[0] == "property"}
    for x in base[2:]:
        if isinstance(x, list) and x and x[0] == "property":
            if x[1] not in have: out.append(x)
        elif isinstance(x, list) and x and x[0] == "symbol":
            y = list(x); y[1] = Str(str(x[1]).replace(str(bname), str(name), 1)); out.append(y)
        else: out.append(x)
    return out

def embed(lib, name):
    sym = flatten(lib, name)
    c = list(sym); c[1] = Str(f"{lib}:{name}")
    return c, symbol_pins(sym)

def q(s): return '"%s"' % str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

class Sheet:
    def __init__(self, project, root_uuid, path_uuids, page, title, instances=None):
        """instances: a sheet file used several times at the top level: [dict(k, path='/root/sheetuuid', pwr=base)]; a reference containing %K gets k substituted per instance."""
        self.project, self.root_uuid, self.page, self.title = project, root_uuid, page, title
        self.instances = instances or []
        self.hier_nets = set()    # nets that leave this sheet through a hierarchical label although no other generated sheet uses them
        self.inst_path = "/" + "/".join([root_uuid] + path_uuids)
        self.libs, self.items, self.pinmap, self.n = {}, [], {}, 0
        self.uuid = root_uuid if not path_uuids else None
        self.conns = []          # pin connections waiting for finalize(): dict(net, x, y, ang, etype, ref, pin)
        self.segs = []           # wires already drawn (x1, y1, x2, y2, net)
        self.points = []         # connection points of every pin / label anchor: (x, y, net)
        self.boxes = []          # symbol bodies and label text boxes: (x0, y0, x1, y1)
        self.aliases = set()     # bus aliases used on this sheet
        self.gnds, self.gndtexts = set(), []     # GND symbols drawn (x, y, rot); their "GND" texts, decided in place_texts(): shown unless they would run into something
        self.symtexts = []       # symbols whose Reference / Value positions are still to be chosen by place_texts()
        self.geo = []            # everything that must not overlap, for overlaps(): (kind 'sym'|'lbl'|'prop', owner, (x0, y0, x1, y1))
        self.ext_hier = []       # hierarchical labels placed by hand (explicitly wired blocks): (net, x, y, angle, shape); drawn and returned by finalize()
    def _lib(self, lib, name):
        key = f"{lib}:{name}"
        if key not in self.libs: self.libs[key] = embed(lib, name)
        return self.libs[key]
    def retype(self, lib, name, types):
        """Override pin electrical types of the embedded copy of a symbol: types = {pin number: type}."""
        sym, _ = self._lib(lib, name)
        def walk(n):
            if isinstance(n, list):
                if n and n[0] == "pin" and len(n) > 2:
                    num = next((x[1] for x in n if isinstance(x, list) and x and x[0] == "number"), None)
                    if num in types: n[1] = types[num]
                for x in n: walk(x)
        walk(sym)
    def _inst(self, ref, pwr=False):
        """The (instances ...) block of a symbol: one path for a normal sheet, one per instance for a reused sheet."""
        if not self.instances:
            paths = [(self.inst_path, ref)]
        elif pwr:
            paths = [(i["path"], f"#PWR{i['pwr'] * 1000 + self.pwr:04d}") for i in self.instances]
        else:
            paths = [(i["path"], ref.replace("%K", str(i["k"]))) for i in self.instances]
        body = "".join(f"\n\t\t\t\t(path {q(pp)}\n\t\t\t\t\t(reference {q(rr)})\n\t\t\t\t\t(unit 1)\n\t\t\t\t)" for pp, rr in paths)
        return f"\t\t(instances\n\t\t\t(project {q(self.project)}{body}\n\t\t\t)\n\t\t)"
    def label(self, net, x, y, angle=0, shape="passive"):
        self.n += 1
        self.items.append(f'''	(global_label {q(busdefs.alow(net))}
		(shape {shape})
		(at {x:.2f} {y:.2f} {angle})
		(effects
			(font
				(size 1.27 1.27)
			)
			(justify {"left" if angle in (0, 270) else "right"})
		)
		(uuid "{uid(self.title, 'lbl', self.n)}")
		(property "Intersheetrefs" "${{INTERSHEET_REFS}}"
			(at 0 0 0)
			(effects
				(font
					(size 1.27 1.27)
				)
				(hide yes)
			)
		)
	)''')
    def no_connect(self, x, y):
        self.n += 1
        self.items.append(f'''	(no_connect
		(at {x:.2f} {y:.2f})
		(uuid "{uid(self.title, 'nc', self.n)}")
	)''')
    def gnd(self, x, y, rot=0): self.power("GND", x, y, rot)
    def power(self, net, x, y, rot=0):
        """Power symbol (value = net name; GND, or the stock +3V3 symbol for every rail) with its pin on (x, y). rot is given in the GND convention: 0 hangs down, 180 up, 90 / 270 point right / left (used on horizontal pins so the symbol does not sit on the next pin's row); a rail symbol is drawn 180 degrees further because its body points up at rot 0."""
        lib = "GND" if net == "GND" else "+3V3"
        sym, pins = self._lib("power", lib)
        srot = rot if net == "GND" else (rot + 180) % 360
        if (round(x, 2), round(y, 2), rot, net) in self.gnds: return          # several pins on one point (USB-C GND pins): one symbol is enough
        self.gnds.add((round(x, 2), round(y, 2), rot, net))
        box = {0: (x - 1.6, y, x + 1.6, y + 3.6), 180: (x - 1.6, y - 3.6, x + 1.6, y), 90: (x, y - 1.6, x + 5.6, y + 1.6), 270: (x - 5.6, y - 1.6, x, y + 1.6)}[rot]
        self.boxes.append(box)
        self.geo.append(("sym", net, {0: (x - 1.27, y, x + 1.27, y + 2.54), 180: (x - 1.27, y - 2.54, x + 1.27, y), 90: (x, y - 1.27, x + 2.54, y + 1.27), 270: (x - 2.54, y - 1.27, x, y + 1.27)}[rot]))
        self.n += 1; self.pwr = getattr(self, "pwr", 0) + 1
        vx, vy = {0: (x, y + 3.0), 180: (x, y - 3.0), 90: (x + 4.4, y), 270: (x - 4.4, y)}[rot]
        # Rail symbols all share the +3V3 graphic, so their value text must never be hidden (2026-11-05: two neighbouring LMX2491
        # supply pins showed bare arrows). Where the horizontal text would collide, it is turned vertical along the arrow instead.
        alt = None
        if net != "GND" and rot in (0, 180):
            half = 0.5 * 0.95 * len(net) + 0.6
            alt = f"(at {x:.2f} {y + (2.3 + half if rot == 0 else -(2.3 + half)):.2f} 90)"
        self.gndtexts.append((len(self.geo) - 1, self._textbox(net, x + {0: 0, 180: 0, 90: 4.4, 270: -4.4}[rot], y + {0: 3.0, 180: -3.0, 90: 0, 270: 0}[rot], True),
                              f"@@GH:{self.pwr}@@", net != "GND", f"(at {vx:.2f} {vy:.2f} 0)", alt, f"@@GA:{self.pwr}@@"))
        ref = f"#PWR{(self.instances[0]['pwr'] if self.instances else self.page) * 1000 + self.pwr:04d}"
        self.items.append(f'''	(symbol
		(lib_id "power:{lib}")
		(at {x:.2f} {y:.2f} {srot})
		(unit 1)
		(exclude_from_sim no)
		(in_bom no)
		(on_board no)
		(dnp no)
		(uuid "{uid(self.title, 'pwr', self.pwr)}")
		(property "Reference" {q(ref)}
			(at {x:.2f} {y:.2f} 0)
			(effects
				(font
					(size 1.27 1.27)
				)
				(hide yes)
			)
		)
		(property "Value" {q(net)}
			@@GA:{self.pwr}@@
			(effects
				(font
					(size 1.27 1.27)
				)
				@@GH:{self.pwr}@@
			)
		)
		(property "Footprint" ""
			(at {x:.2f} {y:.2f} 0)
			(effects
				(font
					(size 1.27 1.27)
				)
				(hide yes)
			)
		)
		(property "Datasheet" ""
			(at {x:.2f} {y:.2f} 0)
			(effects
				(font
					(size 1.27 1.27)
				)
				(hide yes)
			)
		)
		(property "Description" ""
			(at {x:.2f} {y:.2f} 0)
			(effects
				(font
					(size 1.27 1.27)
				)
				(hide yes)
			)
		)
		(pin "1"
			(uuid "{uid(self.title, 'pwrpin', self.pwr)}")
		)
{self._inst(ref, pwr=True)}
	)''')
    # ------------------------------------------------------------ wires and labels
    DIRS = {0: (1, 0), 180: (-1, 0), 90: (0, 1), 270: (0, -1)}      # outward direction (screen coordinates) of a label angle
    def wire(self, x1, y1, x2, y2, net):
        if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6: return
        self.n += 1
        self.items.append(f'''	(wire
		(pts
			(xy {x1:.2f} {y1:.2f}) (xy {x2:.2f} {y2:.2f})
		)
		(stroke
			(width 0)
			(type default)
		)
		(uuid "{uid(self.title, 'wire', self.n)}")
	)''')
        self.segs.append((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2), net))
    def local_label(self, net, x, y, angle=0):
        """Net label at a wire end or on a wire (explicitly wired blocks)."""
        self.points.append((x, y, net)); self._lbl_item("label", net, x, y, angle)
    def hier_label(self, net, x, y, angle, shape):
        """Hierarchical label at a wire end (explicitly wired blocks); counted as a use of the net on this sheet (finalize_all) and
        returned with the other hierarchical nets by finalize(), so the parent sheet gets the matching sheet pin."""
        self.ext_hier.append((net, x, y, angle, shape))
    def _lbl_item(self, kind, net, x, y, angle, shape=None):
        self.n += 1
        just = "left" if angle in (0, 270) else "right"
        if kind == "label":
            head = f"(label {q(busdefs.alow(net))}"
            just += " bottom"
            extra = ""
        else:
            head = f"(hierarchical_label {q(busdefs.alow(net))}\n\t\t(shape {shape})"
            extra = ""
        self.items.append(f'''	{head}
		(at {x:.2f} {y:.2f} {angle})
		(effects
			(font
				(size 1.27 1.27)
			)
			(justify {just})
		)
		(uuid "{uid(self.title, kind, self.n)}")
	)''')
        dx, dy = self.DIRS[angle]
        w = 1.27 * 0.95 * len(net) + (3.0 if kind != "label" else 1.0)
        x2, y2 = x + dx * w, y + dy * w
        self.boxes.append((min(x, x2) - 0.5, min(y, y2) - 1.3, max(x, x2) + 0.5, max(y, y2) + 1.3))
        self.geo.append(("lbl", net, self._labelbox(x, y, x2, y2)))
    @staticmethod
    def _labelbox(x, y, x2, y2):
        """Tight text box of a label from its anchor (x, y) along its text to (x2, y2): 1.27 mm text, 0.8 mm each side."""
        return (min(x, x2) - (0.8 if x == x2 else 0), min(y, y2) - (0.8 if y == y2 else 0), max(x, x2) + (0.8 if x == x2 else 0), max(y, y2) + (0.8 if y == y2 else 0))
    @staticmethod
    def _textbox(txt, x, y, centred=False):
        """Text box of a 1.27 mm property text anchored at (x, y), left justified (or centred)."""
        w = 1.27 * 0.95 * len(txt)
        x0 = x - w / 2 if centred else x
        return (x0, y - 0.8, x0 + w, y + 0.8)
    def _hits(self, b):
        """Number of drawn objects (symbol bodies, labels, texts, wires) a text box b runs into."""
        e = 0.05
        n = sum(1 for _, _, g in self.geo if b[2] > g[0] + e and b[0] < g[2] - e and b[3] > g[1] + e and b[1] < g[3] - e)
        return n + sum(1 for a0, b0, a1, b1, _ in self.segs if a1 > b[0] + e and a0 < b[2] - e and b1 > b[1] + e and b0 < b[3] - e)
    def place_texts(self):
        """Choose the Reference / Value positions of the symbols placed with automatic text: first collision-free candidate around the body, else the least bad."""
        for t in self.symtexts:
            bx0, by0, bx1, by1 = t["box"]
            cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
            (rt, _, rshow), (vt, _, _) = t["txt"]
            wr, wv = 1.27 * 0.95 * len(rt) if rshow else 0, 1.27 * 0.95 * len(vt)
            wide = (bx1 - bx0) > (by1 - by0)
            cands = []
            for k in range(0, 6):
                d = 2.54 * k
                right = ((bx1 + 1.5 + d, cy - 1.0), (bx1 + 1.5 + d, cy + 1.0))
                left = ((bx0 - 1.5 - d - wr, cy - 1.0), (bx0 - 1.5 - d - wv, cy + 1.0))
                split = ((cx - wr / 2, by0 - 3.3 - d), (cx - wv / 2, by1 + 3.3 + d))
                above = ((cx - wr / 2, by0 - 4.9 - d), (cx - wv / 2, by0 - 3.3 - d))
                below = ((cx - wr / 2, by1 + 3.3 + d), (cx - wv / 2, by1 + 4.9 + d))
                cands += ([split, above, below, right, left] if wide else [right, left, split, above, below])
            best = None
            for rp, vp in cands:
                boxes = [self._textbox(vt, *vp)] + ([self._textbox(rt, *rp)] if rshow else [])
                if rshow and self._boxes_hit(boxes[0], boxes[1]): continue
                score = sum(self._hits(b) for b in boxes)
                if best is None or score < best[0]: best = (score, rp, vp, boxes)
                if score == 0: break
            _, rp, vp, boxes = best
            it = self.items[t["idx"]].replace(f"@@R:{t['ref']}@@", f"{rp[0]:.2f} {rp[1]:.2f}").replace(f"@@V:{t['ref']}@@", f"{vp[0]:.2f} {vp[1]:.2f}")
            self.items[t["idx"]] = it
            for b in boxes: self.geo.append(("prop", t["ref"], b))
        self.symtexts = []
        for gi, box, tok, rail, at_h, at_v, atok in self.gndtexts:   # a GND text is only drawn where nothing else is (neighbouring GND pins sit 2.54 mm apart)
            show = self._hits(box) - (1 if self._boxes_hit(box, self.geo[gi][2], 0.01) else 0) == 0
            if show: self.geo.append(("prop", self.geo[gi][1], box))
            at = at_h if (show or not at_v) else at_v           # rails: horizontal if free, else vertical along the arrow; never hidden
            hide = "" if (show or rail) else "(hide yes)"
            for n, it in enumerate(self.items):
                if tok in it: self.items[n] = it.replace(tok, hide).replace(atok, at); break
        self.gndtexts = []
    @staticmethod
    def _boxes_hit(a, b, e=0.05):
        return a[2] > b[0] + e and a[0] < b[2] - e and a[3] > b[1] + e and a[1] < b[3] - e
    def overlaps(self):
        """Pairs of drawn objects that overlap: symbol bodies, label texts, Reference/Value texts, and label texts crossed by a wire of another net.
        Returns [(kind_a, owner_a, kind_b, owner_b, (x, y))]; objects of one owner (a symbol and its own texts) are ignored."""
        e, out = 0.05, []
        g = self.geo
        for i in range(len(g)):
            ka, oa, a = g[i]
            for j in range(i + 1, len(g)):
                kb, ob, b = g[j]
                if oa == ob and ka != kb and "lbl" not in (ka, kb): continue
                if ka == "lbl" and kb == "lbl" and oa == ob: continue          # the same net labelled twice next to each other
                if a[2] > b[0] + e and a[0] < b[2] - e and a[3] > b[1] + e and a[1] < b[3] - e:
                    out.append((ka, oa, kb, ob, (round(max(a[0], b[0]), 1), round(max(a[1], b[1]), 1))))
        for k, o, b in g:
            if k != "lbl": continue
            for a0, b0, a1, b1, n2 in self.segs:
                if n2 != o and a1 > b[0] + e and a0 < b[2] - e and b1 > b[1] + e and b0 < b[3] - e:
                    out.append((k, o, "wire", n2, (round(max(a0, b[0]), 1), round(max(b0, b[1]), 1))))
        return out
    def _stub(self, c, kind, shape=None):
        dx, dy = self.DIRS[c["ang"]]
        net = c["net"]
        x2, y2 = c["x"], c["y"]
        for L in (STUB, 2.54, 0):              # shorten the stub if it would touch another net; 0 = label directly on the pin end
            x2, y2 = c["x"] + dx * L, c["y"] + dy * L
            if L == 0 or not self._blocked((c["x"], c["y"]), (x2, y2), net): break
        if L: self.wire(c["x"], c["y"], x2, y2, net)
        self.points.append((x2, y2, net))
        if kind == "global":                    # power rails: a power symbol at the end of the stub (rot: GND convention, see power())
            self.power(net, x2, y2, {0: 90, 180: 270, 90: 0, 270: 180}[c["ang"]])
        elif kind == "hier": self._lbl_item("hier", net, x2, y2, c["ang"], shape)
        else: self._lbl_item("label", net, x2, y2, c["ang"])
    @staticmethod
    def _ovl(a0, a1, b0, b1, eps=0.0):
        return a1 > b0 + eps and a0 < b1 - eps
    def _blocked(self, p, q_, net):
        (x1, y1), (x2, y2) = p, q_
        lo_x, hi_x, lo_y, hi_y = min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)
        for bx0, by0, bx1, by1 in self.boxes:
            if hi_x > bx0 + 0.05 and lo_x < bx1 - 0.05 and hi_y > by0 + 0.05 and lo_y < by1 - 0.05: return True
        for px, py, pn in self.points:
            if pn != net and lo_x - 0.01 <= px <= hi_x + 0.01 and lo_y - 0.01 <= py <= hi_y + 0.01: return True
        for a0, b0, a1, b1, n2 in self.segs:
            if n2 != net and hi_x >= a0 - 0.01 and lo_x <= a1 + 0.01 and hi_y >= b0 - 0.01 and lo_y <= b1 + 0.01: return True
        return False
    def _why(self, p, q_, net):
        (x1, y1), (x2, y2) = p, q_
        lo_x, hi_x, lo_y, hi_y = min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)
        for b in self.boxes:
            if hi_x > b[0] + 0.05 and lo_x < b[2] - 0.05 and hi_y > b[1] + 0.05 and lo_y < b[3] - 0.05: return ("box", tuple(round(v, 1) for v in b))
        for px, py, pn in self.points:
            if pn != net and lo_x - 0.01 <= px <= hi_x + 0.01 and lo_y - 0.01 <= py <= hi_y + 0.01: return ("point", round(px, 1), round(py, 1), pn)
        for a0, b0, a1, b1, n2 in self.segs:
            if n2 != net and hi_x >= a0 - 0.01 and lo_x <= a1 + 0.01 and hi_y >= b0 - 0.01 and lo_y <= b1 + 0.01: return ("seg", round(a0, 1), round(b0, 1), round(a1, 1), round(b1, 1), n2)
        return None
    def _route(self, cs, maxlen=90):
        """Try to connect the two pins of a small local net with a plain wire; True on success."""
        a, b = cs
        net = a["net"]
        da, db = self.DIRS[a["ang"]], self.DIRS[b["ang"]]
        A, B = (a["x"], a["y"]), (b["x"], b["y"])
        S = 2.54
        A1, B1 = (A[0] + da[0] * S, A[1] + da[1] * S), (B[0] + db[0] * S, B[1] + db[1] * S)
        snap = lambda v: round(v / 1.27) * 1.27
        cands = []
        if abs(A[0] - B[0]) < 1e-6 or abs(A[1] - B[1]) < 1e-6: cands.append([A, B])
        cands.append([A, A1, (A1[0], B1[1]), B1, B]); cands.append([A, A1, (B1[0], A1[1]), B1, B])
        xm, ym = snap((A1[0] + B1[0]) / 2), snap((A1[1] + B1[1]) / 2)
        cands.append([A, A1, (xm, A1[1]), (xm, B1[1]), B1, B]); cands.append([A, A1, (A1[0], ym), (B1[0], ym), B1, B])
        best = None
        for pts in cands:
            pp = [pts[0]]
            for p in pts[1:]:
                if abs(p[0] - pp[-1][0]) > 1e-6 or abs(p[1] - pp[-1][1]) > 1e-6: pp.append(p)
            if any(abs(p[0] - r[0]) > 1e-6 and abs(p[1] - r[1]) > 1e-6 for p, r in zip(pp, pp[1:])): continue     # not Manhattan
            L = sum(abs(p[0] - r[0]) + abs(p[1] - r[1]) for p, r in zip(pp, pp[1:]))
            if L > maxlen or (best and L >= best[0]): continue
            if any(self._blocked(p, r, net) for p, r in zip(pp, pp[1:])): continue
            best = (L, pp)
        if not best: return False
        for p, r in zip(best[1], best[1][1:]): self.wire(p[0], p[1], r[0], r[1], net)
        return best[1]
    def junction(self, x, y):
        self.n += 1
        self.items.append(f'''	(junction
		(at {x:.2f} {y:.2f})
		(diameter 0)
		(color 0 0 0 0)
		(uuid "{uid(self.title, 'junc', self.n)}")
	)''')
    def _cluster(self, cs, maxd=30.0):
        """Wire together the pins of one net that sit close to each other (a divider midpoint, a decoupling pair): one label per cluster is enough.
        Returns [(pin that carries the label, [wire polylines of the cluster])], one per cluster, in the order of cs."""
        parent = list(range(len(cs)))
        def find(i):
            while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
            return i
        pairs = sorted((abs(cs[i]["x"] - cs[j]["x"]) + abs(cs[i]["y"] - cs[j]["y"]), i, j) for i in range(len(cs)) for j in range(i + 1, len(cs)))
        routes = []
        for d, i, j in pairs:
            if d > maxd: break
            if find(i) == find(j): continue
            pts = self._route([cs[i], cs[j]], maxlen=maxd + 10)
            if pts: routes.append((i, pts)); parent[find(j)] = find(i)
        first = {}
        for i in range(len(cs)): first.setdefault(find(i), i)
        return [(cs[i], [pts for k, pts in routes if find(k) == r]) for r, i in sorted(first.items(), key=lambda kv: kv[1])]
    def _label_cluster(self, pin, polys, kind, shape=None):
        """Label a wired cluster from the middle of its longest wire, sideways (the pins of a divider face each other); else from the pin."""
        net = pin["net"]
        w = 1.27 * 0.95 * len(net) + (1.0 if kind == "local" else 3.0)
        segs = sorted(((p, q_) for pl in polys for p, q_ in zip(pl, pl[1:])), key=lambda s_: -(abs(s_[0][0] - s_[1][0]) + abs(s_[0][1] - s_[1][1])))
        for (x1, y1), (x2, y2) in segs:
            vertical = abs(x1 - x2) < 1e-6
            snap = lambda v: round(v / 1.27) * 1.27
            mx, my = (x1, snap((y1 + y2) / 2)) if vertical else (snap((x1 + x2) / 2), y1)
            if not (min(y1, y2) - 1e-6 <= my <= max(y1, y2) + 1e-6 and min(x1, x2) - 1e-6 <= mx <= max(x1, x2) + 1e-6): continue
            for ang in ((0, 180) if vertical else (90, 270)):
                dx, dy = self.DIRS[ang]
                if self._blocked((mx, my), (mx + dx * (STUB + w), my + dy * (STUB + w)), net): continue
                if (mx, my) not in ((x1, y1), (x2, y2)): self.junction(mx, my)
                self._stub(dict(net=net, x=mx, y=my, ang=ang), kind, shape)
                return
        self._stub(pin, kind, shape)
    def _label_pins(self, cs, kind, shape=None, first_kind=None):
        """Label the pins of one net (cs); close pins are wired together first. first_kind: kind of the first label (hier / global), the others are local."""
        cl = self._cluster(cs) if 3 <= len(cs) <= 16 else [(c, []) for c in cs]
        for n, (pin, polys) in enumerate(cl):
            k = first_kind if (n == 0 and first_kind) else ("global" if kind == "global" else "local")
            if polys: self._label_cluster(pin, polys, k, shape if k == "hier" else None)
            else: self._stub(pin, k, shape if k == "hier" else None)
    def bus_wire(self, x1, y1, x2, y2, bid="#bus"):
        self.n += 1
        self.items.append(f'''	(bus
		(pts
			(xy {x1:.2f} {y1:.2f}) (xy {x2:.2f} {y2:.2f})
		)
		(stroke
			(width 0)
			(type default)
		)
		(uuid "{uid(self.title, 'bus', self.n)}")
	)''')
        self.segs.append((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2), bid))
    def bus_entry(self, x, y, dx, dy):
        self.n += 1
        self.items.append(f'''	(bus_entry
		(at {x:.2f} {y:.2f})
		(size {dx:.2f} {dy:.2f})
		(stroke
			(width 0)
			(type default)
		)
		(uuid "{uid(self.title, 'busentry', self.n)}")
	)''')
    def _bus_segment(self, label, cs, dx, hier_shape=None):
        """Draw one bus segment for pins that all point the same horizontal way: wire + net label per member, bus entry, bus line, bus label."""
        bid = "#bus:" + label
        cs = sorted(cs, key=lambda c: (c["y"], c["x"]))
        if len({round(c["y"], 2) for c in cs}) != len(cs):
            if DEBUG_BUS: print("   dup y:", label, [(c["net"], c["y"]) for c in cs])
            return False
        Lw = max(12.7, math.ceil((max(len(c["net"]) for c in cs) * 1.27 * 0.95 + 4.0) / 2.54) * 2.54)
        xb = cs[0]["x"] + dx * (Lw + 2.54)
        if any(abs(c["x"] + dx * (Lw + 2.54) - xb) > 0.01 for c in cs):      # pins not in one column
            if DEBUG_BUS: print("   not one column:", label, sorted({round(c["x"], 2) for c in cs}))
            return False
        ytop, ybot = cs[0]["y"] - 2.54, cs[-1]["y"] + 2.54
        plan = []
        for c in cs:
            plan.append((c["x"], c["y"], c["x"] + dx * Lw, c["y"], c["net"]))
        for x1, y1, x2, y2, net in plan:
            if self._blocked((x1, y1), (x2, y2), net):
                if DEBUG_BUS: print("   bus wire blocked:", label, net, (x1, y1, x2, y2), self._why((x1, y1), (x2, y2), net))
                return False
            if self._blocked((x2, y2 - 0.1), (x2 + dx * 2.54, y2 + 2.54), bid):
                if DEBUG_BUS: print("   bus entry blocked:", label, net, (x2, y2), self._why((x2, y2 - 0.1), (x2 + dx * 2.54, y2 + 2.54), bid))
                return False
        if self._blocked((xb, ytop), (xb, ybot), bid):
            if DEBUG_BUS: print("   bus line blocked:", label, (xb, ytop, ybot), self._why((xb, ytop), (xb, ybot), bid))
            return False
        for x1, y1, x2, y2, net in plan:
            self.wire(x1, y1, x2, y2, net)
            self.points.append((x2, y2, net))
            ang = 0 if dx > 0 else 180
            self._lbl_item("label", net, x1 + dx * 2.54, y1, ang)
            self.bus_entry(x2, y2, dx * 2.54, 2.54)
            self.points.append((xb, y2 + 2.54, bid))
        self.bus_wire(xb, ytop, xb, ybot, bid)
        ang = 0 if dx > 0 else 180
        if hier_shape: self._lbl_item("hier", label, xb, ytop, ang, hier_shape)
        else: self._lbl_item("label", label, xb, ytop, ang)
        self.points.append((xb, ytop, bid))
        return True
    def _bus_pass(self, bus_conns, cross, shapes):
        """bus_conns: {(prefix, alias): [conns]}. Returns ({bus label: shape} of cross-sheet buses, [conns that could not be drawn as a bus])."""
        hier, failed = {}, []
        for (prefix, alias), cs in bus_conns.items():
            label = busdefs.bus_label(prefix, alias)
            self.aliases.add(alias)
            shape = shapes[(prefix, alias)]
            if cross[(prefix, alias)]: hier[label] = shape
            need_hier = cross[(prefix, alias)]
            groups = defaultdict(list)
            for c in cs: groups[(c["ang"], round(c["x"], 1))].append(c)
            for (ang, _x), g in sorted(groups.items()):
                done = False
                self.bus_stats = getattr(self, "bus_stats", [0, 0])
                if DEBUG_BUS and not (ang in (0, 180) and len(g) >= 2): print("   skip group:", label, ang, len(g))
                if ang in (0, 180) and len(g) >= 2:
                    done = self._bus_segment(label, g, 1 if ang == 0 else -1, shape if need_hier else None)
                if done: need_hier = False
                else: failed += g
            if need_hier:            # no segment could be drawn: park the hierarchical bus label in free space (connects by name)
                self.parked = getattr(self, "parked", 0) + 1
                self._lbl_item("hier", label, 15.24 + 45.72 * (self.parked - 1), 7.62, 0, shape)
                print(f"  note: {self.title}: bus {label} could not be drawn, its members use net labels")
        return hier, failed
    def finalize(self, kind_of, bus_cross=None):
        """Turn the recorded pin connections into wires + labels. kind_of(net) -> 'global' | 'hier' | 'local'.
        Returns {net: shape} of the hierarchical nets of this sheet (for the sheet pins on the parent sheet)."""
        by_net = defaultdict(list)
        bus_conns = defaultdict(list)
        for net, x, y, ang, shape in self.ext_hier:          # explicitly placed hierarchical labels first, so the automatic labels avoid them
            self.points.append((x, y, net)); self._lbl_item("hier", net, x, y, ang, shape)
        member_conns = defaultdict(list)                     # bus member net -> all its pins on this sheet
        for c in self.conns:
            b = busdefs.bus_of(c["net"])
            if b and bus_cross is not None: member_conns[(b, c["net"])].append(c)
            else: by_net[c["net"]].append(c)
        colfreq = defaultdict(int)
        for (b, net), cs in member_conns.items():
            for c in cs: colfreq[(b, c["ang"], round(c["x"], 1))] += 1
        for (b, net), cs in member_conns.items():          # one pin per member joins the bus (the one in the most populated column), the others get plain net labels
            rep = max(cs, key=lambda c: colfreq[(b, c["ang"], round(c["x"], 1))])
            bus_conns[b].append(rep)
            for c in cs:
                if c is not rep: by_net[net].append(c)
        hier = {net: shape for net, x, y, ang, shape in self.ext_hier}
        small = []
        if bus_conns:
            shapes = {b: hier_shape(c["etype"] for c in cs) for b, cs in bus_conns.items()}
            bh, failed = self._bus_pass(bus_conns, bus_cross, shapes)
            hier.update(bh)
            for c in failed: by_net[c["net"]].append(c)           # members that could not join a drawn bus: plain net labels
        for net, cs in by_net.items():
            k = "local" if busdefs.bus_of(net) else "global" if busdefs.is_rail(net) else "hier" if net in self.hier_nets else kind_of(net)
            if k == "local" and len(cs) == 2 and not busdefs.bus_of(net): small.append(cs); continue
            if k == "hier":
                shape = hier_shape(c["etype"] for c in cs); hier[net] = shape
                self._label_pins(cs, k, shape, "hier")
            else:
                self._label_pins(cs, k, None, "global" if k == "global" else None)
        self.stats = [len(small), 0]
        for cs in small:
            if self._route(cs, maxlen=45): self.stats[1] += 1
            else:
                for c in cs: self._stub(c, "local")
        self.conns = []
        self.place_texts()
        return hier
    def note(self, text, x, y, size=1.27):
        self.n += 1
        self.items.append(f'''	(text {q(text)}
		(exclude_from_sim no)
		(at {x:.2f} {y:.2f} 0)
		(effects
			(font
				(size {size} {size})
			)
			(justify left top)
		)
		(uuid "{uid(self.title, 'txt', self.n)}")
	)''')
    def place(self, lib, name, ref, value, footprint, x, y, nets, rot=0, fields=None, label_pins=True, dnp=False, text_off=None, snap=True, mirror=None):
        """snap=False keeps an off-grid position (placements copied from a hand-drawn sheet); mirror='y' mirrors about the vertical axis."""
        sym, pins = self._lib(lib, name)
        self.n += 1
        if snap: x, y = round(x / 2.54) * 2.54, round(y / 2.54) * 2.54
        fields = fields or {}
        auto = text_off is None            # Reference / Value positions are chosen in finalize(), once the labels and wires around the symbol are known
        (rx, ry), (vx, vy) = text_off or ((2.54, -2.54), (2.54, 2.54))
        hide_ref = ref.startswith("#")      # virtual symbols (PWR_FLAG): the reference is noise
        at = lambda k, px, py: f"@@{k}:{ref}@@" if auto else f"{px:.2f} {py:.2f}"
        disp = ref.replace("%K", str(self.instances[0]["k"])) if self.instances else ref
        props = [("Reference", disp, at("R", x + rx, y + ry), hide_ref), ("Value", value, at("V", x + vx, y + vy), False),
                 ("Footprint", footprint, f"{x:.2f} {y:.2f}", True), ("Datasheet", fields.get("Datasheet", "~"), f"{x:.2f} {y:.2f}", True),
                 ("Description", "", f"{x:.2f} {y:.2f}", True)]
        for k, v in fields.items():
            if k != "Datasheet": props.append((k, v, f"{x:.2f} {y:.2f}", True))
        ps = "".join(f'''
		(property {q(k)} {q(v)}
			(at {pos} {90 if rot in (90, 270) else 0})
			(effects
				(font
					(size 1.27 1.27)
				)
				(justify left){"" if not hide else chr(10) + "				(hide yes)"}
			)
		)''' for k, v, pos, hide in props)
        pinlist = "".join(f'\n\t\t(pin "{p}"\n\t\t\t(uuid "{uid(self.title, ref, p)}")\n\t\t)' for p in sorted(pins, key=lambda s: (len(s), s)))
        self.items.append(f'''	(symbol
		(lib_id {q(f"{lib}:{name}")})
		(at {x:.2f} {y:.2f} {rot}){chr(10) + chr(9) + chr(9) + "(mirror y)" if mirror == "y" else ""}
		(unit 1)
		(exclude_from_sim no)
		(in_bom yes)
		(on_board yes)
		(dnp {"yes" if dnp else "no"})
		(uuid "{uid(self.title, ref)}"){ps}{pinlist}
{self._inst(ref)}
	)''')
        th = math.radians(rot)
        info = pin_info(sym)
        def xf(px, py):
            if mirror == "y": px = -px          # KiCad mirrors the symbol about its local y axis (mirror y), then rotates
            return x + px * math.cos(th) - py * math.sin(th), y - (px * math.sin(th) + py * math.cos(th))
        inner = []
        for num, (px, py, pa, et, ln) in info.items():
            inner.append(xf(px + ln * math.cos(math.radians(pa)), py + ln * math.sin(math.radians(pa))))
        if inner and all(ln == 0 for _, _, _, _, ln in info.values()):          # PWR_FLAG style: zero-length pin, the body lies beyond the pin point
            _, (px, py, pa, _, _) = next(iter(info.items()))
            (ax, ay), (bx, by) = xf(px, py), xf(px + 3.8 * math.cos(math.radians(pa)), py + 3.8 * math.sin(math.radians(pa)))
            inner = []
            self.boxes.append((min(ax, bx) - 1.4 * (ax == bx), min(ay, by) - 1.4 * (ay == by), max(ax, bx) + 1.4 * (ax == bx), max(ay, by) + 1.4 * (ay == by)))
            self.geo.append(("sym", ref, self.boxes[-1]))
        elif inner:
            m = 0.8
            self.boxes.append((min(p[0] for p in inner) - m, min(p[1] for p in inner) - m, max(p[0] for p in inner) + m, max(p[1] for p in inner) + m))
            self.geo.append(("sym", ref, self.boxes[-1]))
        if auto:
            self.symtexts.append(dict(ref=ref, idx=len(self.items) - 1, x=x, y=y, box=self.boxes[-1] if (inner or info) else (x - 1, y - 1, x + 1, y + 1),
                                      txt=((disp, "R", not hide_ref), (value, "V", True))))
        else:
            for txt, px, py, shown in ((ref, x + rx, y + ry, not hide_ref), (value, x + vx, y + vy, True)):
                if txt and shown: self.geo.append(("prop", ref, self._textbox(txt, px, py)))
        for pnum, net in nets.items():
            net = NET_RENAME.get(net, net)
            px, py, pa, et, ln = info[str(pnum)]
            sx, sy = xf(px, py)
            lab_angle = int(round((pa + rot + 180) % 360))
            if lab_angle in (90, 270): lab_angle = 360 - lab_angle     # vertical pins: KiCad's 90/270 label direction is the opposite of the horizontal case
            if net:
                self.points.append((sx, sy, net))
            if net == "GND" and label_pins:
                # outward direction of the pin in screen terms: lab_angle 90 -> pointing down, 270 -> pointing up (after the swap above)
                self.gnd(sx, sy, {0: 90, 180: 270, 90: 0, 270: 180}[lab_angle])
            elif net and label_pins and (net.endswith("_NC") or net.endswith("_UNUSED")): self.no_connect(sx, sy)   # intentionally unconnected pin
            elif net and label_pins: self.conns.append(dict(net=net, x=sx, y=sy, ang=lab_angle, etype=et, ref=ref, pin=str(pnum)))
        self.pinmap[ref] = {p: (x, y) for p in pins}
    def sheet_symbol(self, name, file, x, y, w, h, page, project, root_uuid, pins=()):
        """pins: [(net, shape, side[, route])] with side 'L' or 'R'; pins are placed top to bottom on that edge, each with a stub wire and a net label.
        net None = a one-slot gap. route ('conn', full net name): no stub or label, the pin is recorded as a connection of this sheet (finalize() draws
        the wire, label and bus entry; used for reused sheets whose pin names differ from the parent's net names); route ('nc',): no-connect flag."""
        su = uid("sheet", name)
        pin_items = ""
        cnt = {"L": 0, "R": 0}
        self.boxes.append((x, y, x + w, y + h))
        for ent in pins:
            net, shape, side = ent[:3]
            route = ent[3] if len(ent) > 3 else None
            if net is None: cnt[side] += 1; continue
            is_bus = "{" in net
            if is_bus: self.aliases.add(net.split("{")[1].rstrip("}"))
            cnt[side] += 1
            py = y + 2.54 * (cnt[side] + 1)
            px, ang = (x, 180) if side == "L" else (x + w, 0)
            pin_items += f'''
		(pin {q(busdefs.alow(net))} {shape}
			(at {px:.2f} {py:.2f} {ang})
			(uuid "{uid("sheetpin", name, net)}")
			(effects
				(font
					(size 1.27 1.27)
				)
				(justify {"left" if side == "L" else "right"})
			)
		)'''
            if route and route[0] == "nc": self.no_connect(px, py); continue
            if route and route[0] == "conn":
                self.conns.append(dict(net=route[1], x=px, y=py, ang=ang, etype="passive", ref=name, pin=net)); self.points.append((px, py, route[1])); continue
            dx = -1 if side == "L" else 1
            x2 = px + dx * 2.54
            if is_bus: self.bus_wire(px, py, x2, py)
            else: self.wire(px, py, x2, py, net)
            self._lbl_item("label", net, x2, py, ang)
        self.items.append(f'''	(sheet
		(at {x} {y})
		(size {w} {h})
		(exclude_from_sim no)
		(in_bom yes)
		(on_board yes)
		(dnp no)
		(stroke
			(width 0.1524)
			(type solid)
		)
		(fill
			(color 0 0 0 0.0000)
		)
		(uuid "{su}")
		(property "Sheetname" {q(name)}
			(at {x} {y - 0.7} 0)
			(effects
				(font
					(size 1.27 1.27)
				)
				(justify left bottom)
			)
		)
		(property "Sheetfile" {q(file)}
			(at {x} {y + h + 0.7} 0)
			(effects
				(font
					(size 1.27 1.27)
				)
				(justify left top)
			)
		){pin_items}
		(instances
			(project {q(project)}
				(path "/{root_uuid}"
					(page "{page}")
				)
			)
		)
	)''')
        return su
    def text(self, paper="A3", title_block=None):
        syms = "\n".join("\t\t" + dump(s[0], 2) for s in self.libs.values())
        alias_txt = "".join(f'\n\t(bus_alias {q(a)}\n\t\t(members {" ".join(q(busdefs.alow(m)) for m in busdefs.BUSES[a]["members"])})\n\t)' for a in sorted(self.aliases))
        tb = ""
        if title_block:
            tb = "\n\t(title_block\n\t\t(title %s)\n\t\t(rev %s)\n\t\t(comment 1 %s)\n\t)" % tuple(q(x) for x in title_block)
        return f'''(kicad_sch
	(version 20250114)
	(generator "eeschema")
	(generator_version "9.0")
	(uuid "{self.uuid or uid(self.title, 'sheetfile')}")
	(paper "{paper}"){tb}
	(lib_symbols
{syms}
	)
{chr(10).join(self.items)}{alias_txt}
	(sheet_instances
		(path "/"
			(page "{self.page}")
		)
	)
	(embedded_fonts no)
)
'''

def write_project(dirpath, name, extra_libs=True):
    # netclass wire/bus widths are in MILS in the .kicad_pro (wire_width 6, bus_width 12), not mm: mm values show as 0 mils in KiCad
    pro = '{\n  "meta": {\n    "filename": "%s.kicad_pro",\n    "version": 3\n  },\n  "net_settings": {\n    "classes": [\n      {\n        "name": "Default",\n        "bus_width": 12,\n        "clearance": 0.15,\n        "track_width": 0.2,\n        "via_diameter": 0.5,\n        "via_drill": 0.25,\n        "wire_width": 6\n      }\n    ]\n  }\n}\n' % name
    open(f"{dirpath}/{name}.kicad_pro", "w").write(pro)
    open(f"{dirpath}/sym-lib-table", "w").write('(sym_lib_table\n  (version 7)\n  (lib (name "radar")(type "KiCad")(uri "${KIPRJMOD}/../lib/radar.kicad_sym")(options "")(descr "Radar project symbols"))\n)\n')
    open(f"{dirpath}/fp-lib-table", "w").write('(fp_lib_table\n  (version 7)\n  (lib (name "radar")(type "KiCad")(uri "${KIPRJMOD}/../lib/radar.pretty")(options "")(descr "Radar project footprints"))\n)\n')
