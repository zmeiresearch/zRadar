"""Colorlight i9 SODIMM-200 data shared by gen_sodimm_assign.py, gen_lib.py and gen_projects.py (parsed from design/*.md)."""
import re, os
DESIGN = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "design")
GND = [1, 3, 5, 7, 9, 11, 39, 40, 55, 56, 105, 106, 107, 108, 157, 158, 199, 200]
V5 = [2, 4, 6, 8, 10, 12]
ETH = {15: "ETH1_1P", 17: "ETH1_1N", 21: "ETH1_2N", 23: "ETH1_2P", 27: "ETH1_3P", 29: "ETH1_3N", 33: "ETH1_4N", 35: "ETH1_4P",
       16: "ETH2_1P", 18: "ETH2_1N", 22: "ETH2_2N", 24: "ETH2_2P", 28: "ETH2_3P", 30: "ETH2_3N", 34: "ETH2_4N", 36: "ETH2_4P"}

def load_map():
    rows = {}
    for l in open(f"{DESIGN}/I9_SODIMM_MAP.md", encoding="utf8"):
        m = re.match(r"\| (\d+) \| (\w+) \| (\d) \| (\w) \| (\w) \|", l)
        if m:
            part = re.search(r"\((\d+)\)", l)
            rows[int(m[1])] = dict(ball=m[2], bank=int(m[3]), side=m[4], pio=m[5], partner=int(part[1]) if part else None,
                                   fn=l.rsplit("|", 2)[-2].strip())
    assert len(rows) == 106, len(rows)
    return rows

def load_assign():
    """pin -> net, from design/I9_SODIMM_ASSIGN.md (assigned and reserved pins)."""
    a = {}
    for l in open(f"{DESIGN}/I9_SODIMM_ASSIGN.md", encoding="utf8"):
        m = re.match(r"\| (\d+) \| \w+ \| \d \| ([A-Za-z0-9_()\s]+?) \| ", l)
        if m: a[int(m[1])] = m[2]
    return a
