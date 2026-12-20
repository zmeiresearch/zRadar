"""Fill the JLCPCB online impedance calculator (4 layers, 1.6 mm, 0.5 oz inner, 1 oz outer, unit mm) with ROWS, select a
JLC04161H stack-up (default 7628, the carrier/mezzanine stack), calculate, save the page text and screenshots into OUT.
Needs Playwright with Chromium (python3 -m venv ~/.venvs/playwright; pip install playwright; playwright install chromium):
  ~/.venvs/playwright/bin/python hw/tools/jlc_impedance.py design/impedance [mezz|carrier] [7628|3313|...]
The page is scraped by its current DOM (Element UI selects, rows .tamplate_row.listContent): expect to adapt it when JLC changes the site."""
import sys
from playwright.sync_api import sync_playwright
OUT = sys.argv[1]
# (impedance, type, signal layer, top ref, bottom ref, spacing mm or None, gap to copper mm or None); "/" = no reference
PRESETS = {
 "mezz": [
  ("50", "Coplanar Single Ended", "L1", "/", "L2", None, "0.25"),
  ("50", "Coplanar Single Ended", "L1", "/", "L2", None, "0.20"),
  ("50", "Coplanar Single Ended", "L1", "/", "L2", None, "0.30"),
  ("50", "Single Ended (Non coplanar)", "L1", "/", "L2", None, None),
  ("70.7", "Single Ended (Non coplanar)", "L1", "/", "L2", None, None),
  ("70.7", "Coplanar Single Ended", "L1", "/", "L2", None, "0.30"),
  ("100", "Differential Pair (Non coplanar)", "L1", "/", "L2", "0.15", None)],
 "carrier": [
  ("100", "Differential Pair (Non coplanar)", "L1", "/", "L2", "0.15", None),
  ("95", "Differential Pair (Non coplanar)", "L1", "/", "L2", "0.15", None),
  ("105", "Differential Pair (Non coplanar)", "L1", "/", "L2", "0.15", None),
  ("100", "Coplanar Differential Pair", "L1", "/", "L2", "0.15", "1.00"),
  ("100", "Differential Pair (Non coplanar)", "L4", "L3", "/", "0.15", None),
  ("90", "Differential Pair (Non coplanar)", "L1", "/", "L2", "0.20", None)],
}
PRESET = sys.argv[2] if len(sys.argv) > 2 else "mezz"
ROWS = PRESETS[PRESET]
STACK = sys.argv[3] if len(sys.argv) > 3 else "7628"     # JLC04161H-<STACK>; the names offered are printed after Calculate
def choose(pg, inp, text):
    inp.click(); pg.wait_for_timeout(500)
    items = pg.locator(".el-select-dropdown__item:visible")
    for i in range(items.count()):
        if items.nth(i).inner_text().strip() == text: items.nth(i).click(); pg.wait_for_timeout(400); return
    raise RuntimeError(f"option {text!r} not found")
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1500, "height": 1100})
    pg.goto("https://jlcpcb.com/pcb-impedance-calculator", wait_until="networkidle", timeout=60000); pg.wait_for_timeout(2000)
    try: pg.get_by_text("Reject All").click(timeout=3000)
    except Exception: pass
    sel = lambda: pg.locator(".el-select input.el-input__inner")
    choose(pg, sel().nth(5), "mm")
    for _ in ROWS[1:]: pg.get_by_text("New Impedance").click(); pg.wait_for_timeout(400)
    rows = pg.locator(".tamplate_row.listContent:visible").filter(has=pg.locator("input"))
    print("rows:", rows.count())
    for i, (z, ty, sig, top, bot, sp, gap) in enumerate(ROWS):
        r = rows.nth(i)
        r.locator("input:not([readonly])").first.fill(z)
        s = lambda: r.locator(".el-select input.el-input__inner")
        choose(pg, s().nth(0), ty); choose(pg, s().nth(1), sig)
        if s().nth(2).input_value() != top: choose(pg, s().nth(2), top)
        if s().nth(3).input_value() != bot: choose(pg, s().nth(3), bot)
        free = r.locator("input:not([readonly])")
        if ty.startswith("Coplanar Single") and gap: free.nth(free.count() - 1).fill(gap)
        if ty.startswith("Differential") and sp: free.nth(1).fill(sp)
        if ty.startswith("Coplanar Diff") and sp and gap: free.nth(1).fill(sp); free.nth(2).fill(gap)
        print(i, [x.input_value() for x in s().all()], [x.input_value() for x in free.all()])
    pg.locator("button:visible").filter(has_text="Calculate").first.click(); pg.wait_for_timeout(8000)
    print("stack-ups offered:", [t.strip() for t in pg.locator(".el-tabs__item").all_inner_texts() if "JLC" in t])
    tab = pg.get_by_text(f"JLC04161H-{STACK}(", exact=False).first
    tab.click(); pg.wait_for_timeout(25000)
    y0 = tab.bounding_box()["y"] + pg.evaluate("window.scrollY") - 20
    pg.screenshot(path=f"{OUT}/jlc_impedance_{STACK}_{PRESET}.png", full_page=True, clip={"x": 40, "y": y0, "width": 1420, "height": 720})
    body = pg.inner_text("body"); open(f"{OUT}/jlc_impedance_{STACK}_{PRESET}.txt", "w").write(body[body.find("Impedance Tolerance"):body.find("Online Chat")])
    b.close()
