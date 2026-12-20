"""Bench composites from top-view KiCad renders: carrier + RF1 (J1) | RF2 (J2) | LO (J3), to scale.

Geometry from the PCB files (mm, carrier-relative, y down from the carrier top edge):
carrier 220 x 100; slot sockets centred at x = 35, 110, 185, y = 7.5.
cards 95 x 65, header (on the bottom side) centred on the short edge, 7.5 mm in;
card face up, body overhanging outwards: card spans y = 15 .. -80.
"""
import sys
from collections import Counter
from pathlib import Path
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
from compose import gradient, frame  # noqa: E402

SRC = Path(sys.argv[1])
OUT = SRC / "final"
OUT.mkdir(exist_ok=True)
PX = 9.0  # output px per mm


def deshadow(im, thr=235):
    a = im.getchannel("A").point(lambda v: 255 if v >= thr else 0)
    im = im.copy()
    im.putalpha(a)
    return im


def mask_bbox(im):
    """Bounding box of solder-mask coloured pixels (the board outline, ignoring overhanging parts)."""
    px = im.load()
    w, h = im.size
    cnt = Counter()
    for y in range(0, h, 7):
        for x in range(0, w, 7):
            r, g, b, a = px[x, y]
            if a == 255:
                cnt[(r // 8, g // 8, b // 8)] += 1
    mc = [c * 8 + 4 for c in cnt.most_common(1)[0][0]]
    m = Image.new("L", im.size, 0)
    mp = m.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 255 and abs(r - mc[0]) + abs(g - mc[1]) + abs(b - mc[2]) < 45:
                mp[x, y] = 255
    m = m.filter(ImageFilter.MinFilter(5))  # drop stray matches outside the board
    return m.getbbox(), mc


def load_board(name, w_mm, h_mm, rotate=0):
    im = deshadow(Image.open(SRC / name).convert("RGBA"))
    if rotate:
        im = im.rotate(rotate, expand=True)
    bb, mc = mask_bbox(im)
    sx = (bb[2] - bb[0]) / w_mm
    sy = (bb[3] - bb[1]) / h_mm
    print(f"{name}: mask colour {mc}, scale x {sx:.2f} y {sy:.2f} px/mm (diff {100 * (sx / sy - 1):+.1f} %)")
    s = PX / ((sx + sy) / 2)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    bb = tuple(round(v * s) for v in bb)
    return im, bb


def shadow(im, blur=14, alpha=120):
    a = im.getchannel("A").point(lambda v: alpha if v > 8 else 0)
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.putalpha(a)
    return sh.filter(ImageFilter.GaussianBlur(blur))


def build(card_bottom_mm, tag):
    carrier, cbb = load_board("carrier_top_clear.png", 220, 100)
    lo, lbb = load_board("lo_top_clear.png", 65, 95, rotate=90)  # header edge to the bottom
    rf, rbb = load_board("rf_top_clear.png", 65, 95, rotate=90)
    x0, y0 = -15, card_bottom_mm - 95 - 15  # canvas origin in mm
    W, H = int((220 + 30) * PX), int((100 + 15 - y0) * PX)
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    def put(im, bb, x_mm, y_mm, cast=True):
        px = round((x_mm - x0) * PX) - bb[0]
        py = round((y_mm - y0) * PX) - bb[1]
        if cast:
            canvas.alpha_composite(shadow(im), (px + 10, py + 22))
        canvas.alpha_composite(im, (px, py))

    put(carrier, cbb, 0, 0)
    for xc, (im, bb) in zip((35, 110, 185), ((rf, rbb), (rf, rbb), (lo, lbb))):
        put(im, bb, xc - 32.5, card_bottom_mm - 95)
    img = frame(canvas)
    for bg, f in {
        "white": lambda s: Image.new("RGBA", s, (255, 255, 255, 255)),
        "lightgrey": lambda s: gradient(s, (246, 247, 249), (214, 218, 224)),
        "dark": lambda s: gradient(s, (58, 62, 70), (20, 22, 26)),
    }.items():
        out = f(img.size)
        out.alpha_composite(img)
        out.convert("RGB").save(OUT / f"bench_{tag}__{bg}.png", optimize=True)
    img.save(OUT / f"bench_{tag}__transparent.png", optimize=True)


if __name__ == "__main__":
    build(15, "assembled")   # cards plugged in
    build(-12, "exploded")   # cards lifted off, carrier fully visible
